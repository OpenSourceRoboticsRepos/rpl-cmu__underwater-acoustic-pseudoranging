---
venue: IROS
year: 2022
repo: rpl-cmu__underwater-acoustic-pseudoranging
url: https://github.com/rpl-cmu/underwater-acoustic-pseudoranging
commit: 0b8937c
paper: Acoustic Localization and Communication Using a MEMS Microphone for Low-cost and Low-power Bio-inspired Underwater Robots
languages: Python
ros: none
upstream_docker: none
replication_files: CLAUDE.md, Dockerfile, docker/run_demo.sh, docker/run_demo.py, docker/simulate_channel.py, docker/tx_smoke.py
base_image: python:3.10-slim-bookworm
gpu_required: "no"
data: synthetic (simulated tank recordings built from the repo's chirp templates)
demo: simulated 7.3 m x 2.7 m tank channel -> PulseAudio virtual mic -> upstream receiver.py recorder()/matched filter/pseudorange at the paper's 18 ground-truth positions; plus transmitter.py smoke test into a virtual 4-ch sink
run_command: docker build --progress=plain -t osrr/rpl-cmu__underwater-acoustic-pseudoranging:demo . && docker run --rm --cpus=3 --name osrr_uwpr [-e DEMO_TX=1] osrr/rpl-cmu__underwater-acoustic-pseudoranging:demo
result: partial
result_detail: Simulated channel only; upstream reader() as-is always returns its initial guess [1.5,1.5,1.5] (typo bug); with 2 bug fixes + converged GN, tank-multipath sim gives 33/36 in-bounds fixes, mean 3D error 0.75 m (std 0.46), XY RMSE 0.41 m vs paper 0.345 m (std 0.228), XY RMSE ~0.19 m; direct-path-only 0.31 m
fixes: inject missing `import codecs` into receiver module; route hard-coded PyAudio device 4 to PulseAudio null-sink monitor (virtual mic); harness fixes `rrec_pos_est` typo and subtracts the 9600-sample per-speaker offset (paper Eq. 2); GN iterated to convergence from paper's init (0,0,1); /templates copy for transmitter.py absolute path
image_size: 1.0 GB
build_minutes: 2
work_minutes: 25
date: "2026-12-06"
---

## Summary

The repository contains two Raspberry Pi scripts (`transmitter.py`, `receiver.py`) and the
chirp templates for GPS-like acoustic pseudoranging with a MEMS microphone. The hardware
(4 Lubell UW30 speakers, USB sound card, Pi Zero W + ICS43434 I2S mic, water tank) is out of
reach, so **the underwater acoustic channel is simulated**: the transmitted 4-channel chirp
sequence from `templates/10ms_chirp_seq.wav` is delayed by the true ranges (c = 1480 m/s) plus an
unknown clock bias, attenuated (1/r), given image-source multipath of the paper's cylindrical
tank (surface, bottom, wall, double bounces), a diffuse reverb tail, a low-pass for the membrane-
covered mic port and white noise (15 dB SNR w.r.t. the weakest direct chirp), at 48 kHz/int16.
The WAV is played with `paplay` into a PulseAudio null sink inside the container while the
upstream `receiver.recorder()` records the sink monitor through PyAudio/PortAudio, then the
upstream `reader()` and a bug-fixed copy of the pseudorange step are evaluated.

The upstream receiver as published cannot localize: `pseudorange()` never updates the estimate
(`rrec_pos_est` typo) and returns the initial guess `[1.5, 1.5, 1.5]` in all 72 trials; in
addition the per-speaker 200 ms offset is not removed, `codecs` is not imported, and the
Gauss-Newton loop stops early. With the offset and typo fixed and the solver iterated to
convergence, the pipeline localizes at all 18 paper positions; the error on the simulated
tank is about 2x the paper's real-tank figure. Hence `partial`.

## Repository

- `receiver.py`: PyAudio recording (2 s, 48 kHz, device index 4), matched filter with
  `templates/10ms_template.wav` (10 ms 4.4-8.5 kHz up-chirp), first-peak > 0.12 picking with
  9000-sample skip, weighted Gauss-Newton pseudorange solver (`compute_pos`, speaker positions
  hard-coded), results to `<timestamp>/results.txt`. Runs forever triggered by wall-clock seconds.
- `transmitter.py`: plays `/templates/10ms_chirp_seq.wav` via `soundcard` on "CM106" at :0x seconds.
- `templates/`: 4-channel sequence, chirp k on channel k at sample 9600*k.
- No dependencies file; README lists numpy, librosa, soundcard, soundfile, pyaudio.

## Steps

1. Read the code and the paper (arXiv 2210.01089): 10 ms 4.5-8.5 kHz chirp, 200 ms stagger,
   48 kHz, c = 1480 m/s, tank D 7.3 m x 2.7 m; results mean error 0.345 m (std 0.228 m),
   Table I mean RMSE 0.276 m / XY RMSE 0.190 m; Configs 2/3 RMSE 0.393/0.351 m.
2. Found upstream bugs by reading and then confirming in the container:
   - `NameError: codecs` in `reader()` (missing import) -> injected `receiver.codecs = codecs`.
   - `rrec_pos_est = rec_pos_est + delta` typo -> as-is result is always `[1.5, 1.5, 1.5]`.
   - timings are `samples[i]/48000`, without the "known 9600 sample delay" adjustment of the paper.
   - loop `while |dx|>0.01 and |dy|>0.01 and |dz|>0.01 and count<4`: with *perfect* pseudoranges
     from init (1.5,1.5,1.5) it stopped at (-1.675, 0.305, 2.293) for truth (-1.9, 0, 1.87), and at
     some positions `compute_pos` hits a singular matrix; iterating to convergence fixes this.
   - `transmitter.py` loads the sequence with `mono=True`: the smoke test confirms every output
     channel carries all 4 chirps (spacings 9600 samples), contrary to the paper's one-chirp-per-speaker
     design. The simulation uses the per-channel sequence as in the WAV.
3. Dockerfile on python:3.10-slim-bookworm with pulseaudio, libasound2-plugins, portaudio19-dev;
   pip numpy 1.26.4, scipy 1.11.4, librosa 0.10.1, soundfile 0.12.1, SoundCard 0.4.2, PyAudio 0.2.14.
   Built first try (~2 min).
4. PyAudio's hard-coded `input_device_index=4` is redirected (monkey-patch of `PyAudio.open`) to the
   ALSA `pulse` device; PulseAudio default source = `tank.monitor`.
5. First run: plumbing OK (receiver records the virtual mic, detects 4 chirps every trial), but the
   upstream-loop variant diverged at 4-5 of 18 positions -> added the `conv` variant.
6. Transmitter smoke test first showed 0 chirps: librosa import took longer than the 4 s window on the
   loaded host -> window widened to 20 s around :00.
7. Debug of the detector with a direct-path-only, 40 dB channel: the first-crossing-of-0.12-of-global-max
   picker lags the true onset by ~460 samples with +-7 samples spread between speakers (amplitude-
   dependent), i.e. up to ~0.2 m pseudorange error even without multipath; this is inherent to the method.

## Result

Final run (load average 6.5-8.7 on the host, `--cpus=3`, 3 min 51 s including ~60 s for the transmitter test):

```
[demo] PyAudio: receiver asked for device 4, using 0 (pulse) -> pulse source 'tank.monitor'
[demo] SIMULATED underwater channel: tank D=7.3 m x 2.7 m, c=1480 m/s, SNR=15.0 dB, seed=1, 18 positions x 2 trial(s) x 2 channel models
[demo] tank   pos01 gt=(-1.90,+0.00,1.87) GDOP= 5.40 | minfix: (-2.46,+0.25,2.22) e=0.705 | conv: (-2.48,+0.25,2.23) e=0.724 | as-is reader(): [1.5, 1.5, 1.5]
[demo] tank   pos02 gt=(-1.20,+0.00,1.87) GDOP= 4.90 | minfix: (-1.27,+0.22,2.42) e=0.593 | conv: (-1.27,+0.22,2.42) e=0.594 | as-is reader(): [1.5, 1.5, 1.5]
...
[demo] direct minfix: solved 26/36 within 2 m (rest diverged/out of bounds); mean 3D err 0.298 m (std 0.424), 3D RMSE 0.518 m, XY RMSE 0.164 m, median 0.127 m
[demo] direct conv  : solved 34/36 within 2 m (rest diverged/out of bounds); mean 3D err 0.313 m (std 0.396), 3D RMSE 0.505 m, XY RMSE 0.200 m, median 0.238 m
[demo] tank   minfix: solved 27/36 within 2 m (rest diverged/out of bounds); mean 3D err 0.713 m (std 0.516), 3D RMSE 0.880 m, XY RMSE 0.353 m, median 0.491 m
[demo] tank   conv  : solved 33/36 within 2 m (rest diverged/out of bounds); mean 3D err 0.749 m (std 0.455), 3D RMSE 0.877 m, XY RMSE 0.411 m, median 0.658 m
[demo] paper (real tank, config. 1-3): mean error 0.345 m (std 0.228 m); Table I mean RMSE 0.276 m, XY RMSE 0.190 m
[demo] as-is receiver.reader() distinct outputs over all trials: ['[1.5, 1.5, 1.5]']
[demo] RESULT: PASS (criterion: tank channel, 'conv' variant, >=80% trials in bounds, mean 3D error < 1.0 m, i.e. same order as the paper)
[tx] transmitter.py output: [<Speaker tank (1 channels)>, <Speaker CM106 (4 channels)>] | <Speaker CM106 (4 channels)> | <Speaker tank (1 channels)> | 00 | 01
[tx] output channel 1: 8 chirps, spacings (samples) [9600, 9600, 9600, 107101, 9600, 9600, 9600]
... (channels 2-4 identical)
```

As in the paper, the error is dominated by depth (z): XY RMSE is about half of the 3D RMSE (the code's
speaker set has only ~1.9 m height spread). XY error in the direct-path case (0.20 m) matches the paper's
XY RMSE (0.19 m); with the simulated tank multipath the 3D error (0.75 m mean) is ~2x the paper's 0.345 m.

## How to reproduce

```bash
git clone -b osrr-replication https://github.com/OpenSourceRoboticsRepos/rpl-cmu__underwater-acoustic-pseudoranging.git
cd rpl-cmu__underwater-acoustic-pseudoranging
docker build --progress=plain -t osrr/rpl-cmu__underwater-acoustic-pseudoranging:demo .
docker run --rm --cpus=3 --name osrr_uwpr osrr/rpl-cmu__underwater-acoustic-pseudoranging:demo
# options: -e DEMO_TRIALS=2 -e DEMO_SEED=1 -e DEMO_SNR_DB=15 ; -e DEMO_TX=1 adds the transmitter.py smoke test (waits up to 60 s for :00)
```

Build log: /data/ecervera/replication_scratch/rpl-cmu__underwater-acoustic-pseudoranging/build3.log; run log run3.log in the same folder.

## Limitations / notes

- **The underwater acoustic channel is simulated** (image-source model with hand-chosen reflection
  coefficients, reverb level, SNR); no real speakers, water or MEMS microphone. Agreement with the paper
  is therefore only order-of-magnitude; the channel was not tuned to match the paper.
- Speaker positions are the ones hard-coded in `receiver.py` (which of the paper's three
  configurations they correspond to is not stated); ground-truth receiver positions are from Tables I/II.
- The paper's accuracy cannot be obtained from the published code without fixes: as-is, `reader()`
  always outputs the initial guess. The fixes live only in `docker/run_demo.py` (upstream files untouched);
  the matched filter / peak picking and `compute_pos()` are the upstream ones.
- The two trials per position differ only in noise/bias realization; the multipath geometry is
  deterministic, so trial-to-trial variance is small.
- Acoustic motion-command communication (shorter chirps) is not in the repository and was not tested.
- `main()` loops forever on wall-clock triggers; the demo calls `recorder()`/`reader()` directly instead.
- CPU only; no GPU needed.
