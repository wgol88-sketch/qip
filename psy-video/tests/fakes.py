"""Підставні Claude і голосові моделі для тесту. Справжніх запитів немає."""
import json
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs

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


CLAUDE = r'''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
if sys.argv[1:3] == ["auth", "status"]:
    print(json.dumps({"loggedIn": True})); sys.exit()
arg = lambda n: sys.argv[sys.argv.index(n) + 1]
content = json.loads(sys.stdin.readline())["message"]["content"]
text, images = content[-1]["text"], [c for c in content if c["type"] == "image"]
state = Path(os.environ["FAKE_STATE"] + ".claude")
def count(k):
    with open(state, "a") as f: f.write(k + "\n")
    return state.read_text().split("\n").count(k)
assert "--safe-mode" in sys.argv and arg("--tools") == ("WebSearch" if text.startswith(("Find video topics", "Plan a", "Documentary topic")) else "")
import re
SEEN = json.dumps({"type": "user", "message": {"content": [{"type": "tool_result", "content": 'Links: [{"title":"Navy","url":"https://navy.mil/x"}]'}]}})
G = lambda **k: {"type": "none", "title": "", "items": [], "active": -1, "start": 0, "end": 0, "unit": "", **k}
I = lambda t, v=0, sub="", c="": {"text": t, "value": v, "sub": sub, "color": c}
if text.startswith("Find video topics"):
    print(SEEN); T = lambda q, s, u="https://navy.mil/x": {"question": q, "ukrainian": "Чому?", "status": s, "gap": "Невідомо.", "source": {"title": "S", "url": u}}
    assert "Already made" in text or not count("again") or True
    out = {"topics": [T("¿Por qué bostezamos?", "open"), T("¿Por qué el cielo es azul?", "answered"), T("¿Inventado?", "open", "https://no.example/"), T("¿Por qué soñamos?", "partly")]}
elif text.startswith("Plan a"):
    print(SEEN); count("outline")
    n = int(re.search(r"exactly (\d+) chapter", text).group(1))
    out = {"titles": ["Doc", "B", "C"], "plot": "Сюжет", "description": "Desc", "status": "open", "known": "Відомо мало.", "cover": {"a": "¿por qué", "b": "bostezas?", "mood": "yawn", "look": "coral"}, "chapters": [{"title": f"Part {i + 1}", "covers": "x", "hook": "y"} for i in range(n)]}
elif text.startswith("Documentary topic"):
    print(SEEN); out = {"facts": ["DOC fact 5000 (Navy)"], "sources": [{"title": "Navy", "url": "https://navy.mil/x"}, {"title": "No", "url": "https://no.example/"}]}
    if count("chapter-research") >= 2 and os.path.exists(os.environ["FAKE_STATE"] + ".limit"):
        print(json.dumps({"type": "result", "is_error": True, "result": "You have hit your session limit"})); sys.exit(1)
elif "\nWrite chapter " in text:
    i = int(re.search(r"\nWrite chapter (\d+)", text).group(1)); count("chapter")
    assert ("(nothing yet)" in text) == (i == 1)
    out = {"script": f"DOC part {i} opens on the ship at dawn. Nearly 5000 people wake up below the flight deck. Then the steel doors close behind them."}
elif "DOC" in text and text.startswith("Edit this narration"):
    out = {"script": text.split("Narration:\n")[1]}
elif "DOC" in text and text.startswith("Compare"):
    out = {"claims": [], "fixed": text.split("Narration:\n")[1]}
elif "The narration is cut into" in text:
    n = int(re.search(r"cut into (\d+) shots", text).group(1)); a = count("plan")
    day = [I("Reveille", 6), I("Taps", 22)]
    gs = [G(type="timeline", title="Day", items=day, active=0, end=24), G(type="timeline", title="Day", items=day, active=1, end=24), G(type="word", title="el barco", items=[I("", c="red")])]
    out = {"shots": [{"show": f"ship {a} {i}", "video": i == 1, "queries": [f"ship {a} {i}", "navy"], "graphic": gs[i % 3]} for i in range(n)], "models": [{"from": 1 if "No run includes shot 0" in text else 0, "to": 2}] if "gets 3D animation" in text else []}
elif "Library of" in text and "Planned picture" in text:
    count("match")
    rows = [int(x) for x in re.findall(r"^(\d+): \"", text, re.M)]
    out = {"shots": [{"shot": x, "picks": [i, i + 1, 9999], "show": f"meaning {x}", "queries": [f"stock {x}"]} for i, x in enumerate(rows)]}
elif "Pictures the film needs" in text:
    count("shelf")
    out = {"queries": ["Ship", "Harbor"]}
elif "Each row of the image" in text:
    assert arg("--model") == "sonnet" and images
    rows = [int(x) for x in re.findall(r"Row (\d+):", text)]; k = count("choose")
    out = {"rows": [{"row": x, "best": [] if x == rows[-1] and k <= 2 else [0, 1], "x": .3, "y": .4, "retry": ["harbor", "sea"]} for x in rows]}
elif text.startswith("Translate the title"):
    count("head"); n = int(re.search(r"in order \((\d+)", text).group(1))
    out = {"title": "Titel", "description": "Beschreibung", "a": "warum", "b": "gähnst du?", "chapters": [f"Teil {i + 1}" for i in range(n)]}
elif text.startswith("Translate this narration"):
    n = int(re.search(r"exactly (\d+) strings", text).group(1)); k = count("translate")
    rows = re.findall(r"^(\d+): (.*)$", text.split("one per picture:")[1].split("Return `pieces`")[0], re.M); g = [int(x) for x in re.findall(r"^(\d+): .* \| ", text, re.M)]
    out = {"pieces": (["Auf Deutsch gesagt " + t for _, t in rows] if k > 1 else ["zu wenig"]), "graphics": [{"piece": x, "title": "das Schiff", "unit": "", "texts": ["a", "b"], "subs": ["", ""]} for x in g]}
elif text.startswith("The narration of this module is now in Deutsch"):
    count("localize"); out = {"edits": [{"old": "title: 'LIFT'", "new": "title: 'AUFZUG'"}]}
elif "Answer with one ```js" in text:
    count("build")
    code = Path(os.environ["FAKE_SCENE"]).read_text()
    k = int(re.search(r"(\d+) shots exactly", text).group(1))
    if k == 2:  # уривок має два кадри, а не три
        code = re.sub(r",\s*\{ view: \{ on: \['spring'\].*", " ] };\n}\n", code, flags=re.S)
    out = "Here:\n```js\n" + code + "```"
elif "fails with this error" in text:
    assert "parts.nope" in text and not images, text[-400:]
    out = {"notes": [], "good": False, "edits": [{"old": "on: ['nope']", "new": "on: ['car']"}]}
elif "contact sheets" in text:
    assert images and "shots[0]" in text
    k = count("review")
    if os.path.exists(os.environ["FAKE_STATE"] + ".limit"):
        print(json.dumps({"type": "result", "is_error": True, "result": "You have hit your session limit"})); sys.exit(1)
    out = {"notes": ["Ліфт завеликий"], "good": False, "edits": [{"old": "fill: .6", "new": "fill: .7"}, {"old": "missing text", "new": "x"}]} if k == 1 else {"notes": [], "good": True, "edits": []}
elif "asks for this change" in text:
    assert "RED" in text and "shots[1]" in text and images
    out = {"notes": ["Ліфт червоний"], "good": False, "edits": [{"old": "'brass'", "new": "'red'"}]}
else:
    raise SystemExit("unexpected prompt: " + text[:200])
r = {"type": "result", "is_error": False, "usage": {"output_tokens": 10}, "result": out if isinstance(out, str) else ""}
if not isinstance(out, str):
    want = set(json.loads(arg("--json-schema"))["required"]); assert want == set(out), (want, set(out)); r["structured_output"] = out
print(json.dumps(r))
'''

# навмисна помилка: у першому кадрі названо деталь, якої немає
SCENE = """// idea: a lift that holds you
export default function create(K) {
  const car = K.group(K.root), spring = K.spring(K.root, .3, 1, 'steel', [0, 0, 0]); K.ground('wood', 0);
  K.box(car, [1.5, 1.5, 1.5], 'brass', [0, .75, 0]);
  return { look: 'teal', parts: { car, spring }, vars: { y: 1 }, apply(v) { car.position.y = v.y; spring.setLength(v.y); },
    shots: [
      { view: { on: ['nope'], dir: [.5, .3, 1], fill: .6 }, set: { y: 2 }, title: 'LIFT', sound: [{ kind: 'thunk', at: .5 }] },
      { view: { on: ['car'], dir: [-.5, .2, 1] }, big: '1854', labels: [{ part: 'spring', text: 'Spring' }] },
      { view: { on: ['spring'], dir: [0, .2, 1] }, set: { y: 1 }, glow: ['spring'] } ] };
}
"""


class Media(BaseHTTPRequestHandler):
    """Commons і Pexels: перший запит отримує «забагато запитів», другий «пошук перевантажений», одне фото має непридатну ліцензію."""
    calls, root = [], None

    def log_message(self, *a):
        pass

    def do_GET(self):
        Media.calls.append(self.path)
        n, base = len(Media.calls), f"http://127.0.0.1:{self.server.server_address[1]}"
        if n == 1:
            self.send_response(429)
            self.send_header("Retry-After", "1")
            self.send_header("Content-Length", "0")
            return self.end_headers()
        if self.path.startswith("/w/api.php"):
            video = "prop=videoinfo" in self.path
            ext = lambda lic: {"LicenseShortName": {"value": lic}, "Artist": {"value": "<b>US Navy</b>"}}
            pages = {}
            for i in range(4 if n > 2 else 0):
                info = {"width": 1500, "height": 1000 if i % 2 else 2400, "mime": "image/jpeg", "thumburl": f"{base}/f/{n}{i}.jpg", "descriptionurl": f"https://commons/{n}{i}", "extmetadata": ext("CC BY-SA 4.0" if i == 3 else "Public domain")}
                if video:
                    info.update(duration=4, derivatives=[{"width": 640, "height": 480, "src": f"{base}/f/v.webm", "type": "video/webm"}])
                pages[str(i)] = {"pageid": n * 10 + i, "index": i, "title": f"File:Ship {n}{i}.jpg", ("videoinfo" if video else "imageinfo"): [info]}
            if "allcategories" in self.path:
                pages, names = {}, [{"*": parse_qs(self.path)["acprefix"][0]}]
            else:
                names = []
            data, kind = json.dumps({"query": {"pages": pages, "allcategories": names}} if n > 2 else {"error": {"code": "cirrussearch-too-busy-error"}}).encode(), "application/json"
        elif self.path.startswith("/advancedsearch.php"):
            data, kind = json.dumps({"response": {"docs": [{"identifier": "old-film", "title": "Scrapping a Ship"}]}}).encode(), "application/json"
        elif self.path.startswith("/metadata/"):
            files = [{"name": "f.mp4", "width": "320", "height": "240", "length": "100", "size": "9"}] + [{"name": f"old-film.thumbs/f_{t:06}.jpg"} for t in range(1, 100, 6)]
            data, kind = json.dumps({"files": files}).encode(), "application/json"
        elif self.path.endswith("f.mp4"):  # ffmpeg читає уривок частинами
            film = (Path(self.root) / "f.mp4").read_bytes()
            a = int((self.headers.get("Range") or "bytes=0-")[6:].split("-")[0])
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {a}-{len(film) - 1}/{len(film)}")
            self.send_header("Content-Length", str(len(film) - a))
            self.end_headers()
            try:
                self.wfile.write(film[a:])
            except OSError:
                pass
            return
        elif self.path.endswith(".webm"):
            data, kind = (Path(self.root) / "v.webm").read_bytes(), "video/webm"
        else:
            from PIL import Image, ImageDraw
            import io
            k = int(self.path.split("/")[-1][:-4].replace("f_", ""))
            im = Image.new("RGB", (1500, 1000 if k % 2 else 2400), ((k * 53) % 200, (k * 97) % 200, 120))
            ImageDraw.Draw(im).ellipse((300, 250, 600, 550), fill="white")
            b = io.BytesIO()
            im.save(b, "JPEG")
            data, kind = b.getvalue(), "image/jpeg"
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def make_media(folder, ffmpeg):
    Media.root = folder
    subprocess.run([ffmpeg, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=640x480:r=25:d=2", "-c:v", "libvpx", "-b:v", "1M", str(Path(folder) / "v.webm")], check=True)
    subprocess.run([ffmpeg, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=320x240:r=5:d=100", "-pix_fmt", "yuv420p", str(Path(folder) / "f.mp4")], check=True)
    s = ThreadingHTTPServer(("127.0.0.1", 0), Media)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    root = f"http://127.0.0.1:{s.server_address[1]}"
    return {"PSY_COMMONS_ROOT": root, "PSY_ARCHIVE_ROOT": root, "PSY_PEXELS_ROOT": root, "PSY_PIXABAY_ROOT": root}


def make_claude(folder):
    exe, scene = Path(folder) / "claude", Path(folder) / "fake-scene.js"
    exe.write_text(CLAUDE)
    exe.chmod(0o755)
    scene.write_text(SCENE)
    return {"PSY_CLAUDE": str(exe), "FAKE_SCENE": str(scene)}
