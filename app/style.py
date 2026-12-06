"""Arka planlar (hazır + yüklenen), arka plana uygun yazı renkleri, fontlar."""
from __future__ import annotations

import colorsys
import hashlib
import os
import shutil
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter, ImageFont

W, H = 1920, 1080
VIDEO_EXT = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}

# id: (ad, renk durakları (üstten alta), parıltı rengi)
PRESETS = {
    "gece": ("Gece mavisi", ["#0b1026", "#1b2a52", "#2c3e75"], "#6c8cff"),
    "gunbatimi": ("Gün batımı", ["#2b1238", "#7a2e52", "#e0795a"], "#ffb47a"),
    "neon": ("Mor neon", ["#0d0221", "#261447", "#540d6e"], "#ff3cac"),
    "orman": ("Orman", ["#0b1f17", "#14392a", "#2d5a3d"], "#9be7a6"),
    "okyanus": ("Okyanus", ["#03222e", "#05445e", "#0d7c8c"], "#7fe0f0"),
    "siyah": ("Siyah minimal", ["#0a0a0a", "#141414", "#1e1e1e"], "#555555"),
    "pastel": ("Pastel", ["#f6e7ec", "#e9e4f6", "#dcebf5"], "#ffffff"),
    "kahve": ("Sıcak kahve", ["#1a120d", "#3a2519", "#6b4430"], "#e8b07a"),
}

# Görünen ad: (ASS font ailesi, kalın mı, Windows font dosyaları)
FONTS = {
    "Segoe UI Black": ("Segoe UI Black", False, ["seguibl.ttf"]),
    "Segoe UI Semibold": ("Segoe UI Semibold", False, ["seguisb.ttf"]),
    "Arial Black": ("Arial Black", False, ["ariblk.ttf"]),
    "Arial": ("Arial", True, ["arial.ttf", "arialbd.ttf"]),
    "Bahnschrift": ("Bahnschrift", True, ["bahnschrift.ttf"]),
    "Impact": ("Impact", False, ["impact.ttf"]),
    "Verdana": ("Verdana", True, ["verdana.ttf", "verdanab.ttf"]),
    "Trebuchet MS": ("Trebuchet MS", True, ["trebuc.ttf", "trebucbd.ttf"]),
    "Georgia": ("Georgia", True, ["georgia.ttf", "georgiab.ttf"]),
    "Comic Sans MS": ("Comic Sans MS", True, ["comic.ttf", "comicbd.ttf"]),
}


def _hex(c: str) -> tuple[int, int, int]:
    c = c.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def to_hex(rgb) -> str:
    return "#%02x%02x%02x" % tuple(int(max(0, min(255, round(v)))) for v in rgb)


# ---------------------------------------------------------------- hazır arka planlar

def make_preset(pid: str, out: Path) -> Path:
    name, stops, glow = PRESETS[pid]
    y = np.linspace(0, 1, H)[:, None]
    x = np.linspace(0, 1, W)[None, :]
    t = np.clip(0.75 * y + 0.25 * x, 0, 1)
    cols = np.array([_hex(s) for s in stops], dtype=np.float32)
    seg = np.clip(t * (len(cols) - 1), 0, len(cols) - 1 - 1e-6)
    i = seg.astype(int)
    f = (seg - i)[..., None]
    img = cols[i] * (1 - f) + cols[i + 1] * f
    # yumuşak ışık lekeleri
    g = np.array(_hex(glow), dtype=np.float32)
    rng = np.random.default_rng(int(hashlib.md5(pid.encode()).hexdigest()[:8], 16))
    for _ in range(3):
        cx, cy = rng.uniform(0.1, 0.9), rng.uniform(0.1, 0.9)
        r = rng.uniform(0.25, 0.45)
        d = np.sqrt(((x - cx) * 16 / 9) ** 2 + (y - cy) ** 2)
        a = np.exp(-(d / r) ** 2)[..., None] * 0.22
        img = img * (1 - a) + g * a
    # vinyet + hafif gren
    d = np.sqrt((x - 0.5) ** 2 + (y - 0.5) ** 2)
    img *= (1 - 0.35 * np.clip(d - 0.25, 0, 1))[..., None]
    img += rng.normal(0, 1.6, img.shape)
    out.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(np.clip(img, 0, 255).astype(np.uint8)).save(out)
    return out


def ensure_presets(folder: Path):
    for pid in PRESETS:
        p = folder / f"{pid}.png"
        if not p.exists():
            make_preset(pid, p)


def extract_frame(video: Path, out: Path, at: float = 1.0) -> Path:
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", str(at), "-i", str(video),
                    "-frames:v", "1", str(out)], check=False)
    if not out.exists():  # çok kısa video
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(video), "-frames:v", "1", str(out)], check=True)
    return out


def cover_resize(img: Image.Image, w: int = W, h: int = H) -> Image.Image:
    img = img.convert("RGB")
    s = max(w / img.width, h / img.height)
    img = img.resize((max(w, round(img.width * s)), max(h, round(img.height * s))), Image.LANCZOS)
    l, t = (img.width - w) // 2, (img.height - h) // 2
    return img.crop((l, t, l + w, t + h))


def process_image(src: Path, out: Path, darken: float, blur: float) -> Path:
    img = cover_resize(Image.open(src))
    if blur > 0:
        img = img.filter(ImageFilter.GaussianBlur(blur * 1.5))
    if darken > 0:
        img = Image.blend(img, Image.new("RGB", img.size, (0, 0, 0)), darken)
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out)
    return out


def video_filter(darken: float, blur: float, w: int, h: int) -> str:
    f = [f"scale={w}:{h}:force_original_aspect_ratio=increase", f"crop={w}:{h}", "setsar=1"]
    if blur > 0:
        f.append(f"gblur=sigma={blur * 1.5 * w / W:.2f}")
    if darken > 0:
        k = 1 - darken
        f.append(f"colorchannelmixer=rr={k:.3f}:gg={k:.3f}:bb={k:.3f}")
    return ",".join(f)


# ---------------------------------------------------------------- renkler

def _lum(rgb) -> float:
    def ch(c):
        c = c / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = rgb
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def contrast(a, b) -> float:
    la, lb = _lum(a), _lum(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def auto_colors(image_path: Path, mode: str = "uyumlu") -> dict:
    """Arka planın orta bölgesine bakıp okunaklı yazı rengi ve
    arka planla uyumlu bir vurgu rengi seçer."""
    img = Image.open(image_path).convert("RGB").resize((192, 108))
    arr = np.asarray(img).astype(np.float32)
    center = arr[22:86, 30:162].reshape(-1, 3)
    bg = center.mean(0)
    dark = _lum(bg) < 0.28

    text = (255, 255, 255) if dark else (20, 20, 24)
    outline = (0, 0, 0) if dark else (255, 255, 255)

    # en canlı baskın renk -> vurgu tonu
    q = img.quantize(colors=8, method=Image.Quantize.MEDIANCUT)
    pal = q.getpalette()[:24]
    counts = sorted(q.getcolors(), reverse=True)
    total = sum(c for c, _ in counts)
    best, best_score = None, 0.0
    for cnt, idx in counts:
        rgb = pal[idx * 3: idx * 3 + 3]
        h, l, s = colorsys.rgb_to_hls(*(v / 255 for v in rgb))
        share = cnt / total
        if share < 0.02:
            continue
        sc = s * (0.4 + 0.6 * min(1, l * 3)) * share ** 0.5
        if sc > best_score:
            best, best_score = (h, l, s), sc
    if best is None or best[2] < 0.12:
        hue, sat = (0.12, 0.95) if dark else (0.62, 0.7)  # sıcak sarı / koyu mavi
    else:
        hue, sat = best[0], min(0.95, max(0.7, best[2]))
        if mode == "zit":  # tamamlayıcı renk: daha çok öne çıkar
            hue = (hue + 0.5) % 1.0
    light = 0.74 if dark else 0.34
    hl = colorsys.hls_to_rgb(hue, light, sat)
    hl = tuple(v * 255 for v in hl)
    for _ in range(16):  # kontrastı garanti et
        if contrast(hl, bg) >= 4.5:
            break
        light = light + 0.04 if dark else light - 0.04
        hl = tuple(v * 255 for v in colorsys.hls_to_rgb(hue, max(0.05, min(0.95, light)), sat))
    return {"text": to_hex(text), "highlight": to_hex(hl), "outline": to_hex(outline),
            "bg_dark": bool(dark)}


# ---------------------------------------------------------------- fontlar

def windows_font_dir() -> Path | None:
    d = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    return d if d.exists() else None


def custom_fonts(folder: Path) -> dict:
    out = {}
    for f in sorted(folder.glob("*.[ot]tf")):
        try:
            fam, style = ImageFont.truetype(str(f), 20).getname()
            out[f"{fam} ({f.name})"] = (fam, "bold" in style.lower() or "black" in style.lower(), [f.name])
        except Exception:
            pass
    return out


def available_fonts(custom_dir: Path) -> dict:
    wd = windows_font_dir()
    fonts = {}
    for k, v in FONTS.items():
        if wd is None or any((wd / f).exists() for f in v[2]):
            fonts[k] = v
    fonts.update(custom_fonts(custom_dir))
    return fonts


def collect_font(name: str, custom_dir: Path, dest: Path) -> tuple[str, bool]:
    """Seçilen fontun dosyalarını render klasörüne kopyalar; (aile, kalın) döner."""
    dest.mkdir(parents=True, exist_ok=True)
    fonts = available_fonts(custom_dir)
    fam, bold, files = fonts.get(name) or ("Arial", True, ["arial.ttf", "arialbd.ttf"])
    wd = windows_font_dir()
    for fn in files:
        for base in (custom_dir, wd):
            if base and (base / fn).exists():
                shutil.copy2(base / fn, dest / fn)
                break
    return fam, bold
