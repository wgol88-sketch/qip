#!/usr/bin/env python3
"""Фото-студія: локальний генератор зображень для macOS на базі Google Nano Banana (Gemini Image API).

Запуск: python3 app.py  (або подвійний клік по "Запустити.command")
"""
import base64
import json
import os
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path

APP_NAME = "Nano Banana Студія"
BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
CONFIG_DIR = Path.home() / "Library" / "Application Support" / "FotoStudio"
if sys.platform != "darwin":
    CONFIG_DIR = Path.home() / ".config" / "fotostudio"
CONFIG_FILE = CONFIG_DIR / "config.json"
OUTPUT_DIR = Path(os.environ.get("FOTOSTUDIO_OUTPUT", Path.home() / "Pictures" / "FotoStudio"))
API_ROOT = os.environ.get("FOTOSTUDIO_API_ROOT", "https://generativelanguage.googleapis.com/v1beta")

MODELS = [
    {"id": "gemini-3.1-flash-image", "name": "Nano Banana 2", "kind": "gemini", "max": 4, "sizes": True},
    {"id": "gemini-2.5-flash-image", "name": "Nano Banana", "kind": "gemini", "max": 4, "sizes": False},
    {"id": "gemini-3-pro-image-preview", "name": "Nano Banana Pro", "kind": "gemini", "max": 4, "sizes": True},
]
IMAGE_SIZES = ["1K", "2K", "4K"]
ASPECTS = ["1:1", "16:9", "9:16", "4:3", "3:4"]


# ---------- налаштування ----------
def load_config():
    try:
        return json.loads(CONFIG_FILE.read_text())
    except Exception:
        return {}


def save_config(cfg):
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_FILE.write_text(json.dumps(cfg, ensure_ascii=False, indent=2))
    try:
        os.chmod(CONFIG_FILE, 0o600)
    except OSError:
        pass


def api_key():
    return os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or load_config().get("api_key", "")


# ---------- Google API ----------
class ApiError(Exception):
    pass


def _post(model, method, body):
    key = api_key()
    if not key:
        raise ApiError("Не вказано API-ключ. Відкрийте ⚙️ Налаштування.")
    req = urllib.request.Request(
        f"{API_ROOT}/models/{model}:{method}",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "x-goog-api-key": key},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read()).get("error", {}).get("message", "")
        except Exception:
            msg = ""
        low = msg.lower()
        if e.code == 429 or "quota" in low or "billing" in low or "paid" in low:
            raise ApiError("Ліміт вичерпано або модель недоступна на безкоштовному ключі. "
                           "Спробуйте модель «Nano Banana» або підключіть оплату в Google AI Studio.\n\n" + msg)
        raise ApiError(f"Помилка Google API ({e.code}): {msg or e.reason}")
    except urllib.error.URLError as e:
        raise ApiError(f"Немає з'єднання з Google API: {e.reason}")


def generate_gemini(model, prompt, count, aspect, refs, negative, size=None):
    text = prompt + (f"\n\nУникати: {negative}" if negative else "")
    parts = [{"text": text}]
    for ref in refs:
        parts.append({"inline_data": {"mime_type": ref["mime"], "data": ref["data"]}})
    body = {
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {"responseModalities": ["IMAGE"], "imageConfig": {"aspectRatio": aspect}},
    }
    if size:
        body["generationConfig"]["imageConfig"]["imageSize"] = size
    out, errors = [], []

    def one():
        try:
            data = _post(model, "generateContent", body)
            for c in data.get("candidates", []):
                for part in c.get("content", {}).get("parts", []):
                    inline = part.get("inlineData") or part.get("inline_data")
                    if inline and inline.get("data"):
                        out.append((base64.b64decode(inline["data"]), inline.get("mimeType", "image/png")))
                        return
            errors.append("Модель не повернула зображення.")
        except ApiError as e:
            errors.append(str(e))

    threads = [threading.Thread(target=one) for _ in range(count)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    if not out:
        raise ApiError(errors[0] if errors else "Модель не повернула зображень.")
    return out


# ---------- галерея ----------
def save_images(images, meta):
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    saved = []
    for raw, mime in images:
        ext = "jpg" if "jpeg" in mime else "png"
        name = f"{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}.{ext}"
        (OUTPUT_DIR / name).write_bytes(raw)
        (OUTPUT_DIR / (name + ".json")).write_text(json.dumps(meta, ensure_ascii=False))
        saved.append({"file": name, **meta})
    return saved


def list_gallery():
    if not OUTPUT_DIR.exists():
        return []
    items = []
    for p in sorted(OUTPUT_DIR.iterdir(), key=lambda x: x.stat().st_mtime, reverse=True):
        if p.suffix.lower() in (".png", ".jpg", ".jpeg") and not p.name.startswith("flow-diagnose"):
            meta = {}
            mp = p.with_name(p.name + ".json")
            if mp.exists():
                try:
                    meta = json.loads(mp.read_text())
                except Exception:
                    pass
            items.append({"file": p.name, **meta})
    return items


# ---------- Google Flow (керування браузером) ----------
from flow_bot import FlowBot  # noqa: E402

flow = FlowBot(CONFIG_DIR / "chrome-profile", OUTPUT_DIR, save_images, load_config)


# ---------- відео з тексту ----------
from video_studio import FORMATS, LANGS, SAMPLES, SIZES, VIDEO_DIR, VideoError, VideoStudio  # noqa: E402


def gemini_models():
    req = urllib.request.Request(f"{API_ROOT}/models?pageSize=1000", headers={"x-goog-api-key": api_key()})
    with urllib.request.urlopen(req, timeout=30) as r:
        return [m["name"].split("/")[-1] for m in json.loads(r.read()).get("models", [])
                if "generateContent" in m.get("supportedGenerationMethods", [])]


def scene_image(model, *args):
    return generate_gemini(model if any(m["id"] == model for m in MODELS) else MODELS[0]["id"], *args)


studio = VideoStudio(load_config, _post, scene_image, gemini_models)
MEDIA_TYPES = {".mp4": "video/mp4", ".mov": "video/quicktime", ".webm": "video/webm", ".jpg": "image/jpeg",
               ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp", ".wav": "audio/wav",
               ".srt": "text/plain; charset=utf-8", ".txt": "text/plain; charset=utf-8"}


# ---------- HTTP ----------
class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _file(self, path, ctype):
        data = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _media(self, path):
        """Віддає файл частинами: без цього вікно macOS не програє відео."""
        size = path.stat().st_size
        start, end, code = 0, size - 1, 200
        rng = self.headers.get("Range", "")
        if rng.startswith("bytes="):
            a, _, b = rng[6:].split(",")[0].partition("-")
            try:
                start, end = (int(a), int(b) if b else end) if a else (max(0, size - int(b)), end)
            except ValueError:
                pass
            end = min(end, size - 1)
            if start > end:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.send_header("Content-Length", "0")
                return self.end_headers()
            code = 206
        self.send_response(code)
        self.send_header("Content-Type", MEDIA_TYPES.get(path.suffix.lower(), "application/octet-stream"))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        if code == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        try:
            with open(path, "rb") as f:
                f.seek(start)
                left = end - start + 1
                while left > 0 and (chunk := f.read(min(left, 1 << 18))):
                    self.wfile.write(chunk)
                    left -= len(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _video_get(self, path):
        q = {k: v[0] for k, v in urllib.parse.parse_qs(self.path.partition("?")[2]).items()}
        if path == "/api/video/info":
            cfg = load_config()
            return self._json({"voices": studio.voices(), "langs": {k: v[0] for k, v in LANGS.items()},
                               "formats": {k: v[0] for k, v in FORMATS.items()}, "aspects": list(SIZES), "models": MODELS, "has_key": bool(api_key()),
                               "has_pexels": bool(cfg.get("pexels_key")), "has_pixabay": bool(cfg.get("pixabay_key")),
                               "contact": cfg.get("contact", "")})
        if path == "/api/video/status":
            return self._json(studio.job)
        if path == "/api/video/script":
            return self._json({"script": studio.last_script()})
        if path == "/api/video/projects":
            return self._json(studio.projects())
        if path == "/api/video/project":
            return self._json(studio.view(q.get("id")))
        if path == "/api/video/design.wav":
            f = VIDEO_DIR / "tmp" / "design.wav"
        else:
            f = studio.file(q.get("id"), q.get("name", "")) if path == "/api/video/file" else None
        return self._media(f) if f and f.exists() else self._json({"error": "not found"}, 404)

    def _video_post(self, path, body):
        if path == "/api/video/create":
            if not api_key():
                raise VideoError("Спершу додайте ключ Gemini в налаштуваннях.")
            return self._json({"id": studio.create(body)})
        if path == "/api/video/script":
            if not api_key():
                raise VideoError("Спершу додайте ключ Gemini в налаштуваннях.")
            studio.start_script(body)
        elif path == "/api/video/scene":
            studio.edit_scene(body)
        elif path == "/api/video/build":
            studio.rebuild(body)
        elif path == "/api/video/resume":
            studio.resume(body.get("id"))
        elif path == "/api/video/stop":
            studio.stop()
        elif path == "/api/video/voice/design":
            text, lang = (body.get("description") or "").strip(), body.get("lang")
            if not text or lang not in LANGS:
                raise VideoError("Опишіть голос і оберіть мову.")
            studio.start(None, studio.design_voice, text, lang)
        elif path == "/api/video/voice/keep":
            wav = VIDEO_DIR / "tmp" / "design.wav"
            if not wav.exists() or body.get("lang") not in SAMPLES:
                raise VideoError("Спершу створіть голос.")
            return self._json({"voice": studio.save_voice(body.get("name") or "", body["lang"], SAMPLES[body["lang"]], wav)})
        elif path == "/api/video/voice/clone":
            f = VIDEO_DIR / "tmp" / Path(body.get("file") or "").name
            if not f.is_file() or body.get("lang") not in LANGS:
                raise VideoError("Додайте запис голосу.")
            studio.start(None, studio.clone_voice, f, body.get("name") or "", body["lang"])
        elif path == "/api/video/reveal":
            d = studio.dir(body.get("id"))
            target = d / "video.mp4"
            if sys.platform == "darwin":
                subprocess.Popen(["open", "-R", str(target)] if target.exists() else ["open", str(d)])
        else:
            return self._json({"error": "not found"}, 404)
        return self._json({"ok": True})

    def _body(self):
        n = int(self.headers.get("Content-Length", 0))
        return json.loads(self.rfile.read(n) or b"{}")

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/":
            return self._file(STATIC_DIR / "index.html", "text/html; charset=utf-8")
        if path == "/video":
            return self._file(STATIC_DIR / "video.html", "text/html; charset=utf-8")
        if path.startswith("/api/video/"):
            try:
                return self._video_get(path)
            except VideoError as e:
                return self._json({"error": str(e)}, 400)
        if path == "/api/info":
            return self._json({"models": MODELS, "aspects": ASPECTS, "has_key": bool(api_key()), "sizes": IMAGE_SIZES,
                               "output_dir": str(OUTPUT_DIR)})
        if path == "/api/flow/status":
            return self._json(flow.status())
        if path == "/api/gallery":
            return self._json(list_gallery())
        if path.startswith("/img/"):
            name = Path(path[5:]).name
            f = OUTPUT_DIR / name
            if f.exists() and f.suffix.lower() in (".png", ".jpg", ".jpeg"):
                return self._file(f, "image/jpeg" if f.suffix.lower() != ".png" else "image/png")
        self._json({"error": "not found"}, 404)

    def do_POST(self):
        path = self.path.split("?")[0]
        try:
            if path == "/api/video/upload":
                name = urllib.parse.parse_qs(self.path.partition("?")[2]).get("name", [""])[0]
                return self._json({"file": studio.save_upload(name, self.rfile, int(self.headers.get("Content-Length", 0)))})
            body = self._body()
            if path.startswith("/api/video/"):
                return self._video_post(path, body)
            if path == "/api/settings":
                cfg = load_config()
                for k in ("api_key", "pexels_key", "pixabay_key", "contact"):
                    if k in body:
                        cfg[k] = (body[k] or "").strip()
                save_config(cfg)
                return self._json({"ok": True, "has_key": bool(api_key())})
            if path == "/api/generate":
                prompt = (body.get("prompt") or "").strip()
                if not prompt:
                    return self._json({"error": "Введіть опис зображення."}, 400)
                model = next((m for m in MODELS if m["id"] == body.get("model")), MODELS[0])
                count = max(1, min(int(body.get("count", 1)), model["max"]))
                aspect = body.get("aspect") if body.get("aspect") in ASPECTS else "1:1"
                negative = (body.get("negative") or "").strip()
                refs = body.get("refs") or []
                size = body.get("size") if model["sizes"] and body.get("size") in IMAGE_SIZES else None
                images = generate_gemini(model["id"], prompt, count, aspect, refs, negative, size)
                meta = {"prompt": prompt, "model": model["name"] + (f" {size}" if size else ""), "aspect": aspect, "created": time.time()}
                return self._json({"images": save_images(images, meta)})
            if path == "/api/flow/open":
                flow.open_chrome()
                return self._json({"ok": True})
            if path == "/api/flow/start":
                prompts = [l.strip() for l in (body.get("prompts") or "").splitlines() if l.strip()]
                if not prompts:
                    return self._json({"error": "Введіть хоча б один промпт (по одному на рядок)."}, 400)
                try:
                    flow.start(prompts, max(3, int(body.get("delay", 10))), int(body.get("per_prompt") or 0),
                               max(30, int(body.get("timeout", 240))))
                except RuntimeError as e:
                    return self._json({"error": str(e)}, 409)
                return self._json({"ok": True})
            if path == "/api/flow/stop":
                flow.stop()
                return self._json({"ok": True})
            if path == "/api/flow/diagnose":
                flow.diagnose()
                return self._json({"ok": True})
            if path == "/api/delete":
                name = Path(body.get("file", "")).name
                for f in (OUTPUT_DIR / name, OUTPUT_DIR / (name + ".json")):
                    if f.exists() and f.parent == OUTPUT_DIR:
                        f.unlink()
                return self._json({"ok": True})
            if path == "/api/reveal":
                name = Path(body.get("file", "")).name
                target = OUTPUT_DIR / name if name else OUTPUT_DIR
                if sys.platform == "darwin":
                    subprocess.Popen(["open", "-R", str(target)] if name else ["open", str(target)])
                return self._json({"ok": True})
        except VideoError as e:
            return self._json({"error": str(e)}, 400)
        except ApiError as e:
            return self._json({"error": str(e)}, 502)
        except Exception as e:
            return self._json({"error": f"Внутрішня помилка: {e}"}, 500)
        self._json({"error": "not found"}, 404)


def main():
    server = ThreadingHTTPServer(("127.0.0.1", int(os.environ.get("FOTOSTUDIO_PORT", 0))), Handler)
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(f"{APP_NAME} працює: {url}")
    if os.environ.get("FOTOSTUDIO_NO_WINDOW"):
        threading.Event().wait()
        return
    try:
        import webview  # pywebview — нативне вікно macOS
        webview.create_window(APP_NAME, url, width=1280, height=860, min_size=(900, 600))
        webview.start()
    except ImportError:
        import webbrowser
        webbrowser.open(url)
        print("pywebview не встановлено — відкрито у браузері. Ctrl+C для виходу.")
        try:
            threading.Event().wait()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
