"""Підставні Claude і голосові моделі для тесту. Справжніх запитів немає."""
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


CLAUDE = r'''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
if sys.argv[1:3] == ["auth", "status"]:
    print(json.dumps({"loggedIn": True})); sys.exit()
arg = lambda n: sys.argv[sys.argv.index(n) + 1]
content = json.loads(sys.stdin.readline())["message"]["content"]
text, images = content[-1]["text"], [c for c in content if c["type"] == "image"]
state = Path(os.environ["FAKE_STATE"] + ".claude"); n = json.loads(state.read_text()) if state.exists() else []
def count(k):
    n.append(k); state.write_text(json.dumps(n)); return n.count(k)
assert "--safe-mode" in sys.argv and arg("--tools") == ("WebSearch" if text.startswith("Research") else "")
KEEP = "sources", "url"
if text.startswith("Research"):
    count("research")
    print(json.dumps({"type": "user", "message": {"content": [{"type": "tool_result", "content": 'Links: [{"title":"Patent","url":"https://patents.google.com/x"}]'}]}}))
    out = {"facts": ["The lift was shown in 1854 (Patent)"], "sources": [{"title": "Patent", "url": "https://patents.google.com/x"}, {"title": "Invented", "url": "https://nowhere.example/"}]}
elif text.startswith("Write the narration"):
    assert "1854" in text
    out = {"titles": ["T1", "T2", "T3"], "plot": "Сюжет", "description": "D", "script": "In today's world, lifts matter. It was shown in 1854. The platform stayed exactly where it was, high above the crowd."}
elif text.startswith("Edit this narration"):
    out = {"script": "In today's world, lifts hold you up. It was shown in 1854. Everybody clapped." if count("edit") == 1 else "They paid 999 dollars."}
elif text.startswith("Compare"):
    out = {"claims": [{"claim": "Everybody clapped", "problem": "Немає в джерелах", "fixed": "The platform stayed exactly where it was, high above the crowd."}], "fixed": "In today's world, lifts hold you up. It was shown in 1854. The platform stayed exactly where it was, high above the crowd."}
elif "Answer with one ```js" in text:
    count("build")
    out = "Here:\n```js\n" + Path(os.environ["FAKE_SCENE"]).read_text() + "```"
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
SCENE = """export default function create(K) {
  const car = K.group(K.root), spring = K.spring(K.root, .3, 1, 'steel', [0, 0, 0]); K.ground('wood', 0);
  K.box(car, [1.5, 1.5, 1.5], 'brass', [0, .75, 0]);
  return { look: 'studio', parts: { car, spring }, vars: { y: 1 }, apply(v) { car.position.y = v.y; spring.setLength(v.y); },
    shots: [
      { view: { on: ['nope'], dir: [.5, .3, 1], fill: .6 }, set: { y: 2 }, title: 'LIFT', sound: [{ kind: 'thunk', at: .5 }] },
      { view: { on: ['car'], dir: [-.5, .2, 1] }, big: '1854', labels: [{ part: 'spring', text: 'Spring' }] },
      { view: { on: ['spring'], dir: [0, .2, 1] }, set: { y: 1 }, glow: ['spring'] } ] };
}
"""


def make_claude(folder):
    exe, scene = Path(folder) / "claude", Path(folder) / "fake-scene.js"
    exe.write_text(CLAUDE)
    exe.chmod(0o755)
    scene.write_text(SCENE)
    return {"VIDEO3D_CLAUDE": str(exe), "FAKE_SCENE": str(scene)}
