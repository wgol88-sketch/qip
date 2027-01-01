#!/usr/bin/env python3
"""Розріз: тема -> сценарій -> 3D-анімація з озвучкою. Запуск: подвійний клік по «Розріз.command»."""
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import engines
import update
from docbrain import ALLOWED
from style import PACE
from brain import FORMATS, MODELS, BrainError, find_claude, plain_env
from news import REGIONS
from voices import COUNTRIES, PASSAGE, best, native, speaks
from studio import LANGS, SAMPLES, SIZES, VIDEO_DIR, Studio, VideoError

APP_NAME = "Розріз"
PAGE = Path(__file__).resolve().parent / "static" / "index.html"
MEDIA = {".mp4": "video/mp4", ".webm": "video/webm", ".jpg": "image/jpeg", ".wav": "audio/wav", ".srt": "text/plain; charset=utf-8", ".txt": "text/plain; charset=utf-8"}
studio = Studio()


def claude_status():
    exe = find_claude()
    if not exe:
        return {"installed": False, "signed": False}
    try:
        r = subprocess.run([exe, "auth", "status"], capture_output=True, text=True, timeout=20, env=plain_env())
        return {"installed": True, "signed": bool(json.loads(r.stdout).get("loggedIn"))}
    except Exception:
        return {"installed": True, "signed": False}


def ai_status(only=None):
    """Чим можна користуватися зараз: {"claude": {"installed", "signed"}, …}"""
    out = {}
    if only in (None, "claude"):
        out["claude"] = claude_status()
    if only in (None, "chatgpt"):
        exe, signed = engines.find_codex(), False
        if exe:
            try:
                signed = subprocess.run([exe, "login", "status"], capture_output=True, timeout=20, env=plain_env()).returncode == 0
            except (OSError, subprocess.SubprocessError):
                pass
        out["chatgpt"] = {"installed": bool(exe), "signed": signed}
    if only in (None, "gemini"):
        out["gemini"] = {"installed": True, "signed": bool(engines.key())}
    return out


def chosen(body):
    """Який ШІ виконуватиме цю дію: названий у запиті, обраний для відео або в програмі."""
    if body.get("model") in MODELS:
        return body["model"]
    try:
        return studio.load(body["id"]).get("model")
    except Exception:
        return prefs().get("model")


def terminal(command):
    """Встановлення і вхід ідуть у Терміналі, щоб було видно, що саме виконується."""
    if sys.platform != "darwin":
        raise VideoError(f"Виконайте в терміналі: {command}")
    script = command.replace("\\", "\\\\").replace('"', '\\"')
    subprocess.run(["osascript", "-e", 'tell application "Terminal" to activate', "-e", f'tell application "Terminal" to do script "{script}"'], check=False)


prefs_lock = threading.Lock()


def prefs():
    try:
        got = json.loads((VIDEO_DIR / "prefs.json").read_text(encoding="utf-8"))
        return got if isinstance(got, dict) else {}
    except (OSError, ValueError):
        return {}


def keep_prefs(body):
    """Останній вибір людини. Адреса вікна щоразу нова, тому пам'ять самого браузера не переживає перезапуску."""
    with prefs_lock:
        now = prefs()
        now[str(body.get("key"))[:60]] = str(body.get("value"))[:2000]
        VIDEO_DIR.mkdir(parents=True, exist_ok=True)
        tmp = VIDEO_DIR / "prefs.tmp"
        tmp.write_text(json.dumps(dict(list(now.items())[-100:]), ensure_ascii=False), encoding="utf-8")
        tmp.replace(VIDEO_DIR / "prefs.json")


def page():
    return PAGE.read_text(encoding="utf-8").replace("/*PREFS*/{}", json.dumps(prefs(), ensure_ascii=False).replace("<", "\\u003c"), 1).encode()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, body, ctype, code=200):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code=200):
        self._send(json.dumps(obj, ensure_ascii=False).encode(), "application/json; charset=utf-8", code)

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
        self.send_header("Content-Type", MEDIA.get(path.suffix.lower(), "application/octet-stream"))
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

    def _local(self):
        """Сторонні сайти в браузері не можуть керувати програмою."""
        host = f"127.0.0.1:{self.server.server_address[1]}"
        return self.headers.get("Host") == host and self.headers.get("Origin", f"http://{host}") == f"http://{host}"

    def do_GET(self):
        path, _, query = self.path.partition("?")
        q = {k: v[0] for k, v in urllib.parse.parse_qs(query).items()}
        if not self._local():
            return self._json({"error": "forbidden"}, 403)
        try:
            if path == "/":
                return self._send(page(), "text/html; charset=utf-8")
            if path == "/api/info":
                return self._json({"voices": [{**{k: v.get(k) for k in ("id", "name", "about", "kind", "lang")}, "langs": [x for x in LANGS if speaks(v, x)], "native": [x for x in LANGS if speaks(v, x) and native(v, x)]} for v in studio.voices()], "langs": COUNTRIES, "best": {x: best(x) for x in LANGS}, "compare": list(PASSAGE), "aspects": list(SIZES), "models": MODELS,
                                   "formats": {k: v[0] for k, v in FORMATS.items()}, "pace": PACE, "regions": {k: v[0] for k, v in REGIONS.items()}, "docFormats": {k: v[0] for k, v in ALLOWED.items()},
                                   "keys": sorted(studio.keys())})
            if path == "/api/manners":
                return self._json({"manners": studio.manners()})
            if path == "/api/update":
                return self._json(update.look())
            if path == "/api/claude":
                return self._json(claude_status())
            if path == "/api/ai":
                return self._json(ai_status(q.get("only")))
            if path == "/api/status":
                return self._json({**studio.job, "idle": round(time.time() - studio.job.get("moved", time.time()))})
            if path == "/api/script":
                return self._json({"script": studio.last_script()})
            if path == "/api/channels":
                return self._json({"channels": studio.channels()})
            if path == "/api/news":
                return self._json(studio.news())
            if path == "/api/topics":
                return self._json(studio.topics())
            if path == "/api/projects":
                return self._json(studio.projects())
            if path == "/api/project":
                return self._json(studio.view(q.get("id")))
            if path == "/api/chat":
                return self._json(studio.view_chat(q.get("id")))
            if path == "/api/samples":
                return self._json({"ready": studio.samples_ready(q.get("lang"), q.get("style", ""))})
            if path == "/api/compare":
                return self._json(studio.view_compare(q.get("voice"), q.get("lang"), q.get("style", "")))
            if path == "/api/compare.wav":
                name = q.get("name", "")
                f = VIDEO_DIR / "samples" / name
                return self._media(f) if re.fullmatch(r"cmp-[0-9a-f]{20}\.wav", name) and f.exists() else self._json({"error": "Немає такої проби."}, 404)
            if path == "/api/take.wav":
                name = q.get("name", "")
                f = VIDEO_DIR / "tmp" / f"take-{name}.wav"
                return self._media(f) if re.fullmatch(r"[0-9a-f]{24}", name) and f.exists() else self._json({"error": "Немає такого уривка."}, 404)
            if path == "/api/sample.wav":
                f = studio.sample(q.get("voice"), q.get("lang"), q.get("style", ""))[0]
                return self._media(f) if f.exists() else self._json({"error": "not found"}, 404)
            f = VIDEO_DIR / "tmp" / "design.wav" if path == "/api/design.wav" else studio.file(q.get("id"), q.get("name", "")) if path == "/api/file" else None
            return self._media(f) if f and f.exists() else self._json({"error": "not found"}, 404)
        except VideoError as e:
            self._json({"error": str(e)}, 400)

    def do_POST(self):
        path, _, query = self.path.partition("?")
        if not self._local():
            return self._json({"error": "forbidden"}, 403)
        try:
            length = int(self.headers.get("Content-Length", 0))
            if path == "/api/upload":
                name = urllib.parse.parse_qs(query).get("name", [""])[0]
                return self._json({"file": studio.save_upload(name, self.rfile, length)})
            if path == "/api/update/file":
                return self._json(renew(self.rfile, length))
            return self._json(self._act(path, json.loads(self.rfile.read(length) or b"{}")) or {"ok": True})
        except (VideoError, BrainError, update.UpdateError) as e:
            self._json({"error": str(e)}, 400)
        except Exception as e:
            self._json({"error": f"Внутрішня помилка: {e}"}, 500)

    def _act(self, path, body):
        if path in ("/api/script", "/api/create", "/api/resume", "/api/change", "/api/more-video", "/api/rematch", "/api/topics", "/api/package", "/api/news", "/api/news/write", "/api/news/proof", "/api/news/footage", "/api/chat", "/api/translate", "/api/manners/learn", "/api/subs"):
            who = engines.engine(chosen(body))
            if not {"claude": find_claude, "chatgpt": engines.find_codex, "gemini": engines.key}[who]():
                raise VideoError(f"{engines.NAMES[who]} ще не підключено: кнопка «ШІ» вгорі.")
        if path == "/api/script":
            return studio.start_script(body)
        if path == "/api/create":
            return {"id": studio.create(body)}
        if path == "/api/resume":
            return studio.resume(body.get("id"))
        if path == "/api/change":
            return studio.change(body)
        if path == "/api/topics":
            return studio.start(None, studio.find_topics, body)
        if path == "/api/channels":
            return studio.save_channels(body)
        if path == "/api/news":
            return studio.start_news(body)
        if path == "/api/news/footage":
            return studio.start_footage(body)
        if path == "/api/news/proof":
            return studio.add_proof(body)
        if path == "/api/news/write":
            return studio.write_news(body)
        if path == "/api/package":
            return studio.package(body.get("id"))
        if path == "/api/cover":
            return studio.edit_cover(body)
        if path == "/api/rematch":
            return studio.rematch(body.get("id"))
        if path == "/api/more-video":
            return studio.more_video(body.get("id"))
        if path == "/api/chat":
            return studio.say(body)
        if path == "/api/update":
            return renew(body.get("name"))
        if path == "/api/manners/learn":
            studio.check_manner(body)  # помилку видно одразу
            return studio.start(None, studio.learn_manner, body)
        if path == "/api/manners/drop":
            return studio.drop_manner(body.get("id"))
        if path == "/api/prefs":
            return keep_prefs(body)
        if path == "/api/revoice":
            return studio.revoice(body)
        if path == "/api/translate":
            return studio.translate(body)
        if path == "/api/subs":
            return studio.start_subs(body)
        if path == "/api/ads":
            return studio.ads(body)
        if path == "/api/shot":
            return studio.edit_shot(body)
        if path == "/api/keys":
            return studio.save_keys(body)
        if path == "/api/undo":
            return studio.undo(body.get("id"))
        if path == "/api/stop":
            return studio.stop()
        if path == "/api/model":
            return studio.switch(body)
        if path == "/api/chatgpt/install":
            return terminal("curl -fsSL https://chatgpt.com/codex/install.sh | sh && PATH=\"$HOME/.local/bin:$PATH\" codex login")
        if path == "/api/chatgpt/login":
            exe = engines.find_codex()
            if not exe:
                raise VideoError("Спершу встановіть Codex, програму ChatGPT.")
            return terminal(f"'{exe}' login")
        if path == "/api/gemini/key":
            try:
                return engines.save_key(body.get("key"))
            except engines.GeminiError as e:
                raise VideoError("Google не прийняв цей ключ." if e.code in (400, 401, 403) else f"Не вдалося перевірити ключ: {e}")
        if path == "/api/claude/install":
            return terminal("curl -fsSL https://claude.ai/install.sh | bash && ~/.local/bin/claude auth login")
        if path == "/api/claude/login":
            exe = find_claude()
            if not exe:
                raise VideoError("Спершу встановіть Claude Code.")
            return terminal(f"'{exe}' auth login")
        if path == "/api/voice/design":
            text, lang = (body.get("description") or "").strip(), body.get("lang")
            if not text or not LANGS.get(lang, (0, 0))[1]:
                raise VideoError("Опишіть голос. Створити голос за описом можна всіма мовами, крім шведської та української.")
            return studio.start(None, studio.design_voice, text, lang)
        if path == "/api/parts":
            return studio.list_parts(body)
        if path == "/api/parts/play":
            return studio.play_part(body)
        if path == "/api/parts/record":
            studio.script_parts(body)  # помилку видно одразу, а не після запуску
            return studio.start(None, studio.record_parts, body)
        if path == "/api/compare":
            return studio.compare(body.get("voice"), body.get("lang"), body.get("style") or "")
        if path == "/api/voice/sample":
            ids, lang, style = body.get("voices") or [], body.get("lang"), body.get("style") or ""
            for vid in ids:
                studio.sample(vid, lang, style)
            return studio.start(None, studio.make_samples, ids, lang, style)
        if path == "/api/voice/keep":
            wav = VIDEO_DIR / "tmp" / "design.wav"
            if not wav.exists() or body.get("lang") not in SAMPLES or body["lang"] == "uk":
                raise VideoError("Спершу створіть голос.")
            return {"voice": studio.save_voice(body.get("name") or "", body["lang"], SAMPLES[body["lang"]], wav)}
        if path == "/api/voice/clone":
            f = VIDEO_DIR / "tmp" / Path(body.get("file") or "").name
            if not f.is_file() or body.get("lang") not in SAMPLES or body["lang"] == "uk":
                raise VideoError("Додайте запис голосу.")
            return studio.start(None, studio.clone_voice, f, body.get("name") or "", body["lang"])
        if path == "/api/reveal":
            d = studio.dir(body.get("id"))
            if sys.platform == "darwin":
                subprocess.Popen(["open", "-R", str(studio.file(body.get("id"), str(body.get("name") or "")) or d / "video.mp4")] if (d / "video.mp4").exists() else ["open", str(d)])
            return None
        raise VideoError("Невідома дія.")


def close_window():
    studio.stop()
    webview = sys.modules.get("webview")
    for w in list(webview.windows) if webview else []:
        w.destroy()


def renew(source, length=0):
    """source: назва знайденого в «Завантаженнях» або потік із вибраним архівом."""
    def free():
        if studio.job["running"]:
            raise VideoError("Зачекайте: ще виконується завдання. Оновити можна, коли воно закінчиться.")
    free()
    if not length:
        new = update.install(update.pick(source))
    else:
        if length > update.LIMIT:
            raise VideoError("Архів завеликий.")
        f = VIDEO_DIR / "tmp" / "update.zip"
        f.parent.mkdir(parents=True, exist_ok=True)
        try:
            with open(f, "wb") as out:
                while length > 0 and (chunk := source.read(min(length, 1 << 20))):
                    out.write(chunk)
                    length -= len(chunk)
            new = update.install(f)
        finally:
            f.unlink(missing_ok=True)
    update.restart(close_window)
    return {"version": new}


def dress():
    """Назва й значок у Dock: без цього macOS показує ракету Python."""
    if sys.platform != "darwin":
        return
    try:
        from AppKit import NSApplication, NSBundle, NSImage
        info = NSBundle.mainBundle().localizedInfoDictionary() or NSBundle.mainBundle().infoDictionary()
        info["CFBundleName"] = APP_NAME
        NSApplication.sharedApplication().setApplicationIconImage_(NSImage.alloc().initWithContentsOfFile_(str(PAGE.with_name("icon.icns"))))
    except Exception as e:
        print(f"Значок не встановлено: {e}", flush=True)


def main():
    server = ThreadingHTTPServer(("127.0.0.1", int(os.environ.get("VIDEO3D_PORT", 0))), Handler)
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    signal.signal(signal.SIGTERM, lambda *a: sys.exit(0))
    print(f"{APP_NAME} працює: {url}", flush=True)
    update.started()
    try:
        if os.environ.get("VIDEO3D_NO_WINDOW"):
            threading.Event().wait()
        try:
            import webview
            dress()
            webview.create_window(APP_NAME, url, width=1320, height=880, min_size=(960, 620), text_select=True)
            webview.start()
        except ImportError:
            import webbrowser
            webbrowser.open(url)
            print("Відкрито у браузері. Ctrl+C для виходу.")
            threading.Event().wait()
    except KeyboardInterrupt:
        pass
    finally:
        studio.stop()
        time.sleep(1)  # встигають завершитися Claude і рендер


if __name__ == "__main__":
    main()
