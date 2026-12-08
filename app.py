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
            body = self._body()
            if path == "/api/settings":
                cfg = load_config()
                cfg["api_key"] = (body.get("api_key") or "").strip()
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
