#!/usr/bin/env python3
"""Фото-студія: локальний генератор зображень для macOS на базі Google Gemini API (Imagen / Gemini Image).

Запуск: python3 app.py  (або подвійний клік по "Запустити.command")
"""
import base64
import json
import os
import random
import urllib.parse
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path

APP_NAME = "Фото-студія"
BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
CONFIG_DIR = Path.home() / "Library" / "Application Support" / "FotoStudio"
if sys.platform != "darwin":
    CONFIG_DIR = Path.home() / ".config" / "fotostudio"
CONFIG_FILE = CONFIG_DIR / "config.json"
OUTPUT_DIR = Path(os.environ.get("FOTOSTUDIO_OUTPUT", Path.home() / "Pictures" / "FotoStudio"))
POLLINATIONS_FREE = os.environ.get("FOTOSTUDIO_POLL_FREE", "https://image.pollinations.ai/prompt")
POLLINATIONS_KEYED = os.environ.get("FOTOSTUDIO_POLL_KEYED", "https://gen.pollinations.ai/image")
API_ROOT = os.environ.get("FOTOSTUDIO_API_ROOT", "https://generativelanguage.googleapis.com/v1beta")

MODELS = [
    {"id": "pollinations:flux", "name": "🆓 FLUX (безкоштовно, Pollinations)", "kind": "pollinations", "max": 4},
    {"id": "pollinations:turbo", "name": "🆓 Turbo (безкоштовно, швидко)", "kind": "pollinations", "max": 4},
    {"id": "imagen-4.0-generate-001", "name": "Imagen 4", "kind": "imagen", "max": 4},
    {"id": "imagen-4.0-ultra-generate-001", "name": "Imagen 4 Ultra", "kind": "imagen", "max": 1},
    {"id": "imagen-4.0-fast-generate-001", "name": "Imagen 4 Fast", "kind": "imagen", "max": 4},
    {"id": "gemini-2.5-flash-image", "name": "Gemini 2.5 Flash Image (з референсами)", "kind": "gemini", "max": 4},
    {"id": "gemini-3-pro-image-preview", "name": "Gemini 3 Pro Image (з референсами)", "kind": "gemini", "max": 4},
]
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


def pollinations_key():
    return os.environ.get("POLLINATIONS_API_KEY") or load_config().get("pollinations_key", "")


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
            raise ApiError("Ця модель Google недоступна на безкоштовному ключі (потрібен платний акаунт). "
                           "Виберіть модель 🆓 FLUX — вона безкоштовна.\n\n" + msg)
        raise ApiError(f"Помилка Google API ({e.code}): {msg or e.reason}")
    except urllib.error.URLError as e:
        raise ApiError(f"Немає з'єднання з Google API: {e.reason}")


def generate_imagen(model, prompt, count, aspect, negative):
    params = {"sampleCount": count, "aspectRatio": aspect, "personGeneration": "allow_adult"}
    if negative:
        params["negativePrompt"] = negative
    data = _post(model, "predict", {"instances": [{"prompt": prompt}], "parameters": params})
    out = []
    for p in data.get("predictions", []):
        if p.get("bytesBase64Encoded"):
            out.append((base64.b64decode(p["bytesBase64Encoded"]), p.get("mimeType", "image/png")))
    if not out:
        raise ApiError("Модель не повернула зображень (можливо, запит заблоковано фільтром безпеки).")
    return out


def generate_gemini(model, prompt, count, aspect, refs, negative):
    text = prompt + (f"\n\nУникати: {negative}" if negative else "")
    parts = [{"text": text}]
    for ref in refs:
        parts.append({"inline_data": {"mime_type": ref["mime"], "data": ref["data"]}})
    body = {
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {"responseModalities": ["IMAGE"], "imageConfig": {"aspectRatio": aspect}},
    }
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


SIZES = {"1:1": (1024, 1024), "16:9": (1344, 768), "9:16": (768, 1344), "4:3": (1152, 864), "3:4": (864, 1152)}


def generate_pollinations(model, prompt, count, aspect, negative):
    w, h = SIZES[aspect]
    key = pollinations_key()
    text = prompt + (f". Avoid: {negative}" if negative else "")
    out, errors = [], []

    def one(i):
        seed = random.randint(1, 2_000_000_000)
        q = urllib.parse.urlencode({"model": model, "width": w, "height": h, "seed": seed,
                                    "nologo": "true", "private": "true"})
        enc = urllib.parse.quote(text, safe="")
        if key:
            url, headers = f"{POLLINATIONS_KEYED}/{enc}?{q}", {"Authorization": f"Bearer {key}"}
        else:
            url, headers = f"{POLLINATIONS_FREE}/{enc}?{q}", {}
        headers["User-Agent"] = "FotoStudio/1.0"
        for attempt in range(3):
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=180) as r:
                    data, ctype = r.read(), r.headers.get("Content-Type", "image/jpeg")
                if not ctype.startswith("image/"):
                    raise ApiError("Сервіс повернув не зображення.")
                out.append((data, ctype))
                return
            except urllib.error.HTTPError as e:
                if e.code == 429 and attempt < 2:
                    time.sleep(16)  # безкоштовний ліміт: ~1 запит / 15 с
                    continue
                if e.code in (401, 402, 403):
                    errors.append("Pollinations вимагає ключ. Отримайте безкоштовний на enter.pollinations.ai "
                                  "і вставте його в ⚙️ Налаштування.")
                else:
                    errors.append(f"Помилка Pollinations ({e.code}): {e.reason}")
                return
            except urllib.error.URLError as e:
                errors.append(f"Немає з'єднання з Pollinations: {e.reason}")
                return
            except ApiError as e:
                errors.append(str(e))
                return

    # без ключа — по черзі (ліміт), з ключем — паралельно
    if key:
        threads = [threading.Thread(target=one, args=(i,)) for i in range(count)]
        [t.start() for t in threads]
        [t.join() for t in threads]
    else:
        for i in range(count):
            if i:
                time.sleep(15)
            one(i)
    if not out:
        raise ApiError(errors[0] if errors else "Сервіс не повернув зображень.")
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
        if p.suffix.lower() in (".png", ".jpg", ".jpeg"):
            meta = {}
            mp = p.with_name(p.name + ".json")
            if mp.exists():
                try:
                    meta = json.loads(mp.read_text())
                except Exception:
                    pass
            items.append({"file": p.name, **meta})
    return items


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

    def _body(self):
        n = int(self.headers.get("Content-Length", 0))
        return json.loads(self.rfile.read(n) or b"{}")

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/":
            return self._file(STATIC_DIR / "index.html", "text/html; charset=utf-8")
        if path == "/api/info":
            return self._json({"models": MODELS, "aspects": ASPECTS, "has_key": bool(api_key()), "has_poll_key": bool(pollinations_key()),
                               "output_dir": str(OUTPUT_DIR)})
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
            body = self._body()
            if path == "/api/settings":
                cfg = load_config()
                for k in ("api_key", "pollinations_key"):
                    if k in body and body[k] is not None:
                        cfg[k] = body[k].strip()
                save_config(cfg)
                return self._json({"ok": True, "has_key": bool(api_key()), "has_poll_key": bool(pollinations_key())})
            if path == "/api/generate":
                prompt = (body.get("prompt") or "").strip()
                if not prompt:
                    return self._json({"error": "Введіть опис зображення."}, 400)
                model = next((m for m in MODELS if m["id"] == body.get("model")), MODELS[0])
                count = max(1, min(int(body.get("count", 1)), model["max"]))
                aspect = body.get("aspect") if body.get("aspect") in ASPECTS else "1:1"
                negative = (body.get("negative") or "").strip()
                refs = body.get("refs") or []
                if model["kind"] == "pollinations":
                    images = generate_pollinations(model["id"].split(":", 1)[1], prompt, count, aspect, negative)
                elif model["kind"] == "imagen":
                    images = generate_imagen(model["id"], prompt, count, aspect, negative)
                else:
                    images = generate_gemini(model["id"], prompt, count, aspect, refs, negative)
                meta = {"prompt": prompt, "model": model["name"], "aspect": aspect, "created": time.time()}
                return self._json({"images": save_images(images, meta)})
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
