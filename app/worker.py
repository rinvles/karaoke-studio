"""Arka plan işçisi: indir -> vokal ayır -> sözleri bul. GPU tek olduğu için sırayla çalışır."""
from __future__ import annotations

import queue
import threading
import traceback

from . import audio, lyrics, ml, sources, store

Q: "queue.Queue[tuple[str, str, dict]]" = queue.Queue()


def enqueue(kind: str, song_id: str, payload: dict | None = None):
    Q.put((kind, song_id, payload or {}))


def start():
    threading.Thread(target=_loop, daemon=True).start()
    # yarım kalan işleri devam ettir
    for s in list(store.STATE["songs"]):
        if s["status"] not in ("ready", "error"):
            store.update(s["id"], status="queued", step="Sırada")
            enqueue("process", s["id"])


def _loop():
    while True:
        kind, sid, payload = Q.get()
        try:
            if store.get(sid) is None:
                continue
            if kind == "process":
                process(sid)
            elif kind == "lyrics":
                lyrics_job(sid, payload.get("mode", "auto"), payload.get("text", ""))
        except Exception as e:
            traceback.print_exc()
            store.update(sid, status="error", step="Hata", error=str(e)[:500])
        finally:
            Q.task_done()


def _settings():
    return store.STATE["settings"]


def process(sid: str):
    s = store.get(sid)
    folder = store.folder(sid)
    src = folder / "source.wav"
    if not src.exists():
        store.update(sid, status="downloading", step="İndiriliyor", error="")

        def prog(f):
            s["step"] = f"İndiriliyor %{int(f * 100)}"

        info = sources.download(s, folder, prog)
        store.update(sid, url=info["url"], yt_title=info["yt_title"], thumb=s.get("thumb") or info["thumb"],
                     artist=s.get("artist") or info["artist"], title=s.get("title") or info["title"])
    dur = audio.wav_duration(src)
    store.update(sid, duration=round(dur, 2))

    st = _settings()
    has_stems = (folder / "vocals.wav").exists() and (folder / "instrumental.wav").exists()
    if st.get("separate", True) and not has_stems:
        store.update(sid, status="separating", step="Vokal ayrılıyor")
        try:
            ml.separate(src, folder)
            has_stems = True
        except Exception as e:
            traceback.print_exc()
            store.update(sid, lyrics_warning=f"Vokal ayrılamadı ({e}); vokal ayarı bu şarkıda çalışmaz.")
    store.update(sid, has_stems=has_stems)

    s = store.get(sid)
    if not s.get("lyrics"):
        lyrics_job(sid, "auto", "")
    store.update(sid, status="ready", step="Hazır")


def lyrics_job(sid: str, mode: str, text: str):
    s = store.get(sid)
    folder = store.folder(sid)
    st = _settings()
    prev_status = s["status"]
    store.update(sid, status="lyrics", step="Sözler aranıyor")
    dur = s.get("duration")
    warn, src_name, lines = "", "", []

    def whisper_data():
        store.update(sid, step="Whisper dinliyor")
        return ml.cached_transcript(folder, st.get("whisper_model", "turbo"), st.get("whisper_language", ""))

    try:
        if mode in ("auto", "lrclib"):
            found = lyrics.lrclib_lookup(s.get("artist", ""), s.get("title", ""), dur)
            if found and found["synced"]:
                lines, src_name = lyrics.parse_lrc(found["synced"]), "LRCLIB (zamanlı)"
                if dur and found.get("duration") and abs(found["duration"] - dur) > 3:
                    warn = (f"LRCLIB sürümü {found['duration']:.0f} sn, indirilen ses {dur:.0f} sn. "
                            "Zamanlama kayabilir: önizlemede kontrol et, gerekirse 'Whisper ile zamanla'.")
            elif found and found["plain"]:
                words = whisper_data()["words"]
                lines, ratio = lyrics.align_text(found["plain"], words)
                src_name = f"LRCLIB metni + Whisper zamanlama (%{int(ratio * 100)} eşleşme)"
                if ratio < 0.5:
                    warn = "Metin ile ses az eşleşti; zamanlamayı kontrol et."
            elif mode == "lrclib":
                warn = "LRCLIB'de bulunamadı. Sanatçı/şarkı adını düzeltip tekrar dene ya da Whisper kullan."
                lines = s.get("lyrics") or []
                src_name = s.get("lyrics_source", "")
            if not lines and mode == "auto":
                mode = "whisper"
        if mode == "whisper":
            data = whisper_data()
            lines, src_name = lyrics.whisper_to_lines(data["segments"]), "Whisper (otomatik, kontrol et)"
            warn = warn or "Sözler kulaktan yazıldı; Genius'tan doğru metni yapıştırıp 'Zamanla' diyebilirsin."
        elif mode == "align":
            if not text.strip():
                text = "\n".join(l["text"] for l in s.get("lyrics") or [])
            words = whisper_data()["words"]
            lines, ratio = lyrics.align_text(text, words)
            src_name = f"Yapıştırılan metin + Whisper zamanlama (%{int(ratio * 100)} eşleşme)"
            warn = "" if ratio >= 0.5 else "Metin ile ses az eşleşti; zamanlamayı kontrol et."
    finally:
        cur = store.get(sid)
        if cur is not None:
            upd = {"step": "Hazır" if prev_status == "ready" else cur["step"]}
            if prev_status in ("ready", "error"):
                upd["status"] = "ready" if (folder / "source.wav").exists() else prev_status
            store.update(sid, **upd)
    store.update(sid, lyrics=lines, lyrics_source=src_name,
                 lyrics_warning=warn or ("" if lines else "Söz bulunamadı."),
                 lyrics_offset=s.get("lyrics_offset", 0.0) if lines is s.get("lyrics") else 0.0)
