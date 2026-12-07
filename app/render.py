"""Uzun karaoke videosunun üretimi: zaman çizelgesi, ASS altyazı, ffmpeg (NVENC)."""
from __future__ import annotations

import hashlib
import re
import shutil
import subprocess
import time
from pathlib import Path

from . import audio, style
from .lyrics import layout_blocks, shift_lines

FPS = 30


# ---------------------------------------------------------------- arka plan

def resolve_background(bg_id: str, darken: float, blur: float, dirs: dict) -> dict:
    """bg_id: 'preset:gece' veya 'upload:dosya.jpg'.
    Döner: {kind: image|video, src, image (işlenmiş png, sadece image), preview (png)}"""
    kind_, _, name = (bg_id or "preset:gece").partition(":")
    src = (dirs["presets"] / f"{name}.png") if kind_ == "preset" else (dirs["uploads"] / name)
    if not src.exists():
        style.ensure_presets(dirs["presets"])
        src = dirs["presets"] / "gece.png"
    key = hashlib.md5(f"{src}|{src.stat().st_mtime}|{darken:.3f}|{blur:.2f}".encode()).hexdigest()[:12]
    cache = dirs["cache"]
    cache.mkdir(parents=True, exist_ok=True)
    is_video = src.suffix.lower() in style.VIDEO_EXT
    if is_video:
        frame = cache / f"frame_{hashlib.md5(str(src).encode()).hexdigest()[:10]}.png"
        if not frame.exists():
            style.extract_frame(src, frame)
        prev = cache / f"bg_{key}.png"
        if not prev.exists():
            style.process_image(frame, prev, darken, blur)
        return {"kind": "video", "src": src, "preview": prev}
    out = cache / f"bg_{key}.png"
    if not out.exists():
        style.process_image(src, out, darken, blur)
    return {"kind": "image", "src": src, "image": out, "preview": out}


# ---------------------------------------------------------------- zaman çizelgesi

def build_timeline(songs: list[dict], settings: dict, songs_dir: Path) -> list[dict]:
    tl = []
    gvoc = float(settings.get("vocal", 1.0))
    for s in songs:
        if s.get("status") != "ready":
            continue
        dur = float(s.get("duration") or 0)
        ts = max(0.0, float(s.get("trim_start") or 0))
        te = s.get("trim_end")
        te = dur if te in (None, "") else min(dur, float(te))
        if te - ts < 1:
            continue
        voc = s.get("vocal")
        tl.append({
            "song": s, "folder": songs_dir / s["id"],
            "trim_start": ts, "trim_end": te, "dur": te - ts,
            "cut_end": te < dur - 0.5,
            "vocal": gvoc if voc is None else float(voc),
            "overlap_next": 0.0,
        })
    mode = settings.get("transition", "dj")
    L = float(settings.get("transition_len", 6.0))
    gap = float(settings.get("song_gap", 2.0))
    for i in range(len(tl) - 1):
        a, b = tl[i], tl[i + 1]
        a["trans_next"] = mode
        if mode == "creative" and plan_creative(a, b):
            continue
        if mode == "creative":
            a["trans_next"] = "dj"   # ritim bulunamadı: DJ geçişine düş
        if mode != "gap":
            a["overlap_next"] = round(min(L, a["dur"] / 3, b["dur"] / 3), 3)
    breath = float(settings.get("breath", 0) or 0)
    if breath > 0 and mode != "gap":
        for e in tl[1:]:
            bn = _beats_cached(e["folder"], e["trim_start"], min(e["trim_end"], e["trim_start"] + 12))
            beat = bn["beat"] if bn and bn.get("conf", 0) >= 0.12 else None
            if beat:
                bars = max(1, round(breath / (4 * beat)))
                lead = bars * 4 * beat
            else:
                lead = breath
            e["lead"] = round(lead, 4)
            e["bed_beat"] = beat
            e["dur"] += e["lead"]
    t = 0.0
    for i, e in enumerate(tl):
        e["offset"] = t
        if i < len(tl) - 1:
            t += e["dur"] - e["overlap_next"] + (gap if mode == "gap" else 0)
    return tl


def _beats_cached(folder: Path, start: float, end: float) -> dict | None:
    """Şarkının bir bölümünün ritim analizi (data/songs/<id>/beats.json içinde saklanır)."""
    import json
    from . import beats
    cache = folder / "beats.json"
    try:
        data = json.loads(cache.read_text()) if cache.exists() else {}
    except Exception:
        data = {}
    key = f"{start:.2f}-{end:.2f}"
    if key not in data:
        src = folder / "instrumental.wav" if (folder / "instrumental.wav").exists() else folder / "source.wav"
        try:
            data[key] = beats.analyze(audio.read_wav(src, start, end))
        except Exception:
            data[key] = None
        try:
            cache.write_text(json.dumps(data))
        except Exception:
            pass
    return data[key]


def plan_creative(a: dict, b: dict) -> bool:
    """a'nın sonunu ritme oturan bir vuruşta keser (roll başlar), b'yi ilk vuruşundan başlatır."""
    from .transitions import ROLL_BEATS
    ws = max(a["trim_start"], a["trim_end"] - 16)
    an = _beats_cached(a["folder"], ws, a["trim_end"])
    if not an or an["conf"] < 0.12 or not an["beats"]:
        return False
    beat = an["beat"]
    cands = [ws + x for x in an["beats"] if ws + x + 4 * beat <= a["trim_end"] and ws + x >= a["trim_start"] + 8 * beat]
    if not cands:
        return False
    cut = cands[-1]
    # gelen şarkıyı ilk güçlü vuruşundan başlat (en fazla 3 sn kaydır)
    bn = _beats_cached(b["folder"], b["trim_start"], min(b["trim_end"], b["trim_start"] + 12))
    if bn and bn["beats"] and bn["beats"][0] <= 3.0:
        b["trim_start"] = round(b["trim_start"] + bn["beats"][0], 3)
        b["dur"] = b["trim_end"] - b["trim_start"]
    b["impact"] = True
    a["cut"] = cut
    a["roll_beat"] = beat
    a["trim_end"] = min(a["trim_end"], cut + 4 * beat + 0.05)
    a["dur"] = cut - a["trim_start"] + ROLL_BEATS * beat
    a["lyrics_until"] = cut - a["trim_start"]
    a["cut_end"] = True
    return True


def total_duration(tl: list[dict], gap: float = 0.0) -> float:
    return (tl[-1]["offset"] + tl[-1]["dur"]) if tl else 0.0


def song_blocks(song: dict, settings: dict, trim: tuple[float, float] | None = None) -> list[dict]:
    lines = shift_lines(song.get("lyrics") or [], float(song.get("lyrics_offset") or 0))
    if trim:
        lines = [l for l in lines if trim[0] - 0.2 <= l["start"] < trim[1] - 0.3]
    return layout_blocks(lines, int(settings.get("max_lines", 4)), float(settings.get("block_gap", 2.5)))


# ---------------------------------------------------------------- ASS

def ass_color(hexc: str) -> str:
    r, g, b = style._hex(hexc)
    return f"&H{b:02X}{g:02X}{r:02X}&"


def style_color(hexc: str, alpha: int = 0) -> str:
    r, g, b = style._hex(hexc)
    return f"&H{alpha:02X}{b:02X}{g:02X}{r:02X}"


def ass_time(t: float) -> str:
    t = max(0.0, t)
    cs = int(round(t * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def ass_escape(s: str) -> str:
    return s.replace("\\", "/").replace("{", "(").replace("}", ")").replace("\n", " ")


def build_ass(tl: list[dict], settings: dict, colors: dict, family: str, bold: bool,
              out: Path, limit: float | None = None):
    fs = int(settings.get("font_size", 76))
    txt, hl = ass_color(colors["text"]), ass_color(colors["highlight"])
    T, HL, OL = (lambda a=0: style_color(colors["text"], a)), (lambda a=0: style_color(colors["highlight"], a)), \
        (lambda a=0: style_color(colors["outline"], a))
    b = -1 if bold else 0
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 0
ScaledBorderAndShadow: yes
YCbCr Matrix: TV.709

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Lyric,{family},{fs},{T()},{T()},{OL(0x40)},&H90000000,{b},0,0,0,100,100,0,0,1,{max(2, fs // 22)},2,5,150,150,60,1
Style: Title,{family},{int(fs * 0.5)},{T()},{T()},{OL(0x50)},&HA0000000,{b},0,0,0,100,100,0,0,1,2,1,1,80,80,70,1
Style: Dots,{family},{int(fs * 0.7)},{HL()},{HL()},{OL(0x50)},&HA0000000,{b},0,0,0,100,100,0,0,1,2,1,5,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    ev: list[str] = []

    def add(st, en, sty, text):
        if limit is not None:
            if st >= limit:
                return
            en = min(en, limit)
        if en - st < 0.03:
            return
        ev.append(f"Dialogue: 0,{ass_time(st)},{ass_time(en)},{sty},,0,0,0,,{text}")

    cur_tag = f"{{\\1c{hl}\\1a&H00&\\3a&H10&\\4a&H60&}}"
    past_tag = f"{{\\1c{txt}\\1a&HA8&\\3a&HD8&\\4a&HF0&}}"
    next_tag = f"{{\\1c{txt}\\1a&H50&\\3a&H80&\\4a&HB0&}}"
    show_titles = settings.get("title_cards", True)
    countdown = settings.get("countdown", True)

    for e in tl:
        s = e["song"]
        lead = e.get("lead", 0.0)
        seg0 = e["offset"] + lead
        seg1 = e["offset"] + (e["lyrics_until"] + lead if "lyrics_until" in e else e["dur"] - e.get("overlap_next", 0.0) * 0.5)
        shift = seg0 - e["trim_start"]
        if lead > 1.0:  # nefes arası: ekranda "Sıradaki" kartı
            name = " — ".join(x for x in (s.get("artist"), s.get("title")) if x)
            add(e["offset"] + 0.3, seg0 - 0.2, "Lyric",
                f"{{\\fad(500,400)\\1c{txt}\\1a&H60&\\fscx55\\fscy55}}Sıradaki\\N{{\\1a&H00&\\1c{hl}\\fscx100\\fscy100}}" + ass_escape(name))
        if show_titles and lead <= 1.0:
            name = " — ".join(x for x in (s.get("artist"), s.get("title")) if x)
            add(seg0 + 0.4, min(seg0 + 6.0, seg1), "Title", "{\\fad(500,600)}" + ass_escape(name))
        blocks = song_blocks(s, settings, (e["trim_start"], e["trim_start"] + (seg1 - seg0)))
        prev_end = seg0
        for bl in blocks:
            ss = max(bl["show_start"] + shift, seg0)
            se = min(bl["show_end"] + shift, seg1)
            if se <= ss:
                continue
            lines = bl["lines"]
            n = len(lines)
            t0 = lines[0]["start"] + shift
            # geri sayım noktaları (uzun enstrümantal aradan sonra)
            if countdown and t0 - prev_end >= 6.0 and t0 - 3 >= seg0:
                y = 540 - (n * fs * 1.25) / 2 - fs * 0.8
                for k, dots in enumerate(("● ● ●", "● ●", "●")):
                    a, z = t0 - 3 + k, t0 - 2 + k
                    add(max(a, prev_end), min(z, ss) if k == 2 else z, "Dots",
                        f"{{\\an5\\pos(960,{int(y)})}}{dots}")
            # fazlar: ilk satır başlamadan önce / her satırın söylendiği aralık
            cuts = [ss] + [max(ss, min(se, l["start"] + shift)) for l in lines] + [se]
            phases = []
            for i in range(len(cuts) - 1):
                a, z = cuts[i], cuts[i + 1]
                if z - a < 0.03:
                    continue
                phases.append((a, z, i - 1))  # -1: henüz hiçbiri
            for pi, (a, z, cur) in enumerate(phases):
                parts = []
                for li, l in enumerate(lines):
                    tag = cur_tag if li == cur else (past_tag if li < cur else next_tag)
                    parts.append(tag + ass_escape(l["text"]))
                fad = ""
                fin = 250 if pi == 0 else 0
                fout = 300 if pi == len(phases) - 1 else 0
                if fin or fout:
                    fad = f"{{\\fad({fin},{fout})}}"
                add(a, z, "Lyric", fad + "\\N".join(parts))
            prev_end = se
    out.write_text(head + "\n".join(ev) + "\n", encoding="utf-8")
    return len(ev)


def chapters(tl: list[dict]) -> str:
    total = tl[-1]["offset"] + tl[-1]["dur"] if tl else 0
    rows = []
    for e in tl:
        t = int(e["offset"])
        h, r = divmod(t, 3600)
        m, s = divmod(r, 60)
        ts = f"{h}:{m:02d}:{s:02d}" if total >= 3600 else f"{m:02d}:{s:02d}"
        name = " - ".join(x for x in (e["song"].get("artist"), e["song"].get("title")) if x)
        rows.append(f"{ts} {name}")
    return "\n".join(rows)


# ---------------------------------------------------------------- ffmpeg

_NVENC: bool | None = None


def has_nvenc() -> bool:
    global _NVENC
    if _NVENC is None:
        try:
            r = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
                                "color=black:s=256x256:d=0.2", "-c:v", "h264_nvenc", "-f", "null", "-"],
                               capture_output=True, timeout=30)
            _NVENC = r.returncode == 0
        except Exception:
            _NVENC = False
    return _NVENC


def ffmpeg_cmd(bg: dict, settings: dict, total: float, out: Path, nvenc: bool) -> list[str]:
    w, h = (1280, 720) if settings.get("resolution") == "720p" else (1920, 1080)
    if bg["kind"] == "image":
        inp = ["-loop", "1", "-framerate", str(FPS), "-i", str(bg["image"])]
        vf = f"scale={w}:{h},setsar=1"
    else:
        inp = ["-stream_loop", "-1", "-i", str(bg["src"])]
        vf = style.video_filter(float(settings.get("darken", 0)), float(settings.get("blur", 0)), w, h) + f",fps={FPS}"
    vf += ",ass=subs.ass:fontsdir=fonts,format=yuv420p"
    if nvenc:
        venc = ["-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "24", "-b:v", "0",
                "-maxrate", "8M", "-bufsize", "16M", "-g", str(FPS * 4)]
    else:
        venc = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-g", str(FPS * 4)]
        if bg["kind"] == "image":
            venc += ["-tune", "stillimage"]
    return (["ffmpeg", "-y", "-hide_banner", "-nostats", "-loglevel", "error", "-progress", "pipe:1"]
            + inp + ["-i", "master.wav", "-map", "0:v", "-map", "1:a", "-vf", vf]
            + venc + ["-r", str(FPS), "-c:a", "aac", "-b:a", "192k", "-t", f"{total:.3f}",
                      "-shortest", "-movflags", "+faststart", str(out)])


def run_ffmpeg(cmd, workdir: Path, total: float, progress, cancel) -> tuple[int, str]:
    p = subprocess.Popen(cmd, cwd=str(workdir), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         text=True, encoding="utf-8", errors="replace")
    pat = re.compile(r"out_time_(?:us|ms)=(\d+)")
    for line in p.stdout:
        m = pat.match(line.strip())
        if m and total > 0:
            progress(min(0.999, int(m.group(1)) / 1e6 / total))
        if cancel():
            p.kill()
            return -9, "iptal edildi"
    err = p.stderr.read()
    return p.wait(), err[-2000:]


def run_render(songs: list[dict], settings: dict, colors: dict, dirs: dict,
               progress, cancel, limit: float | None = None) -> dict:
    """progress(aşama_metni, oran). Döner: {output, chapters, duration, encoder}."""
    tl = build_timeline(songs, settings, dirs["songs"])
    if not tl:
        raise RuntimeError("Hazır şarkı yok.")
    gap = float(settings.get("song_gap", 2.0))
    total = total_duration(tl, gap)
    if limit:
        total = min(total, limit)
    work = dirs["render"]
    if work.exists():
        shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)

    progress("Ses birleştiriliyor", 0.0)
    audio.build_master(tl, work / "master.wav", settings, limit)
    progress("Altyazı hazırlanıyor", 0.0)
    family, bold = style.collect_font(settings.get("font", "Segoe UI Black"), dirs["fonts"], work / "fonts")
    build_ass(tl, settings, colors, family, bold, work / "subs.ass", limit)
    bg = resolve_background(settings.get("background"), float(settings.get("darken", 0)),
                            float(settings.get("blur", 0)), dirs)

    dirs["output"].mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M")
    out = dirs["output"] / (f"karaoke_{stamp}{'_test' if limit else ''}.mp4")
    nv = has_nvenc()
    t_start = time.time()
    rc, err = run_ffmpeg(ffmpeg_cmd(bg, settings, total, out, nv), work, total,
                         lambda f: progress("Video oluşturuluyor" + (" (NVIDIA)" if nv else ""), f), cancel)
    if rc != 0 and nv and rc != -9:  # NVENC sorun çıkarırsa CPU ile tekrar dene
        nv = False
        rc, err = run_ffmpeg(ffmpeg_cmd(bg, settings, total, out, nv), work, total,
                             lambda f: progress("Video oluşturuluyor (CPU)", f), cancel)
    if rc != 0:
        raise RuntimeError("ffmpeg hatası: " + (err or str(rc)))
    chap = chapters(tl if not limit else [e for e in tl if e["offset"] < limit])
    (out.with_suffix(".bolumler.txt")).write_text(chap, encoding="utf-8")
    return {"output": out.name, "chapters": chap, "duration": total,
            "encoder": "NVENC" if nv else "x264", "seconds": round(time.time() - t_start)}
