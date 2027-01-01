"""Підставні Claude і голосові моделі для тесту. Справжніх запитів немає."""
import json
import os
import re
import subprocess
import threading
import time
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
    def generate(self, text, lang_code="auto", voice=None, instruct=None, ref_audio=None, ref_text=None, exaggeration=0, cfg_weight=0, inference_timesteps=0, cfg_value=0):
        assert os.path.exists(ref_audio) and inference_timesteps if "Vox" in self.name else (lang_code in ("sv", "de") and os.path.exists(ref_audio)) if "chatterbox" in self.name else instruct if "Design" in self.name else (voice or (ref_audio and ref_text)) and lang_code != "sv"
        print(self.name, file=open(os.environ["FAKE_STATE"] + ".models", "a"))
        n = os.environ["FAKE_STATE"]; k = int(open(n).read() or 0) if os.path.exists(n) else 0; open(n, "w").write(str(k + 1))
        said = "completely different words here" if k == 1 or "Holme" in text else text   # друга спроба навмисно невдала
        f = tempfile.mktemp(suffix=".wav")
        subprocess.run(["espeak-ng", "-w", f, said], check=True)
        a, sr = read_wav(f)
        a = np.interp(np.arange(0, len(a), sr / 24000), np.arange(len(a)), a)
        open(os.environ["FAKE_STATE"] + ".said", "w").write(said)
        if "Vox" in self.name:  # ця модель говорить у 48 кГц
            yield SimpleNamespace(audio=np.interp(np.arange(0, len(a), .5), np.arange(len(a)), a), sample_rate=48000); return
        yield SimpleNamespace(audio=a)
def load_model(name):
    m = M(); m.name = name
    S = SimpleNamespace; shape = S(shape=(2, 2))
    def swap(items, strict):
        assert [k for k, _ in items] == ["tfmr.model.x"]; m.name = "chatterbox-parambe-sv"
    m.t3 = S(parameters=lambda: {"tfmr.model.x": shape, "tfmr.lm_head.weight": shape}, sanitize=lambda w: {"tfmr.model.x": w["tfmr.x"]}, load_weights=swap)
    m.config, m.mtl_tokenizer = S(text_preprocessing="v3"), S(text_preprocessing="v3")
    return m
''',
    "mlx/__init__.py": "", "mlx/utils.py": "tree_flatten = lambda d: list(d.items())\n",
    "mlx/core.py": "from types import SimpleNamespace as S\nload = lambda f: {'t3.tfmr.x': S(shape=(2, 2)), 've.y': S(shape=(1,))}\neval = lambda *a: None\n",
    "huggingface_hub.py": "hf_hub_download = lambda repo, name: name\n",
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
assert "--safe-mode" in sys.argv and arg("--tools") == ("WebSearch" if text.startswith(("Research", "Plan a", "Documentary topic", "Suggest topics", "YouTube package", "News desk")) else "")
import re
SEEN = json.dumps({"type": "user", "message": {"content": [{"type": "tool_result", "content": 'Links: [{"title":"Navy","url":"https://navy.mil/x"}]'}]}})
G = lambda **k: {"type": "none", "title": "", "items": [], "active": -1, "start": 0, "end": 0, "unit": "", **k}
I = lambda t, v=0, sub="", c="": {"text": t, "value": v, "sub": sub, "color": c}
if text.startswith("Suggest topics"):
    print(SEEN); T = lambda n, u: {"title": n, "angle": "Про що", "facts": ["1968"], "written": "Пишуть", "format": "origin", "picture": "all3d", "sources": [{"title": "Navy", "url": u}]}
    out = {"topics": [T("Перша тема" if "Перша тема" not in text else "Друга тема", "https://navy.mil/x"), T("Вигадана", "https://no.example/")]}
elif text.startswith("YouTube package"):
    print(SEEN); count("package"); assert len(images) == 1
    n = len(re.findall(r"^\d+: (?:3D animation|photo|footage)", text, re.M)); assert n
    C = lambda i, **k: {"frame": i % n, "text": "Größter Verlust", "accent": "Verlust", "color": "yellow", "side": "left", "x": .5, "y": .5, "zoom": 1.2, "mark": "arrow", "mx": .6, "my": .5, "size": .15, "idea": "Чому", "people": [], "tag": "", "more": [{"frame": (i + j) % n, "x": .5, "y": .5, "zoom": 1.5} for j in (1, 2)], **k}
    out = {"titles": [{"text": f"Titel <{i}>", "why": "чому"} for i in range(5)], "description": "Der <erste> Satz.", "tags": ["Schiff", "schiff", "a, b"] + ["langer Suchbegriff %d" % i for i in range(60)],
           "hashtags": ["#Schiff", "See Fahrt", "1942"], "covers": [C(0, people=[{"frame": i, "x": .5, "y": .5, "head": .4} for i, x in enumerate(re.findall(r"^\d+: (\w[\w ]*),", text, re.M)) if x == "photo"][:2], tag="Stempel"), C(1, side="right", mark="circle"), C(999, x=7, text="")], "prompt": "A ship", "prompt_side": "left"}
elif text.startswith("News desk, comparison of the press"):
    count("press"); urls = [f"https://{h}/a" for h in ("tagesschau.de", "polsatnews.pl", "zakon.kz", "rt.com")]
    print(json.dumps({"type": "user", "message": {"content": [{"type": "tool_result", "content": "Links: " + json.dumps([{"title": "t", "url": u} for u in urls])}]}}))
    V = lambda u, o="Reuters", st=False: {"country": "Країна", "outlet": u.split("/")[2], "url": u, "says": "винна сторона Б", "origin": o, "state": st}
    out = {"views": [V(u) for u in urls] + [V("https://made.up/x", "own reporting")], "agreed": ["PRESS agreed"], "disputed": [{"question": "Хто винен?", "versions": [{"claim": "Б", "by": "А"}, {"claim": "А", "by": "Б"}]}], "evidence": [{"kind": "video", "what": "w", "supports": "s", "url": "https://made.up/video", "title": "t"}], "status": "confirmed", "summary": "Підсумок"}
elif text.startswith("News desk, who filmed it"):
    count("leads")
    print(json.dumps({"type": "user", "message": {"content": [{"type": "tool_result", "content": 'Links: [{"title":"YT","url":"https://www.youtube.com/watch?v=1"}]'}]}}))
    out = {"channels": [{"handle": "@DSNS_Test", "who": "DSNS Test", "words": ["Місто"]}, {"handle": "FanPage", "who": "Police", "words": []}, {"handle": "no such!", "who": "X", "words": []}] if "Germany 0" in text else [],
           "pages": [{"title": "YT", "url": "https://www.youtube.com/watch?v=1", "what": "запис"}, {"title": "no", "url": "https://made.up/y", "what": "x"}]}
elif text.startswith("Pick footage of one event"):
    count("pick footage"); assert "Alt" not in text and "Weitergeleitet" not in text
    ns = [(int(n), c) for n, c in re.findall(r"^Post (\d+) \[([^,]*)", text, re.M)]
    out = {"channels": [{"handle": "DSNS_Test", "genuine": True}, {"handle": "FanPage", "genuine": False}], "posts": [{"number": n, "shows": "FOOTAGE crew"} for n, _ in ns] + [{"number": 99, "shows": "x"}]}
elif text.startswith("News desk, check of a video"):
    count("proof"); assert images
    print(json.dumps({"type": "user", "message": {"content": [{"type": "tool_result", "content": 'Links: [{"title":"RMF","url":"https://rmf24.pl/v"}]'}]}}))
    out = {"match": "yes", "shows": "PROOF flash", "why": "чому", "limits": "not whose drone", "author": "RMF24", "pages": [{"title": "RMF24: x", "url": "https://rmf24.pl/v" if "Ukraine 0" in text else "https://made.up/v"}], "start": 1, "length": 30, "harsh": False}
elif text.startswith("News desk"):
    count("news"); region = "Germany" if "in Germany." in text else "Ukraine" if "in Ukraine." in text else "x"
    import datetime; day = datetime.datetime.now(datetime.timezone.utc).date(); urls = [f"https://{h}/{region}{i}" for i in range(4) for h in ("dw.com", "amp.dw.com", "bbc.co.uk", "rt.com")]
    print(json.dumps({"type": "user", "message": {"content": [{"type": "tool_result", "content": "Links: " + json.dumps([{"title": "t", "url": u} for u in urls])}]}}))
    if region == "Ukraine" and os.path.exists(os.environ["FAKE_STATE"] + ".limit"): print(json.dumps({"type": "result", "is_error": True, "result": "You have hit your session limit"})); sys.exit(1)
    S = lambda i, hosts, d=day: {"title": f"{region} {i}", "what": "Що", "when": "heute", "facts": [f"{region} fact {i} 5000 (DW)"], "sides": "Kyiv says" if i == 0 else "", "weight": 5, "sources": [{"title": h, "url": f"https://{h}/{region}{i}", "published": str(d)} for h in hosts]}
    out = {"stories": [S(0, ["dw.com", "bbc.co.uk"]), S(1, ["dw.com", "amp.dw.com"]), S(2, ["dw.com", "rt.com"]), S(3, ["dw.com", "bbc.co.uk"], day - datetime.timedelta(days=5)), S(0, ["dw.com", "invented.example"])]}
elif text.startswith("Match posts with news stories"):
    count("match posts"); assert "Alt" not in text and "Weitergeleitet" not in text and "Post 0 [" in text
    out = {"stories": [{"story": 1, "posts": [int(n) for n, x in re.findall(r"^Post (\d+) \[([^,\]]*)", text, re.M) if "Генштаб" in x] * 2 + [77]}, {"story": 99, "posts": [0]}]}
elif text.startswith("The image shows numbered frames of official footage"):
    ks = [int(k) for k in re.findall(r"^Shot (\d+):", text, re.M)]
    if "DSNS Test" in text:
        assert len(ks) > 2
    out = {"picks": [{"shot": k, "frame": n, "x": .5, "y": .5} for n, k in enumerate(ks[:2])] + [{"shot": ks[-1], "frame": int(re.search(r"No (\d+): [^\n]*Генштаб", text)[1]), "x": .5, "y": .5}]} if "DSNS Test" in text else {"picks": [{"shot": ks[0], "frame": 0, "x": .5, "y": .5}, {"shot": ks[0], "frame": 1, "x": .5, "y": .5}, {"shot": 9999, "frame": 2, "x": .5, "y": .5}, {"shot": ks[-1], "frame": 0, "x": .5, "y": .5}]}
elif text.startswith("Make the running order"):
    out = {"order": [1, 1, 99, 0], "same": []}
elif text.startswith("Write the news programme"):
    n = len(re.findall(r"^Story \d+", text, re.M)); assert "Kyiv says" in text and "PRESS agreed" in text and "responsibility is not established" in text
    out = {"intro": "DOC heute.", "stories": [{"title": f"# Thema {i}", "place": "Kyjiw, Ukraine", "lon": 30.5, "lat": 50.4, "text": ("Ein Video von RMF24 zeigt einen Blitz. " if i == n - 1 and "PROOF flash" in text else "") + f"DOC Meldung {i}. Nach Angaben waren 5000 Menschen dort. Die Lage bleibt offen." + (" Auch heute zählten sie 7000 Menschen. Mehr ist nicht bekannt." if i == 0 else "")} for i in range(n)], "end": "Das war der Tag.", "titles": ["N1", "N2", "N3"], "description": "D", "plot": "П"}
elif text.startswith("Translate for the author"):
    count("translate"); a, b = text.split("\nTitles:\n")[1].split("\nThumbnails, ")
    row = lambda t: [{"n": int(n), "uk": "Переклад: " + w, "about": "Про подію"} for n, w in re.findall(r"^(\d+): (.*?)(?:; pictures.*)?$", t, re.M)]
    out = {"titles": row(a), "covers": row(b)}
elif text.startswith("Film archive, queries"):
    count("reel-queries"); out = {"queries": ["liberty ship", "ship scrapping"]}
elif text.startswith("Film archive, choice"):
    count("reel-choice"); assert "0: Scrapping a Ship" in text; out = {"films": [0, 0, 9]}
elif text.startswith("Film archive, log"):
    count("reel-log"); assert len(images) == 1
    out = {"frames": [{"n": i, "good": i != 1, "see": f"REEL welder {i}"} for i in range(4)] + [{"n": 99, "good": True, "see": "x"}]}
elif text.startswith("Translate into Ukrainian"):
    out = {"parts": [{"n": int(n), "uk": "УКР " + t} for n, t in re.findall(r"^\[(\d+)\] (.*)$", text, re.M)]}
elif text.startswith("Check the titles and the description"):
    count("cover-checked"); assert "DOC fact 5000" in text and "Narration:" in text
    out = {"titles": ["Doc", "B", "C"], "description": "CHECKED desc", "plot": "", "changed": ["Число спірне"]}
elif text.startswith("Write the numbers as words"):
    count("in-words" if "stay as they are written" in text else "in-voice")
    out = {"lines": [{"n": int(n), "said": t.replace("5000", "five thousand").replace("1854", "eighteen fifty-four")} for n, t in re.findall(r"^\[(\d+)\] (.*)$", text, re.M)]}
elif text.startswith("Advertiser check"):
    n = count("ads"); assert len(images) == 1; ids = [int(x) for x in re.findall(r"^FRAME (\d+):", text, re.M)]
    out = {"frames": [{"frame": ids[0], "level": "replace", "kind": "watermark", "why": "Видно водяний знак"}, {"frame": ids[-1], "level": "look", "kind": "hate", "why": "Символ на тлі"}, {"frame": 999, "level": "replace", "kind": "death", "why": "x"}] if n == 1 else []}
elif text.startswith("Subtitles in "):
    count("subs-" + re.search(r"Subtitles in (.*?) for", text)[1]); rows = re.findall(r"^\[(\d+)\] (.*)$", text, re.M)
    out = {"lines": [{"n": int(i), "text": f"TR {t}"} for i, t in rows][:-1 if len(rows) > 2 else None]}
elif text.startswith("Translate into ") and "for YouTube viewers" in text:
    count("subs-head"); out = {"title": "Titolo <x>", "description": "Testo"}
elif text.startswith("Judge these thumbnails"):
    count("judge"); assert len(images) == 5
    out = {"covers": [{**json.loads(x), "idea": "Нове", **({"zoom": 1.5} if i == 0 else {})} for i, x in enumerate(re.findall(r"^Image \d+: (.*)$", text, re.M))]}
elif text.startswith("Plan a"):
    print(SEEN); count("outline")
    if "Scrapping" in text: assert "REEL welder 0" in text and "REEL welder 1" not in text; count("reel-outline")
    n = int(re.search(r"exactly (\d+) chapters", text).group(1))
    out = {"titles": ["Doc", "B", "C"], "plot": "Сюжет", "description": "Desc", "chapters": [{"title": f"Part {i + 1}", "covers": "x", "hook": "y"} for i in range(n)], "mechanism": 1}
    if "`riddles`" in text:
        out.update(riddles=[{"riddle": "RIDDLE gap", "answer": "ANSWER heat", "chapter": 1}, {"riddle": "LOST", "answer": "x", "chapter": 99}], guess={"question": "GUESS limit?", "hint": "HINT", "answer": "METAL", "chapter": n - 1}, human="HUMAN cap", human_chapter=1, object="OBJECT box")
elif text.startswith("Documentary topic"):
    print(SEEN); out = {"facts": ["DOC fact 5000 (Navy)"], "sources": [{"title": "Navy", "url": "https://navy.mil/x"}, {"title": "No", "url": "https://no.example/"}]}
    if count("chapter-research") >= 2 and os.path.exists(os.environ["FAKE_STATE"] + ".limit"):
        print(json.dumps({"type": "result", "is_error": True, "result": "You have hit your session limit"})); sys.exit(1)
elif "\nWrite chapter " in text:
    i = int(re.search(r"\nWrite chapter (\d+)", text).group(1)); count("chapter")
    assert ("(nothing yet)" in text) == (i == 1)
    n, news = len(re.findall(r"\(leaves open: ", text)), "Rules of the news desk" in text
    has = lambda w: w in text and not news
    if "RULE open on a sound" in text:
        count("with-manner"); assert "put one spoken sentence" in text if i == 2 else "put one spoken sentence" not in text
        assert ("very last sentence invites" in text) == (i == n)
    else: assert "spoken sentence of at most 22" not in text
    assert "LOST" not in text and not (news and ("RIDDLE" in text or "How it sounds" in text))
    if not news and n > 1:
        assert has("RIDDLE gap") == (i <= 2) and has("ANSWER heat") == (i == 2) == has("HUMAN cap") and has("METAL") == (i == n) == has("OBJECT box") and has("HINT") == (i == 1), (i, n)
    assert "Rules of the news desk" not in text or ("fact 0 5000" in text and "never name a culprit" in text)
    out = {"script": f"DOC part {i} opens on the ship at dawn. Nearly 5000 people wake up below the flight deck. Then the steel doors close behind them."}
elif "DOC" in text and text.startswith("Edit this narration"):
    if "Daily" not in text and "HOLE two" in text: assert "DOC part 2" in text and "FIX cut it" in text; count("hole-fixed")
    if "copied word for word" in text: count("copied")
    out = {"script": text.split("Narration:\n")[1]}
elif "DOC" in text and text.startswith("Compare"):
    out = {"claims": [], "fixed": text.split("Narration:\n")[1]}
elif "The narration is cut into" in text:
    n = int(re.search(r"cut into (\d+) shots", text).group(1)); a = count("plan")
    day = [I("Reveille", 6), I("Taps", 22)]
    gs = [G(type="timeline", title="Day", items=day, active=0, end=24), G(type="timeline", title="Day", items=day, active=1, end=24), G(type="stat", title="people", items=[I("", 5000)])]
    if "daily news programme" in text: gs[2] = G(type="faces", title="Wer", items=[I("Ada Eins", sub="A"), I("Ben Zwei", sub="B")])
    out = {"shots": [{"show": f"ship {a} {i}", "video": i == 1, "queries": [f"ship {a} {i}", "navy"], "graphic": gs[i % 3], "subject": "USS Ship", **({"map": {"photo": i % 2 == 0, "places": [{"name": "Kiel", "lat": 54.3, "lon": 10.1, "kind": "city"}, {"name": "X", "lat": 999, "lon": 0, "kind": "city"}], "route": []}} if "antique sea chart" in text else {})} for i in range(n)], "models": [{"from": 0, "to": 2}] if "gets 3D animation" in text else []}
elif text.startswith("Picture desk"):
    k = count("desk"); wish = text.split("The author writes now:\n")[1].split("\n\n")[0]
    import time; k == 1 and time.sleep(2)
    nums = [int(x) for x in re.findall(r"\d+", wish)]
    if nums: assert all(re.search(rf"^No {n} \[", text, re.M) for n in nums if n < 900), wish
    out = {"reply": "Відповідь " + wish[:20], "rule": "only modern" if "modern" in wish else "", "shots": [{"shot": n, "action": "back" if "back" in wish else "replace", "show": "harbor view", "kind": "video" if "video" in wish else "any", "queries": ["fresh harbor", "sea"]} for n in nums]}
elif "Library of" in text and "Planned picture" in text:
    count("match")
    if "REEL welder" in text: assert "\n0: REEL welder 0 (video)" in text; count("reel-match")
    rows = [int(x) for x in re.findall(r"^(\d+): \"", text, re.M)]
    out = {"shots": [{"shot": x, "picks": [i, i + 1, 9999], "show": f"meaning {x}", "queries": [f"stock {x}"]} for i, x in enumerate(rows)]}
elif "Pictures the film needs" in text:
    count("shelf")
    out = {"queries": ["Ship", "Harbor"]}
elif "These shots now use photographs" in text:
    rows = [int(x) for x in re.findall(r"^(\d+): ", text, re.M)]
    out = {"shots": [{"shot": x, "show": "waves", "queries": ["sea waves", "harbor"]} for x in rows[1:]] + [{"shot": 999, "show": "x", "queries": ["x"]}]}
elif "Each row of the image" in text:
    assert arg("--model") == "sonnet" and images
    rows = [int(x) for x in re.findall(r"Row (\d+):", text)]; k = count("choose")
    out = {"rows": [{"row": x, "best": [] if x == rows[-1] and k <= 2 else [0, 1], "x": .3, "y": .4, "retry": ["harbor", "sea"]} for x in rows]}
elif text.startswith("Listen to this narration"):
    count("viewer"); assert "[Chapter 1] DOC part 1" in text
    out = {"holes": [{"chapter": 2, "quote": "HOLE two", "why": "Тут нудно", "fix": "FIX cut it"}, {"chapter": 77, "quote": "x", "why": "x", "fix": "x"}]}
elif text.startswith("Study the manner"):
    count("manner"); assert "0:0" not in text and "музик" not in text and "секунд" not in text and "The keeper opens" in text
    out = {"name": "Тиха манера", "rules": "- RULE open on a sound.\n" * 6, "learned": ["Починає зі звуку"], "weak": ""}
elif text.startswith("Research"):
    count("research")
    print(json.dumps({"type": "user", "message": {"content": [{"type": "tool_result", "content": 'Links: [{"title":"Patent","url":"https://patents.google.com/x"}]'}]}}))
    out = {"facts": ["The lift was shown in 1854 (Patent)"], "sources": [{"title": "Patent", "url": "https://patents.google.com/x"}, {"title": "Invented", "url": "https://nowhere.example/"}]}
elif text.startswith("Write the narration"):
    assert "1854" in text
    out = {"idea": "I", "steps": ["S"], "titles": ["T1", "T2", "T3"], "plot": "Сюжет", "description": "D", "script": "In today's world, lifts matter. It was shown in 1854. The platform stayed exactly where it was, high above the crowd."}
elif text.startswith("Edit this narration"):
    out = {"script": "In today's world, lifts hold you up. It was shown in 1854. Everybody clapped." if count("edit") == 1 else "They paid 999 dollars."}
elif text.startswith("Compare"):
    out = {"claims": [{"claim": "Everybody clapped", "problem": "Немає в джерелах", "fixed": "The platform stayed exactly where it was, high above the crowd."}], "fixed": "In today's world, lifts hold you up. It was shown in 1854. The platform stayed exactly where it was, high above the crowd."}
elif "This module is not a film" in text and "contact sheets" not in text:
    count("hero")
    out = """```js
export default function hero(K, parent) {
  const group = K.group(parent), parts = {};
  for (const [i, n] of ['bow', 'middle', 'stern'].entries()) { parts[n] = K.group(group); K.box(parts[n], [1.8, 1, 1], ['brass', 'steel', 'red'][i], [2 - i * 2, 1, 0]); }
  parts.shell = K.box(group, [6, 1.4, .1], 'navy', [0, 1, .7]); parts.gun = K.cyl(group, .1, 2, 'steel', [0, 2, 0], { axis: 'x' });
  return { group, parts, compartments: ['bow', 'middle', 'stern'], key: 'gun', length: 1, vars: { open: 0 }, apply(v) { parts.shell.visible = v.open < .5; } };
}
```"""
elif "Answer with one ```js" in text:
    count("build")
    code = Path(os.environ["FAKE_SCENE"]).read_text()
    if "insert in a photographic documentary" in text:  # уривок має два кадри, а не три
        code = re.sub(r",\s*\{ view: \{ on: \['spring'\].*", " ] };\n}\n", code, flags=re.S)
    if "const h = K.hero(parent)" in text:
        assert "parts.shell" in text; count("with-hero")
        code = code.replace("const car = K.group(K.root),", "const h = K.hero(K.root), car = h.group,")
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
        elif self.path.startswith("/media/search"):
            data, kind = json.dumps({"items": self.europe(base)}).encode(), "application/json"
        elif self.path.startswith("/eu/"):
            data, kind = (Path(self.root) / self.path.split("/")[-1]).read_bytes(), "video/mp4"
            if r := self.headers.get("Range"):
                a, b = map(int, r[6:].split("-"))
                data = data[a:b + 1]
        elif self.path.startswith("/gallery/"):
            img = lambda n, by: f'<img src="{base}/wp-content/uploads/2026/12/P20261215{n}.jpg?w=9" alt="President at the summit ({by} by A B)" />'
            data, kind = f'<li data-wp-key="1" class="wp-block-post x"><a href="{base}/gallery/summit/"></a>{img(1, "Official White House Photo")}{img(2, "Agency Photo")}<h2 class="wp-block-post-title">Summit</h2></li>'.encode(), "text/html"
        elif self.path.startswith("/s/"):
            data, kind = self.telegram(self.path[3:].split("?")[0], base).encode(), "text/html"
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
            k = int(self.path.split("?")[0].split("/")[-1][:-4].replace("f_", "").replace("P", ""))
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


    @staticmethod
    def europe(base):
        """Перший ролик належить ЄС, другий телеканалу, третій з обмеженням."""
        t = lambda x: [{"language": "EN", "content": x}]
        film = lambda n, owner="European Union", scopes=(): {"reference": f"I-{n}", "titles": t(f"<p>Summit {n}</p>"), "summaries": [], "genres": [{"titles": t("News")}], "copyright": {"holders": t(owner), "scopes": list(scopes)}, "isDownloadable": True,
            "embargo": " ", "startDateTime": time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(time.time() - 7200)), "duration": 20, "thumbnailUrl": f"{base}/f/{n}.jpg", "solrVideoFiles": [{"type": "H264_480", "language": "INT", "url": f"{base}/eu/v480.mp4?x=1"}]}
        return [film(1), film(2, "Telewizja Polska (TVP)"), film(3, scopes=["Nur"])]

    @staticmethod
    def telegram(channel, base):
        """Свіжий допис із відео й роликом «лише в застосунку», старий і пересланий."""
        def post(n, text, hours, extra=""):
            at = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(time.time() - hours * 3600))
            player = lambda video: f"""<a class="tgme_widget_message_video_player js" href="https://t.me/{channel}/{n}?single"><i class="tgme_widget_message_video_thumb" style="background-image:url('{base}/f/{n}.jpg')"></i>{video}<time class="message_video_duration js-message_video_duration">1:40</time></a>"""
            return f"""<div class="tgme_widget_message_wrap js"><div class="tgme_widget_message" data-post="{channel}/{n}">{extra}{player(f'<video src="{base}/x/f.mp4" class="v"></video>')}{player('')}<div class="tgme_widget_message_text js" dir="auto">{text}<br/>mehr</div><time datetime="{at}" class="time">x</time></div></div>"""
        if channel in ("DSNS_Test", "FanPage"):
            return f'<div class="tgme_channel_info_header_title"><span>{channel}</span></div><div class="tgme_channel_info_description">Official</div>' + post(1, "Alt", 200) + post(2, "Weitergeleitet", 2, '<div class="tgme_widget_message_forwarded_from">x</div>') + post(7, "Einsatz", 3)
        if channel != "GeneralStaffZSU":
            return "<html></html>"
        return post(1, "Alt", 90) + post(2, "Weitergeleitet", 2, '<div class="tgme_widget_message_forwarded_from">x</div>') + post(3, "Frisch", 1)


def make_media(folder, ffmpeg):
    Media.root = folder
    subprocess.run([ffmpeg, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=640x480:r=25:d=2", "-c:v", "libvpx", "-b:v", "1M", str(Path(folder) / "v.webm")], check=True)
    subprocess.run([ffmpeg, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=320x240:r=5:d=100", "-pix_fmt", "yuv420p", str(Path(folder) / "f.mp4")], check=True)
    subprocess.run([ffmpeg, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=854x480:r=25:d=20", "-pix_fmt", "yuv420p", "-g", "50", "-f", "hls", "-hls_time", "6", "-hls_segment_type", "fmp4", "-hls_flags", "single_file", "-hls_playlist_type", "vod", str(Path(folder) / "v480.m3u8")], check=True)
    s = ThreadingHTTPServer(("127.0.0.1", 0), Media)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    root = f"http://127.0.0.1:{s.server_address[1]}"
    return {"VIDEO3D_COMMONS_ROOT": root, "VIDEO3D_ARCHIVE_ROOT": root, "VIDEO3D_PEXELS_ROOT": root, "VIDEO3D_PIXABAY_ROOT": root, "VIDEO3D_TELEGRAM_ROOT": root, "VIDEO3D_EU_API": root, "VIDEO3D_WH_ROOT": root}


CODEX = r'''#!/usr/bin/env python3
"""Фальшивий Codex: перевіряє прапорці справжнього й передає запит фальшивому claude."""
import base64, json, os, subprocess, sys
from pathlib import Path
a = sys.argv[1:]
home = Path(os.environ["FAKE_STATE"] + ".codex")
if a == ["login", "status"]:
    sys.exit(0 if home.exists() else 1)
val = lambda n: a[a.index(n) + 1]
assert a[0] == "exec" and a[-1] == "-" and val("-s") == "read-only" and "--ephemeral" in a and "--ignore-user-config" in a
assert {"shell_tool", "unified_exec"} <= {a[i + 1] for i, x in enumerate(a) if x == "--disable"} and "OPENAI_API_KEY" not in a
say = lambda **k: print(json.dumps(k), flush=True)
if home.read_text() == "limit":
    say(type="turn.failed", error={"message": "You have hit your usage limit."}); sys.exit(1)
with open(home, "a") as f: f.write(val("--effort") + "\n")
images = [{"type": "image", "source": {"data": base64.b64encode(Path(a[i + 1]).read_bytes()).decode()}} for i, x in enumerate(a) if x == "-i"]
msg = json.dumps({"message": {"content": images + [{"type": "text", "text": sys.stdin.read()}]}})
extra = ["--json-schema", Path(val("--output-schema")).read_text()] if "--output-schema" in a else []
r = subprocess.run([os.environ["VIDEO3D_CLAUDE"], "-p", "--safe-mode", "--model", "opus", "--tools", "WebSearch" if val("--web-search") == "live" else "", *extra], input=msg + "\n", capture_output=True, text=True)
sys.stderr.write(r.stderr)
say(type="turn.started")
for line in r.stdout.splitlines():
    e = json.loads(line)
    if e["type"] == "user": say(type="item.completed", item={"type": "web_search", "query": "q", "action": {"type": "open_page", "url": "https://navy.mil/x"}})
    if e["type"] == "result":
        out = e.get("structured_output"); say(type="item.completed", item={"type": "agent_message", "text": json.dumps(out) if out is not None else e["result"]})
        say(type="turn.completed", usage={"output_tokens": 5})
'''


def found(text):
    return [u for line in text.splitlines() if json.loads(line)["type"] == "user" for u in re.findall(r'"url":\s*"(https?://[^"]+)"', line.replace('\\"', '"'))]


class Gemini(BaseHTTPRequestHandler):
    """Фальшивий Gemini: ті самі відповіді фальшивого claude у форматі Google."""
    calls, claude, env = [], "", {}

    def log_message(self, *a):
        pass

    def reply(self, code, out):
        b = json.dumps(out).encode()
        self.send_response(code); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

    def do_GET(self):
        if self.headers["x-goog-api-key"] != "good-key-good-key-good":
            return self.reply(400, {"error": {"message": "API key not valid."}})
        self.reply(200, {"models": [{"name": "models/" + n, "supportedGenerationMethods": ["generateContent"]} for n in ("gemini-3.8-flash", "gemini-3.10-flash", "gemini-3.10-flash-lite", "gemini-4-pro", "gemini-5-pro-preview")]})

    def do_POST(self):
        b = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        conf, text, search = b["generationConfig"], b["contents"][0]["parts"][-1]["text"], "tools" in b
        Gemini.calls.append((self.path, search, "responseJsonSchema" in conf))
        if len(Gemini.calls) == 1:
            return self.reply(503, {"error": {"message": "overloaded"}})
        form = conf.get("responseJsonSchema") or ("match this JSON Schema exactly:\n" in text and json.loads(text.rsplit("exactly:\n", 1)[1]))
        r = subprocess.run([Gemini.claude, "-p", "--safe-mode", "--model", "opus", "--tools", "WebSearch" if search else "", *(["--json-schema", json.dumps(form)] if form else [])], input=json.dumps({"message": {"content": [{"type": "image"} for p in b["contents"][0]["parts"][:-1]] + [{"type": "text", "text": text.split("\n\nAnswer with one JSON")[0]}]}}) + "\n",
                           capture_output=True, text=True, env={**os.environ, **Gemini.env})
        e = json.loads(r.stdout.splitlines()[-1]); out = e.get("structured_output")
        said = json.dumps(out) if out is not None else e["result"]
        self.reply(200, {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": f"```json\n{said}\n```" if search else said}]}, "groundingMetadata": {"groundingChunks": [{"web": {"uri": u}} for u in found(r.stdout)]} if search else {}}], "usageMetadata": {"candidatesTokenCount": 3}})


def make_others(folder, claude):
    exe = Path(folder) / "codex"
    exe.write_text(CODEX)
    exe.chmod(0o755)
    Gemini.calls, Gemini.claude, Gemini.env = [], claude["VIDEO3D_CLAUDE"], {**claude, "FAKE_STATE": str(Path(folder) / "state")}
    s = ThreadingHTTPServer(("127.0.0.1", 0), Gemini)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return {"VIDEO3D_CODEX": str(exe), "VIDEO3D_GEMINI_ROOT": f"http://127.0.0.1:{s.server_address[1]}"}


def make_claude(folder):
    exe, scene = Path(folder) / "claude", Path(folder) / "fake-scene.js"
    exe.write_text(CLAUDE)
    exe.chmod(0o755)
    scene.write_text(SCENE)
    return {"VIDEO3D_CLAUDE": str(exe), "FAKE_SCENE": str(scene)}
