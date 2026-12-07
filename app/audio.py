"""WAV okuma/yazma (44.1 kHz, stereo, 16-bit) ve uzun oturumun ana ses dosyasını oluşturma."""
from __future__ import annotations

import wave
from pathlib import Path

import numpy as np

from . import transitions

SR = 44100
TARGET_RMS = 0.14   # ses eşitleme hedefi (~ -17 dBFS)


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


def song_segment(folder: Path, start: float, end: float, vocal: float, cut_end: bool,
                 normalize: bool = True, fade_out: bool = True) -> np.ndarray:
    """Kırpılmış, vokal seviyesi ayarlanmış, ses seviyesi eşitlenmiş şarkı parçası."""
    voc, inst, orig = folder / "vocals.wav", folder / "instrumental.wav", folder / "source.wav"
    if voc.exists() and inst.exists():
        x = read_wav(inst, start, end)
        v = read_wav(voc, start, end)
        n = min(len(x), len(v))
        x = x[:n] + v[:n] * vocal
    else:
        x = read_wav(orig, start, end)
    n = len(x)
    if n == 0:
        return x
    if normalize:
        rms = float(np.sqrt(np.mean(x.astype(np.float64) ** 2)))
        if rms > 1e-4:
            x *= min(4.0, TARGET_RMS / rms)
    fi = min(n, int(0.04 * SR))
    if fi:
        x[:fi] *= np.linspace(0, 1, fi, dtype=np.float32)[:, None]
    if fade_out:
        fo = min(n, int((1.8 if cut_end else 0.25) * SR))
        if fo:
            x[n - fo:] *= np.linspace(1, 0, fo, dtype=np.float32)[:, None] ** 1.5
    return transitions.soft_limit(x)


def _bed(e: dict, song: np.ndarray) -> np.ndarray:
    """Nefes arası için yeni şarkının sözsüz başından döngü (vokal kanalı katılmaz)."""
    folder = e["folder"]
    src_file = folder / "instrumental.wav" if (folder / "instrumental.wav").exists() else folder / "source.wav"
    beat = e.get("bed_beat")
    src = read_wav(src_file, e["trim_start"], e["trim_start"] + (4 * beat if beat else 4.0) + 0.1)
    bed = transitions.breath_bed(src, int(e["lead"] * SR), beat)
    # şarkının kendi seviyesine yakın olsun
    ref = song[: int(10 * SR)]
    r_song = float(np.sqrt(np.mean(ref ** 2))) if len(ref) else 0
    r_src = float(np.sqrt(np.mean(src ** 2))) if len(src) else 0
    if r_song > 1e-4 and r_src > 1e-4:
        bed *= min(4.0, r_song / r_src)
    return transitions.soft_limit(bed)


class _Writer:
    def __init__(self, w, limit_frames):
        self.w, self.limit, self.n = w, limit_frames, 0

    def write(self, x):
        if self.limit is not None:
            room = self.limit - self.n
            if room <= 0:
                return
            x = x[:room]
        self.w.writeframes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())
        self.n += len(x)


def chunks(timeline: list[dict], settings: dict):
    """Oturumun sesini sırayla parça parça üretir (geçişler dahil)."""
    gap = float(settings.get("song_gap", 2.0))
    norm = bool(settings.get("normalize", True))
    gap_mode = settings.get("transition", "dj") == "gap"
    carry, carry_mode = None, "dj"
    for i, e in enumerate(timeline):
        lout = int(e.get("overlap_next", 0) * SR)
        rolling = "cut" in e
        x = song_segment(e["folder"], e["trim_start"], e["trim_end"], e["vocal"], e["cut_end"],
                         normalize=norm, fade_out=lout == 0 and not rolling)
        if e.get("impact"):
            n = min(len(x), int(0.9 * SR))
            x[:n] = transitions.soft_limit(x[:n] + transitions.impact(n))
        if e.get("lead"):
            x = np.concatenate([_bed(e, x), x])
            if "cut" in e:
                e = dict(e, cut=e["cut"] + e["lead"])  # yatak eklendiği için kesme noktası ileri kayar
        start = 0
        if carry is not None:
            L = min(len(carry), len(x) // 2)
            yield carry[:len(carry) - L]
            yield transitions.mix(carry[len(carry) - L:], x[:L], carry_mode)
            start = L
        carry = None
        if rolling:
            c = max(start, int((e["cut"] - e["trim_start"]) * SR))
            yield x[start:c]
            yield transitions.roll(x[c:], e["roll_beat"])
            continue
        lout = min(lout, (len(x) - start) // 2)
        yield x[start:len(x) - lout]
        if lout:
            carry, carry_mode = x[len(x) - lout:], e.get("trans_next", "dj")
        elif gap_mode and i < len(timeline) - 1 and gap > 0:
            yield np.zeros((int(gap * SR), 2), np.float32)
    if carry is not None:
        yield carry


def build_master(timeline: list[dict], out: Path, settings: dict, limit: float | None = None):
    """Tüm oturumu tek WAV'a yazar (geçişlerle)."""
    with wave.open(str(out), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        wr = _Writer(w, None if limit is None else int(limit * SR))
        for c in chunks(timeline, settings):
            wr.write(c)
            if limit is not None and wr.n >= wr.limit:
                break
    return wr.n / SR


def transition_preview(a: dict, b: dict, settings: dict, pad: float = 8.0) -> np.ndarray:
    """a'dan b'ye geçişin kısa önizlemesi: geçişten önceki ~8 sn + geçiş + sonraki ~8 sn."""
    a2, b2 = dict(a), dict(b)
    edge = a["cut"] if "cut" in a else a["trim_end"] - a.get("overlap_next", 0)
    a2["trim_start"] = max(a["trim_start"], edge - pad)
    b2["trim_end"] = min(b["trim_end"], b["trim_start"] + a.get("overlap_next", 0) + pad)
    for k in ("overlap_next", "cut", "roll_beat"):
        b2.pop(k, None)
    b2["cut_end"] = True
    y = np.concatenate(list(chunks([a2, b2], settings)))
    fo = min(len(y), int(0.6 * SR))
    y[len(y) - fo:] *= np.linspace(1, 0, fo, dtype=np.float32)[:, None]
    return y
