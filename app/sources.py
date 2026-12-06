"""Şarkı kaynakları: YouTube linki/playlisti, Spotify linki (isim listesi olarak),
'Sanatçı - Şarkı' metni. Ses her zaman YouTube'dan indirilir (yt-dlp)."""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from .lyrics import split_artist_title, clean_title
from . import store

BROWSER_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")

_SPOTIFY = re.compile(r"open\.spotify\.com/(?:intl-[a-z]+/)?(track|playlist|album)/([A-Za-z0-9]+)")


def is_youtube(s: str) -> bool:
    return bool(re.search(r"(youtube\.com|youtu\.be|music\.youtube\.com)", s))


def expand(text: str) -> list[dict]:
    """Kullanıcının yapıştırdığı metni (her satır bir öğe) şarkı tohumlarına çevirir."""
    seeds: list[dict] = []
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        m = _SPOTIFY.search(line)
        if m:
            seeds += spotify_tracks(m.group(1), m.group(2))
        elif is_youtube(line):
            if ("list=" in line and "watch?v=" not in line) or "/playlist" in line:
                seeds += youtube_playlist(line)
            else:
                seeds.append({"url": line})
        else:
            artist, title = split_artist_title(line)
            seeds.append({"query": line, "artist": artist, "title": title})
    return seeds


# ---------------------------------------------------------------- YouTube

def thumb_url(vid: str) -> str:
    return f"https://i.ytimg.com/vi/{vid}/mqdefault.jpg"


def search(q: str, n: int = 10) -> list[dict]:
    """YouTube'da isimle arar; seçilebilir sonuç listesi döndürür."""
    from yt_dlp import YoutubeDL
    with YoutubeDL({"extract_flat": True, "quiet": True, "no_warnings": True, "skip_download": True}) as y:
        info = y.extract_info(f"ytsearch{n}:{q}", download=False)
    out = []
    for e in info.get("entries") or []:
        vid = e.get("id")
        if not vid or len(vid) != 11:
            continue
        raw = e.get("title") or ""
        ch = e.get("channel") or e.get("uploader") or ""
        low = raw.lower()
        topic = ch.endswith(" - Topic")
        if topic:
            artist, title = ch[:-8].strip(), clean_title(raw)
        else:
            artist, title = split_artist_title(raw)
            if not artist:
                artist = re.sub(r"\s*(VEVO|Official|Music|Resmi)\s*$", "", ch, flags=re.I).strip()
        tags = []
        if topic or "audio" in low:
            tags.append("Stüdyo kaydı")
        elif "lyric" in low or "sözleri" in low:
            tags.append("Sözlü video")
        elif "video" in low or "klip" in low or " mv" in low:
            tags.append("Klip")
        if "live" in low or "canlı" in low or "concert" in low or "konser" in low:
            tags.append("Canlı")
        if "karaoke" in low or "instrumental" in low or "altyapı" in low:
            tags.append("Karaoke/altyapı")
        out.append({
            "url": f"https://www.youtube.com/watch?v={vid}", "id": vid, "yt_title": raw,
            "artist": artist, "title": title, "channel": ch,
            "duration": e.get("duration"), "views": e.get("view_count"),
            "thumb": thumb_url(vid), "tags": tags,
        })
    return out


def youtube_playlist(url: str) -> list[dict]:
    from yt_dlp import YoutubeDL
    with YoutubeDL({"extract_flat": "in_playlist", "quiet": True, "no_warnings": True}) as y:
        info = y.extract_info(url, download=False)
    out = []
    for e in info.get("entries") or []:
        vid = e.get("id")
        if not vid:
            continue
        artist, title = split_artist_title(e.get("title") or "")
        out.append({"url": f"https://www.youtube.com/watch?v={vid}", "artist": artist, "title": title,
                    "thumb": thumb_url(vid)})
    return out


def download(song: dict, folder: Path, progress=lambda f: None) -> dict:
    """Sesi indirip folder/source.wav (44.1 kHz stereo) olarak kaydeder."""
    from yt_dlp import YoutubeDL

    for old in folder.glob("dl.*"):
        old.unlink()
    if song.get("url"):
        target = song["url"]
    else:
        q = f"{song['artist']} {song['title']} audio" if song.get("artist") else (song.get("query") or song["title"])
        target = f"ytsearch1:{q}"

    def hook(d):
        if d.get("status") == "downloading":
            tot = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            if tot:
                progress(d.get("downloaded_bytes", 0) / tot)

    opts = {
        "format": "bestaudio/best",
        "outtmpl": str(folder / "dl.%(ext)s"),
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "progress_hooks": [hook],
    }
    with YoutubeDL(opts) as y:
        info = y.extract_info(target, download=True)
    if info.get("entries"):
        info = info["entries"][0]
    files = [p for p in folder.glob("dl.*") if not p.suffix.endswith("part")]
    if not files:
        raise RuntimeError("İndirilen dosya bulunamadı.")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(files[0]), "-vn", "-ar", "44100",
                    "-ac", "2", "-c:a", "pcm_s16le", str(folder / "source.wav")], check=True)
    for f in files:
        f.unlink(missing_ok=True)

    artist = info.get("artist") or info.get("creator") or ""
    title = info.get("track") or ""
    if not (artist and title):
        a2, t2 = split_artist_title(info.get("title") or "")
        artist = artist or a2 or (info.get("uploader") or "").replace(" - Topic", "")
        title = title or t2
    return {
        "thumb": thumb_url(info["id"]) if info.get("id") else None,
        "yt_title": info.get("title"),
        "artist": (artist or "").split(",")[0].strip(),
        "title": clean_title(title),
        "url": info.get("webpage_url") or song.get("url"),
    }


# ---------------------------------------------------------------- Spotify

def spotify_tracks(kind: str, sid: str) -> list[dict]:
    cfg = store.config()
    if cfg.get("spotify_client_id") and cfg.get("spotify_client_secret"):
        try:
            return _spotify_api(kind, sid, cfg["spotify_client_id"], cfg["spotify_client_secret"])
        except Exception:
            pass
    return _spotify_embed(kind, sid)


def _spotify_api(kind, sid, cid, secret) -> list[dict]:
    import requests
    tok = requests.post("https://accounts.spotify.com/api/token", data={"grant_type": "client_credentials"},
                        auth=(cid, secret), timeout=15).json()["access_token"]
    h = {"Authorization": f"Bearer {tok}"}
    api = "https://api.spotify.com/v1"
    if kind == "track":
        t = requests.get(f"{api}/tracks/{sid}", headers=h, timeout=15).json()
        return [{"artist": t["artists"][0]["name"], "title": t["name"]}]
    url = f"{api}/{kind}s/{sid}/tracks?limit=100"
    out = []
    while url:
        d = requests.get(url, headers=h, timeout=15).json()
        for it in d.get("items", []):
            t = it.get("track", it)
            if t and t.get("name"):
                out.append({"artist": t["artists"][0]["name"], "title": t["name"]})
        url = d.get("next")
    return out


def _find(obj, key):
    if isinstance(obj, dict):
        if key in obj:
            return obj[key]
        for v in obj.values():
            r = _find(v, key)
            if r is not None:
                return r
    elif isinstance(obj, list):
        for v in obj:
            r = _find(v, key)
            if r is not None:
                return r
    return None


def _spotify_embed(kind, sid) -> list[dict]:
    """API anahtarı yoksa Spotify'ın gömme (embed) sayfasındaki listeyi okur."""
    import requests
    html = requests.get(f"https://open.spotify.com/embed/{kind}/{sid}",
                        headers={"User-Agent": BROWSER_UA}, timeout=20).text
    m = re.search(r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>', html, re.S)
    if not m:
        raise RuntimeError("Spotify listesi okunamadı. config.json'a Spotify API anahtarı ekleyebilir "
                           "ya da şarkıları 'Sanatçı - Şarkı' olarak yapıştırabilirsin.")
    data = json.loads(m.group(1))
    tl = _find(data, "trackList")
    if tl:
        return [{"title": t.get("title", ""), "artist": (t.get("subtitle") or "").split(",")[0].strip()}
                for t in tl if t.get("title")]
    ent = _find(data, "entity") or {}
    if ent.get("name"):
        arts = ent.get("artists") or [{}]
        return [{"title": ent["name"], "artist": arts[0].get("name", "")}]
    raise RuntimeError("Spotify linkinde şarkı bulunamadı.")
