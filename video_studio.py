"""Відео з тексту: сцени -> озвучка -> стокові відео та картинки -> субтитри -> MP4."""
import base64
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from script_writer import FORMATS, ScriptWriter
from tts_worker import RATE, read_wav, write_wav

BASE_DIR = Path(__file__).resolve().parent
VIDEO_DIR = Path(os.environ.get("FOTOSTUDIO_VIDEO", Path.home() / "Movies" / "VideoStudio"))
PEXELS = os.environ.get("FOTOSTUDIO_PEXELS_ROOT", "https://api.pexels.com")
PIXABAY = os.environ.get("FOTOSTUDIO_PIXABAY_ROOT", "https://pixabay.com")
COMMONS = os.environ.get("FOTOSTUDIO_COMMONS_ROOT", "https://commons.wikimedia.org")
OPENVERSE = os.environ.get("FOTOSTUDIO_OPENVERSE_ROOT", "https://api.openverse.org")
FREE_LICENSE = r"(?i)(public domain|pd\b|cc0|cc[ -]by[ -]\d)"
MAX_CLIP_BYTES = 80 * 1024 * 1024   # більші файли з архіву не завантажуємо
FPS = 30
GAP = 0.18          # пауза між реченнями
TAIL = 0.6          # запас у кінці
MIN_SCORE = 6       # нижче цієї оцінки сток замінюється картинкою
SIZES = {"9:16": (1080, 1920), "16:9": (1920, 1080), "1:1": (1080, 1080)}
LANGS = {
    "en": ("English", "english"), "es": ("Español", "spanish"), "de": ("Deutsch", "german"),
    "ru": ("Русский", "russian"), "fr": ("Français", "french"), "it": ("Italiano", "italian"),
    "pt": ("Português", "portuguese"), "uk": ("Українська", None),
}
SAMPLES = {
    "en": "Every machine hides a story. Tonight, we open this one and look inside.",
    "es": "Cada máquina esconde una historia. Esta noche abrimos esta y miramos dentro.",
    "de": "Jede Maschine verbirgt eine Geschichte. Heute öffnen wir diese und schauen hinein.",
    "ru": "Каждая машина скрывает историю. Сегодня мы откроем эту и заглянем внутрь.",
    "fr": "Chaque machine cache une histoire. Ce soir, nous ouvrons celle-ci pour regarder dedans.",
    "it": "Ogni macchina nasconde una storia. Stasera apriamo questa e guardiamo dentro.",
    "pt": "Cada máquina esconde uma história. Hoje abrimos esta e olhamos por dentro.",
}
PRESETS = [
    {"id": "preset:Ryan", "name": "Ryan", "kind": "preset", "speaker": "Ryan"},
    {"id": "preset:Aiden", "name": "Aiden", "kind": "preset", "speaker": "Aiden"},
    {"id": "preset:Eric", "name": "Eric", "kind": "preset", "speaker": "Eric"},
    {"id": "preset:Dylan", "name": "Dylan", "kind": "preset", "speaker": "Dylan"},
    {"id": "preset:Uncle_Fu", "name": "Uncle Fu", "kind": "preset", "speaker": "Uncle_Fu"},
    {"id": "preset:Vivian", "name": "Vivian", "kind": "preset", "speaker": "Vivian"},
    {"id": "preset:Serena", "name": "Serena", "kind": "preset", "speaker": "Serena"},
    {"id": "say:Lesya", "name": "Lesya: українська, системний голос macOS", "kind": "say", "speaker": "Lesya"},
]
FONTS = [
    "/System/Library/Fonts/Supplemental/Arial Black.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/Library/Fonts/Arial Bold.ttf", "/usr/share/fonts/opentype/inter/Inter-Black.otf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
]


class VideoError(Exception):
    pass


# ---------- текст ----------
def split_sentences(text):
    text = re.sub(r"\s+", " ", text).strip()
    parts = re.split(r"(?<=[.!?…])[\"»”')\]]*\s+(?=[\"«“'(\[¿¡]*[A-ZА-ЯЁЇІЄҐÀ-ÖØ-Þ0-9])", text)
    out = []
    for p in (p.strip() for p in parts):
        if not re.search(r"\w", p):
            continue
        short_abbr = out and re.search(r"(?:\b[A-ZА-ЯЇІЄҐ]|\b(?:Mr|Mrs|Dr|St|vs|No))\.$", out[-1])
        if short_abbr:
            out[-1] += " " + p
        else:
            out.append(p)
    return out


def split_scenes(sentence, most=13, least=4):
    """Ділить довге речення на шматки по 4–13 слів, бажано на розділових знаках."""
    words = sentence.split()
    if len(words) <= most:
        return [len(words)]
    cuts, start = [], 0
    while len(words) - start > most:
        window = range(start + least, min(start + most, len(words) - least) + 1)
        soft = [i for i in window if re.search(r"[,;:—–]$", words[i - 1]) or words[i - 1] in "—–-"]
        middle = start + min(most, (len(words) - start) / 2)
        cut = min(soft or window, key=lambda i: abs(i - middle))
        cuts.append(cut - start)
        start = cut
    return cuts + [len(words) - start]


def split_hints(text):
    """«Речення. [bank vault; old safe]» -> [(речення, [запити])]. Підказка в дужках стосується тексту перед нею."""
    out, parts = [], re.split(r"\[([^\[\]]*)\]", re.sub(r"\*\*|(?m:^#+\s*)", "", text))
    for i in range(0, len(parts), 2):
        hint = re.sub(r"^[^:]{1,20}:\s*", "", parts[i + 1]) if i + 1 < len(parts) else ""
        queries = [q.strip()[:80] for q in re.split(r"[;,|]", hint) if q.strip()][:3]
        out += [(s, queries) for s in split_sentences(parts[i])]
    return out


def keywords(text):
    """Пошукові запити без Gemini: найвагоміші слова сцени, від точного запиту до простого."""
    words = [w for w in re.findall(r"[^\W\d_][\w'’-]*", text) if len(w) > 3]
    weight = {w: len(w) + (6 if i and w[0].isupper() else 0) for i, w in reversed(list(enumerate(words)))}
    best = sorted(weight, key=lambda w: -weight[w])[:3]
    pick = lambda n: " ".join(w for w in dict.fromkeys(words) if w in best[:n])
    return list(dict.fromkeys(q for q in (pick(3), pick(2), pick(1)) if q)) or [text[:40]]


# ---------- мережа ----------
def http(url, headers=None, data=None, timeout=60):
    req = urllib.request.Request(url, data=data, headers={"User-Agent": "Mozilla/5.0 VideoStudio", **(headers or {})})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            wait = e.headers.get("Retry-After") or ""
            wait = int(wait) if wait.isdigit() else 2 * (attempt + 1)
            if e.code not in (429, 503) or attempt == 2 or wait > 10:
                raise
            time.sleep(wait)


class Wikimedia:
    """Темп запитів до Wikimedia: анонімній програмі дозволено близько 10 за хвилину, з контактом близько 200."""
    contact, last, lock = "", 0.0, threading.Lock()

    @classmethod
    def agent(cls):
        contact = re.sub(r"[^\x21-\x7e]", "", cls.contact)
        return {"User-Agent": f"FotoStudio/1.0 ({contact or 'macOS desktop app'})"}

    @classmethod
    def api(cls, url):
        with cls.lock:
            pause = 0.4 if cls.contact or "127.0.0.1" in COMMONS else 6.5
            time.sleep(max(0, cls.last + pause - time.time()))
            try:
                return http(url, cls.agent())
            finally:
                cls.last = time.time()


def search_pexels(key, query, portrait):
    q = urllib.parse.urlencode({"query": query, "per_page": 8, "orientation": "portrait" if portrait else "landscape"})
    items = []
    for v in json.loads(http(f"{PEXELS}/videos/search?{q}", {"Authorization": key})).get("videos", []):
        files = [f for f in v.get("video_files", []) if f.get("width") and f.get("height") and f.get("link")]
        if files:
            items.append({"id": f"pexels-{v['id']}", "thumb": v.get("image"), "duration": v.get("duration", 0),
                          "files": [(f["width"], f["height"], f["link"]) for f in files], "page": v.get("url", ""),
                          "author": (v.get("user") or {}).get("name", ""), "source": "Pexels"})
    return items


def search_pixabay(key, query, portrait):
    q = urllib.parse.urlencode({"key": key, "q": query[:100], "per_page": 8, "safesearch": "true"})
    items = []
    for v in json.loads(http(f"{PIXABAY}/api/videos/?{q}")).get("hits", []):
        files = [f for f in (v.get("videos") or {}).values() if f.get("url") and f.get("width")]
        thumb = next((f["thumbnail"] for n in ("medium", "small", "large", "tiny")
                      if (f := (v.get("videos") or {}).get(n)) and f.get("thumbnail")), None)
        if files:
            items.append({"id": f"pixabay-{v['id']}", "thumb": thumb, "duration": v.get("duration", 0),
                          "files": [(f["width"], f["height"], f["url"]) for f in files], "page": v.get("pageURL", ""),
                          "author": v.get("user", ""), "source": "Pixabay"})
    return items


def photos_pexels(key, query, portrait):
    q = urllib.parse.urlencode({"query": query, "per_page": 6, "orientation": "portrait" if portrait else "landscape"})
    return [{"id": f"pexels-photo-{v['id']}", "photo": True, "thumb": v["src"].get("medium"), "duration": 0,
             "files": [(v.get("width", 0), v.get("height", 0), v["src"].get("large2x") or v["src"]["original"])],
             "page": v.get("url", ""), "author": v.get("photographer", ""), "source": "Pexels фото"}
            for v in json.loads(http(f"{PEXELS}/v1/search?{q}", {"Authorization": key})).get("photos", []) if v.get("src")]


def photos_pixabay(key, query, portrait):
    q = urllib.parse.urlencode({"key": key, "q": query[:100], "per_page": 6, "safesearch": "true", "image_type": "photo",
                                "orientation": "vertical" if portrait else "horizontal"})
    return [{"id": f"pixabay-photo-{v['id']}", "photo": True, "thumb": v.get("webformatURL"), "duration": 0,
             "files": [(v.get("imageWidth", 0), v.get("imageHeight", 0), v["largeImageURL"])],
             "page": v.get("pageURL", ""), "author": v.get("user", ""), "source": "Pixabay фото"}
            for v in json.loads(http(f"{PIXABAY}/api/?{q}")).get("hits", []) if v.get("largeImageURL")]


def commons_files(query, filetype, prop, **params):
    """Файли Wikimedia Commons з вільною ліцензією: суспільне надбання, CC0 та CC BY."""
    q = urllib.parse.urlencode({
        "action": "query", "format": "json", "generator": "search", "gsrnamespace": 6, "gsrlimit": 40,
        "gsrsearch": f"{query} filetype:{filetype}", "prop": prop, **params})
    for attempt in range(2):
        data = json.loads(Wikimedia.api(f"{COMMONS}/w/api.php?{q}"))
        if "error" not in data:
            break
    else:       # помилка приходить з кодом 200
        raise VideoError(str(data["error"].get("info", "помилка пошуку"))[:150])
    pages = (data.get("query") or {}).get("pages", {})
    for v in sorted(pages.values(), key=lambda v: v.get("index", 0)):
        info = (v.get(prop) or [{}])[0]
        meta = {k: re.sub(r"<[^>]+>", "", str(x.get("value", ""))).strip() for k, x in (info.get("extmetadata") or {}).items()}
        lic = meta.get("LicenseShortName", "")
        if re.match(FREE_LICENSE, lic):
            yield v["pageid"], info, {"page": info.get("descriptionurl", ""), "source": "Wikimedia Commons",
                                      "author": f"{meta.get('Artist', '')[:80] or 'автор невідомий'} ({lic})"}


def photos_commons(_key, query, _portrait):
    items = []
    for pid, info, about in commons_files(query, "bitmap", "imageinfo", iiprop="url|size|mime|extmetadata", iiurlwidth=1280):
        if info.get("mime") not in ("image/jpeg", "image/png") or not info.get("thumburl"):
            continue
        if min(info.get("width", 0), info.get("height", 0)) < 500:
            continue
        items.append({"id": f"commons-{pid}", "photo": True, "duration": 0, "thumb": info["thumburl"].replace("/1280px-", "/330px-"),
                      "files": [(info["width"], info["height"], info["thumburl"])], **about})
    return items


def videos_commons(_key, query, _portrait):
    items = []
    for pid, info, about in commons_files(query, "video", "videoinfo", viprop="url|size|mime|extmetadata|derivatives", viurlwidth=500):
        duration = float(info.get("duration") or 0)
        files = [(int(f["width"]), int(f["height"]), f["src"]) for f in info.get("derivatives") or []
                 if f.get("src") and f.get("width") and f.get("height") and str(f.get("type", "")).startswith("video/")
                 and f.get("transcodekey") and int(f["height"]) <= 1080
                 and float(f.get("bandwidth") or 0) * duration / 8 <= MAX_CLIP_BYTES]
        if info.get("url") and info.get("width") and info.get("height") and 0 < info.get("size", 0) <= MAX_CLIP_BYTES:
            files.append((info["width"], info["height"], info["url"]))
        # короткі уривки корисні, довгі фільми й лекції ні
        if not info.get("thumburl") or not 2 <= duration <= 300 or not files or max(min(f[:2]) for f in files) < 360:
            continue
        items.append({"id": f"commons-video-{pid}", "thumb": info["thumburl"], "duration": round(duration), "files": files,
                      "start": round(min(5, duration * 0.1), 1) if duration > 20 else 0, **about})   # минаємо титри
    return items


def photos_openverse(_key, query, portrait):
    """Openverse: вільні фото з Flickr, музеїв та архівів, без ключа."""
    q = urllib.parse.urlencode({"q": query, "license": "cc0,pdm,by", "page_size": 20, "extension": "jpg,png"})
    items = []
    for v in json.loads(http(f"{OPENVERSE}/v1/images/?{q}")).get("results", []):
        w, h = v.get("width") or 0, v.get("height") or 0
        if v.get("mature") or not v.get("url") or min(w, h) < 500:
            continue
        lic = {"cc0": "CC0", "pdm": "Public domain"}.get(v.get("license"), f"CC BY {v.get('license_version') or ''}".strip())
        items.append({"id": "openverse-" + re.sub(r"[^\w-]", "", str(v["id"])), "photo": True, "duration": 0, "source": "Openverse",
                      "thumb": v.get("thumbnail") or v["url"], "files": [(w, h, v["url"])],
                      "page": v.get("foreign_landing_url") or "", "author": f"{(v.get('creator') or 'автор невідомий')[:80]} ({lic})"})
    # спершу фото, які краще лягають у кадр
    return sorted(items, key=lambda i: (i["files"][0][1] > i["files"][0][0]) != portrait)


def pick_file(files, w, h):
    """Найменший файл, якого вистачає для кадру без розтягування; якщо такого немає, найбільший."""
    enough = [f for f in files if f[0] >= w and f[1] >= h]
    return min(enough, key=lambda f: f[0] * f[1]) if enough else max(files, key=lambda f: f[0] * f[1])


# ---------- ffmpeg ----------
def ffmpeg_exe():
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        exe = shutil.which("ffmpeg")
        if not exe:
            raise VideoError("Не знайдено ffmpeg. Запустіть програму через «Запустити.command».")
        return exe


def ffmpeg(*args):
    r = subprocess.run([ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y", *map(str, args)],
                       capture_output=True, text=True)
    if r.returncode:
        raise VideoError("ffmpeg: " + r.stderr.strip()[-600:])


def fit_photo(src, size, out):
    """Готує фото під кадр. Якщо обрізка з'їла б багато, ціле фото лягає на розмите тло."""
    from PIL import Image, ImageFilter, ImageOps
    img = ImageOps.exif_transpose(Image.open(src)).convert("RGB")
    W, H = size
    if min(W / H, img.width / img.height) / max(W / H, img.width / img.height) >= 0.6:
        img = ImageOps.fit(img, size, Image.LANCZOS, centering=(0.5, 0.4))
    else:
        back = ImageOps.fit(img, (W // 8, H // 8), Image.BILINEAR).filter(ImageFilter.GaussianBlur(9)).point(lambda v: int(v * 0.45))
        back = back.resize(size, Image.BICUBIC)
        front = ImageOps.contain(img, (int(W * 0.94), int(H * 0.86)), Image.LANCZOS)
        back.paste(front, ((W - front.width) // 2, int((H - front.height) * 0.42)))
        img = back
    img.save(out, quality=93)


# ---------- субтитри ----------
def caption_groups(words, most=4, chars=20):
    groups, cur = [], []
    for w in words:
        if cur and (len(cur) >= most or len(" ".join(x["w"] for x in cur + [w])) > chars
                    or re.search(r"[.!?…,;:]$", cur[-1]["w"]) or w["s"] - cur[-1]["e"] > 0.6):
            groups.append(cur)
            cur = []
        cur.append(w)
    return groups + ([cur] if cur else [])


def draw_caption(group, active, size, path, accent):
    from PIL import Image, ImageDraw, ImageFont
    W, H = size
    img = Image.new("RGBA", size, (0, 0, 0, 0))
    if group:
        d = ImageDraw.Draw(img)
        words = [re.sub(r"^[—–-]+$|[,;:.]+$", "", w["w"]).upper() for w in group]
        path_font = next((f for f in FONTS if Path(f).exists()), None)
        px = int(H * 0.36)
        while True:
            font = ImageFont.truetype(path_font, px) if path_font else ImageFont.load_default(px)
            space = d.textlength(" ", font=font)
            lines, line, width = [], [], 0
            for i, w in enumerate(words):
                wl = d.textlength(w, font=font)
                if line and width + space + wl > W * 0.86:
                    lines.append((line, width))
                    line, width = [], 0
                width += (space if line else 0) + wl
                line.append((i, w, wl))
            lines.append((line, width))
            if (len(lines) <= 2 and max(l[1] for l in lines) <= W * 0.92) or px < 24:
                break
            px = int(px * 0.92)
        lh = px * 1.18
        y = (H - lh * len(lines)) / 2
        for line, width in lines:
            x = (W - width) / 2
            for i, w, wl in line:
                d.text((x, y), w, font=font, fill=accent if i == active else "#ffffff",
                       stroke_width=max(3, px // 11), stroke_fill="#000000")
                x += wl + space
            y += lh
    img.save(path, compress_level=1)


def srt_time(t):
    ms = int(round(t * 1000))
    return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}"


# ---------- студія ----------
class VideoStudio:
    def __init__(self, load_config, gemini_post, generate_image, gemini_models, has_gemini=lambda: True):
        self.cfg, self.gemini, self.generate_image, self.gemini_models = (
            load_config, gemini_post, generate_image, gemini_models)
        self.job = {"running": False, "project": None, "stage": "", "done": 0, "total": 0, "log": [], "error": ""}
        self.lock = threading.RLock()
        self.cancelled = threading.Event()
        self.proc = None
        self._text_model = None
        self.has_gemini = has_gemini
        self.found = {}      # уже виконані пошукові запити
        self.paused = {}     # джерело -> до якого часу його не чіпати

    # --- файли проєктів
    def dir(self, pid):
        if not re.fullmatch(r"[0-9a-f-]{8,40}", pid or ""):
            raise VideoError("Невідомий проєкт.")
        return VIDEO_DIR / "projects" / pid

    def load(self, pid):
        f = self.dir(pid) / "project.json"
        if not f.exists():
            raise VideoError("Проєкт не знайдено.")
        return json.loads(f.read_text(encoding="utf-8"))

    def save(self, p):
        with self.lock:
            d = self.dir(p["id"])
            d.mkdir(parents=True, exist_ok=True)
            tmp = d / "project.tmp"
            tmp.write_text(json.dumps(p, ensure_ascii=False, indent=1), encoding="utf-8")
            tmp.replace(d / "project.json")

    def projects(self):
        out = []
        for f in (VIDEO_DIR / "projects").glob("*/project.json"):
            try:
                p = json.loads(f.read_text(encoding="utf-8"))
                out.append({k: p.get(k) for k in ("id", "title", "created", "video", "aspect")})
            except Exception:
                continue
        return sorted(out, key=lambda p: p["created"] or 0, reverse=True)

    # --- голоси
    def voices(self):
        own = []
        for f in (VIDEO_DIR / "voices").glob("*/voice.json"):
            try:
                own.append(json.loads(f.read_text(encoding="utf-8")))
            except Exception:
                continue
        return sorted(own, key=lambda v: v["name"]) + PRESETS

    def voice(self, vid):
        v = next((v for v in self.voices() if v["id"] == vid), None)
        if not v:
            raise VideoError("Оберіть голос.")
        return v

    def save_voice(self, name, lang, text, wav):
        vid = uuid.uuid4().hex[:12]
        d = VIDEO_DIR / "voices" / vid
        d.mkdir(parents=True, exist_ok=True)
        shutil.copy(wav, d / "ref.wav")
        v = {"id": vid, "name": name.strip()[:60] or "Мій голос", "kind": "clone", "lang": lang,
             "ref_audio": str(d / "ref.wav"), "ref_text": text}
        (d / "voice.json").write_text(json.dumps(v, ensure_ascii=False), encoding="utf-8")
        return v

    # --- фонові завдання
    def warn(self, text):
        """Попередження без повторів."""
        with self.lock:
            if not any(line.endswith("⚠️ " + text) for line in self.job["log"]):
                self.log("⚠️ " + text)

    def log(self, text):
        self.job["log"] = (self.job["log"] + [time.strftime("%H:%M:%S ") + text])[-200:]

    def stage(self, text, done=0, total=0):
        if self.cancelled.is_set():
            raise VideoError("Зупинено.")
        self.job.update(stage=text, done=done, total=total)

    def start(self, project, fn, *args):
        with self.lock:
            if self.job["running"]:
                raise VideoError("Зачекайте: ще виконується попереднє завдання.")
            self.cancelled.clear()
            self.job = {"running": True, "project": project, "stage": "Починаю…", "done": 0, "total": 0,
                        "log": [], "error": "", "result": None}

        def run():
            try:
                self.job["result"] = fn(*args)
                self.job["stage"] = "Готово"
            except Exception as e:
                self.job["error"] = str(e) or type(e).__name__
                self.log("❌ " + self.job["error"])
            finally:
                self.job["running"] = False
        threading.Thread(target=run, daemon=True).start()

    def stop(self):
        self.cancelled.set()
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()

    def worker(self, task, stage):
        """Запускає tts_worker.py і повертає його результат."""
        work = VIDEO_DIR / "tmp"
        work.mkdir(parents=True, exist_ok=True)
        jf, ef = work / f"{uuid.uuid4().hex}.json", work / f"{uuid.uuid4().hex}.log"
        jf.write_text(json.dumps(task, ensure_ascii=False), encoding="utf-8")
        self.stage(stage)
        result = error = None
        env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1",
               "PATH": str(Path(ffmpeg_exe()).parent) + os.pathsep + os.environ.get("PATH", "")}
        try:
            with open(ef, "w", encoding="utf-8") as err:
                self.proc = subprocess.Popen([sys.executable, str(BASE_DIR / "tts_worker.py"), str(jf)], env=env,
                                             stdout=subprocess.PIPE, stderr=err, text=True, encoding="utf-8")
                for line in self.proc.stdout:
                    if not line.startswith("@@"):
                        continue
                    m = json.loads(line[2:])
                    if m["type"] == "log":
                        self.log(m["text"])
                    elif m["type"] == "progress":
                        self.job.update(stage=stage, done=m["done"], total=m["total"])
                    elif m["type"] == "result":
                        result = m
                    elif m["type"] == "error":
                        error = m["text"]
                self.proc.wait()
            if self.cancelled.is_set():
                raise VideoError("Зупинено.")
            if result is None:
                raise VideoError("Озвучка: " + (error or ef.read_text(encoding="utf-8", errors="replace").strip()[-400:]
                                                or "процес зупинився без пояснення."))
            return result
        finally:
            jf.unlink(missing_ok=True)
            ef.unlink(missing_ok=True)

    def design_voice(self, description, lang):
        if not LANGS[lang][1]:
            raise VideoError("Qwen3-TTS не підтримує українську. Оберіть голос Lesya.")
        out = VIDEO_DIR / "tmp" / "design.wav"
        out.parent.mkdir(parents=True, exist_ok=True)
        self.worker({"mode": "design", "description": description, "sample": SAMPLES[lang],
                     "language": LANGS[lang][1], "out": str(out)}, "Створюю голос")
        return {"design": True, "lang": lang}

    def clone_voice(self, upload, name, lang):
        wav = VIDEO_DIR / "tmp" / f"{uuid.uuid4().hex}.wav"
        try:
            ffmpeg("-i", upload, "-t", 20, "-ac", 1, "-ar", RATE, "-c:a", "pcm_s16le", wav)
            text = self.worker({"mode": "transcribe", "audio": str(wav), "lang": lang}, "Слухаю зразок голосу")["text"]
            if not text:
                raise VideoError("У зразку не чути мовлення.")
            self.log("Почув: " + text)
            return {"voice": self.save_voice(name, lang, text, wav)}
        finally:
            wav.unlink(missing_ok=True)
            Path(upload).unlink(missing_ok=True)

    # --- Gemini
    def text_model(self):
        if not self._text_model:
            try:
                found = []
                for name in self.gemini_models():
                    m = re.fullmatch(r"gemini-(\d+(?:\.\d+)?)-flash", name)
                    if m:
                        found.append((float(m.group(1)), name))
                self._text_model = max(found)[1] if found else "gemini-flash-latest"
            except Exception:
                return "gemini-flash-latest"
        return self._text_model

    def ask(self, parts):
        body = {"contents": [{"role": "user", "parts": parts}],
                "generationConfig": {"responseMimeType": "application/json", "temperature": 0.4}}
        for attempt in range(3):
            if self.cancelled.is_set():
                raise VideoError("Зупинено.")
            try:
                data = self.gemini(self.text_model(), "generateContent", body)
                text = "".join(p.get("text", "") for p in data["candidates"][0]["content"]["parts"]
                               if not p.get("thought"))
                return json.loads(re.sub(r"^```(?:json)?|```$", "", text.strip()).strip())
            except (KeyError, IndexError, ValueError):
                error = VideoError("Gemini повернула незрозумілу відповідь.")
            except Exception as e:
                error = e
                if "429" not in str(e) and "Ліміт" not in str(e) and "50" not in str(e):
                    raise
            if attempt < 2:
                self.cancelled.wait(6 * (attempt + 1))
        raise error

    def google(self, prompt):
        """Відповідь Gemini з пошуком Google: (текст, джерела)."""
        body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}], "tools": [{"google_search": {}}]}
        try:
            data = self.gemini(self.text_model(), "generateContent", body)["candidates"][0]
        except Exception as e:
            self.log(f"⚠️ Пошук Google недоступний ({str(e).splitlines()[0]}). Пишу зі знань моделі.")
            body.pop("tools")
            data = self.gemini(self.text_model(), "generateContent", body)["candidates"][0]
        text = "".join(x.get("text", "") for x in (data.get("content") or {}).get("parts", []) if not x.get("thought")).strip()
        if not text:
            raise VideoError("Gemini не знайшла фактів за цією темою. Опишіть її конкретніше.")
        sources, seen = [], set()
        for c in (data.get("groundingMetadata") or {}).get("groundingChunks", []):
            web = c.get("web") or {}
            if web.get("uri") and web["uri"] not in seen:
                seen.add(web["uri"])
                sources.append({"title": web.get("title") or web["uri"], "url": web["uri"]})
        return text, sources

    def write_script(self, body):
        lang = body["lang"]
        names = {"en": "English", "es": "Spanish", "de": "German", "ru": "Russian", "fr": "French", "it": "Italian",
                 "pt": "Portuguese", "uk": "Ukrainian"}
        result = ScriptWriter(self.ask, self.google, self.stage, self.log).write(
            body["topic"], lang, names[lang], body["seconds"], body["format"], body["notes"])
        VIDEO_DIR.mkdir(parents=True, exist_ok=True)
        (VIDEO_DIR / "last_script.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
        return result

    def start_script(self, body):
        topic = (body.get("topic") or "").strip()[:500]
        if not topic:
            raise VideoError("Напишіть тему.")
        self.start(None, self.write_script, {
            "topic": topic, "lang": body.get("lang") if body.get("lang") in LANGS else "en",
            "seconds": max(20, min(900, int(body.get("seconds") or 60))), "notes": (body.get("notes") or "").strip()[:2000],
            "format": body.get("format") if body.get("format") in FORMATS else "free"})

    def last_script(self):
        try:
            return json.loads((VIDEO_DIR / "last_script.json").read_text(encoding="utf-8"))
        except Exception:
            return None

    def plan(self, p):
        self.stage("Придумую, що показати")
        scenes = p["scenes"]
        if not self.has_gemini():
            self.warn("Без ключа Gemini кадри підібрано за словами й не перевірено. Перегляньте сцени й замініть невдалі.")
            for s in scenes:
                s["kind"], s["prompt"], s["queries"] = "video", s["text"], s.get("hints") or keywords(s["text"])
            return
        listing = "\n".join(f"{i}: {s['text']}" for i, s in enumerate(scenes))
        prompt = f"""You are the picture editor of a short narrated video. Choose a visual for every scene.

Full narration, split into numbered scenes:
{listing}

Desired image style: {p['style'] or 'cinematic, realistic, natural light'}

Return a JSON array with exactly {len(scenes)} objects in order:
{{"i": scene number,
 "kind": "video" if real stock footage of this could plausibly exist on Pexels; "archive" for named historical people, places, events, documents and machines likely to have a real photo or engraving on Wikimedia Commons; "photo" when a still stock photo suits better than motion; "image" only for what nobody could have photographed (fantasy, inner workings, reconstructed moments),
 "queries": 3 English search queries of 2-4 words, from most specific to broader, naming visible things and actions, never abstract ideas; for "archive" use proper names,
 "image_prompt": one detailed English prompt for a still picture: subject, setting, period, light, camera; keep recurring people and places consistent between scenes; no text in the picture}}

Show what the sentence means in the context of the whole story. Avoid repeating the same visual."""
        try:
            data = self.ask([{"text": prompt}])
            if isinstance(data, dict):
                data = next((v for v in data.values() if isinstance(v, list)), [])
            plan = {int(x["i"]): x for x in data if isinstance(x, dict) and str(x.get("i", "")).isdigit()}
        except Exception as e:
            raise VideoError(f"Не вдалося скласти сцени: {e}")
        for i, s in enumerate(scenes):
            x = plan.get(i, {})
            s["kind"] = x.get("kind") if x.get("kind") in ("image", "photo", "archive") else "video"
            queries = x.get("queries") or []
            queries = [queries] if isinstance(queries, str) else queries
            s["prompt"] = str(x.get("image_prompt") or s["text"])
            s["queries"] = s.get("hints") or [str(q)[:80] for q in queries if q][:3] or [" ".join(re.findall(r"\w+", s["prompt"])[:4])]

    # --- пошук картинки для сцени
    def search(self, queries, aspect, kind="video"):
        cfg, found, seen = self.cfg(), [], set()
        pexels, pixabay = cfg.get("pexels_key"), cfg.get("pixabay_key")
        Wikimedia.contact = cfg.get("contact") or ""
        video = [("Pexels", search_pexels, pexels), ("Pixabay", search_pixabay, pixabay)]
        photo = [("Pexels", photos_pexels, pexels), ("Pixabay", photos_pixabay, pixabay)]
        film = [("Wikimedia", videos_commons, "-")]           # ці три працюють без ключа
        archive = [("Wikimedia", photos_commons, "-")]
        openverse = [("Openverse", photos_openverse, "-")]
        providers = [p for p in {"video": video + photo + film + openverse + archive,
                                 "photo": photo + openverse + archive + video + film,
                                 "archive": archive + film + openverse + photo + video}.get(
            kind, video + photo + film + openverse + archive) if p[2]]
        # коротші запити, якщо точні нічого не дали
        shorter = [" ".join(q.split()[-2:]) for q in queries if len(q.split()) > 2]
        for n, q in enumerate(dict.fromkeys(queries + shorter)):
            if n >= len(queries) and found:
                break
            for name, fn, key in providers:
                if len(found) >= 12 or self.cancelled.is_set():
                    break
                if self.paused.get(name, 0) > time.time():
                    continue
                try:
                    asked = (fn.__name__, q, aspect == "9:16")
                    items = self.found[asked] if asked in self.found else fn(key, q, aspect == "9:16")
                    self.found[asked] = items
                except urllib.error.HTTPError as e:
                    if e.code == 429:
                        wait = e.headers.get("Retry-After") or ""
                        self.paused[name] = time.time() + max(60, min(86400, int(wait) if wait.isdigit() else 0))
                        self.warn(f"{name}: ліміт запитів вичерпано, поки що пропускаю це джерело")
                    elif e.code in (400, 401, 403) and key != "-":
                        self.warn(f"{name}: перевірте ключ (помилка {e.code})")
                    else:
                        self.warn(f"{name}: помилка {e.code}")
                    continue
                except Exception as e:
                    self.warn(f"{name}: немає відповіді ({getattr(e, 'reason', None) or e})")
                    continue
                for it in map(dict, items[:6]):
                    if it["id"] not in seen:
                        seen.add(it["id"])
                        found.append(it)
            if len(found) >= 12:
                break
        return found[:16]

    def rank(self, scene, context, items):
        """Gemini дивиться на кадри знайдених кліпів і оцінює відповідність 0–10."""
        parts, shown = [{"text": f"""Pick stock footage for one scene of a narrated video.
Whole narration: {context[:1500]}
This scene: "{scene['text']}"
Wanted picture: {scene['prompt']}
Preview frames follow, each after its number. Score how well each fits the scene's meaning, period and mood:
10 = perfect, 6 = acceptable, 0 = misleading. Penalise wrong era, wrong place, visible text and logos.
Return a JSON array: [{{"n": number, "score": 0-10}}] for every frame."""}], []

        def thumb(it):
            try:
                agent = Wikimedia.agent() if it["source"].startswith("Wikimedia") else {}
                return http(it["thumb"], agent, timeout=20) if it.get("thumb") else None
            except Exception:
                return None
        with ThreadPoolExecutor(4) as pool:
            for it, raw in zip(items, pool.map(thumb, items)):
                if raw:
                    mime = "image/png" if raw[:4] == b"\x89PNG" else "image/webp" if raw[8:12] == b"WEBP" else "image/jpeg"
                    parts += [{"text": f"Frame {len(shown)}:"},
                              {"inline_data": {"mime_type": mime, "data": base64.b64encode(raw).decode()}}]
                    shown.append(it)
        if not shown:
            return
        for x in self.ask(parts):
            n = int(x.get("n", -1))
            if 0 <= n < len(shown):
                shown[n]["score"] = max(0, min(10, float(x.get("score", 0))))

    def find(self, p, s, kind=None):
        s["options"] = self.search(s["queries"], p["aspect"], kind or s["kind"])
        if s["options"]:
            try:
                if self.has_gemini():
                    self.rank(s, p["text"], s["options"])
            except Exception as e:
                self.warn(f"Не вдалося оцінити кліпи: {str(e).splitlines()[0] if str(e) else type(e).__name__}")
            # за рівної відповідності рухоме відео краще за фото, крім сцен, де потрібне саме фото
            s["options"].sort(key=lambda o: -o.get("score", 0) - (0.9 if s["kind"] == "video" and not o.get("photo") else 0))

    def use_first(self, p, s, items, used):
        """Бере перший кадр, який справді завантажився."""
        for o in items[:4]:
            try:
                self.use_clip(p, s, o)
                used.add(o["id"])
                return True
            except Exception as e:
                self.log(f"⚠️ {o['source']}: файл не завантажився ({str(e)[:120]}).")
        return False

    def make_image(self, p, s):
        if not self.has_gemini():
            raise VideoError("Щоб малювати картинки, потрібен ключ Gemini.")
        style = p["style"] or "cinematic, realistic, natural light"
        raw, mime = self.generate_image(p["image_model"], f"{s['prompt']}\n\nStyle: {style}. No text, no captions, no watermark.",
                                        1, p["aspect"], [], "")[0]
        name = f"img-{uuid.uuid4().hex[:8]}.{'jpg' if 'jpeg' in mime else 'png'}"
        (self.dir(p["id"]) / name).write_bytes(raw)
        s["media"] = {"type": "image", "file": name, "source": "Nano Banana", "id": name}

    def use_clip(self, p, s, item):
        w, h = SIZES[p["aspect"]]
        photo = bool(item.get("photo"))
        url = item["files"][0][2] if photo else pick_file(item["files"], w, h)[2]
        name = item["id"] + (".jpg" if photo else ".webm" if urllib.parse.urlparse(url).path.lower().endswith(".webm") else ".mp4")
        path = self.dir(p["id"]) / name
        if not path.exists():
            tmp = path.with_suffix(".part")
            agent = Wikimedia.agent() if item["source"].startswith("Wikimedia") else {}
            tmp.write_bytes(http(url, agent, timeout=180))
            try:
                if photo:        # замість фото сайт може віддати сторінку з помилкою
                    from PIL import Image
                    with Image.open(tmp) as img:
                        img.verify()
            except Exception:
                tmp.unlink(missing_ok=True)
                raise VideoError("це не зображення")
            if urllib.parse.urlparse(url).path.lower().endswith((".ogv", ".ogg")):     # вікно macOS не програє Theora
                new = path.with_suffix(".new.mp4")
                try:
                    ffmpeg("-i", tmp, "-t", 60, "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", 18, "-pix_fmt", "yuv420p",
                           "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2", new)
                    new.replace(tmp)
                finally:
                    new.unlink(missing_ok=True)
            tmp.replace(path)
        s["media"] = {"type": "image" if photo else "video", "file": name, "id": item["id"], "source": item["source"], "author": item["author"],
                      "page": item["page"], "score": item.get("score"), "start": item.get("start", 0)}

    def visuals(self, p):
        scenes, n = p["scenes"], 0
        cfg = self.cfg()
        if not (cfg.get("pexels_key") or cfg.get("pixabay_key")):
            self.warn("Немає ключа Pixabay: шукаю лише у вільних архівах Wikimedia та Openverse. З ключем відео буде більше.")
        todo = [s for s in scenes if s["kind"] != "image"]
        if todo:
            with ThreadPoolExecutor(3) as pool:
                for _ in pool.map(lambda s: self.find(p, s), todo):
                    n += 1
                    self.stage("Шукаю відео та фото", n, len(todo))
        used, images = set(), []
        for i, s in enumerate(scenes):
            self.stage("Завантажую відео та фото", i, len(scenes))
            fresh = [o for o in s.get("options", []) if o["id"] not in used]
            rated = any("score" in o for o in fresh)
            good = [o for o in fresh if not rated or o.get("score", 0) >= MIN_SCORE]
            if not self.use_first(p, s, good, used):
                images.append((i, s))
        self.save(p)
        for k, (i, s) in enumerate(images):
            self.stage("Малюю картинки", k, len(images))
            try:
                self.make_image(p, s)
            except Exception as e:
                if self.has_gemini():
                    self.warn(f"Картинка не вийшла: {str(e).splitlines()[0]}")
                if not s.get("options") and s["kind"] == "image":
                    self.find(p, s, "any")
                options = s.get("options", [])
                options = [o for o in options if o["id"] not in used] or options
                near = next((x["media"] for x in scenes[:i][::-1] + scenes[i + 1:] if x.get("media")), None)
                if self.use_first(p, s, options, used):
                    self.log(f"⚠️ Сцена {i + 1}: узяв найближчий стоковий кадр, перевірте його.")
                elif near:
                    s["media"] = near
                    self.log(f"⚠️ Сцена {i + 1}: нічого не знайдено, повторюю кадр сусідньої сцени. Краще замініть його.")
                else:
                    self.log(f"⚠️ Сцена {i + 1}: нічого не знайдено, у відео буде темне тло. Замініть її вручну.")
            self.save(p)
        p["warnings"] = [line[9:] for line in self.job["log"] if "⚠️" in line]

    # --- озвучка і таймінг
    def narrate(self, p):
        d, v = self.dir(p["id"]), dict(p["voice"])
        if v["kind"] != "say" and not LANGS[p["lang"]][1]:
            raise VideoError("Qwen3-TTS не підтримує українську. Оберіть голос Lesya.")
        v["style"] = p.get("voice_style", "")
        res = self.worker({"mode": "speak", "sentences": p["sentences"], "voice": v, "lang": p["lang"],
                           "language": LANGS[p["lang"]][1], "out": str(d)}, "Озвучую текст")["sentences"]
        import numpy as np
        t, chunks, words = 0.0, [], []
        for r in res:
            audio, _ = read_wav(d / r["file"])
            peak = float(np.abs(audio).max()) if len(audio) else 0
            chunks += [audio * (0.85 / peak) if peak else audio, np.zeros(int(GAP * RATE), np.float32)]
            words.append([{**w, "s": round(w["s"] + t, 3), "e": round(w["e"] + t, 3)} for w in r["words"]])
            t += (len(chunks[-2]) + len(chunks[-1])) / RATE
        chunks.append(np.zeros(int(TAIL * RATE), np.float32))
        write_wav(d / "voice.wav", np.concatenate(chunks))
        p["duration"] = round(t + TAIL, 3)
        p["words"] = [w for s in words for w in s]
        k = 0
        for s in p["scenes"]:
            s["start"] = p["words"][k]["s"] if k else 0.0
            k += s["n"]
        for a, b in zip(p["scenes"], p["scenes"][1:]):
            a["end"] = b["start"]
        p["scenes"][-1]["end"] = p["duration"]

    # --- збірка
    def clip(self, p, i, s, frames):
        d, (w, h) = self.dir(p["id"]), SIZES[p["aspect"]]
        out, m = d / f"clip{i:03}.mp4", s.get("media")
        enc = ["-frames:v", frames, "-r", FPS, "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", 17, "-pix_fmt", "yuv420p"]
        if not m:
            ffmpeg("-f", "lavfi", "-i", f"color=0x141821:s={w}x{h}:r={FPS}", *enc, out)
        elif m["type"] == "video":
            ffmpeg("-stream_loop", -1, *(["-ss", m["start"]] if m.get("start") else []), "-i", d / m["file"], "-vf",
                   f"scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,crop={w}:{h},fps={FPS},setsar=1", *enc, out)
        else:
            z = f"1+0.10*on/{frames}" if i % 2 == 0 else f"1.10-0.10*on/{frames}"
            still = d / f"still{i:03}.jpg"
            fit_photo(d / m["file"], (w * 2, h * 2), still)
            ffmpeg("-i", still, "-vf", f"zoompan=z='{z}':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d={frames}:s={w}x{h}:fps={FPS},setsar=1", *enc, out)
            still.unlink(missing_ok=True)
        return out

    def captions(self, p):
        d, (w, h) = self.dir(p["id"]) / "captions", SIZES[p["aspect"]]
        shutil.rmtree(d, ignore_errors=True)
        d.mkdir()
        size = (w, int(h * (0.16 if h > w else 0.24)))
        groups = caption_groups(p["words"])
        marks = []
        for g, group in enumerate(groups):
            end = groups[g + 1][0]["s"] if g + 1 < len(groups) else p["duration"]
            end = min(end, group[-1]["e"] + 0.5)
            for i, x in enumerate(group):
                marks.append((round(x["s"] * FPS), group, i))
            marks.append((round(end * FPS), None, 0))
        total, listing, at = round(p["duration"] * FPS), [], 0
        draw_caption(None, 0, size, d / "none.png", "")
        current = "none.png"
        for k, (frame, group, i) in enumerate(marks):
            frame = min(max(frame, at), total)
            if frame > at:
                listing.append((current, frame - at))
                at = frame
            if group:
                current = f"{k:04}.png"
                draw_caption(group, i, size, d / current, p.get("accent") or "#ffd83d")
            else:
                current = "none.png"
        if total > at:
            listing.append((current, total - at))
        text = "ffconcat version 1.0\n" + "".join(f"file {n}\nduration {c / FPS:.6f}\n" for n, c in listing)
        (d / "list.txt").write_text(text + f"file {listing[-1][0]}\n")
        (self.dir(p["id"]) / "subtitles.srt").write_text("\n".join(
            f"{i + 1}\n{srt_time(g[0]['s'])} --> {srt_time(max(g[-1]['e'], g[0]['s'] + 0.1))}\n{' '.join(x['w'] for x in g)}\n"
            for i, g in enumerate(groups)), encoding="utf-8")
        return d / "list.txt", int(h * (0.66 if h > w else 0.72))

    def build(self, p):
        d, scenes = self.dir(p["id"]), p["scenes"]
        total = round(p["duration"] * FPS)
        edges = [round(s["start"] * FPS) for s in scenes] + [total]
        clips = []
        for i, s in enumerate(scenes):
            self.stage("Монтую сцени", i, len(scenes))
            if edges[i + 1] > edges[i]:
                clips.append(self.clip(p, i, s, edges[i + 1] - edges[i]))
        self.stage("Збираю відео із субтитрами")
        (d / "clips.txt").write_text("".join(f"file {c.name}\n" for c in clips))
        inputs = ["-f", "concat", "-i", d / "clips.txt", "-i", d / "voice.wav"]
        fc = []
        if p.get("captions", True):
            lst, y = self.captions(p)
            inputs += ["-f", "concat", "-i", lst]
            fc.append(f"[2:v]fps={FPS},format=rgba[c];[0:v][c]overlay=0:{y}:eof_action=pass,format=yuv420p[v]")
        else:
            fc.append("[0:v]format=yuv420p[v]")
        music = d / p["music"] if p.get("music") else None
        if music and music.exists():
            n = 3 if p.get("captions", True) else 2
            inputs += ["-stream_loop", -1, "-i", music]
            fc.append("[1:a]aresample=48000,asplit=2[a][key]")
            fc.append(f"[{n}:a]aresample=48000,volume=0.22,afade=t=out:st={max(0, p['duration'] - 1.5)}:d=1.5[m0]")
            fc.append("[m0][key]sidechaincompress=threshold=0.03:ratio=6:attack=20:release=350[m]")
            fc.append("[a][m]amix=inputs=2:duration=first:normalize=0,loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[a1]")
        else:
            fc.append("[1:a]loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[a1]")
        name = "video.mp4"
        ffmpeg(*inputs, "-filter_complex", ";".join(fc), "-map", "[v]", "-map", "[a1]", "-frames:v", total,
               "-t", f"{total / FPS:.3f}", "-r", FPS, "-c:v", "libx264", "-preset", "medium", "-crf", 19,
               "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", d / "video.part.mp4")
        (d / "video.part.mp4").replace(d / name)
        for c in clips:
            c.unlink(missing_ok=True)
        credits = sorted({f"{m['source']}: {m.get('author') or 'автор не вказаний'}: {m.get('page', '')}"
                          for s in scenes if (m := s.get("media")) and m.get("page")})
        if p.get("sources"):
            credits += ["", "Джерела фактів:"] + [f"{x['title']}: {x['url']}" for x in p["sources"]]
        (d / "credits.txt").write_text("\n".join(credits), encoding="utf-8")
        p["video"], p["built"] = name, time.time()
        self.save(p)
        return {"video": name}

    # --- дії
    def create(self, body):
        text = (body.get("text") or "").strip()
        lang = body.get("lang") if body.get("lang") in LANGS else "en"
        source, hinted = text, split_hints(text)
        sentences = [s for s, _ in hinted]
        text = " ".join(sentences)
        if not sentences:
            raise VideoError("Вставте текст.")
        if len(text) > 12000:
            raise VideoError("Текст задовгий: до 12 000 знаків за раз.")
        scenes = []
        for s, hints in hinted:
            words = s.split()
            for n in split_scenes(s):
                scenes.append({"text": " ".join(words[:n]), "n": n, "hints": hints})
                words = words[n:]
        p = {"id": time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6], "created": time.time(),
             "title": (body.get("title") or sentences[0]).strip()[:80], "text": text, "source": source, "lang": lang,
             "aspect": body.get("aspect") if body.get("aspect") in SIZES else "9:16",
             "voice": self.voice(body.get("voice")), "voice_style": (body.get("voice_style") or "").strip()[:300],
             "style": (body.get("style") or "").strip()[:300], "image_model": body.get("image_model"),
             "captions": bool(body.get("captions", True)),
             "accent": body.get("accent") if re.fullmatch(r"#[0-9a-fA-F]{6}", body.get("accent") or "") else "#ffd83d",
             "sentences": sentences, "scenes": scenes,
             "sources": [{"title": str(x.get("title", ""))[:200], "url": str(x.get("url", ""))[:1000]}
                         for x in body.get("sources") or [] if isinstance(x, dict)][:30]}
        music = body.get("music")
        if music:
            src = VIDEO_DIR / "tmp" / Path(music).name
            if src.exists():
                self.dir(p["id"]).mkdir(parents=True, exist_ok=True)
                p["music"] = "music" + src.suffix
                shutil.move(src, self.dir(p["id"]) / p["music"])
        self.save(p)
        self.start(p["id"], self.run_all, p)
        return p["id"]

    def run_all(self, p):
        if "words" not in p:
            self.plan(p)
            self.save(p)
            self.narrate(p)
            self.save(p)
        self.visuals(p)
        self.save(p)
        return self.build(p)

    def resume(self, pid):
        """Продовжує перерваний проєкт із місця, де він зупинився."""
        p = self.load(pid)
        self.start(pid, self.build if all(s.get("media") for s in p["scenes"]) and "words" in p else self.run_all, p)

    def edit_scene(self, body):
        p = self.load(body.get("id"))
        i, action = int(body.get("scene", -1)), body.get("action")
        if not 0 <= i < len(p["scenes"]):
            raise VideoError("Сцену не знайдено.")
        s = p["scenes"][i]

        def work():
            if action == "clip":
                item = next((o for o in s.get("options", []) if o["id"] == body.get("clip")), None)
                if not item:
                    raise VideoError("Кліп не знайдено.")
                self.stage("Завантажую кліп")
                self.use_clip(p, s, item)
            elif action == "search":
                q = (body.get("query") or "").strip()
                if not q:
                    raise VideoError("Введіть, що шукати.")
                self.stage("Шукаю відео")
                found = self.search([q], p["aspect"], "any")
                if not found:
                    problems = [line.split("⚠️ ")[1] for line in self.job["log"] if "⚠️ " in line]
                    raise VideoError("Нічого не знайдено. " + ("; ".join(problems) or "Спробуйте простіші слова англійською."))
                s["options"] = found
            elif action == "image":
                s["prompt"] = (body.get("prompt") or "").strip() or s["prompt"]
                self.stage("Малюю картинку")
                self.make_image(p, s)
            elif action == "upload":
                src = VIDEO_DIR / "tmp" / Path(body.get("file") or "").name
                if not src.is_file():
                    raise VideoError("Файл не завантажився.")
                kind = "image" if src.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp") else "video"
                name = f"own-{uuid.uuid4().hex[:8]}{src.suffix.lower()}"
                shutil.move(src, self.dir(p["id"]) / name)
                s["media"] = {"type": kind, "file": name, "id": name, "source": "Мій файл"}
            else:
                raise VideoError("Невідома дія.")
            self.save(p)
        self.start(p["id"], work)

    def rebuild(self, body):
        p = self.load(body.get("id"))
        p["captions"] = bool(body.get("captions", p.get("captions", True)))
        self.start(p["id"], self.build, p)

    def view(self, pid):
        p = self.load(pid)
        p.pop("words", None)
        p.pop("voice", None)
        for s in p["scenes"]:
            s["options"] = [{k: o.get(k) for k in ("id", "thumb", "score", "source", "author", "duration", "photo")}
                            for o in s.get("options", [])]
        return p

    def save_upload(self, name, stream, length):
        ext = Path(name).suffix.lower()
        if ext not in (".mp3", ".wav", ".m4a", ".aac", ".mp4", ".mov", ".webm", ".jpg", ".jpeg", ".png", ".webp"):
            raise VideoError("Такий тип файлу не підтримується.")
        if length > 500 * 1024 * 1024:
            raise VideoError("Файл завеликий: до 500 МБ.")
        out = VIDEO_DIR / "tmp" / (uuid.uuid4().hex + ext)
        out.parent.mkdir(parents=True, exist_ok=True)
        with open(out, "wb") as f:
            while length > 0:
                chunk = stream.read(min(length, 1 << 20))
                if not chunk:
                    break
                f.write(chunk)
                length -= len(chunk)
        return out.name

    def file(self, pid, name):
        """Лише медіафайли всередині папки проєкту."""
        f = self.dir(pid) / Path(name).name
        if f.suffix.lower() in (".mp4", ".mov", ".webm", ".jpg", ".jpeg", ".png", ".webp", ".wav", ".srt", ".txt") and f.is_file():
            return f
        return None
