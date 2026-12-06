"""GPU işleri: Demucs ile vokal ayırma, Whisper ile söz çıkarma.
Modeller ilk kullanımda yüklenir ve bellekte kalır (RTX 4060 8 GB ikisine de yeter)."""
from __future__ import annotations

import json
import threading
from pathlib import Path

import numpy as np

from . import audio

_lock = threading.Lock()
_demucs = None
_whisper = None
_whisper_name = None


def device() -> str:
    import torch
    return "cuda" if torch.cuda.is_available() else "cpu"


def gpu_info() -> str:
    try:
        import torch
        if torch.cuda.is_available():
            return torch.cuda.get_device_name(0)
        return "GPU bulunamadı (CPU ile çalışıyor, yavaş olur)"
    except Exception as e:  # torch yok
        return f"torch yüklenemedi: {e}"


def separate(src: Path, out_dir: Path):
    """src -> out_dir/vocals.wav + out_dir/instrumental.wav"""
    global _demucs
    import torch
    from demucs.apply import apply_model
    from demucs.pretrained import get_model

    with _lock:
        if _demucs is None:
            _demucs = get_model("htdemucs")
            _demucs.eval()
        model = _demucs
        dev = device()
        x = audio.read_wav(src)                       # (n, 2)
        wav = torch.from_numpy(np.ascontiguousarray(x.T))  # (2, n)
        ref = wav.mean(0)
        mean, std = ref.mean(), ref.std() + 1e-8
        with torch.no_grad():
            srcs = apply_model(model, ((wav - mean) / std)[None], device=dev, shifts=1,
                               split=True, overlap=0.25, progress=False)[0]
        srcs = srcs * std + mean
        vi = model.sources.index("vocals")
        voc = srcs[vi]
        inst = srcs.sum(0) - voc
        audio.write_wav(out_dir / "vocals.wav", voc.cpu().numpy().T)
        audio.write_wav(out_dir / "instrumental.wav", inst.cpu().numpy().T)
        if dev == "cuda":
            torch.cuda.empty_cache()


def transcribe(path: Path, model_name: str = "turbo", language: str = "") -> dict:
    """Whisper: {segments: [...], words: [{word,start,end}], language}"""
    global _whisper, _whisper_name
    import torch
    import whisper

    with _lock:
        if _whisper is None or _whisper_name != model_name:
            _whisper = whisper.load_model(model_name, device=device())
            _whisper_name = model_name
        res = _whisper.transcribe(
            str(path), word_timestamps=True, condition_on_previous_text=False,
            fp16=device() == "cuda", language=language or None,
            no_speech_threshold=0.5, compression_ratio_threshold=2.2,
        )
        if device() == "cuda":
            torch.cuda.empty_cache()
    segs, words = [], []
    for s in res.get("segments", []):
        ws = [{"word": w["word"], "start": float(w["start"]), "end": float(w["end"])} for w in s.get("words", [])]
        segs.append({"start": float(s["start"]), "end": float(s["end"]), "text": s["text"], "words": ws})
        words += ws
    return {"segments": segs, "words": words, "language": res.get("language")}


def cached_transcript(folder: Path, model_name: str, language: str) -> dict:
    cache = folder / "whisper.json"
    if cache.exists():
        try:
            return json.loads(cache.read_text(encoding="utf-8"))
        except Exception:
            pass
    src = folder / "vocals.wav" if (folder / "vocals.wav").exists() else folder / "source.wav"
    data = transcribe(src, model_name, language)
    cache.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return data


def prefetch(model_name: str = "turbo"):
    """Kurulumda modelleri önceden indirir."""
    from demucs.pretrained import get_model
    import whisper
    print("Demucs (htdemucs) indiriliyor...")
    get_model("htdemucs")
    print(f"Whisper ({model_name}) indiriliyor...")
    whisper.load_model(model_name, device="cpu")
    print("GPU:", gpu_info())


if __name__ == "__main__":
    prefetch()
