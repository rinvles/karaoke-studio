"""Sözler: LRC okuma/yazma, LRCLIB, Whisper çıktısını satırlara çevirme,
düz metni Whisper kelime zamanlarına hizalama ve ekran bloklarına bölme."""
from __future__ import annotations

import difflib
import math
import re
import unicodedata

LRCLIB = "https://lrclib.net/api"
UA = {"User-Agent": "KaraokeStudio/1.0 (personal use)"}

_TS = re.compile(r"\[(\d+):(\d+(?:[.:]\d+)?)\]")


# ---------------------------------------------------------------- LRC

def parse_lrc(text: str) -> list[dict]:
    """'[mm:ss.xx] metin' satırlarını [{start, end, text}] listesine çevirir.
    Metni boş bir zaman damgası, önceki satırın bittiği yeri gösterir."""
    raw = []
    for row in (text or "").splitlines():
        stamps = _TS.findall(row)
        if not stamps:
            continue
        body = _TS.sub("", row).strip()
        for m, s in stamps:
            t = int(m) * 60 + float(s.replace(":", "."))
            raw.append((t, body))
    raw.sort(key=lambda x: x[0])
    lines: list[dict] = []
    for t, body in raw:
        if body:
            lines.append({"start": round(t, 3), "end": None, "text": body})
        elif lines and lines[-1]["end"] is None:
            lines[-1]["end"] = round(t, 3)
    return finalize_ends(lines)


def fmt_ts(t: float) -> str:
    t = max(0.0, t)
    m = int(t // 60)
    return f"[{m:02d}:{t - m * 60:05.2f}]"


def to_lrc(lines: list[dict]) -> str:
    out = []
    for i, ln in enumerate(lines):
        out.append(f"{fmt_ts(ln['start'])} {ln['text']}")
        nxt = lines[i + 1]["start"] if i + 1 < len(lines) else None
        end = ln.get("end")
        if end is not None and (nxt is None or nxt - end > 1.0):
            out.append(fmt_ts(end))
    return "\n".join(out)


def est_duration(text: str) -> float:
    return max(2.5, min(8.0, 0.42 * len(text.split()) + 1.2))


def finalize_ends(lines: list[dict]) -> list[dict]:
    lines = sorted([dict(l) for l in lines if l.get("text", "").strip()], key=lambda l: l["start"])
    for i, ln in enumerate(lines):
        nxt = lines[i + 1]["start"] if i + 1 < len(lines) else None
        cap = est_duration(ln["text"]) + 2.0
        end = ln.get("end")
        if end is None or end <= ln["start"]:
            end = ln["start"] + cap if nxt is None else min(nxt, ln["start"] + cap)
        if nxt is not None:
            end = min(end, nxt)
        ln["end"] = round(max(end, ln["start"] + 0.3), 3)
    return lines


# ---------------------------------------------------------------- başlık temizleme

_JUNK = re.compile(
    r"[\(\[][^\)\]]*(official|video|audio|lyric|lyrics|klip|hd|4k|remaster|visualizer|live|mv|m/v|şarkı sözleri)[^\)\]]*[\)\]]",
    re.I,
)


def clean_title(title: str) -> str:
    t = _JUNK.sub("", title or "")
    t = re.sub(r"\s*\|.*$", "", t)
    t = re.sub(r"\s+(ft\.?|feat\.?)\s+.*$", "", t, flags=re.I)
    return re.sub(r"\s{2,}", " ", t).strip(" -–—")


def split_artist_title(text: str) -> tuple[str, str]:
    t = clean_title(text)
    for sep in (" - ", " – ", " — ", " -- "):
        if sep in t:
            a, b = t.split(sep, 1)
            return a.strip(), clean_title(b)
    return "", t


# ---------------------------------------------------------------- LRCLIB

def lrclib_lookup(artist: str, title: str, duration: float | None) -> dict | None:
    """En iyi eşleşmeyi döndürür: {synced, plain, duration, artist, title}."""
    import requests

    def pack(d):
        return {
            "synced": d.get("syncedLyrics") or "",
            "plain": d.get("plainLyrics") or "",
            "duration": d.get("duration"),
            "artist": d.get("artistName"),
            "title": d.get("trackName"),
            "instrumental": d.get("instrumental", False),
        }

    if artist and title:
        p = {"artist_name": artist, "track_name": title}
        if duration:
            p["duration"] = int(round(duration))
        try:
            r = requests.get(f"{LRCLIB}/get", params=p, headers=UA, timeout=15)
            if r.ok and (r.json().get("syncedLyrics") or r.json().get("plainLyrics")):
                return pack(r.json())
        except Exception:
            pass
    params = {"track_name": title, "artist_name": artist} if artist else {"q": title}
    try:
        r = requests.get(f"{LRCLIB}/search", params=params, headers=UA, timeout=15)
        results = r.json() if r.ok else []
    except Exception:
        results = []
    if not results and artist:
        try:
            r = requests.get(f"{LRCLIB}/search", params={"q": f"{artist} {title}"}, headers=UA, timeout=15)
            results = r.json() if r.ok else []
        except Exception:
            results = []
    best, best_score = None, -1e9
    for d in results[:15]:
        score = 0.0
        if d.get("syncedLyrics"):
            score += 10
        elif d.get("plainLyrics"):
            score += 3
        else:
            continue
        if duration and d.get("duration"):
            score -= min(20, abs(d["duration"] - duration))
        if score > best_score:
            best, best_score = d, score
    return pack(best) if best else None


# ---------------------------------------------------------------- Whisper

def whisper_to_lines(segments: list[dict]) -> list[dict]:
    """Whisper segmentlerini satırlara çevirir, çok uzunları ikiye böler."""
    lines = []
    for seg in segments:
        words = [w for w in seg.get("words", []) if w.get("word", "").strip()]
        text = seg.get("text", "").strip()
        if not text:
            continue
        if len(words) > 10:
            mid = len(words) // 2
            # ortaya yakın en büyük boşluktan böl
            lo, hi = max(3, mid - 3), min(len(words) - 3, mid + 3)
            cut = max(range(lo, hi + 1), key=lambda i: words[i]["start"] - words[i - 1]["end"]) if hi >= lo else mid
            for part in (words[:cut], words[cut:]):
                lines.append({
                    "start": round(part[0]["start"], 3),
                    "end": round(part[-1]["end"], 3),
                    "text": "".join(w["word"] for w in part).strip(),
                })
        else:
            st = words[0]["start"] if words else seg["start"]
            en = words[-1]["end"] if words else seg["end"]
            lines.append({"start": round(st, 3), "end": round(en, 3), "text": text})
    return finalize_ends(lines)


def _norm(tok: str) -> str:
    tok = tok.lower().replace("ı", "i").replace("İ", "i")
    tok = unicodedata.normalize("NFKD", tok)
    tok = "".join(c for c in tok if c.isalnum())
    return tok


def align_text(text: str, words: list[dict]) -> tuple[list[dict], float]:
    """Doğru metni (Genius/LRCLIB'den yapıştırılmış) Whisper kelime zamanlarına hizalar.
    Döner: (satırlar, eşleşme oranı 0-1)."""
    text_lines = [l.strip() for l in (text or "").splitlines()]
    text_lines = [l for l in text_lines if l and not re.fullmatch(r"\[.*\]", l)]  # [Chorus] vb. at
    tgt, owner = [], []
    for li, l in enumerate(text_lines):
        for tok in l.split():
            n = _norm(tok)
            if n:
                tgt.append(n)
                owner.append(li)
    src = [(_norm(w.get("word", "")), w["start"], w["end"]) for w in words]
    src = [s for s in src if s[0]]
    if not tgt or not src:
        return [], 0.0
    sm = difflib.SequenceMatcher(None, tgt, [s[0] for s in src], autojunk=False)
    tmatch: dict[int, tuple[float, float]] = {}
    for a, b, size in sm.get_matching_blocks():
        for k in range(size):
            tmatch[a + k] = (src[b + k][1], src[b + k][2])
    ratio = len(tmatch) / len(tgt)

    n = len(text_lines)
    starts: list[float | None] = [None] * n
    ends: list[float | None] = [None] * n
    tok_idx_by_line: dict[int, list[int]] = {}
    for i, li in enumerate(owner):
        tok_idx_by_line.setdefault(li, []).append(i)
    for li, idxs in tok_idx_by_line.items():
        matched = [(pos, i) for pos, i in enumerate(idxs) if i in tmatch]
        if not matched:
            continue
        pos0, i0 = matched[0]
        pos1, i1 = matched[-1]
        starts[li] = tmatch[i0][0] - pos0 * 0.3
        ends[li] = tmatch[i1][1] + (len(idxs) - 1 - pos1) * 0.3
    # eşleşmeyen satırları komşular arasında dağıt
    i = 0
    while i < n:
        if starts[i] is not None:
            i += 1
            continue
        j = i
        while j < n and starts[j] is None:
            j += 1
        left = ends[i - 1] if i > 0 and ends[i - 1] is not None else (src[0][1] if i == 0 else 0.0)
        right = starts[j] if j < n else max(left + 3.0 * (j - i), src[-1][2])
        span = max(0.5, (right - left)) / (j - i)
        for k in range(i, j):
            starts[k] = left + (k - i) * span
            ends[k] = starts[k] + span * 0.9
        i = j
    lines = []
    prev = -1.0
    for li in range(n):
        st = max(starts[li], prev + 0.1, 0.0)
        en = max(ends[li], st + 0.4)
        lines.append({"start": round(st, 3), "end": round(en, 3), "text": text_lines[li]})
        prev = st
    return finalize_ends(lines), ratio


# ---------------------------------------------------------------- bloklar

def layout_blocks(lines: list[dict], max_lines: int = 4, block_gap: float = 2.5,
                  lead: float = 0.8, tail: float = 0.5) -> list[dict]:
    """Satırları ekranda birlikte görünecek bloklara böler.
    Arada `block_gap` saniyeden uzun sessizlik yoksa satırlar aynı 'koşu'dadır;
    koşu en fazla `max_lines` satırlık eşit parçalara bölünür."""
    lines = finalize_ends(lines)
    if not lines:
        return []
    runs, cur = [], [lines[0]]
    for prev, ln in zip(lines, lines[1:]):
        if ln["start"] - prev["end"] >= block_gap:
            runs.append(cur)
            cur = [ln]
        else:
            cur.append(ln)
    runs.append(cur)

    chunks = []
    for run in runs:
        k = math.ceil(len(run) / max_lines)
        base, extra = divmod(len(run), k)
        i = 0
        for c in range(k):
            size = base + (1 if c < extra else 0)
            chunks.append(run[i:i + size])
            i += size

    blocks = []
    for ci, ch in enumerate(chunks):
        prev_end = blocks[-1]["show_end"] if blocks else -1e9
        show_start = max(ch[0]["start"] - lead, prev_end + 0.05, 0.0)
        nxt_start = chunks[ci + 1][0]["start"] if ci + 1 < len(chunks) else None
        show_end = ch[-1]["end"] + tail
        if nxt_start is not None:
            # bir sonraki blok hemen başlıyorsa boşluk bırakmadan devret
            limit = nxt_start - min(lead, max(0.05, (nxt_start - ch[-1]["end"]) / 2))
            show_end = min(show_end, max(limit, ch[-1]["start"] + 0.3))
        blocks.append({
            "show_start": round(show_start, 3),
            "show_end": round(max(show_end, show_start + 0.3), 3),
            "lines": [{"start": l["start"], "end": l["end"], "text": l["text"]} for l in ch],
        })
    return blocks


def shift_lines(lines: list[dict], offset: float) -> list[dict]:
    return [{**l, "start": l["start"] + offset, "end": (l["end"] + offset) if l.get("end") is not None else None}
            for l in lines]
