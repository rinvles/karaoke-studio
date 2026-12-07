"""Şarkılar arası geçişler: giden şarkının sonu (out) ile gelen şarkının başı (inn)
aynı uzunlukta üst üste bindirilir ve karıştırılır.

- crossfade : eşit güçlü klasik geçiş
- dj        : giden şarkıya yükselen yüksek geçiren filtre, ortada bas değişimi
              (giden şarkının bası kesilir, gelenin bası girer)
- echo      : giden şarkı yankıyla söner, gelen şarkı içeri girer
- creative  : ritme oturan "loop roll": giden şarkının ölçüsü giderek sıklaşan
              tekrarlarla döner (1/2 → 1/4 → 1/8 → 1/16), filtre ve yükselen gürültüyle
              gerilim artar, yeni şarkı tam vuruşunda "drop" ile girer (roll() + impact())
"""
from __future__ import annotations

import numpy as np

SR = 44100
BASS_HZ = 180.0


def _smooth(a, b, t):
    x = np.clip((t - a) / max(1e-6, b - a), 0, 1)
    return x * x * (3 - 2 * x)


def spectral(x: np.ndarray, gain_fn, n: int = 2048, hop: int = 512) -> np.ndarray:
    """Zamanla değişen frekans kazancı uygular (STFT). x: (N, 2) float32.
    gain_fn(t, f) -> kazanç; t: (kare, 1) 0..1, f: (1, bin) Hz."""
    N = len(x)
    if N < n:
        return x
    win = np.sqrt(np.hanning(n + 1)[:-1]).astype(np.float32)  # analiz+sentez = Hann
    pad = np.pad(x, ((n, n + hop), (0, 0)))
    frames = 1 + (len(pad) - n) // hop
    t = ((np.arange(frames) * hop + n / 2 - n) / N).clip(0, 1)[:, None]
    f = np.fft.rfftfreq(n, 1 / SR)[None, :]
    G = gain_fn(t, f).astype(np.float32)
    out = np.zeros_like(pad)
    norm = np.zeros(len(pad), np.float32)
    idx = np.arange(n)[None, :] + (np.arange(frames) * hop)[:, None]
    for ch in range(2):
        fr = pad[idx, ch] * win
        spec = np.fft.rfft(fr, axis=1) * G
        y = np.fft.irfft(spec, n=n, axis=1).astype(np.float32) * win
        np.add.at(out[:, ch], idx.ravel(), y.ravel())
    np.add.at(norm, idx.ravel(), np.tile(win * win, frames))
    out /= np.maximum(norm, 1e-3)[:, None]
    return out[n:n + N]


def _echo(x: np.ndarray, delay: float = 0.375, feedback: float = 0.55, taps: int = 10) -> np.ndarray:
    d = int(delay * SR)
    y = x.copy()
    for k in range(1, taps + 1):
        if k * d >= len(x):
            break
        y[k * d:] += x[: len(x) - k * d] * (feedback ** k)
    return y


def mix(out: np.ndarray, inn: np.ndarray, mode: str) -> np.ndarray:
    """out ve inn aynı uzunlukta (N, 2). Karışık N örnek döndürür."""
    N = min(len(out), len(inn))
    out, inn = out[:N].astype(np.float32), inn[:N].astype(np.float32)
    if N == 0:
        return out
    t = np.linspace(0, 1, N, dtype=np.float32)[:, None]

    if mode == "dj":
        def g_out(tt, f):
            fc = 20.0 * (900.0 / 20.0) ** (tt ** 1.6)          # 20 Hz -> 900 Hz yükselen filtre
            hp = 1 / (1 + (fc / np.maximum(f, 1)) ** 4)
            bass_kill = 1 - _smooth(0.42, 0.55, tt) * (f < BASS_HZ)
            return hp * bass_kill

        def g_in(tt, f):
            bass_in = np.where(f < BASS_HZ, _smooth(0.45, 0.62, tt), 1.0)
            return bass_in

        o = spectral(out, g_out) * np.cos(np.pi / 2 * _smooth(0.25, 1.0, t))
        i = spectral(inn, g_in) * np.sin(np.pi / 2 * _smooth(0.0, 0.55, t))
        y = o + i
    elif mode == "echo":
        dry_env = 1 - _smooth(0.2, 0.35, t)                     # kuru ses kesilir, yankı kalır
        dry = out * dry_env
        wet = _echo(dry)
        wet = spectral(wet, lambda tt, f: 1 / (1 + (250.0 / np.maximum(f, 1)) ** 2))  # yankılardan bası al
        o = dry + (wet - dry) * 0.9
        o *= (1 - _smooth(0.55, 1.0, t))
        i = inn * np.sin(np.pi / 2 * _smooth(0.08, 0.5, t))
        y = o + i
    else:  # crossfade
        y = out * np.cos(np.pi / 2 * t) + inn * np.sin(np.pi / 2 * t)

    return soft_limit(y)


def soft_limit(y: np.ndarray, knee: float = 0.9) -> np.ndarray:
    a = np.abs(y)
    over = a > knee
    if over.any():
        y = y.copy()
        y[over] = np.sign(y[over]) * (knee + (1 - knee) * np.tanh((a[over] - knee) / (1 - knee)))
    return y


# ---------------------------------------------------------------- yaratıcı geçiş

ROLL = [(2, 2), (1, 2), (0.5, 2), (0.25, 4), (0.125, 4)]   # (parça uzunluğu [vuruş], tekrar) — toplam 8 vuruş
ROLL_BEATS = sum(a * b for a, b in ROLL)


def roll(src: np.ndarray, beat: float) -> np.ndarray:
    """src: kesilen vuruştan başlayan en az 4 vuruşluk ses. 8 vuruşluk roll döndürür."""
    b = int(beat * SR)
    edge = int(0.003 * SR)
    parts = []
    for size, rep in ROLL:
        n = max(edge * 3, int(size * b))
        chunk = src[:n].copy()
        if len(chunk) < n:
            chunk = np.pad(chunk, ((0, n - len(chunk)), (0, 0)))
        ramp = np.linspace(0, 1, edge, dtype=np.float32)[:, None]
        chunk[:edge] *= ramp
        chunk[-edge:] *= ramp[::-1]
        parts += [chunk] * rep
    y = np.concatenate(parts)
    N = len(y)
    # yükselen yüksek geçiren filtre: bas yavaşça çekilir
    y = spectral(y, lambda tt, f: 1 / (1 + ((25.0 * (1600 / 25.0) ** (tt ** 2)) / np.maximum(f, 1)) ** 4))
    t = np.linspace(0, 1, N, dtype=np.float32)[:, None]
    y *= (0.95 + 0.2 * t)
    # yükselen gürültü (riser)
    rng = np.random.default_rng(7)
    noise = rng.normal(0, 1, (N, 2)).astype(np.float32)
    noise = spectral(noise, lambda tt, f: np.exp(-0.5 * (np.log2(np.maximum(f, 1) / (400 * 2 ** (4 * tt))) / 0.8) ** 2))
    noise *= (t ** 2.2) * 0.12 / (np.abs(noise).mean() * 3 + 1e-6)
    y = y + noise
    # drop'tan hemen önce yarım vuruşluk nefes (sessizlik)
    gap = int(0.5 * b)
    y[N - gap:] *= np.linspace(1, 0, gap, dtype=np.float32)[:, None] ** 3
    return soft_limit(y)


def impact(n: int) -> np.ndarray:
    """Drop anında vurgulu alçak 'bum'."""
    t = np.arange(n) / SR
    boom = np.sin(2 * np.pi * (48 + 60 * np.exp(-t * 25)) * t) * np.exp(-t * 5.5) * 0.45
    return np.stack([boom, boom], 1).astype(np.float32)


# ---------------------------------------------------------------- nefes arası

def breath_bed(src: np.ndarray, length: int, beat: float | None) -> np.ndarray:
    """Yeni şarkının sözsüz ilk ölçüsünü (ya da ilk saniyelerini) `length` örnek boyunca döndürür.
    Boğuk başlar, filtre yavaşça açılır; sonunda şarkı tam vuruşta başlar."""
    if length <= 0 or len(src) == 0:
        return np.zeros((max(0, length), 2), np.float32)
    if beat:
        loop = src[: int(4 * beat * SR)]
        xf = int(0.004 * SR)
    else:
        loop = src[: int(4.0 * SR)]
        xf = int(0.4 * SR)
    loop = loop.copy()
    if len(loop) < xf * 3:
        return np.zeros((length, 2), np.float32)
    ramp = np.linspace(0, 1, xf, dtype=np.float32)[:, None]
    loop[:xf] *= ramp
    loop[-xf:] *= ramp[::-1]
    reps = int(np.ceil(length / max(1, len(loop) - xf))) + 1
    out = np.zeros((reps * len(loop), 2), np.float32)
    pos = 0
    for _ in range(reps):
        out[pos:pos + len(loop)] += loop
        pos += len(loop) - (0 if beat else xf)
    y = out[:length]
    # alçak geçiren filtre yavaşça açılır (boğuk -> net), ses hafifçe yükselir
    y = spectral(y, lambda tt, f: 1 / (1 + (np.maximum(f, 1) / (350.0 * (9000 / 350.0) ** (tt ** 2.2))) ** 4))
    t = np.linspace(0, 1, length, dtype=np.float32)[:, None]
    y *= 0.55 + 0.4 * t
    return soft_limit(y)
