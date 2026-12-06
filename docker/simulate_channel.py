"""Simulated underwater acoustic channel (NO real water / hardware involved).

Builds what the receiver's MEMS microphone would record in a cylindrical water tank
(paper: diameter 7.3 m, depth 2.7 m) when the four speakers play the 4-channel chirp
sequence templates/10ms_chirp_seq.wav (10 ms 4.5-8.5 kHz up-chirp, speaker k at sample
9600*k, k=1..4).

Per speaker: direct path + image-source reflections (water surface, tank bottom, cylindrical
wall approximated by its tangent plane, surface-bottom double bounce), 1/r spreading,
fractional-sample delays, a diffuse exponentially decaying reverberation tail, a mild
low-pass (membrane-covered MEMS port), white noise at a given SNR and 16-bit quantisation.
"""
import numpy as np
import soundfile as sf

FS = 48000
C_WATER = 1480.0
TANK_R = 7.3 / 2
TANK_DEPTH = 2.7   # bottom at z=0, surface at z=2.7

# speaker positions hard-coded in receiver.py pseudorange()
BEACONS = np.array([[-2.42, -2.42, 2.1376],
                    [-2.42, 2.42, 2.0],
                    [2.42, 2.420, 0.20144],
                    [3.42, 0, 1.5494]])


def frac_delay(x, delay_samples, n_out):
    """Delay x by a (fractional) number of samples using an FFT phase shift."""
    n = int(2 ** np.ceil(np.log2(n_out + len(x) + 16)))
    X = np.fft.rfft(x, n)
    f = np.fft.rfftfreq(n)
    y = np.fft.irfft(X * np.exp(-2j * np.pi * f * delay_samples), n)
    return y[:n_out]


def image_paths(src, rcv, multipath=True):
    """Return list of (path_length, reflection_coeff) for direct + first/second-order images."""
    paths = [(np.linalg.norm(src - rcv), 1.0)]
    if not multipath:
        return paths
    sx, sy, sz = src
    imgs = [
        (np.array([sx, sy, 2 * TANK_DEPTH - sz]), -0.85),          # water surface (pressure release)
        (np.array([sx, sy, -sz]), 0.6),                             # tank bottom
        (np.array([sx, sy, 2 * TANK_DEPTH + sz]), -0.5),            # surface->bottom
        (np.array([sx, sy, -2 * TANK_DEPTH + sz]), -0.5),           # bottom->surface
    ]
    # cylindrical wall: mirror across the tangent plane at the wall point closest to the receiver
    # and at the wall point closest to the source
    for p in (rcv, src):
        r = np.hypot(p[0], p[1])
        nrm = np.array([p[0] / r, p[1] / r, 0.0]) if r > 1e-6 else np.array([1.0, 0, 0])
        d = TANK_R - np.dot(src, nrm)
        imgs.append((src + 2 * d * nrm, 0.45))
    for img, g in imgs:
        paths.append((np.linalg.norm(img - rcv), g))
    return paths


def synthesize(rcv, seq, lead_s=0.05, dur_s=1.3, snr_db=15.0, multipath=True, reverb_db=-18.0,
               rng=None, c_true=C_WATER):
    """seq: (N,4) transmitted sequence. Returns mono float signal at FS."""
    rng = np.random.default_rng() if rng is None else rng
    n_out = int(dur_s * FS)
    y = np.zeros(n_out)
    lead = lead_s * FS
    direct_amp = []
    for k in range(4):
        s = seq[:, k]
        for j, (L, g) in enumerate(image_paths(BEACONS[k], np.asarray(rcv, float), multipath)):
            amp = g / max(L, 0.1)
            if j == 0:
                direct_amp.append(abs(amp))
            y += amp * frac_delay(s, lead + L / c_true * FS, n_out)
        if multipath and reverb_db is not None:
            # diffuse tail: exp-decaying noise (T60 ~ 60 ms) starting ~3 ms after the direct path
            L0 = np.linalg.norm(BEACONS[k] - rcv)
            nt = int(0.08 * FS)
            tail = rng.standard_normal(nt) * np.exp(-np.arange(nt) / (0.06 * FS / 6.9))
            tail *= 10 ** (reverb_db / 20) / L0 / np.sqrt(np.mean(tail[:480] ** 2))
            h = np.zeros(nt + 150); h[150:] = tail
            y += frac_delay(np.convolve(s, h)[:len(s) + 150 + nt], lead + L0 / c_true * FS, n_out) * 0.05
    # membrane-covered MEMS port: gentle 1st-order low-pass at 12 kHz
    Y = np.fft.rfft(y); f = np.fft.rfftfreq(len(y), 1 / FS)
    y = np.fft.irfft(Y / (1 + 1j * f / 12000.0), len(y))
    # noise relative to the weakest direct chirp (chirp rms ~0.707 * amplitude)
    sig_rms = 0.707 * min(direct_amp)
    y += rng.standard_normal(n_out) * sig_rms * 10 ** (-snr_db / 20)
    y *= 0.5 / np.max(np.abs(y))
    return y


def load_sequence(path):
    seq, sr = sf.read(path, dtype='float64')
    assert sr == FS and seq.shape[1] == 4
    return seq


if __name__ == '__main__':
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument('--seq', default='templates/10ms_chirp_seq.wav')
    ap.add_argument('--pos', type=float, nargs=3, required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--snr', type=float, default=15.0)
    ap.add_argument('--no-multipath', action='store_true')
    a = ap.parse_args()
    y = synthesize(np.array(a.pos), load_sequence(a.seq), snr_db=a.snr, multipath=not a.no_multipath)
    sf.write(a.out, y, FS, subtype='PCM_16')
