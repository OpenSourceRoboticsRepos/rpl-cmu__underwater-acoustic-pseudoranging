"""Smoke test of the UNMODIFIED transmitter.py: it plays /templates/10ms_chirp_seq.wav through
SoundCard to a speaker named "CM106" (here a 4-channel PulseAudio null sink) during seconds
:00-:09 of every minute. We wait for the next minute, record the sink monitor and count the
chirps seen on each of the 4 output channels."""
import subprocess, time, datetime, numpy as np, soundfile as sf
now = datetime.datetime.now()
wait = 60 - now.second - now.microsecond / 1e6 - 15.0
if wait < 0: wait += 60
print(f"[tx] waiting {wait:.1f} s for the next :00 second (transmitter.py plays at :0x)", flush=True)
time.sleep(max(wait, 0))
rec = subprocess.Popen(['parecord', '--device=CM106.monitor', '--channels=4', '--rate=48000',
                        '--format=s16le', '--file-format=wav', '/tmp/tx_rec.wav'])
tx = subprocess.Popen(['python3', '-u', '/opt/uwpr/transmitter.py'], cwd='/opt/uwpr',
                      stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
time.sleep(20.0)   # librosa import (can take >10 s on a loaded host) + plays at :00-:05
tx.terminate(); rec.terminate(); out = tx.communicate()[0]; rec.wait()
print('[tx] transmitter.py output:', ' | '.join(l for l in out.splitlines() if l.strip())[:600])
x, sr = sf.read('/tmp/tx_rec.wav'); t, _ = sf.read('/opt/uwpr/templates/10ms_template.wav')
for ch in range(x.shape[1]):
    r = np.abs(np.correlate(x[:, ch], t, 'valid')); thr = 0.5 * r.max() if r.max() > 0 else 1
    pk, i = [], 0
    while i < len(r):
        if r[i] > thr: pk.append(i); i += 4000
        else: i += 1
    print(f"[tx] output channel {ch+1}: {len(pk)} chirps, spacings (samples) {np.diff(pk)[:8].tolist()}")
print("[tx] NOTE: transmitter.py loads the 4-channel sequence with librosa mono=True, so every speaker "
      "channel carries all 4 chirps; the paper/receiver assume speaker k emits only chirp k "
      "(the simulated channel uses the per-channel sequence as in the WAV file).")
