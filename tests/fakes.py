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
            raw = base64.b64encode((Path(self.root) / "i.jpg").read_bytes()).decode()
            return self.send({"candidates": [{"content": {"parts": [{"inlineData": {"mimeType": "image/jpeg", "data": raw}}]}}]})
        assert "gemini-9.5-flash:" in self.path, self.path
        if "picture editor" in text:
            n = int(re.search(r"exactly (\d+) objects", text).group(1))
            out = [{"i": i, "kind": "image" if i == 1 else "video", "queries": ["old safe", "bank"], "image_prompt": f"picture {i}"} for i in range(n)]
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
    run("-f", "lavfi", "-i", "testsrc=s=160x284", "-frames:v", "1", f"{root}/t.jpg")
    run("-f", "lavfi", "-i", "sine=220:d=3", f"{root}/m.mp3")
    s = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{s.server_address[1]}"
