"""Headless demo: synthesized (SIMULATED) tank recordings -> PulseAudio null sink ->
receiver.py's own PyAudio recorder() -> receiver.py's matched filter + pseudorange.

Variants reported per trial:
  as-is : receiver.reader() exactly as in the repo (only the missing `import codecs` is
          injected into the module namespace so it can write results.txt).
  minfix: same matched filter/peak picking code and the upstream compute_pos() Gauss-Newton
          step, with two bugs fixed (see CLAUDE.md): the 9600-sample (200 ms) per-speaker
          offset is subtracted from the chirp sample numbers (as described in the paper, Eq. 2),
          and the position update typo `rrec_pos_est` is corrected so the estimate is updated.
          Loop condition / 4-iteration cap / initial guess (1.5,1.5,1.5) unchanged.
  conv  : minfix + Gauss-Newton iterated until all steps < 1 cm (max 20) from the paper's
          initial guess (0,0,1).
"""
import codecs, contextlib, io, os, sys, subprocess, threading, time, random
import numpy as np
import soundfile as sf

sys.path.insert(0, '/opt/uwpr'); sys.path.insert(0, '/opt/uwpr/docker')
import pyaudio
import simulate_channel as sim

# ---- route PyAudio's hard-coded input_device_index=4 to the PulseAudio ALSA device ----
_orig_open = pyaudio.PyAudio.open
def _open(self, *a, **kw):
    idx = None
    for i in range(self.get_device_count()):
        info = self.get_device_info_by_index(i)
        if info['name'] in ('pulse', 'default') and info['maxInputChannels'] > 0:
            idx = i if idx is None or info['name'] == 'pulse' else idx
    print(f"[demo] PyAudio: receiver asked for device {kw.get('input_device_index')}, using "
          f"{idx} ({self.get_device_info_by_index(idx)['name']}) -> pulse source 'tank.monitor'")
    kw['input_device_index'] = idx
    return _orig_open(self, *a, **kw)
pyaudio.PyAudio.open = _open

WORK = '/tmp/uwpr_run'; os.makedirs(WORK, exist_ok=True); os.chdir(WORK)
os.symlink('/opt/uwpr/templates', 'templates') if not os.path.exists('templates') else None
import receiver   # creates <timestamp>/ folder and opens the PyAudio stream (module level)
receiver.codecs = codecs   # receiver.py uses codecs.open() without importing codecs

FS = 48000
SEED = int(os.environ.get('DEMO_SEED', '1'))
TRIALS = int(os.environ.get('DEMO_TRIALS', '2'))
SNR = float(os.environ.get('DEMO_SNR_DB', '15'))
rng = np.random.default_rng(SEED); random.seed(SEED)

# ground-truth receiver positions from the paper (Tables I and II)
POSITIONS = [(-1.90, 0.00, 1.87), (-1.20, 0.00, 1.87), (0.00, 0.00, 1.87), (1.80, 0.00, 1.87),
             (-1.10, -2.05, 1.87), (-0.30, -1.58, 1.87), (0.77, -0.77, 1.87), (2.45, 0.42, 1.87),
             (1.05, 1.05, 1.87), (0.00, 1.45, 1.87),
             (-1.90, 0.00, 1.23), (-1.90, 0.00, 2.36), (-1.20, 0.00, 1.23), (-1.20, 0.00, 2.36),
             (0.77, -0.77, 1.23), (0.77, -0.77, 2.36), (0.00, 1.45, 1.23), (0.00, 1.45, 2.36)]

template1, _ = sf.read('/opt/uwpr/templates/10ms_template.wav', dtype='float32')
seq = sim.load_sequence('/opt/uwpr/templates/10ms_chirp_seq.wav')


def detect_samples(path):
    """Identical to the matched-filter / first-peak logic inside receiver.reader()."""
    data, _ = sf.read(path, dtype='float32')
    r1 = np.abs(np.correlate(template1, data, mode='full')[len(template1) - 1:])[::-1]
    r1 = receiver.NormalizeData(r1)
    i, samples = 0, []
    while i < r1.size:
        if r1[i] > 0.12:
            samples.append(i); i += 9000
        else:
            i += 1
    return samples


def pseudorange_fixed(timings, rec_pose_init, converge=False):
    """receiver.pseudorange() with the `rrec_pos_est` typo fixed.
    converge=False: loop otherwise unchanged (stops when ANY |step| < 1 cm, max 4 iterations).
    converge=True : iterate until ALL |step| < 1 cm (max 20), as described in the paper."""
    sound_speed = 1480; bias_guess = 1.0
    pr = np.asarray(timings) * sound_speed
    rec_pos_est = np.asarray(rec_pose_init, float)
    res = [100, 100, 100, 1]; count = 0
    cond = (lambda r: np.any(np.abs(r[:3]) > 0.01)) if converge else \
           (lambda r: np.abs(r[0]) > 0.01 and np.abs(r[1]) > 0.01 and np.abs(r[2]) > 0.01)
    while cond(res) and count < (20 if converge else 4):
        d, A, b = receiver.compute_pos(pr, sim.BEACONS, rec_pos_est, bias_guess)
        res = d[0:4]
        rec_pos_est = rec_pos_est + d[0:3].T
        bias_guess = bias_guess + res[3]; count += 1
        gdop = np.sqrt(np.trace(np.linalg.inv(A.T @ A)))
        if gdop > 1000:
            break
    return rec_pos_est, bias_guess


def gdop_at(p):
    R = np.linalg.norm(sim.BEACONS - p, axis=1)
    A = np.hstack([(p - sim.BEACONS) / R[:, None], np.ones((4, 1))])
    return float(np.sqrt(np.trace(np.linalg.inv(A.T @ A))))


def record_trial(wav_path, rec_path):
    delay = random.uniform(0.1, 0.5)   # unknown transmit time w.r.t. recording start (clock bias)
    def play():
        time.sleep(delay)
        subprocess.run(['paplay', '--device=tank', wav_path], check=True)
    th = threading.Thread(target=play); th.start()
    receiver.recorder(rec_path)        # upstream: 2 s, 48 kHz, int16 via PyAudio
    th.join()
    return delay


results = []
VARIANTS = [('minfix', [1.5, 1.5, 1.5], False),   # typo + offset fixed, upstream loop & init
            ('conv', [0.0, 0.0, 1.0], True)]       # + iterate to convergence, paper's init (0,0,1)
txt = os.path.join(WORK, receiver.txt_name)
print(f"[demo] SIMULATED underwater channel: tank D=7.3 m x 2.7 m, c=1480 m/s, SNR={SNR} dB, "
      f"seed={SEED}, {len(POSITIONS)} positions x {TRIALS} trial(s) x 2 channel models")
for mode in ('direct', 'tank'):
    for pi, gt in enumerate(POSITIONS):
        gt = np.array(gt)
        for t in range(TRIALS):
            y = sim.synthesize(gt, seq, snr_db=(40.0 if mode == 'direct' else SNR),
                               multipath=(mode == 'tank'), rng=rng)
            wav = f'{WORK}/tx_{mode}_{pi}_{t}.wav'; rec = f'{WORK}/{receiver.fldr_name}/rx_{mode}_{pi}_{t}.wav'
            sf.write(wav, y, FS, subtype='PCM_16')
            record_trial(wav, rec)
            # ---- as-is upstream reader() ----
            asis = None
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    receiver.reader(rec, txt, template1)
                with open(txt) as f:
                    asis = f.read().strip().splitlines()[-1]
            except Exception as e:
                asis = f'ERROR {type(e).__name__}: {e}'
            # ---- fixed ----
            s = detect_samples(rec)
            line = f"[demo] {mode:6s} pos{pi+1:02d} gt=({gt[0]:+.2f},{gt[1]:+.2f},{gt[2]:.2f}) GDOP={gdop_at(gt):5.2f}"
            for var, init, conv in VARIANTS:
                est = None
                if len(s) >= 4:
                    timings = [(s[k] - 9600 * k) / FS for k in range(4)]
                    try:
                        est, _ = pseudorange_fixed(timings, init, conv)
                    except np.linalg.LinAlgError:
                        est = None
                if est is None or not np.all(np.isfinite(est)):
                    err = xy = np.nan; line += f" | {var}: FAIL(peaks={len(s)})"
                else:
                    err = float(np.linalg.norm(est - gt)); xy = float(np.linalg.norm(est[:2] - gt[:2]))
                    line += f" | {var}: ({est[0]:+.2f},{est[1]:+.2f},{est[2]:.2f}) e={err:.3f}"
                results.append((mode, var, pi, err, xy))
            print(line + f" | as-is reader(): {asis}")

print("[demo] ---------------- summary (fixed pipeline) ----------------")
ok = True
for mode in ('direct', 'tank'):
    for var, _, _ in VARIANTS:
        e = np.array([r[3] for r in results if r[0] == mode and r[1] == var])
        xy = np.array([r[4] for r in results if r[0] == mode and r[1] == var])
        inb = np.nan_to_num(e, nan=99) <= 2.0
        print(f"[demo] {mode:6s} {var:6s}: solved {inb.sum()}/{len(e)} within 2 m (rest diverged/out of bounds); "
              f"mean 3D err {np.mean(e[inb]):.3f} m (std {np.std(e[inb]):.3f}), 3D RMSE {np.sqrt(np.mean(e[inb]**2)):.3f} m, "
              f"XY RMSE {np.sqrt(np.mean(xy[inb]**2)):.3f} m, median {np.median(e[inb]):.3f} m")
        if mode == 'tank' and var == 'conv':
            ok = inb.sum() >= 0.8 * len(e) and np.mean(e[inb]) < 1.0
print("[demo] paper (real tank, config. 1-3): mean error 0.345 m (std 0.228 m); Table I mean RMSE 0.276 m, XY RMSE 0.190 m")
asis_vals = set(r for r in open(txt).read().split('\n') if r)
print(f"[demo] as-is receiver.reader() distinct outputs over all trials: {sorted(asis_vals)}")
print(f"[demo] RESULT: {'PASS' if ok else 'FAIL'} (criterion: tank channel, 'conv' variant, >=80% trials in bounds, mean 3D error < 1.0 m, i.e. same order as the paper)")
receiver.stream.close(); receiver.audio.terminate()
