"""Karaoke Studio — yerel web sunucusu (http://127.0.0.1:8765)."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import threading
import traceback
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Body, FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse

from . import lyrics, render, sources, store, style, worker, youtube

STATIC = Path(__file__).parent / "static"
_cancel = threading.Event()


@asynccontextmanager
async def lifespan(_app):
    store.load()
    style.ensure_presets(store.DIRS["presets"])
    refresh_colors()
    worker.start()
    yield


app = FastAPI(title="Karaoke Studio", lifespan=lifespan)


# ---------------------------------------------------------------- yardımcılar

def bg_info() -> dict:
    st = store.STATE["settings"]
    return render.resolve_background(st.get("background"), float(st.get("darken", 0)),
                                     float(st.get("blur", 0)), store.DIRS)


def refresh_colors():
    try:
        st = store.STATE["settings"]
        store.STATE["colors_auto"] = style.auto_colors(bg_info()["preview"], st.get("accent_mode", "uyumlu"))
    except Exception:
        traceback.print_exc()
        store.STATE["colors_auto"] = {"text": "#ffffff", "highlight": "#ffd166", "outline": "#000000"}


def colors() -> dict:
    c = dict(store.STATE.get("colors_auto") or {})
    for k, v in (store.STATE["settings"].get("colors_override") or {}).items():
        if v:
            c[k] = v
    return c


def backgrounds() -> list[dict]:
    out = [{"id": f"preset:{k}", "name": v[0], "kind": "image"} for k, v in style.PRESETS.items()]
    for f in sorted(store.DIRS["uploads"].iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
        if f.suffix.lower() in style.IMAGE_EXT | style.VIDEO_EXT:
            out.append({"id": f"upload:{f.name}", "name": f.name,
                        "kind": "video" if f.suffix.lower() in style.VIDEO_EXT else "image"})
    return out


# ---------------------------------------------------------------- sayfa + durum

@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/api/state")
def state():
    st = store.STATE["settings"]
    tl = render.build_timeline(store.STATE["songs"], st, store.DIRS["songs"])
    return {
        "songs": store.STATE["songs"],
        "settings": st,
        "colors": colors(),
        "colors_auto": store.STATE.get("colors_auto"),
        "render": store.RENDER,
        "total": render.total_duration(tl),
        "queue": worker.Q.qsize(),
        "youtube": youtube.status(),
    }


@app.get("/api/meta")
def meta():
    from . import ml
    return {
        "fonts": list(style.available_fonts(store.DIRS["fonts"]).keys()),
        "backgrounds": backgrounds(),
        "gpu": ml.gpu_info(),
        "nvenc": render.has_nvenc(),
    }


# ---------------------------------------------------------------- şarkılar

@app.get("/api/search")
def search(q: str = ""):
    q = q.strip()
    if len(q) < 2:
        return {"results": []}
    try:
        return {"results": sources.search(q)}
    except Exception as e:
        raise HTTPException(500, f"Arama yapılamadı: {e}")


@app.post("/api/songs")
def add_songs(body: dict = Body(...)):
    if body.get("items"):
        seeds = [{k: it.get(k) for k in ("url", "artist", "title", "thumb")} for it in body["items"] if it.get("url")]
    else:
        try:
            seeds = sources.expand(body.get("text", ""))
        except Exception as e:
            raise HTTPException(400, f"Liste okunamadı: {e}")
    added = []
    with store.LOCK:
        for seed in seeds:
            s = store.new_song(seed)
            store.STATE["songs"].append(s)
            added.append(s["id"])
        store.save()
    for sid in added:
        worker.enqueue("process", sid)
    return {"added": len(added), "ids": added}


_EDITABLE = {"title", "artist", "trim_start", "trim_end", "vocal", "lyrics_offset"}


@app.patch("/api/songs/{sid}")
def edit_song(sid: str, body: dict = Body(...)):
    s = store.get(sid)
    if not s:
        raise HTTPException(404)
    upd = {k: v for k, v in body.items() if k in _EDITABLE}
    if "lrc" in body:
        upd["lyrics"] = lyrics.parse_lrc(body["lrc"])
        upd["lyrics_source"] = "Elle düzenlendi"
        upd["lyrics_warning"] = ""
    return store.update(sid, **upd)


@app.delete("/api/songs/{sid}")
def delete_song(sid: str):
    with store.LOCK:
        store.STATE["songs"] = [s for s in store.STATE["songs"] if s["id"] != sid]
        store.save()
    shutil.rmtree(store.DIRS["songs"] / sid, ignore_errors=True)
    return {"ok": True}


@app.post("/api/songs/{sid}/retry")
def retry(sid: str):
    store.update(sid, status="queued", step="Sırada", error="")
    worker.enqueue("process", sid)
    return {"ok": True}


@app.post("/api/songs/{sid}/redownload")
def redownload(sid: str, body: dict = Body(...)):
    """Başka bir YouTube linkiyle değiştir."""
    url = (body.get("url") or "").strip()
    folder = store.DIRS["songs"] / sid
    shutil.rmtree(folder, ignore_errors=True)
    store.update(sid, url=url or None, status="queued", step="Sırada", error="", lyrics=[],
                 has_stems=False, trim_start=0.0, trim_end=None, lyrics_offset=0.0)
    worker.enqueue("process", sid)
    return {"ok": True}


@app.post("/api/songs/{sid}/lyrics")
def relyrics(sid: str, body: dict = Body(...)):
    mode = body.get("mode", "auto")
    if mode not in ("auto", "lrclib", "whisper", "align"):
        raise HTTPException(400)
    store.update(sid, step="Sırada (sözler)")
    worker.enqueue("lyrics", sid, {"mode": mode, "text": body.get("text", "")})
    return {"ok": True}


@app.post("/api/order")
def order(body: dict = Body(...)):
    ids = body.get("ids", [])
    with store.LOCK:
        by = {s["id"]: s for s in store.STATE["songs"]}
        new = [by[i] for i in ids if i in by] + [s for s in store.STATE["songs"] if s["id"] not in ids]
        store.STATE["songs"] = new
        store.save()
    return {"ok": True}


@app.get("/api/songs/{sid}/blocks")
def blocks(sid: str):
    s = store.get(sid)
    if not s:
        raise HTTPException(404)
    return {"blocks": render.song_blocks(s, store.STATE["settings"]), "lrc": lyrics.to_lrc(s.get("lyrics") or [])}


@app.get("/api/songs/{sid}/peaks")
def peaks(sid: str):
    """Kırpma zaman çizelgesi için dalga formu (en fazla 1200 tepe değeri)."""
    import json
    import numpy as np
    from . import audio
    if not re.fullmatch(r"[0-9a-f]+", sid):
        raise HTTPException(400)
    folder = store.DIRS["songs"] / sid
    src, cache = folder / "source.wav", folder / "peaks.json"
    if not src.exists():
        raise HTTPException(404)
    if cache.exists() and cache.stat().st_mtime >= src.stat().st_mtime:
        return json.loads(cache.read_text())
    x = np.abs(audio.read_wav(src)).mean(1)
    n = 1200
    step = max(1, len(x) // n)
    pk = x[: step * (len(x) // step)].reshape(-1, step)
    vals = np.sqrt((pk ** 2).mean(1))
    vals = vals / (vals.max() or 1)
    data = {"peaks": [round(float(v), 3) for v in vals], "duration": len(x) / audio.SR}
    cache.write_text(json.dumps(data))
    return data


@app.get("/api/songs/{sid}/transition")
def transition_preview(sid: str):
    """Bu şarkıdan sıradaki hazır şarkıya geçişin kısa önizlemesi (WAV)."""
    from . import audio
    st = store.STATE["settings"]
    tl = render.build_timeline(store.STATE["songs"], st, store.DIRS["songs"])
    idx = next((i for i, e in enumerate(tl) if e["song"]["id"] == sid), None)
    if idx is None or idx == len(tl) - 1:
        raise HTTPException(404, "Bundan sonra hazır bir şarkı yok.")
    a, b = tl[idx], tl[idx + 1]
    y = audio.transition_preview(a, b, st)
    out = store.DIRS["cache"] / "transition_preview.wav"
    audio.write_wav(out, y)
    return FileResponse(out, media_type="audio/wav", headers={"Cache-Control": "no-store"})


@app.get("/audio/{sid}/{kind}")
def song_audio(sid: str, kind: str):
    if kind not in ("vocals", "instrumental", "source") or not re.fullmatch(r"[0-9a-f]+", sid):
        raise HTTPException(400)
    p = store.DIRS["songs"] / sid / f"{kind}.wav"
    if not p.exists():
        raise HTTPException(404)
    return FileResponse(p, media_type="audio/wav")


# ---------------------------------------------------------------- ayarlar / arka plan / font

@app.post("/api/settings")
def set_settings(body: dict = Body(...)):
    st = store.STATE["settings"]
    with store.LOCK:
        for k, v in body.items():
            if k in store.DEFAULT_SETTINGS:
                st[k] = v
        store.save()
    if {"background", "darken", "blur", "accent_mode"} & set(body):
        refresh_colors()
    return {"settings": st, "colors": colors()}


@app.get("/api/bg/preview")
def bg_preview():
    return FileResponse(bg_info()["preview"], headers={"Cache-Control": "no-store"})


@app.get("/api/bg/thumb")
def bg_thumb(id: str):
    kind_, _, name = id.partition(":")
    src = (store.DIRS["presets"] / f"{name}.png") if kind_ == "preset" else (store.DIRS["uploads"] / name)
    if not src.exists() or ".." in name:
        raise HTTPException(404)
    thumb = store.DIRS["cache"] / f"thumb_{kind_}_{name}.jpg"
    if not thumb.exists() or thumb.stat().st_mtime < src.stat().st_mtime:
        from PIL import Image
        img_src = src
        if src.suffix.lower() in style.VIDEO_EXT:
            img_src = style.extract_frame(src, store.DIRS["cache"] / f"thumbframe_{name}.png")
        style.cover_resize(Image.open(img_src), 320, 180).save(thumb, quality=85)
    return FileResponse(thumb)


@app.post("/api/bg/upload")
async def bg_upload(file: UploadFile = File(...)):
    name = re.sub(r"[^\w.\-]", "_", file.filename or "arka_plan")
    ext = Path(name).suffix.lower()
    if ext not in style.IMAGE_EXT | style.VIDEO_EXT:
        raise HTTPException(400, "Desteklenmeyen dosya türü")
    dest = store.DIRS["uploads"] / name
    with open(dest, "wb") as f:
        while chunk := await file.read(1 << 20):
            f.write(chunk)
    bid = f"upload:{name}"
    set_settings({"background": bid})
    return {"id": bid}


@app.delete("/api/bg")
def bg_delete(id: str):
    kind_, _, name = id.partition(":")
    if kind_ != "upload" or ".." in name:
        raise HTTPException(400)
    (store.DIRS["uploads"] / name).unlink(missing_ok=True)
    if store.STATE["settings"].get("background") == id:
        set_settings({"background": "preset:gece"})
    return {"ok": True}


@app.post("/api/fonts/upload")
async def font_upload(file: UploadFile = File(...)):
    name = re.sub(r"[^\w.\-]", "_", file.filename or "font.ttf")
    if Path(name).suffix.lower() not in (".ttf", ".otf"):
        raise HTTPException(400, "Sadece .ttf / .otf")
    (store.DIRS["fonts"] / name).write_bytes(await file.read())
    return {"fonts": list(style.available_fonts(store.DIRS["fonts"]).keys())}


# ---------------------------------------------------------------- render

def _render_thread(test: bool):
    R = store.RENDER
    try:
        def prog(stage, f):
            R["stage"], R["progress"] = stage, round(f, 4)
        res = render.run_render(list(store.STATE["songs"]), dict(store.STATE["settings"]), colors(),
                                store.DIRS, prog, _cancel.is_set, 60 if test else None)
        R.update(status="done", progress=1.0, stage="Bitti", output=res["output"], chapters=res["chapters"],
                 message=f"{res['encoder']} ile {res['seconds']} sn'de oluşturuldu.")
    except Exception as e:
        traceback.print_exc()
        R.update(status="error", stage="Hata", message=str(e)[-800:])


@app.post("/api/render")
def start_render(body: dict = Body(default={})):
    if store.RENDER["status"] == "running":
        raise HTTPException(409, "Zaten bir video oluşturuluyor.")
    _cancel.clear()
    test = bool(body.get("test"))
    store.RENDER.update(status="running", stage="Başlıyor", progress=0.0, message="", output=None, test=test,
                        upload={"status": "idle", "progress": 0.0, "message": "", "video_id": None})
    threading.Thread(target=_render_thread, args=(test,), daemon=True).start()
    return {"ok": True}


def clear_session(video: Path):
    """Yükleme başarılı olduktan sonra: oturumdaki şarkıları ve videoyu siler."""
    with store.LOCK:
        ids = [s["id"] for s in store.STATE["songs"]]
        store.STATE["songs"] = []
        store.save()
    for sid in ids:
        shutil.rmtree(store.DIRS["songs"] / sid, ignore_errors=True)
    for f in (video, video.with_suffix(".bolumler.txt")):
        f.unlink(missing_ok=True)
    shutil.rmtree(store.DIRS["render"], ignore_errors=True)
    return len(ids)


def _video() -> Path:
    R = store.RENDER
    if R["status"] != "done" or not R.get("output") or R.get("test"):
        raise HTTPException(400, "Hazır bir video yok.")
    v = store.DIRS["output"] / R["output"]
    if not v.is_file():
        raise HTTPException(404, "Video dosyası bulunamadı.")
    return v


@app.post("/api/show_video")
def show_video():
    """Video dosyasını klasörde seçili olarak açar (YouTube'a sürükleyip bırakmak için)."""
    v = _video()
    if sys.platform.startswith("win"):
        subprocess.Popen(["explorer", "/select,", str(v)])
    elif sys.platform == "darwin":
        subprocess.Popen(["open", "-R", str(v)])
    else:
        subprocess.Popen(["xdg-open", str(v.parent)])
    return {"ok": True}


def _upload_thread(video: Path, title: str):
    U = store.RENDER["upload"]
    try:
        desc = ("Şarkılar:\n" + (store.RENDER.get("chapters") or "") + "\n\nKaraoke Studio ile hazırlandı.").strip()
        vid = youtube.upload(video, title, desc,
                             lambda f: U.update(progress=round(f, 4), message="YouTube'a yükleniyor"),
                             lambda: U.update(message="Bilgisayarda açılan Google penceresinde hesabını seç ve izin ver"))
        U.update(status="done", progress=1.0, video_id=vid, message="YouTube'a gizli olarak yüklendi")
    except Exception as e:
        traceback.print_exc()
        U.update(status="error", message=f"Yüklenemedi: {str(e)[-400:]}")


@app.post("/api/youtube_upload")
def youtube_upload(body: dict = Body(default={})):
    v = _video()
    if not youtube.CLIENT.exists():
        raise HTTPException(400, "YouTube otomatik yükleme kurulmamış (client_secret.json yok).")
    if store.RENDER["upload"]["status"] == "running":
        raise HTTPException(409, "Yükleme zaten sürüyor.")
    store.RENDER["upload"] = {"status": "running", "progress": 0.0, "message": "Hazırlanıyor", "video_id": None}
    threading.Thread(target=_upload_thread, args=(v, (body.get("title") or "Karaoke oturumu")[:100]), daemon=True).start()
    return {"ok": True}


@app.post("/api/clear_session")
def clear():
    """Kullanıcı YouTube'a yüklediğini onayladıktan sonra şarkıları ve videoyu siler."""
    v = _video()
    n = clear_session(v)
    store.RENDER.update(status="idle", stage="", progress=0.0, message=f"Temizlendi: {n} şarkı ve video silindi.",
                        output=None, chapters="", upload={"status": "idle", "progress": 0.0, "message": "", "video_id": None})
    return {"deleted": n}


@app.post("/api/render/cancel")
def cancel_render():
    _cancel.set()
    return {"ok": True}


@app.get("/output/{name}")
def output(name: str):
    p = store.DIRS["output"] / name
    if ".." in name or not p.exists():
        raise HTTPException(404)
    return FileResponse(p)


@app.post("/api/shutdown")
def shutdown():
    """Uygulamayı kapatır (arayüzdeki Kapat butonu)."""
    _cancel.set()
    threading.Timer(0.5, os._exit, [0]).start()
    return {"ok": True}


@app.post("/api/open_output")
def open_output():
    d = store.DIRS["output"]
    if sys.platform.startswith("win"):
        os.startfile(d)  # noqa
    elif sys.platform == "darwin":
        subprocess.Popen(["open", d])
    else:
        subprocess.Popen(["xdg-open", d])
    return {"ok": True}
