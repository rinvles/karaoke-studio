"""Basit ritim analizi (sadece numpy): tempo (BPM) ve vuruş zamanları."""
from __future__ import annotations

import numpy as np

SR = 44100


def _flux(S):
    f = np.maximum(0, np.diff(S, axis=0)).sum(1)
    f = np.concatenate([[0], f])
    f -= np.convolve(f, np.ones(16) / 16, "same")  # yavaş değişimi çıkar
    f = np.maximum(f, 0)
    return f / (f.max() or 1)


def onset_envelope(x: np.ndarray, n: int = 2048, hop: int = 512):
    """Döner: (tam bant zarfı, alçak bant zarfı [davul/bas], kare/sn)."""
    m = x.mean(1) if x.ndim == 2 else x
    if len(m) < n * 4:
        return np.zeros(1), np.zeros(1), SR / hop
    frames = 1 + (len(m) - n) // hop
    idx = np.arange(n)[None, :] + (np.arange(frames) * hop)[:, None]
    S = np.abs(np.fft.rfft(m[idx] * np.hanning(n), axis=1))
    full = _flux(np.log1p(S[:, : n // 4] * 10))         # ~0-5.5 kHz
    low = _flux(np.log1p(S[:, 1:12] * 10))              # ~20-250 Hz (kick, bas)
    return full, low, SR / hop


def analyze(x: np.ndarray) -> dict | None:
    """x: (N,2). Döner: {bpm, beat (sn), beats: [sn...], conf} ya da None."""
    env, low, fps = onset_envelope(x)
    if len(env) < fps * 4:
        return None
    ac = np.correlate(env, env, "full")[len(env) - 1:]
    lags = np.arange(len(ac)) / fps                  # sn
    bpm_all = 60 / np.maximum(lags, 1e-9)
    ok = (bpm_all >= 70) & (bpm_all <= 180)
    if not ok.any():
        return None
    # dans müziğine yakın tempoları hafifçe tercih et
    w = np.exp(-0.5 * (np.log2(bpm_all / 118) / 0.9) ** 2)
    score = np.where(ok, ac * w, -1)
    lag = int(np.argmax(score))
    conf = float(ac[lag] / (ac[0] or 1))
    # kare altı hassasiyet: tepe etrafında parabol + katlarındaki tepelerin ortalaması
    def peak(k):
        c = int(round(k))
        if c < 1 or c + 1 >= len(ac):
            return None
        c = c - 1 + int(np.argmax(ac[c - 1:c + 2]))
        if c < 1 or c + 1 >= len(ac):
            return None
        y0, y1, y2 = ac[c - 1], ac[c], ac[c + 1]
        d = 0.5 * (y0 - y2) / (y0 - 2 * y1 + y2) if (y0 - 2 * y1 + y2) != 0 else 0
        return c + float(np.clip(d, -0.5, 0.5))
    ests = []
    for m in (1, 2, 3, 4):
        pk = peak(lag * m)
        if pk:
            ests.append(pk / m)
    period_f = float(np.median(ests)) if ests else float(lag)   # kare cinsinden
    # vuruş fazı: kesirli adımlarla, ara değerlenmiş zarf üzerinde tarak
    idx = np.arange(len(env))
    def spikes(e):
        # sadece ani vuruşları bırak (yerel tepeler), yavaş kabarmaları at
        pk = (e > np.roll(e, 1)) & (e >= np.roll(e, -1)) & (e > 0.15)
        sp = np.where(pk, e, 0.0)
        return np.convolve(sp, [0.25, 0.5, 1.0, 0.5, 0.25], "same")
    phase_env = 2.0 * spikes(low) + spikes(env)   # vuruşlar genelde davul/basta
    best, best_s = 0.0, -1.0
    for ph in np.arange(0, period_f, 0.25):
        pos = np.arange(ph, len(env) - 1, period_f)
        sc = np.interp(pos, idx, phase_env).sum()
        if sc > best_s:
            best, best_s = ph, sc
    period = period_f / fps
    beats = np.arange(best, len(env) - 1, period_f) / fps
    beats = beats + (2048 / 2) / SR     # zarf karesi, pencerenin ortasındaki olayı gösterir
    return {"bpm": round(60 / period, 2), "beat": period, "beats": beats.tolist(), "conf": round(conf, 3)}
