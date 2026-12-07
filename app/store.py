"""Proje durumu (şarkılar, ayarlar) — data/project.json içinde tutulur."""
from __future__ import annotations

import json
import os
import threading
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
DIRS = {
    "presets": DATA / "backgrounds" / "presets",
    "uploads": DATA / "backgrounds" / "uploads",
    "cache": DATA / "cache",
    "songs": DATA / "songs",
    "render": DATA / "render_tmp",
    "fonts": DATA / "fonts",
    "output": ROOT / "Videolar",
}
CONFIG = ROOT / "config.json"

DEFAULT_SETTINGS = {
    "background": "preset:gece",
    "darken": 0.15,
    "blur": 0.0,
    "font": "Segoe UI Black",
    "font_size": 76,
    "accent_mode": "uyumlu",
    "colors_override": {},          # {"text": "#..", "highlight": "#.."}
    "max_lines": 4,
    "block_gap": 2.5,
    "song_gap": 2.0,
    "transition": "dj",             # gap | crossfade | dj | echo
    "transition_len": 6.0,          # saniye
    "breath": 0.0,                  # şarkılar arası nefes (sn); 0 = yok
    "normalize": True,              # şarkıların ses seviyesini eşitle
    "vocal": 1.0,                   # 0..1 — tüm şarkılar için varsayılan vokal seviyesi
    "title_cards": True,
    "countdown": True,
    "resolution": "1080p",
    "separate": True,               # Demucs ile vokal ayır
    "whisper_model": "turbo",
    "whisper_language": "",         # "" = otomatik
}

LOCK = threading.RLock()
STATE: dict = {"songs": [], "settings": dict(DEFAULT_SETTINGS), "colors_auto": None}
RENDER: dict = {"status": "idle", "stage": "", "progress": 0.0, "message": "", "output": None,
                "chapters": "", "test": False,
                "upload": {"status": "idle", "progress": 0.0, "message": "", "video_id": None}}


def ensure_dirs():
    for d in DIRS.values():
        d.mkdir(parents=True, exist_ok=True)


def load():
    ensure_dirs()
    p = DATA / "project.json"
    if p.exists():
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            STATE["songs"] = data.get("songs", [])
            STATE["settings"] = {**DEFAULT_SETTINGS, **data.get("settings", {})}
        except Exception:
            pass


def save():
    with LOCK:
        p = DATA / "project.json"
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps({"songs": STATE["songs"], "settings": STATE["settings"]},
                                  ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, p)


def config() -> dict:
    try:
        return json.loads(CONFIG.read_text(encoding="utf-8"))
    except Exception:
        return {}


def new_song(seed: dict) -> dict:
    s = {
        "id": uuid.uuid4().hex[:10],
        "url": seed.get("url"),
        "query": seed.get("query"),
        "title": seed.get("title") or "",
        "artist": seed.get("artist") or "",
        "thumb": seed.get("thumb"),
        "duration": None,
        "status": "queued",
        "step": "Sırada",
        "error": "",
        "trim_start": 0.0,
        "trim_end": None,
        "vocal": None,           # None = genel ayar
        "lyrics_offset": 0.0,
        "lyrics": [],
        "lyrics_source": "",
        "lyrics_warning": "",
        "has_stems": False,
        "rev": 0,
    }
    return s


def get(song_id: str) -> dict | None:
    with LOCK:
        for s in STATE["songs"]:
            if s["id"] == song_id:
                return s
    return None


def update(song_id: str, **kw):
    with LOCK:
        s = get(song_id)
        if s is None:
            return None
        s.update(kw)
        s["rev"] = s.get("rev", 0) + 1
        save()
        return s


def folder(song_id: str) -> Path:
    p = DIRS["songs"] / song_id
    p.mkdir(parents=True, exist_ok=True)
    return p
