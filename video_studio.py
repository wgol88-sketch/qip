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

from tts_worker import RATE, read_wav, write_wav

BASE_DIR = Path(__file__).resolve().parent
VIDEO_DIR = Path(os.environ.get("FOTOSTUDIO_VIDEO", Path.home() / "Movies" / "VideoStudio"))
PEXELS = os.environ.get("FOTOSTUDIO_PEXELS_ROOT", "https://api.pexels.com")
PIXABAY = os.environ.get("FOTOSTUDIO_PIXABAY_ROOT", "https://pixabay.com")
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


# ---------- мережа ----------
def http(url, headers=None, data=None, timeout=60):
    req = urllib.request.Request(url, data=data, headers={"User-Agent": "Mozilla/5.0 VideoStudio", **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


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
    def __init__(self, load_config, gemini_post, generate_image, gemini_models):
        self.cfg, self.gemini, self.generate_image, self.gemini_models = (
            load_config, gemini_post, generate_image, gemini_models)
        self.job = {"running": False, "project": None, "stage": "", "done": 0, "total": 0, "log": [], "error": ""}
        self.lock = threading.RLock()
        self.cancelled = threading.Event()
        self.proc = None
        self._text_model = None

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

    def plan(self, p):
        self.stage("Придумую, що показати")
        scenes = p["scenes"]
        listing = "\n".join(f"{i}: {s['text']}" for i, s in enumerate(scenes))
        prompt = f"""You are the picture editor of a short narrated video. Choose a visual for every scene.

Full narration, split into numbered scenes:
{listing}

Desired image style: {p['style'] or 'cinematic, realistic, natural light'}

Return a JSON array with exactly {len(scenes)} objects in order:
{{"i": scene number,
 "kind": "video" if real stock footage of this could plausibly exist on Pexels, otherwise "image" (specific historical events, named people or places, rare machines, fantasy, inner workings),
 "queries": 3 English stock search queries of 2-4 words, from most specific to broader, naming visible things and actions, never abstract ideas,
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
            s["kind"] = "image" if x.get("kind") == "image" else "video"
            s["queries"] = [str(q)[:80] for q in (x.get("queries") or []) if q][:3]
            s["prompt"] = str(x.get("image_prompt") or s["text"])

    # --- пошук картинки для сцени
    def search(self, queries, aspect):
        cfg, found, seen, errors = self.cfg(), [], set(), []
        providers = [(f, cfg.get(k)) for f, k in ((search_pexels, "pexels_key"), (search_pixabay, "pixabay_key"))
                     if cfg.get(k)]
        for q in queries:
            for fn, key in providers:
                try:
                    items = fn(key, q, aspect == "9:16")
                except urllib.error.HTTPError as e:
                    name = "Pexels" if fn is search_pexels else "Pixabay"
                    errors.append(f"{name}: " + ("перевірте ключ" if e.code in (400, 401, 403) else f"помилка {e.code}"))
                    continue
                except Exception as e:
                    errors.append(str(e))
                    continue
                for it in items[:5]:
                    if it["id"] not in seen:
                        seen.add(it["id"])
                        found.append(it)
            if len(found) >= 10:
                break
        for e in sorted(set(errors)):
            self.log("⚠️ " + e)
        return found[:12]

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
                return http(it["thumb"], timeout=20) if it.get("thumb") else None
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

    def find(self, p, s):
        s["options"] = self.search(s["queries"], p["aspect"]) if s["queries"] else []
        if s["options"]:
            try:
                self.rank(s, p["text"], s["options"])
            except Exception as e:
                self.log(f"⚠️ Не вдалося оцінити кліпи: {e}")
            s["options"].sort(key=lambda o: -o.get("score", 0))

    def make_image(self, p, s):
        style = p["style"] or "cinematic, realistic, natural light"
        raw, mime = self.generate_image(p["image_model"], f"{s['prompt']}\n\nStyle: {style}. No text, no captions, no watermark.",
                                        1, p["aspect"], [], "")[0]
        name = f"img-{uuid.uuid4().hex[:8]}.{'jpg' if 'jpeg' in mime else 'png'}"
        (self.dir(p["id"]) / name).write_bytes(raw)
        s["media"] = {"type": "image", "file": name, "source": "Nano Banana", "id": name}

    def use_clip(self, p, s, item):
        w, h = SIZES[p["aspect"]]
        name = f"{item['id']}.mp4"
        path = self.dir(p["id"]) / name
        if not path.exists():
            tmp = path.with_suffix(".part")
            tmp.write_bytes(http(pick_file(item["files"], w, h)[2], timeout=180))
            tmp.replace(path)
        s["media"] = {"type": "video", "file": name, "id": item["id"], "source": item["source"], "author": item["author"],
                      "page": item["page"], "score": item.get("score")}

    def visuals(self, p):
        scenes, n = p["scenes"], 0
        cfg = self.cfg()
        if cfg.get("pexels_key") or cfg.get("pixabay_key"):
            todo = [s for s in scenes if s["kind"] == "video"]
            with ThreadPoolExecutor(3) as pool:
                for _ in pool.map(lambda s: self.find(p, s), todo):
                    n += 1
                    self.stage("Шукаю стокові відео", n, len(todo))
        else:
            self.log("Немає ключа Pexels чи Pixabay: усі сцени будуть картинками.")
        used, images = set(), []
        for i, s in enumerate(scenes):
            self.stage("Завантажую відео", i, len(scenes))
            fresh = [o for o in s.get("options", []) if o["id"] not in used]
            rated = any("score" in o for o in fresh)
            best = next((o for o in fresh if not rated or o.get("score", 0) >= MIN_SCORE), None)
            if best:
                try:
                    self.use_clip(p, s, best)
                    used.add(best["id"])
                    continue
                except Exception as e:
                    self.log(f"⚠️ Сцена {i + 1}: кліп не завантажився ({e}).")
            images.append((i, s, fresh))
        self.save(p)
        for k, (i, s, fresh) in enumerate(images):
            self.stage("Малюю картинки", k, len(images))
            try:
                self.make_image(p, s)
            except Exception as e:
                self.log(f"⚠️ Сцена {i + 1}: картинка не вийшла. {str(e).splitlines()[0]}")
                options = [o for o in fresh if o["id"] not in used] or (self.search(s["queries"], p["aspect"]) if s["queries"] else [])
                options = [o for o in options if o["id"] not in used] or options
                if options:
                    s.setdefault("options", options)
                    try:
                        self.use_clip(p, s, options[0])
                        used.add(options[0]["id"])
                        self.log(f"Сцена {i + 1}: узяв найближчий стоковий кліп, перевірте його.")
                    except Exception as e2:
                        self.log(f"⚠️ Сцена {i + 1}: {e2}")
            self.save(p)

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
            ffmpeg("-stream_loop", -1, "-i", d / m["file"], "-vf",
                   f"scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,crop={w}:{h},fps={FPS},setsar=1", *enc, out)
        else:
            z = f"1+0.10*on/{frames}" if i % 2 == 0 else f"1.10-0.10*on/{frames}"
            ffmpeg("-i", d / m["file"], "-vf",
                   f"scale={w * 2}:{h * 2}:force_original_aspect_ratio=increase,crop={w * 2}:{h * 2},"
                   f"zoompan=z='{z}':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d={frames}:s={w}x{h}:fps={FPS},setsar=1", *enc, out)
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
                          for s in scenes if (m := s.get("media")) and m["type"] == "video" and m.get("page")})
        (d / "credits.txt").write_text("\n".join(credits), encoding="utf-8")
        p["video"], p["built"] = name, time.time()
        self.save(p)
        return {"video": name}

    # --- дії
    def create(self, body):
        text = (body.get("text") or "").strip()
        lang = body.get("lang") if body.get("lang") in LANGS else "en"
        sentences = split_sentences(text)
        if not sentences:
            raise VideoError("Вставте текст.")
        if len(text) > 12000:
            raise VideoError("Текст задовгий: до 12 000 знаків за раз.")
        scenes = []
        for s in sentences:
            words = s.split()
            for n in split_scenes(s):
                scenes.append({"text": " ".join(words[:n]), "n": n})
                words = words[n:]
        p = {"id": time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6], "created": time.time(),
             "title": sentences[0][:60], "text": text, "lang": lang,
             "aspect": body.get("aspect") if body.get("aspect") in SIZES else "9:16",
             "voice": self.voice(body.get("voice")), "voice_style": (body.get("voice_style") or "").strip()[:300],
             "style": (body.get("style") or "").strip()[:300], "image_model": body.get("image_model"),
             "captions": bool(body.get("captions", True)),
             "accent": body.get("accent") if re.fullmatch(r"#[0-9a-fA-F]{6}", body.get("accent") or "") else "#ffd83d",
             "sentences": sentences, "scenes": scenes}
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
                found = self.search([q], p["aspect"])
                if not found:
                    raise VideoError("Нічого не знайдено. Спробуйте простіші слова англійською.")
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
            s["options"] = [{k: o.get(k) for k in ("id", "thumb", "score", "source", "author", "duration")}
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
