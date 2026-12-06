# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

Code for "Acoustic Localization and Communication Using a MEMS Microphone for Low-cost and
Low-power Bio-inspired Underwater Robots" (IROS 2022, arXiv 2210.01089). GPS-like acoustic
pseudoranging: four underwater speakers play the same 10 ms 4.5-8.5 kHz linear up-chirp,
staggered by 200 ms (9600 samples at 48 kHz); a receiver with an ICS43434 I2S MEMS microphone
(Raspberry Pi Zero W) records 2 s, matched-filters against the chirp, picks the first peak
above 0.12 (normalized) per chirp, converts sample numbers to pseudoranges (c = 1480 m/s) and
solves position + receiver clock bias with a weighted Gauss-Newton least-squares.
Two plain Python 3 scripts, no package/build system.

## Files

- `transmitter.py` (Raspberry Pi 4 + USB sound card "CM106"): loads `/templates/10ms_chirp_seq.wav`
  with librosa and plays it with `soundcard` on channels 1-4 whenever the wall-clock second is :0x.
- `receiver.py` (Pi Zero W): at import creates a `<YYYY-MM-DDTHH:MM>/` folder and opens a PyAudio
  input stream (device index 4, 48 kHz, int16, mono). `main()` records 2 s at every :x9 second
  (`recorder()`), then `reader()` = matched filter with `templates/10ms_template.wav` + peak picking
  + `pseudorange()` (calls `compute_pos()`), appending the estimate to `results.txt`.
  Speaker positions are hard-coded in `pseudorange()`. `goertzel()` is unused.
- `templates/`: `10ms_template.wav` (480-sample chirp), `10ms_chirp_seq{,2}.wav` (4-channel, chirp on
  channel k at sample 9600*k, k=1..4).

## Known bugs in upstream code (not edited; worked around in docker/run_demo.py)

1. `receiver.py` uses `codecs.open` without `import codecs` -> NameError in `reader()`.
2. `pseudorange()` assigns `rrec_pos_est = ...` (typo) so the estimate is never updated: it always
   returns the initial guess `[1.5, 1.5, 1.5]`.
3. `reader()` passes raw sample numbers (`samples[i]/48000`) without subtracting the known
   9600-sample per-speaker offset described in the paper (Eq. 2), giving pseudoranges off by
   296 m per speaker index.
4. The Gauss-Newton loop stops when ANY of |dx|,|dy|,|dz| < 1 cm (`and` chain) and after 4
   iterations; it often stops before convergence or diverges from (1.5,1.5,1.5).
5. `transmitter.py` loads the 4-channel sequence with `mono=True`, so every speaker plays all four chirps.

## Docker (replication)

No hardware: the underwater acoustic channel is SIMULATED (`docker/simulate_channel.py`:
true range delays, unknown clock bias, 1/r spreading, image-source multipath for surface /
bottom / cylindrical wall of the paper's 7.3 m x 2.7 m tank, reverb tail, low-pass, noise,
int16). A PulseAudio null sink is the virtual microphone: the WAV is played with `paplay`
while the upstream `receiver.recorder()` records through PyAudio/PortAudio (ALSA pulse plugin).

```bash
docker build --progress=plain -t osrr/rpl-cmu__underwater-acoustic-pseudoranging:demo .
docker run --rm --cpus=3 --name osrr_uwpr osrr/rpl-cmu__underwater-acoustic-pseudoranging:demo
# options: -e DEMO_TRIALS=2 -e DEMO_SEED=1 -e DEMO_SNR_DB=15 -e DEMO_TX=1 (transmitter smoke test, waits for :00)
```

- `docker/run_demo.sh`: starts PulseAudio (sinks `tank` mono and `CM106` 4-ch), runs `run_demo.py`.
- `docker/run_demo.py`: 18 ground-truth positions from the paper's Tables I/II x `DEMO_TRIALS` x
  {direct-path-only 40 dB, tank multipath at `DEMO_SNR_DB`}; reports as-is `reader()` output,
  `minfix` (bugs 2+3 fixed, upstream loop) and `conv` (+ iterate to convergence from the paper's
  initial guess (0,0,1)); prints `[demo] RESULT: PASS|FAIL`.
- `docker/tx_smoke.py`: runs unmodified `transmitter.py` into the `CM106` null sink and counts chirps per channel.
CPU only, no GPU.
