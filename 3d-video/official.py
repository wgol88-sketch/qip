"""Відео Єврокомісії та фото Білого дому з їхніх власних сайтів. Береться лише те, чим володіє сам Євросоюз чи уряд США."""
import html
import json
import os
import re
import time
import urllib.parse
from datetime import datetime

import media

EU_API = os.environ.get("VIDEO3D_EU_API", "https://8hwk2cyeyb.execute-api.eu-west-1.amazonaws.com/parrotfish-prod")
EU_PAGE = "https://audiovisual.ec.europa.eu/en/media/video/"
WHITE_HOUSE = os.environ.get("VIDEO3D_WH_ROOT", "https://www.whitehouse.gov")
TALK = ("speech", "press conference", "briefing", "conference", "doorstep")  # довгі виступи: багато однакових кадрів
SKIP = ("animation", "clip", "teaser", "magazine")                           # змонтовані ролики з титрами й музикою
YEARS = 6
CLIP = 6
_seen = {}


def _once(url, get):
    if url not in _seen:
        _seen[url] = get(url)
    return _seen[url]


def _text(parts):
    got = {x.get("language"): x.get("content", "") for x in parts or []}
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", got.get("EN") or next(iter(got.values()), "")))).strip()


def eu_film(x):
    """Один ролик із відповіді порталу. None, якщо права не лише в ЄС, є обмеження або ролик змонтований."""
    c = x.get("copyright") or {}
    owners = [_text([h]) for h in c.get("holders") or [] if h.get("language") == "EN"]
    kind = " ".join(_text(g.get("titles")) for g in x.get("genres") or []).lower()
    if owners != ["European Union"] or c.get("scopes") or not x.get("isDownloadable") or (x.get("embargo") or "").strip() or any(w in kind for w in SKIP):
        return None
    files = {}
    for f in x.get("solrVideoFiles") or []:
        m = re.fullmatch(r"H264_(480|720|1080)", f.get("type", ""))
        if m and f.get("aspectRatio", "16:9") == "16:9" and not f.get("signLanguage"):
            h = int(m[1])
            files.setdefault(h, (854 if h == 480 else h * 16 // 9, h, re.sub(r"-\w+(?=\.mp4)", "", f["url"].split("?")[0])))
    if not files or (x.get("duration") or 0) < CLIP + 2:
        return None
    thumb = x.get("thumbnailUrl", "")
    about = _text(x.get("summaries"))
    at = datetime.fromisoformat(x["startDateTime"].replace("Z", "+00:00")).timestamp()
    return {"ref": x["reference"], "title": _text(x.get("titles")), "about": about[:300], "at": at, "duration": x["duration"], "talk": any(w in kind for w in TALK),
            "files": [files[h] for h in sorted(files)], "thumb": "https:" + thumb if thumb.startswith("//") else thumb, "page": EU_PAGE + x["reference"]}


def eu_list(get, limit, **more):
    q = urllib.parse.urlencode({"mediaType": "VIDEO", "limit": limit, **more})
    d = json.loads(_once(f"{EU_API}/media/search?{q}", get))
    return [f for f in map(eu_film, d.get("items") or []) if f]


def moments(length, most):
    """Рівномірно розкладені початки уривків, без перших і останніх секунд."""
    last = max(1, int(length) - CLIP - 2)
    n = max(1, min(most, last // CLIP))
    return [min(last, 2 + round((last - 2) * i / max(1, n - 1))) if n > 1 else min(last, 2) for i in range(n)]


def eu_clip(film, t):
    day = datetime.fromtimestamp(film["at"])
    return {"id": f"eu-{film['ref']}-{t}", "photo": False, "duration": CLIP, "start": t, "parts": True, "source": "Відео Єврокомісії", "page": film["page"], "files": film["files"], "thumb": film["thumb"],
            "author": f"© European Union, {day:%Y} (CC BY 4.0)", "credit": f"© European Union, {day:%d.%m.%Y}", "name": f"{day:%Y-%m-%d}: {film['title']}"[:140]}


def europe(query, video, get, stopped=lambda: False, **_):
    """Пошук серед відео Єврокомісії: спершу нові зйомки з місця, потім виступи."""
    if not video:
        return []
    words = re.findall(r"[\w-]{2,}", query)
    films = []
    for part in dict.fromkeys((" ".join(words), " ".join(words[:2]))):
        films = [f for f in eu_list(get, 12, keywords=part) if f["at"] > time.time() - YEARS * 365 * 86400] if part else []
        if films:
            break
    films = sorted(films, key=lambda f: f["talk"])[:3]
    clips = [[{**eu_clip(f, t), "archival": True} for t in moments(f["duration"], 3)] for f in films]
    return [c[k] for k in range(max(map(len, clips), default=0)) for c in clips if k < len(c)]


def gallery(page):
    """Фото галереї Білого дому. Лише з підписом офіційного фотографа: решта може належати комусь іншому."""
    out = {}
    for tag in re.findall(r"<img[^>]+>", page):
        alt, src = re.search(r'alt="([^"]*)"', tag), re.search(r'src="([^"?]+/wp-content/uploads/[^"?]+\.jpe?g)', tag)
        if not alt or not src or "White House Photo" not in alt[1]:
            continue
        name, m = html.unescape(alt[1]), re.search(r"/P(20\d{6})[^/]*$", src[1])
        if not m:
            continue
        try:
            day = datetime.strptime(m[1], "%Y%m%d")
        except ValueError:  # P20264320: такого дня немає, решта галереї через це не зникає
            continue
        by = re.search(r"White House Photo by ([^)]+)", name)
        out.setdefault(src[1], {"id": "wh-" + re.sub(r"[^\w-]", "", src[1].rsplit("/", 1)[1].rsplit(".", 1)[0]), "photo": True, "duration": 0, "at": day.timestamp(), "source": "Фото Білого дому", "page": src[1],
                                "thumb": src[1] + "?w=600", "files": [(2048, 1365, src[1] + "?w=2048")], "author": f"White House Photo{' by ' + by[1].strip() if by else ''} (public domain)",
                                "credit": f"The White House, {day:%d.%m.%Y}", "name": re.sub(r"\s*\([^()]*White House Photo[^()]*\)", "", name)[:140]})
    return list(out.values())


def whitehouse(query, video, get, stopped=lambda: False, **_):
    if video:
        return []
    url = f"{WHITE_HOUSE}/gallery/?" + urllib.parse.urlencode({"query-8-s": query})
    return [{**x, "archival": True} for x in gallery(_once(url, get).decode("utf-8", "replace"))][:6]


# --- свіже: дописи в тому ж вигляді, що й з Telegram
def eu_posts(since, get):
    _seen.pop(f"{EU_API}/media/search?mediaType=VIDEO&limit=60", None)
    return [{"n": f["ref"], "at": f["at"], "text": f"{f['title']}. {f['about']}"[:700], "items": [
        {"key": f"eu-{f['ref']}", "page": f["page"], "thumb": f["thumb"], "photo": False, "duration": f["duration"], "url": f["files"][0][2], "files": f["files"], "parts": True}]} for f in eu_list(get, 60) if f["at"] >= since]


def wh_posts(since, get):
    """Перша сторінка галереї показує обкладинки подій; свіжі події відкриваються повністю."""
    out, front = [], get(WHITE_HOUSE + "/gallery/").decode("utf-8", "replace")
    for part in re.split(r'(?=<li [^>]*class="wp-block-post )', front)[1:]:
        cover, link, title = gallery(part), re.search(r'href="([^"]+/gallery/[^"?]+)"', part), re.search(r'wp-block-post-title[^>]*>([^<]+)', part)
        if cover and link and cover[0]["at"] >= since:
            photos = gallery(get(urllib.parse.urljoin(WHITE_HOUSE, link[1])).decode("utf-8", "replace"))[:8] or cover
            out.append({"n": link[1], "at": photos[0]["at"], "text": f"{html.unescape(title[1]).strip() if title else ''}. {photos[0]['name']}", "items": [
                {"key": x["id"], "page": link[1], "thumb": x["thumb"], "photo": True, "duration": 0, "url": x["files"][0][2]} for x in photos]})
    return out


# --- уривок без завантаження всього ролика
def part(url, start, length, folder, get):
    """Файли ЄС поділені на шматки по 6 секунд. Завантажує лише потрібні. Повертає (файл, зсув початку в ньому)."""
    lines = _once(re.sub(r"\.mp4$", ".m3u8", url), get).decode().splitlines()
    head, pieces, at, took, span = None, [], 0, 0, None
    for x in lines:
        if x.startswith("#EXT-X-MAP"):
            n, o = re.search(r'BYTERANGE="(\d+)@(\d+)"', x).groups()
            head = (re.search(r'URI="([^"]+)"', x)[1], int(o), int(n))
        elif x.startswith("#EXTINF:"):
            took = float(x[8:].split(",")[0])
        elif x.startswith("#EXT-X-BYTERANGE:"):
            n, _, o = x[17:].partition("@")
            span = (int(o) if o else span[0] + span[1], int(n))
        elif x and not x.startswith("#"):
            if at + took > start and at < start + length:
                pieces.append((at, x, *span))
            at += took
    if not head or not pieces:
        raise RuntimeError("уривка немає")
    load = lambda name, o, n: get(urllib.parse.urljoin(url, name), {"Range": f"bytes={o}-{o + n - 1}"})
    f = folder / f"part-{abs(hash((url, start, length)))}.mp4"
    f.write_bytes(load(*head) + b"".join(load(name, o, n) for _, name, o, n in pieces))
    return f, max(0, start - pieces[0][0])


def frame(it, t, dest, get):
    """Один кадр ролика ЄС для перегляду."""
    from studio import ffmpeg
    if not dest.exists():
        f, at = part(it["files"][0][2], t, .1, dest.parent, get)
        try:
            ffmpeg("-ss", at, "-i", f, "-frames:v", 1, "-vf", "scale=640:-2,format=yuvj420p", dest)
        finally:
            f.unlink(missing_ok=True)
    return dest
