"""WAV okuma/yazma (44.1 kHz, stereo, 16-bit) ve uzun oturumun ana ses dosyasını oluşturma."""
from __future__ import annotations

import wave
from pathlib import Path

import numpy as np

SR = 44100


def read_wav(path: Path, start: float = 0.0, end: float | None = None) -> np.ndarray:
    """float32 (n, 2) dizi döndürür, -1..1."""
    with wave.open(str(path), "rb") as w:
        sr, ch, n = w.getframerate(), w.getnchannels(), w.getnframes()
        a = int(max(0, start) * sr)
        b = n if end is None else min(n, int(end * sr))
        w.setpos(min(a, n))
        raw = w.readframes(max(0, b - a))
    x = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    x = x.reshape(-1, ch)
    if ch == 1:
        x = np.repeat(x, 2, axis=1)
    return x[:, :2]


def write_wav(path: Path, x: np.ndarray, sr: int = SR):
    y = (np.clip(x, -1, 1) * 32767).astype(np.int16)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(y.tobytes())


def wav_duration(path: Path) -> float:
    with wave.open(str(path), "rb") as w:
        return w.getnframes() / w.getframerate()


def song_segment(folder: Path, start: float, end: float, vocal: float, cut_end: bool) -> np.ndarray:
    """Kırpılmış, vokal seviyesi ayarlanmış şarkı parçası."""
    voc, inst, orig = folder / "vocals.wav", folder / "instrumental.wav", folder / "source.wav"
    if voc.exists() and inst.exists():
        x = read_wav(inst, start, end)
        v = read_wav(voc, start, end)
        n = min(len(x), len(v))
        x = x[:n] + v[:n] * vocal
    else:
        x = read_wav(orig, start, end)
    n = len(x)
    fi = min(n, int(0.04 * SR))
    fo = min(n, int((1.8 if cut_end else 0.25) * SR))
    if fi:
        x[:fi] *= np.linspace(0, 1, fi, dtype=np.float32)[:, None]
    if fo:
        x[n - fo:] *= np.linspace(1, 0, fo, dtype=np.float32)[:, None] ** 1.5
    peak = float(np.abs(x).max()) if n else 0
    if peak > 0.99:  # vokal + enstrüman toplamı taşarsa yumuşakça indir
        x *= 0.99 / peak
    return x


def build_master(timeline: list[dict], out: Path, song_gap: float, limit: float | None = None):
    """Tüm şarkıları sırayla, aralarında `song_gap` saniye sessizlikle tek WAV'a yazar."""
    with wave.open(str(out), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        written = 0
        for i, e in enumerate(timeline):
            x = song_segment(e["folder"], e["trim_start"], e["trim_end"], e["vocal"], e["cut_end"])
            if limit is not None:
                room = int(limit * SR) - written
                if room <= 0:
                    break
                x = x[:room]
            w.writeframes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())
            written += len(x)
            if i < len(timeline) - 1 and song_gap > 0:
                gap = int(song_gap * SR)
                if limit is not None:
                    gap = max(0, min(gap, int(limit * SR) - written))
                w.writeframes(np.zeros((gap, 2), np.int16).tobytes())
                written += gap
    return written / SR
