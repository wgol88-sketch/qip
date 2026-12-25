"""Пошук справжніх фото й відео: Wikimedia Commons без ключа, Pexels і Pixabay з безкоштовними ключами."""
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

PEXELS = os.environ.get("VIDEO3D_PEXELS_ROOT", "https://api.pexels.com")
PIXABAY = os.environ.get("VIDEO3D_PIXABAY_ROOT", "https://pixabay.com")
COMMONS = os.environ.get("VIDEO3D_COMMONS_ROOT", "https://commons.wikimedia.org")
FREE = r"(?i)(public domain|pd\b|cc0|cc[ -]by[ -]\d|no restrictions)"
PAUSE = 0.35 if COMMONS.startswith("https") else 0
_locks, _last, _guard = {}, {}, threading.Lock()


class MediaError(Exception):
    pass


def http(url, headers=None, timeout=60, stopped=lambda: False):
    """Один запит за раз до кожного сайту. На «забагато запитів» чекає й повторює."""
    host = urllib.parse.urlsplit(url).netloc
    with _guard:
        lock = _locks.setdefault(host, threading.Lock())
    for attempt in range(5):
        with lock:
            time.sleep(max(0, _last.get(host, 0) + (PAUSE if "/api" in url or "search" in url else PAUSE / 5) - time.time()))
            _last[host] = time.time()
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Video3D/1.0 (desktop video editor)", **(headers or {})}), timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code not in (429, 503) or attempt == 4:
                raise
            after = e.headers.get("Retry-After", "")
            wait = int(after) if after.isdigit() else 4 * 2 ** attempt
            if wait > 90:
                raise
            _last[host] = time.time() + wait  # інші запити до цього сайту теж чекають
        except urllib.error.URLError:
            if attempt >= 2:
                raise
            wait = 2
        for _ in range(int(wait * 5)):
            if stopped():
                raise MediaError("Зупинено.")
            time.sleep(.2)


def _q(**kw):
    return urllib.parse.urlencode(kw)


def wiki(url, get, stopped):
    """Перевантажений пошук Commons відповідає помилкою зі статусом 200, її легко сплутати з «нічого не знайдено»."""
    for attempt in range(5):
        d = json.loads(get(url))
        if "error" not in d:
            return d
        code = d["error"].get("code", "")
        if not re.search(r"busy|ratelimit|maxlag|timeout", code) or attempt == 4:
            raise RuntimeError(f"пошук не відповів ({code})")
        for _ in range(5 * 3 * 2 ** attempt if PAUSE else 1):
            if stopped():
                raise MediaError("Зупинено.")
            time.sleep(.2)


def commons(query, video, get, stopped=lambda: False, **_):
    kind = "video" if video else "bitmap"
    q = _q(action="query", format="json", generator="search", gsrnamespace=6, gsrlimit=15, gsrsearch=f"{query} filetype:{kind}",
           prop="videoinfo" if video else "imageinfo", iiurlwidth=1920, viurlwidth=500, iiprop="url|size|mime|extmetadata", viprop="url|size|mime|extmetadata|derivatives")
    pages = (wiki(f"{COMMONS}/w/api.php?{q}", get, stopped).get("query") or {}).get("pages", {})
    out = []
    for v in sorted(pages.values(), key=lambda v: v.get("index", 0)):
        info = (v.get("videoinfo") or v.get("imageinfo") or [{}])[0]
        meta = {k: re.sub(r"<[^>]+>", "", str(x.get("value", ""))).strip() for k, x in (info.get("extmetadata") or {}).items() if isinstance(x, dict)}
        lic = meta.get("LicenseShortName", "")
        if not re.match(FREE, lic) or not info.get("thumburl"):
            continue
        item = {"id": f"commons-{v['pageid']}", "source": "Wikimedia Commons", "page": info.get("descriptionurl", ""), "name": re.sub(r"^File:|\.\w+$", "", v.get("title", ""))[:140],
                "author": f"{re.sub(chr(10), ' ', meta.get('Artist', ''))[:80].strip() or 'автор невідомий'} ({lic})"}
        if video:
            files = [(d["width"], d["height"], d["src"]) for d in info.get("derivatives", []) if d.get("width") and "video" in d.get("type", "") and d.get("height", 0) <= 1080]
            if not files or max(f[1] for f in files) < 480 or info.get("duration", 0) < 3:
                continue
            item.update(photo=False, duration=info["duration"], thumb=info["thumburl"], files=files)
        else:
            if info.get("mime") not in ("image/jpeg", "image/png") or min(info.get("width", 0), info.get("height", 0)) < 700:
                continue
            item.update(photo=True, duration=0, thumb=re.sub(r"/\d+px-", "/330px-", info["thumburl"]), files=[(info["width"], info["height"], info["thumburl"])])
        out.append(item)
    return out


def pexels(query, video, get, key, portrait=False):
    q = _q(query=query, per_page=8, orientation="portrait" if portrait else "landscape")
    d = json.loads(get(f"{PEXELS}/{'videos' if video else 'v1'}/search?{q}", {"Authorization": key}))
    if video:
        return [{"id": f"pexels-{v['id']}", "photo": False, "thumb": v.get("image"), "duration": v.get("duration", 0), "page": v.get("url", ""), "name": "",
                 "files": [(f["width"], f["height"], f["link"]) for f in v["video_files"] if f.get("width") and f.get("height")],
                 "author": (v.get("user") or {}).get("name", ""), "source": "Pexels"} for v in d.get("videos", []) if v.get("video_files")]
    return [{"id": f"pexels-photo-{v['id']}", "photo": True, "thumb": v["src"].get("medium"), "duration": 0, "page": v.get("url", ""), "name": v.get("alt") or "",
             "files": [(v.get("width", 0), v.get("height", 0), v["src"].get("large2x") or v["src"]["original"])], "author": v.get("photographer", ""), "source": "Pexels"}
            for v in d.get("photos", []) if v.get("src")]


def pixabay(query, video, get, key, portrait=False):
    q = _q(key=key, q=query[:100], per_page=8, safesearch="true", **({} if video else {"image_type": "photo", "orientation": "vertical" if portrait else "horizontal"}))
    hits = json.loads(get(f"{PIXABAY}/api/{'videos/' if video else ''}?{q}")).get("hits", [])
    out = []
    for v in hits:
        base = {"id": f"pixabay-{'' if video else 'photo-'}{v['id']}", "page": v.get("pageURL", ""), "author": v.get("user", ""), "source": "Pixabay", "name": v.get("tags", ""), "photo": not video}
        if video:
            files = [(f["width"], f["height"], f["url"]) for f in (v.get("videos") or {}).values() if f.get("url") and f.get("width")]
            thumb = next((f["thumbnail"] for f in (v.get("videos") or {}).values() if f.get("thumbnail")), None)
            if files and thumb:
                out.append({**base, "files": files, "thumb": thumb, "duration": v.get("duration", 0)})
        elif v.get("largeImageURL"):
            out.append({**base, "files": [(v.get("imageWidth", 0), v.get("imageHeight", 0), v["largeImageURL"])], "thumb": v.get("webformatURL"), "duration": 0})
    return out


def pick_file(files, w, h):
    """Найменший файл, якого вистачає для кадру без розтягування; якщо такого немає, найбільший."""
    enough = [f for f in files if f[0] >= w and f[1] >= h]
    return min(enough, key=lambda f: f[0] * f[1]) if enough else max(files, key=lambda f: f[0] * f[1])


def search(queries, video, keys, log, stopped, portrait=False, most=8, used=()):
    """Кандидати з усіх джерел упереміш, без повторів."""
    get = lambda url, headers=None: http(url, headers, 40, stopped)
    sources = [(commons, None)] + [(f, keys[k]) for f, k in ((pexels, "pexels_key"), (pixabay, "pixabay_key")) if keys.get(k)]
    found, seen, answered = [], set(used), 0
    for q in queries:
        for kind in ([True, False] if video else [False]):
            lists = []
            for fn, key in sources:
                try:
                    lists.append(fn(q, kind, get, **({"key": key, "portrait": portrait} if key else {"stopped": stopped})))
                    answered += 1
                except MediaError:
                    raise
                except Exception as e:
                    code = getattr(e, "code", None)
                    log(f"⚠️ {fn.__name__.title()}: " + ("перевірте ключ" if code in (400, 401, 403) and key else "забагато запитів, пропускаю" if code == 429 else str(e)[:120]))
            for row in range(6):
                for items in lists:
                    if row < len(items) and items[row]["id"] not in seen and items[row].get("thumb") and len(found) < most:
                        seen.add(items[row]["id"])
                        found.append(items[row])
        if len(found) >= most:
            break
    if queries and not answered:  # краще зупинитися, ніж зібрати відео без фото
        raise MediaError("Сайти з фото зараз не відповідають. Зачекайте кілька хвилин і натисніть «Продовжити»: зроблене збережено.")
    return found
