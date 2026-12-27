"""Пошук справжніх фото й відео: Wikimedia Commons без ключа, Pexels і Pixabay з безкоштовними ключами."""
import http.client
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
ARCHIVE = os.environ.get("VIDEO3D_ARCHIVE_ROOT", "https://archive.org")
# державні фільми США, рекламні й навчальні стрічки, кінохроніка; решту завантажують випадкові люди з довільними ліцензіями
TRUSTED = "(collection:(prelinger OR FedFlix OR universal_newsreels) OR (licenseurl:*publicdomain* AND creator:(Navy OR Army OR \"Atomic Energy\" OR \"Department of\" OR \"Coast Guard\")))"
FREE = r"(?i)(public domain|pd\b|cc0|cc[ -]by[ -]\d|no restrictions)"
FREE_SA = FREE[:-1] + r"|cc[ -]by[ -]sa)"  # лише якщо автор відео сам це дозволив
SLOW = 6.5 if COMMONS.startswith("https") else 0  # Wikimedia дозволяє програмам без входу лише кілька запитів за хвилину
contact = [""]  # адреса, яку автор сам вказав для Wikimedia: з нею ліміт 200 запитів за хвилину замість 10
PAUSE = 0.35 if COMMONS.startswith("https") else 0
_locks, _last, _guard = {}, {}, threading.Lock()


class MediaError(Exception):
    pass


def set_contact(text):
    text = (text or "").strip()
    contact[0] = text if re.fullmatch(r"https?://[\w./@%~?=&+-]+|[\w.+-]+@[\w-]+(\.[\w-]+)+", text, re.ASCII) else ""
    return contact[0]


broken = http.client.IncompleteRead  # нижче ім'я http уже зайняте функцією


def http(url, headers=None, timeout=60, stopped=lambda: False, patience=90):
    """Один запит за раз до кожного сайту. На «забагато запитів» чекає й повторює, разом не довше за patience секунд."""
    end = time.time() + patience
    host = urllib.parse.urlsplit(url).netloc
    ours = contact[0] and (url.startswith(COMMONS) or host.endswith(".wikimedia.org"))  # іншим сайтам контакт не передається
    agent = f"Video3D/1.0 ({contact[0]})" if ours else "Video3D/1.0 (desktop video editor)"
    with _guard:
        lock = _locks.setdefault(host, threading.Lock())
    for attempt in range(5):
        with lock:
            time.sleep(max(0, _last.get(host, 0) + ((SLOW and .5 if ours else SLOW) if url.startswith(COMMONS + "/w/api") else PAUSE if "/api" in url or "search" in url else PAUSE / 5) - time.time()))
            _last[host] = time.time()
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": agent, **(headers or {})}), timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code not in (429, 503) or attempt == 4:
                raise
            after = e.headers.get("Retry-After", "")
            wait = int(after) if after.isdigit() else 4 * 2 ** attempt
            if time.time() + wait > end:
                raise
            _last[host] = time.time() + wait  # інші запити до цього сайту теж чекають
        except (urllib.error.URLError, ConnectionError, broken):  # зв'язок обірвався, зокрема посеред файлу
            if attempt >= 2 or time.time() + 2 > end:
                raise
            wait = 2
        for _ in range(int(wait * 5)):
            if stopped():
                raise MediaError("Зупинено.")
            time.sleep(.2)


def _q(**kw):
    return urllib.parse.urlencode(kw)


def wiki(url, get, stopped, tries=5):
    """Перевантажений пошук Commons відповідає помилкою зі статусом 200, її легко сплутати з «нічого не знайдено»."""
    for attempt in range(tries):
        d = json.loads(get(url))
        if "error" not in d:
            return d
        code = d["error"].get("code", "")
        if not re.search(r"busy|ratelimit|maxlag|timeout", code) or attempt == tries - 1:
            raise RuntimeError(f"пошук не відповів ({code})")
        for _ in range(5 * 3 * 2 ** attempt if PAUSE else 1):
            if stopped():
                raise MediaError("Зупинено.")
            time.sleep(.2)


INFO = {False: dict(prop="imageinfo", iiurlwidth=1920, iiprop="url|size|mime|extmetadata"), True: dict(prop="videoinfo", viurlwidth=500, viprop="url|size|mime|extmetadata|derivatives")}
_busy, _memo, _rest = [0], {}, {}


def busy():
    """Чи перевантажений зараз повнотекстовий пошук Commons."""
    return time.time() < _busy[0]


def commons(query, video, get, stopped=lambda: False, log=lambda t: None, sa=False, limit=15, **_):
    """Пошук, а якщо він перевантажений, то категорії: вони працюють окремо від пошуку."""
    if not busy():
        try:
            kind = "video" if video else "bitmap"
            q = _q(action="query", format="json", generator="search", gsrnamespace=6, gsrlimit=limit, gsrsearch=f"{query} filetype:{kind}",
                   **INFO[video])
            return _files(wiki(f"{COMMONS}/w/api.php?{q}", get, stopped, 1).get("query") or {}, video, sa)
        except RuntimeError as e:
            if "busy" not in str(e):
                raise
            quiet, _busy[0] = busy(), time.time() + 300
            quiet or log("Пошук Wikimedia перевантажений, беру фото з її категорій.")
    return categories(query, video, get, stopped, sa)


def categories(query, video, get, stopped, sa=False):
    """«Otto Hahn nuclear ship» -> категорії, що починаються з «Otto Hahn», -> файли, найближчі до запиту."""
    words = re.sub(r"[^\w\s().,'-]", " ", query).split()
    low, found = {w.lower() for w in words}, []

    def ask(**kw):
        url = f"{COMMONS}/w/api.php?{_q(action='query', format='json', **kw)}"
        if url not in _memo:
            _memo[url] = wiki(url, get, stopped).get("query") or {}
        return _memo[url]
    for n in range(len(words), 0, -1):
        prefix = " ".join(words[:n])
        if n == 1 and len(prefix) < 5:
            break
        names = [c["*"] for c in ask(list="allcategories", acprefix=prefix[0].upper() + prefix[1:], acmin=2, aclimit=20).get("allcategories", [])]
        if names:
            match = lambda t: sum(w.rstrip("s") in t.lower() for w in low)
            top = max(match(t) for t in names)
            for name in sorted(names, key=lambda t: (-match(t), len(t)))[:3]:
                if match(name) < top:  # «Otto Hahn (ship)» краща за «Otto Hahn (painter)»
                    break
                pages = ask(generator="categorymembers", gcmtype="file", gcmlimit=40, gcmtitle="Category:" + name, **INFO[video])
                found += _files(pages, video, sa)
            found = list({f["id"]: f for f in found}.values())
            return sorted(found, key=lambda f: -match(f["name"]))
    return []


def _files(query, video, sa=False):
    pages = query.get("pages") or {}
    out = []
    for v in sorted(pages.values(), key=lambda v: v.get("index", 0)):
        info = (v.get("videoinfo") or v.get("imageinfo") or [{}])[0]
        meta = {k: re.sub(r"<[^>]+>", "", str(x.get("value", ""))).strip() for k, x in (info.get("extmetadata") or {}).items() if isinstance(x, dict)}
        lic = meta.get("LicenseShortName", "")
        if not re.match(FREE_SA if sa else FREE, lic) or not info.get("thumburl"):
            continue
        item = {"id": f"commons-{v['pageid']}", "source": "Wikimedia Commons", "page": info.get("descriptionurl", ""), "name": re.sub(r"^File:|\.\w+$", "", v.get("title", ""))[:140],
                "author": f"{re.sub(chr(10), ' ', meta.get('Artist', ''))[:80].strip() or 'автор невідомий'} ({lic})"}
        item["about"] = meta.get("ImageDescription", "")[:300]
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


def archive(query, video, get, stopped=lambda: False, **_):
    """Стара кінохроніка з Internet Archive. Кожна мініатюра фільму є окремим уривком зі своїм часом."""
    if not video:
        return []

    def ask(url):
        if url not in _memo:
            _memo[url] = json.loads(get(url))
        return _memo[url]
    words = re.findall(r"\w{2,}", query)
    films = []
    for part in dict.fromkeys((" AND ".join(words), " AND ".join(words[-2:]))):
        q = _q(q=f"(title:({part})^4 OR description:({part}) OR subject:({part})) AND mediatype:movies AND {TRUSTED}", rows=3, output="json")
        films = ask(f"{ARCHIVE}/advancedsearch.php?{q}&fl[]=identifier&fl[]=title")["response"]["docs"] if part else []
        if films:
            break
    clips = []
    for film in films:
        name = film["identifier"]
        files = ask(f"{ARCHIVE}/metadata/{urllib.parse.quote(name)}").get("files") or []
        mp4 = [f for f in files if f["name"].endswith(".mp4") and int(float(f.get("height") or 0)) >= 240]
        if not mp4:
            continue
        best = min(mp4, key=lambda f: (int(float(f["height"])) < 480, int(f.get("size") or 0)))
        path = lambda f: f"{ARCHIVE}/download/{urllib.parse.quote(name)}/{urllib.parse.quote(f)}"
        stem = re.sub(r"(\.ia|_512kb)?\.mp4$", "", best["name"])
        shots = sorted((int(m[1]), f["name"]) for f in files if (m := re.search(r"\.thumbs/" + re.escape(stem) + r"_(\d{6})\.jpg$", f["name"])))
        length = float(best.get("length") or 0) if re.fullmatch(r"[\d.]+", str(best.get("length") or "")) else 0
        shots = [s for s in shots if s[0] >= 20 and (not length or s[0] < length - 25)]  # без титрів
        step = max(1, len(shots) // 6)
        clips.append([{"id": f"archive-{re.sub(r'[^A-Za-z0-9-]', '-', name)[:60]}-{t}", "photo": False, "thumb": path(f), "duration": 12, "start": t, "source": "Internet Archive", "author": str(film.get("title", name))[:80],
                       "page": f"https://archive.org/details/{name}", "name": f"{film.get('title', '')} (film, {t // 60}:{t % 60:02})"[:140],
                       "files": [(int(float(best.get("width") or 640)), int(float(best["height"])), path(best["name"]))]} for k in range(step) for t, f in shots[k::step]])
    return [c[k] for k in range(max(map(len, clips), default=0)) for c in clips if k < len(c)]


def pexels(query, video, get, key, portrait=False):
    q = _q(query=query, per_page=40, orientation="portrait" if portrait else "landscape")
    d = json.loads(get(f"{PEXELS}/{'videos' if video else 'v1'}/search?{q}", {"Authorization": key}))
    if video:
        return [{"id": f"pexels-{v['id']}", "photo": False, "thumb": v.get("image"), "duration": v.get("duration", 0), "page": v.get("url", ""), "name": "",
                 "files": [(f["width"], f["height"], f["link"]) for f in v["video_files"] if f.get("width") and f.get("height")],
                 "author": (v.get("user") or {}).get("name", ""), "source": "Pexels"} for v in d.get("videos", []) if v.get("video_files")]
    return [{"id": f"pexels-photo-{v['id']}", "photo": True, "thumb": v["src"].get("medium"), "duration": 0, "page": v.get("url", ""), "name": v.get("alt") or "",
             "files": [(v.get("width", 0), v.get("height", 0), v["src"].get("large2x") or v["src"]["original"])], "author": v.get("photographer", ""), "source": "Pexels"}
            for v in d.get("photos", []) if v.get("src")]


def pixabay(query, video, get, key, portrait=False):
    q = _q(key=key, q=query[:100], per_page=40, safesearch="true", **({} if video else {"image_type": "photo", "orientation": "vertical" if portrait else "horizontal"}))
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


def collect(library, videos, photos, sa, log, stopped, stage, save):
    """Збирає бібліотеку Wikimedia для всього фільму кількома десятками запитів. library: {"todo": [запити], "items": {id: файл}}."""
    get = lambda url, headers=None: http(url, headers, 40, stopped, 120)
    work = [[q, kind] for kind, on in ((False, photos), (True, videos)) if on for q in library["queries"][:None if kind is False or not photos else 8]]
    left = library.setdefault("todo", work)
    total, failed = len(left), 0
    while left:
        stage(total - len(left), total)
        q, kind = left[0]
        try:
            for f in commons(q, kind, get, stopped, log, sa, 50):
                old = library["items"].setdefault(f["id"], f)
                old["found"] = (old.get("found", "") + " " + q)[:300]
            failed = 0
        except MediaError:
            raise
        except Exception as e:
            failed += 1
            log(f"⚠️ Wikimedia: «{q}» не вдалося ({getattr(e, 'code', None) or str(e)[:60]}).")
            if failed == 3:  # решту спробуємо під час наступного «Продовжити»
                break
        left.pop(0)
        save()
    log(f"Бібліотека Wikimedia: {len(library['items'])} файлів.")


def shelf(library, query, video, seen, offered):
    """Файли бібліотеки, найближчі до запиту; ті, що вже пропонувались, ідуть далі в черзі."""
    words = {w[:max(4, len(w) - 2)].lower() for w in re.findall(r"\w{3,}", query)}
    rated = []
    for f in list(library["items"].values()):
        if f["photo"] == video or f["id"] in seen:
            continue
        name, more = f["name"].lower(), f"{f.get('about', '')} {f.get('found', '')}".lower()
        score = sum(2 if w in name else w in more for w in words)
        if score:
            rated.append((-score, f["id"]))
    with _guard:  # сусідні кадри шукають одночасно й мають отримати різні фото
        best = [i for _, i in sorted((offered.get(i, 0) * 2 + r, i) for r, i in rated)[:4]]
        offered.update({i: offered.get(i, 0) + 1 for i in best})
    return [library["items"][i] for i in best]


def search(queries, video, keys, log, stopped, portrait=False, most=8, used=(), only=False, library=None, offered=None, patience=8, first=()):
    """Кандидати з усіх джерел упереміш, без повторів."""
    get = lambda url, headers=None: http(url, headers, 15, stopped, patience)
    offered = {} if offered is None else offered
    sources = [(archive, None)] if library else [(commons, None), (archive, None)]
    sources = sources + [(f, keys[k]) for f, k in ((pexels, "pexels_key"), (pixabay, "pixabay_key")) if keys.get(k)]
    if keys.get("official"):  # новини: замість старої кінохроніки сайти ЄС і Білого дому
        import official
        sources = [(getattr(official, n), None) for n in keys["official"]] + [x for x in sources if x[0] is not archive]
    found, seen, answered = [], set(used), 0
    for q in queries:
        for kind in ([True] if only else [True, False] if video else [False, True]):
            if len(found) >= most:
                break
            lists = [list(first) if first else shelf(library, q, kind, seen, offered)] if library else []
            first = ()  # обране Claude за змістом іде першим, далі стоки
            for fn, key in sources:
                if _rest.get(fn.__name__, 0) > time.time():  # гальмує: поки обходимося без нього
                    continue
                try:
                    lists.append(fn(q, kind, get, **({"key": key, "portrait": portrait} if key else {"stopped": stopped, "log": log, "sa": bool(keys.get("by_sa"))})))
                    answered += bool(lists[-1]) or fn is not archive
                except MediaError:
                    raise
                except Exception as e:
                    code, name = getattr(e, "code", None), {"commons": "Wikimedia", "archive": "Internet Archive", "europe": "Сайт Єврокомісії", "whitehouse": "Сайт Білого дому"}.get(fn.__name__, fn.__name__.title())
                    if code in (400, 401, 403) and key:
                        log(f"⚠️ {name}: перевірте ключ")
                        continue
                    quiet, _rest[fn.__name__] = _rest.get(fn.__name__, 0) > time.time(), time.time() + 180
                    quiet or log(f"⚠️ {name} не встигає відповідати ({code or str(e)[:80] or type(e).__name__}). Пропускаю на 3 хвилини, шукаю в інших джерелах.")
            for items in lists:  # використані не займають місця в черзі
                items[:] = [x for x in items if x["id"] not in seen]
            for row in range(6):
                for items in lists:
                    if row < len(items) and items[row]["id"] not in seen and items[row].get("thumb") and len(found) < most:
                        seen.add(items[row]["id"])
                        found.append(items[row])
        if len(found) >= most:
            break
    if queries and not answered and not library:  # краще зупинитися, ніж зібрати відео без фото
        raise MediaError("Сайти з фото зараз не відповідають. Зачекайте кілька хвилин і натисніть «Продовжити»: зроблене збережено.")
    return found
