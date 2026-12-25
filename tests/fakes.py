"""Підставні сервіси для тесту: Gemini, Pexels, Pixabay і бібліотека mlx_audio. Справжніх запитів немає."""
import base64
import json
import re
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

MLX = {
    "mlx_audio/__init__.py": "", "mlx_audio/tts/__init__.py": "", "mlx_audio/stt/__init__.py": "",
    "mlx_audio/tts/utils.py": '''
import json, os, subprocess, tempfile
import numpy as np
from types import SimpleNamespace
from tts_worker import read_wav
class M:
    def generate(self, text, lang_code="auto", voice=None, instruct=None, ref_audio=None, ref_text=None):
        assert voice or instruct or (ref_audio and ref_text)
        n = os.environ["FAKE_STATE"]; k = int(open(n).read() or 0) if os.path.exists(n) else 0; open(n, "w").write(str(k + 1))
        said = "completely different words here" if k == 1 else text   # друга спроба навмисно невдала
        f = tempfile.mktemp(suffix=".wav")
        subprocess.run(["espeak-ng", "-w", f, said], check=True)
        a, sr = read_wav(f)
        a = np.interp(np.arange(0, len(a), sr / 24000), np.arange(len(a)), a)
        open(os.environ["FAKE_STATE"] + ".said", "w").write(said)
        yield SimpleNamespace(audio=a)
def load_model(name): return M()
''',
    "mlx_audio/stt/utils.py": '''
import os
from types import SimpleNamespace
from tts_worker import read_wav
class W:
    def generate(self, path, language=None, word_timestamps=False):
        a, sr = read_wav(path); d = len(a) / sr
        words = open(os.environ["FAKE_STATE"] + ".said").read().split(); step = d / len(words)
        w = [{"word": " " + x, "start": i * step, "end": (i + 1) * step} for i, x in enumerate(words)]
        return SimpleNamespace(text=" ".join(words), segments=[{"words": w}])
def load(name): return W()
''',
}


def make_mlx(root):
    for name, code in MLX.items():
        f = Path(root) / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(code)


class Fake(BaseHTTPRequestHandler):
    root = None
    calls = []

    no_images = False

    def log_message(self, *a):
        pass

    def send(self, data, ctype="application/json"):
        data = data if isinstance(data, bytes) else json.dumps(data).encode()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def base(self):
        return f"http://127.0.0.1:{self.server.server_address[1]}"

    def do_GET(self):
        Fake.calls.append(self.path)
        n = len(Fake.calls)
        if self.path.startswith("/v1beta/models"):
            return self.send({"models": [{"name": f"models/{m}", "supportedGenerationMethods": ["generateContent"]}
                                         for m in ("gemini-2.5-flash", "gemini-9.5-flash", "gemini-9.5-flash-image")]})
        if self.path.startswith("/videos/search"):
            assert self.headers["Authorization"] == "PX"
            return self.send({"videos": [{"id": n * 10 + i, "image": self.base() + "/t.jpg", "duration": 2, "url": "https://pexels/x",
                                          "user": {"name": "Ann"}, "video_files": [{"width": 270, "height": 480, "link": self.base() + "/v.mp4"}]}
                                         for i in range(3)]})
        if self.path.startswith("/v1/search"):
            return self.send({"photos": [{"id": n, "width": 1500, "height": 1000, "url": "https://pexels/p", "photographer": "Pho",
                                          "src": {"medium": self.base() + "/t.jpg", "large2x": self.base() + "/w.jpg"}}]})
        if self.path.startswith("/api/?"):
            return self.send({"hits": []})
        if self.path.startswith("/v1/images/"):
            return self.send({"results": [
                {"id": f"bad-{n}", "url": self.base() + "/v.mp4", "thumbnail": self.base() + "/t.jpg", "width": 1500, "height": 1000, "license": "by", "license_version": "2.0"},
                {"id": f"ok-{n}", "url": self.base() + "/w.jpg", "thumbnail": self.base() + "/t.jpg", "width": 1500, "height": 1000,
                 "license": "cc0", "creator": "Ola", "foreign_landing_url": "https://openverse/x"}]})
        if self.path.startswith("/w/api.php") and "videoinfo" in self.path:
            film = lambda i, lic, sec: {"pageid": i, "index": i, "videoinfo": [{"width": 480, "height": 480, "size": 1000, "duration": sec, "mime": "video/webm",
                "url": self.base() + "/f.webm", "thumburl": self.base() + "/t.jpg", "descriptionurl": "https://commons/f", "derivatives": [],
                "extmetadata": {"LicenseShortName": {"value": lic}, "Artist": {"value": "NASA"}}}]}
            i = 1000 + n * 10
            return self.send({"query": {"pages": {"1": film(i, "CC BY-SA 4.0", 9), "2": film(i + 1, "Public domain", 25), "3": film(i + 2, "CC0", 4000)}}})
        if self.path.startswith("/w/api.php"):
            page = lambda i, lic: {"pageid": i, "index": i, "imageinfo": [{"width": 1500, "height": 1000, "mime": "image/jpeg",
                                   "thumburl": self.base() + "/w.jpg", "descriptionurl": "https://commons/x",
                                   "extmetadata": {"LicenseShortName": {"value": lic}, "Artist": {"value": "<a>Jet Lowe</a>"}}}]}
            return self.send({"query": {"pages": {"1": page(1, "CC BY-SA 4.0"), "2": page(2, "Public domain"), "3": page(3, "Fair use")}}})
        if self.path.startswith("/api/videos/"):
            return self.send({"hits": [{"id": n, "duration": 2, "pageURL": "https://pixabay/x", "user": "Bob",
                                        "videos": {"medium": {"url": self.base() + "/v.mp4", "width": 480, "height": 270, "thumbnail": self.base() + "/t.jpg"}}}]})
        f = Path(self.root) / self.path.strip("/")
        self.send(f.read_bytes(), "video/mp4" if f.suffix == ".mp4" else "image/jpeg")

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        parts = body["contents"][0]["parts"]
        text = parts[0]["text"]
        Fake.calls.append(self.path)
        if "flash-image" in self.path:
            if Fake.no_images:
                return self.send({"candidates": []})
            raw = base64.b64encode((Path(self.root) / "i.jpg").read_bytes()).decode()
            return self.send({"candidates": [{"content": {"parts": [{"inlineData": {"mimeType": "image/jpeg", "data": raw}}]}}]})
        assert "gemini-9.5-flash:" in self.path, self.path
        if body.get("tools"):
            return self.send({"candidates": [{"content": {"parts": [{"text": "The raid was on September 7, 1876."}]}, "groundingMetadata": {
                "groundingChunks": [{"web": {"uri": "https://occ.gov/x", "title": "occ.gov"}}, {"web": {"uri": "https://occ.gov/x", "title": "occ.gov"}}]}}]})
        if "Write the narration" in text:
            assert "September 7, 1876" in text
            out = {"titles": ["T1", "T2", "T3"], "plot": "Сюжет", "description": "D",
                   "script": "In today's world, safes matter. The raid was in 1876. It was open."}
        elif "sounds like one particular person" in text:
            Fake.edits = getattr(Fake, "edits", 0) + 1
            assert "in today's world" in text.lower()
            # друга правка вигадує число, її треба відкинути
            out = {"script": "In today's world, safes matter. The raid was in 1876. Nobody tried the door." if Fake.edits == 1
                   else "The raid was in 1876. They stole 999 dollars."}
        elif "Compare the narration" in text:
            out = [{"claim": "Nobody tried the door", "problem": "Немає в джерелах"}]
        elif "picture editor" in text:
            n = int(re.search(r"exactly (\d+) objects", text).group(1))
            out = [{"i": i, "kind": {1: "image", 2: "archive"}.get(i, "video"), "queries": ["old safe", "bank"], "image_prompt": f"picture {i}"} for i in range(n)]
        else:
            frames = sum("inline_data" in p for p in parts)
            low = "This scene: \"The robbers" in text       # для цієї сцени сток не підходить
            out = [{"n": i, "score": 2 if low else 9 - i} for i in range(frames)]
        self.send({"candidates": [{"content": {"parts": [{"text": json.dumps(out)}]}}]})


def serve(root, ffmpeg):
    Fake.root = root
    run = lambda *a: subprocess.run([ffmpeg, "-v", "error", "-y", *a], check=True)
    run("-f", "lavfi", "-i", "testsrc2=s=270x480:r=25:d=1", "-pix_fmt", "yuv420p", f"{root}/v.mp4")
    run("-f", "lavfi", "-i", "mandelbrot=s=768x1344", "-frames:v", "1", f"{root}/i.jpg")
    run("-f", "lavfi", "-i", "mandelbrot=s=1500x1000", "-frames:v", "1", f"{root}/w.jpg")
    run("-f", "lavfi", "-i", "testsrc=s=160x284", "-frames:v", "1", f"{root}/t.jpg")
    run("-f", "lavfi", "-i", "testsrc2=s=480x480:r=25:d=25", "-c:v", "libvpx-vp9", "-deadline", "realtime", "-cpu-used", "8", f"{root}/f.webm")
    run("-f", "lavfi", "-i", "sine=220:d=3", f"{root}/m.mp3")
    s = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{s.server_address[1]}"
