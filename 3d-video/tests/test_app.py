"""Наскрізний тест: python -m unittest discover tests (потрібні espeak-ng, ffmpeg і браузер)."""
import json
import os
import shutil
import zipfile
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import docbrain  # noqa: E402
import fakes  # noqa: E402
from sound import effect  # noqa: E402
from studio import ffmpeg_exe  # noqa: E402

class App(unittest.TestCase):
    PORT = 0

    @classmethod
    def setUpClass(cls):
        cls.PORT += int(os.environ.get("VIDEO3D_TEST_SHIFT", 0))  # щоб кілька запусків ішли поруч
        if cls is App:
            raise unittest.SkipTest("спільна основа")
        cls.tmp = Path(tempfile.mkdtemp())
        fakes.make_mlx(cls.tmp / "lib")
        env = {**os.environ, "HOME": str(cls.tmp), "PYTHONPATH": f"{cls.tmp / 'lib'}:{ROOT}", "FAKE_STATE": str(cls.tmp / "state"), "VIDEO3D_NO_WINDOW": "1", "VIDEO3D_FAKE_CUT": "1",
               "VIDEO3D_PORT": str(cls.PORT), "VIDEO3D_HOME": str(cls.tmp / "video"), "VIDEO3D_VOICES": str(cls.tmp / "voices"), **fakes.make_claude(cls.tmp), **fakes.make_media(cls.tmp, ffmpeg_exe())}
        env.update(fakes.make_others(cls.tmp, {k: env[k] for k in ("VIDEO3D_CLAUDE", "FAKE_SCENE")}))
        cls.app = subprocess.Popen([sys.executable, str(ROOT / "app.py")], env=env, stdout=subprocess.DEVNULL)
        for _ in range(50):
            try:
                cls.call("/api/info")
                break
            except urllib.error.URLError:
                time.sleep(.2)

    @classmethod
    def tearDownClass(cls):
        if cls is App:
            return
        cls.app.terminate()
        cls.app.wait()

    @classmethod
    def call(cls, path, body=None, headers=None):
        r = urllib.request.Request(f"http://127.0.0.1:{cls.PORT}{path}", None if body is None else json.dumps(body).encode(), headers or {})
        with urllib.request.urlopen(r, timeout=60) as f:
            return json.loads(f.read())

    def wait(self):
        for _ in range(1500):
            j = self.call("/api/status")
            if not j["running"]:
                return j
            time.sleep(.2)
        self.fail("завдання не завершилося: " + j["stage"])

    def probe(self, f, what):
        return subprocess.run(["ffprobe", "-v", "error", "-show_entries", what, "-of", "csv=p=0:nk=1", str(f)], capture_output=True, text=True).stdout.replace(",\n", "\n").split()


class Voices(App):
    PORT = 8765

    def test_samples(self):
        """Проба створюється раз, прослуховується й залежить від мови та манери."""
        ready = lambda **q: self.call("/api/samples?" + urllib.parse.urlencode(q))["ready"]
        self.assertEqual(ready(lang="de"), [])
        self.call("/api/voice/sample", {"voices": ["preset:Ryan", "preset:Serena"], "lang": "de"})
        self.assertEqual(self.wait()["error"], "")
        self.assertEqual(ready(lang="de"), ["preset:Ryan", "preset:Serena"])
        self.assertEqual((ready(lang="en"), ready(lang="de", style="Slow")), ([], []))
        with urllib.request.urlopen(f"http://127.0.0.1:{self.PORT}/api/sample.wav?voice=preset:Ryan&lang=de") as f:
            self.assertEqual((f.headers["Content-Type"], f.read(4)), ("audio/wav", b"RIFF"))
        made = (self.tmp / "state").read_text()
        self.call("/api/voice/sample", {"voices": ["preset:Ryan"], "lang": "de"})
        self.assertEqual((self.wait()["error"], (self.tmp / "state").read_text()), ("", made), "готова проба не створюється вдруге")
        # персонаж країни: образ створюється раз, шведською говорить Chatterbox
        self.call("/api/voice/sample", {"voices": ["cast:de:veteran"], "lang": "de"})
        self.assertEqual(self.wait()["error"], "")
        self.call("/api/voice/sample", {"voices": ["cast:sv:narrator", "cast:sv:host"], "lang": "sv"})
        self.assertEqual(self.wait()["error"], "")
        self.assertEqual(ready(lang="sv"), ["cast:sv:narrator", "cast:sv:host"])
        used = [x.split("-")[-2] for x in (self.tmp / "state.models").read_text().split()]
        self.assertEqual(used, ["CustomVoice"] * 2 + ["VoiceDesign"] * 3 + ["multilingual"] * 2)
        voices = self.call("/api/info")["voices"]
        self.assertEqual({v["kind"] for v in voices if "sv" in v["langs"]}, {"cast", "live"})
        info = self.call("/api/info")
        ids = {v["id"]: v for v in info["voices"]}
        for lang, top in info["best"].items():  # радимо лише тих, для кого мова рідна
            self.assertTrue(lang == "uk" or all(lang in ids[i]["native"] for i in top), lang)
        self.assertEqual((ids["preset:Ryan"]["native"], [i for i in ids if i.startswith("live:sv")]), (["en"], ["live:sv:vox", "live:sv:parambe", "live:sv:chatterbox"]))
        self.assertEqual(sum(v["kind"] == "cast" for v in voices if "de" in v["langs"]), 6)

        # порівняння: теперішній голос і живий диктор на трьох моделях, однакова тривалість попри різну частоту
        view = lambda: self.call("/api/compare?voice=preset:Ryan&lang=de")["voices"]
        self.assertEqual([(v["id"], v["file"]) for v in view()], [(i, None) for i in ("preset:Ryan", "live:de:vox", "live:de:chatterbox", "live:de:qwen")])
        self.call("/api/compare", {"voice": "preset:Ryan", "lang": "de"})
        j = self.wait()
        self.assertEqual(j["error"], "", j["log"])
        rows = view()
        self.assertTrue(all(v["file"] and v["took"] > 0 for v in rows), j["log"])
        self.assertLess(max(v["length"] for v in rows) - min(v["length"] for v in rows), 1, rows)
        with urllib.request.urlopen(f"http://127.0.0.1:{self.PORT}/api/compare.wav?name={rows[1]['file']}") as f:
            self.assertEqual(int.from_bytes(f.read(28)[24:28], "little"), 48000)
        with self.assertRaises(urllib.error.HTTPError):
            self.call("/api/compare", {"voice": "preset:Ryan", "lang": "fr"})
        part = {"text": "Das Schiff fuhr los.", "lang": "de", "voice": "live:de:vox", "parts": [0]}
        self.call("/api/parts/record", part)
        self.assertEqual(self.wait()["error"], "")
        self.assertIn("VoxCPM2", (self.tmp / "state.models").read_text().split()[-1])
        self.assertTrue(self.call("/api/parts", part)["parts"][0]["ready"])

        # шведська: мовна частина Chatterbox замінюється на навчену шведською
        self.assertEqual(info["best"]["sv"][0], "live:sv:parambe")
        self.call("/api/parts/record", {"text": "Fartyget lämnade hamnen.", "lang": "sv", "voice": "live:sv:parambe", "parts": [0]})
        self.assertEqual(self.wait()["error"], "")
        self.assertIn("parambe", (self.tmp / "state.models").read_text().split()[-1])

        # сценарій частинами: записане слухається з іншою швидкістю й тоном без нового запису, а потім іде у відео
        body = {"text": "# One\nThe ship left the harbour at dawn. Nobody knew what was waiting outside.\n\n# Two\nThen the steel doors closed behind them.", "lang": "en", "voice": "preset:Ryan"}
        ready = lambda **k: [x["ready"] for x in self.call("/api/parts", {**body, **k})["parts"]]
        self.assertEqual(ready(), [False, False])
        with self.assertRaises(urllib.error.HTTPError):
            self.call("/api/parts/play", {**body, "part": 0})
        self.call("/api/parts/record", {**body, "parts": [0]})
        self.assertEqual(self.wait()["error"], "")
        self.assertEqual((ready(), ready(voice_style="Calm"), ready(voice="preset:Serena")), ([True, False], [False] * 2, [False] * 2))
        count = lambda: (self.tmp / "state").read_text()
        made, sizes = count(), []
        for k in ({}, {"speed": 1.25}, {"pitch": .85}, {"speed": 9, "pitch": 9}):
            name = self.call("/api/parts/play", {**body, **k, "part": 0})["name"]
            with urllib.request.urlopen(f"http://127.0.0.1:{self.PORT}/api/take.wav?name={name}") as f:
                sizes.append(len(f.read()))
        self.assertAlmostEqual(sizes[0] / sizes[1], 1.25, delta=.03)
        self.assertAlmostEqual(sizes[0] / sizes[2], 1, delta=.03, msg="тон не змінює тривалості")
        self.assertEqual(count(), made)
        self.call("/api/parts/record", {**body, "parts": [0, 1]})
        self.wait()
        self.assertEqual((ready(), int(count()) - int(made)), ([True, True], 1), "записується лише нове речення")
        made = count()
        self.call("/api/create", {**body, "mode": "doc", "title": "S", "speed": 1.1, "visuals": "", "insert3d": ""})
        for _ in range(100):
            if any("shots" in json.loads(f.read_text()) for f in (self.tmp / "video" / "projects").glob("*/project.json")):
                break
            time.sleep(.2)
        self.call("/api/stop", {})
        self.wait()
        self.assertEqual(count(), made, "відео бере вже записаний голос")
        self.call("/api/parts/record", {**body, "parts": [1], "fresh": True})
        self.wait()
        self.assertEqual(int(count()) - int(made), 1)

        # швидкість: той самий текст звучить коротше, а слова лишаються в межах звуку
        made = []
        for speed in (1, 1.25):
            pid = self.call("/api/create", {"text": "Skeppet lämnade hamnen i gryningen. Ingen visste vad som väntade.", "lang": "sv", "voice": "cast:sv:narrator", "speed": speed, "title": "S"})["id"]
            f = self.tmp / "video" / "projects" / pid / "project.json"
            for _ in range(200):
                p = json.loads(f.read_text())
                if p.get("duration"):
                    break
                time.sleep(.2)
            self.call("/api/stop", {})
            self.wait()
            made.append(p)
        a, b = (p["words"][-1]["e"] - p["words"][0]["s"] for p in made)
        self.assertAlmostEqual(a / b, 1.25, delta=.12)
        self.assertLess(made[1]["words"][-1]["e"], made[1]["duration"])
        for body in ({"voices": ["preset:Ryan"], "lang": "uk"}, {"voices": ["preset:Ryan"], "lang": "sv"}, {"voices": ["cast:de:host"], "lang": "es"}, {"voices": ["../x"], "lang": "de"}):
            with self.assertRaises(urllib.error.HTTPError) as e:
                self.call("/api/voice/sample", body)
            self.assertEqual(e.exception.code, 400)


class Subs(unittest.TestCase):
    def test_cues(self):
        import subs
        long = "Nel marzo 1945 la nave fu colpita da un aereo, ma l'equipaggio riuscì a tenerla a galla per tre giorni interi, finché un rimorchiatore non arrivò da sud."
        out = subs.cues([(long, 1, 11), ("Poi silenzio.", 11.2, 11.6), ("Fine.", 20, 20.4)], "it")
        self.assertEqual(" ".join(x[2].replace("\n", " ") for x in out), long + " Poi silenzio. Fine.")
        self.assertTrue(all(len(l) <= 42 for x in out for l in x[2].split("\n")) and all(x[2].count("\n") < 2 for x in out), out)
        self.assertTrue(all(a[1] <= b[0] for a, b in zip(out, out[1:])) and out[-2][1] - out[-2][0] >= 1.19, out)
        ja = subs.cues([("一九四五年三月、この船は飛行機の攻撃を受けましたが、乗組員は三日間にわたって船を沈めずに守り続け、南から曳船が来るのを待っていました。", 0, 9)], "ja")
        self.assertTrue(len(ja) > 1 and all(len(l) <= 24 for x in ja for l in x[2].split("\n")), ja)
        # «6. März» не кінець речення: межі беруться з тексту
        words = [{"w": w, "s": i, "e": i + .9} for i, w in enumerate("Am 6. März sank sie. Niemand sah es.".split())]
        self.assertEqual([x[0] for x in subs.sentences_of({"sentences": ["Am 6. März sank sie.", "Niemand sah es."], "words": words})], ["Am 6. März sank sie.", "Niemand sah es."])


class Engines(App):
    """ChatGPT і Gemini роблять ту саму роботу, що й Claude."""
    PORT = 8790

    def bad(self, path, body, text):
        with self.assertRaises(urllib.error.HTTPError) as e:
            self.call(path, body)
        self.assertIn(text, json.loads(e.exception.read())["error"])

    def test_switch(self):
        ai = lambda: {k: v["signed"] for k, v in self.call("/api/ai").items()}
        self.assertEqual(ai(), {"claude": True, "chatgpt": False, "gemini": False})
        ask = {"topic": "Lift", "lang": "en", "format": "how", "seconds": 30}
        self.bad("/api/script", {**ask, "model": "gemini-pro"}, "Gemini ще не підключено")
        self.bad("/api/gemini/key", {"key": "wrong-key-wrong-key-wrong"}, "не прийняв")
        self.call("/api/gemini/key", {"key": "good-key-good-key-good"})
        f = self.tmp / "video" / "gemini.key"
        self.assertEqual((f.stat().st_mode & 0o777, "good-key" in json.dumps(self.call("/api/info"))), (0o600, False))

        # Gemini: сценарій із пошуком, тимчасова відмова переживається, береться найновіша модель
        self.call("/api/script", {**ask, "model": "gemini-pro"})
        j = self.wait()
        self.assertEqual(j["error"], "", j["log"])
        self.assertTrue(j["result"]["script"] and j["result"]["sources"], j)
        calls = fakes.Gemini.calls
        self.assertIn("gemini-4-pro:", calls[0][0])
        self.assertTrue(any(s and not k for _, s, k in calls) and any(k and not s for _, s, k in calls), calls)

        # ChatGPT: ліміт зрозумілою мовою, потім те саме відео доробляє інший ШІ
        state = self.tmp / "state.codex"
        state.write_text("limit")
        self.assertTrue(ai()["chatgpt"])
        pid = self.call("/api/create", {"mode": "3d", "text": j["result"]["script"], "lang": "en", "aspect": "16:9", "voice": "preset:Ryan", "speed": 1, "pitch": 1, "model": "chatgpt"})["id"]
        j = self.wait()
        self.assertIn("оберіть інший ШІ", j["error"], j["log"])
        self.bad("/api/model", {"id": pid, "model": "x"}, "Немає такого")
        self.call("/api/model", {"id": pid, "model": "gemini-flash"})
        self.assertEqual(self.call("/api/project?id=" + pid)["model"], "gemini-flash")
        self.call("/api/model", {"id": pid, "model": "chatgpt"})
        state.write_text("")
        self.call("/api/resume", {"id": pid})
        j = self.wait()
        self.assertEqual(j["error"], "", j["log"])
        self.assertTrue(self.call("/api/project?id=" + pid)["video"])
        self.assertIn("high", state.read_text())
        self.assertFalse([x for x in j["log"] if "Claude" in x], "у журналі ім'я того, хто працював")

    def test_sources(self):
        import engines
        opens, engines.opens = engines.opens, lambda u: u if "real" in u else None
        self.addCleanup(setattr, engines, "opens", opens)
        out = {"s": [{"url": "https://real.org/a"}, {"url": "https://fake.org/b"}]}
        self.assertEqual((engines.confirm(out, []), engines.confirm({"s": []}, [])), (["https://real.org/a"], ["-"]), "вигадане джерело не проходить")
        self.assertEqual((opens("http://127.0.0.1/x"), opens("http://localhost/x")), (None, None))
        self.assertFalse(engines.fits({"a": "1"}, {"type": "object", "required": ["a"], "properties": {"a": {"type": "integer"}}}))


class EndToEnd(App):
    PORT = 8766

    def test_topic_to_video(self):
        self.assertEqual(self.call("/api/claude"), {"installed": True, "signed": True})
        self.call("/api/script", {"topic": "Lift", "lang": "en", "format": "how", "seconds": 30})
        j = self.wait()
        self.assertEqual(j["error"], "")
        s = j["result"]
        self.assertEqual(s["script"], "In today's world, lifts hold you up. It was shown in eighteen fifty-four. The platform stayed exactly where it was, high above the crowd.")
        self.assertEqual([x["title"] for x in s["sources"]], ["Patent"], "джерело, якого не було в пошуку, відкидається")
        self.assertTrue(any("999" in x for x in j["log"]), "вигадане число помічено")

        # ліміт підписки на перегляді кадрів не губить роботу
        limit = self.tmp / "state.limit"
        pid = self.call("/api/create", {"text": s["script"], "lang": "en", "aspect": "9:16", "voice": "preset:Ryan", "captions": True, "title": "Lift", "sources": s["sources"], "facts": s["facts"]})["id"]
        j = self.wait()
        self.assertEqual(j["error"], "", j["log"])
        d = self.tmp / "video" / "projects" / pid
        p = self.call("/api/project?id=" + pid)
        code = (d / "scene.js").read_text()
        self.assertIn("on: ['car'], dir: [.5", code)
        self.assertIn("fill: .7", code)
        self.assertEqual((p["video"], len(p["stills"]), len(p["lines"])), ("video.mp4", len(p["lines"]), len(p["lines"])))
        self.assertEqual(self.probe(d / "video.mp4", "stream=codec_name,width,height")[:2], ["h264,1080,1920", "aac"])
        self.assertAlmostEqual(float(self.probe(d / "video.mp4", "format=duration")[0]), p["duration"], delta=.1)
        self.assertIn("LIFT", (d / "subtitles.srt").read_text().upper())
        self.assertIn("patents.google.com", (d / "description.txt").read_text())
        self.assertFalse((d / "frames").exists() or (d / "work").exists(), "тимчасові файли прибрано")

        limit.touch()
        self.call("/api/change", {"id": pid, "wish": "RED lift", "shot": 1})
        j = self.wait()
        self.assertEqual(j["error"], "", j["log"])
        self.assertTrue(any("Ліміт" in x for x in j["log"]))
        self.assertIn("'red'", (d / "scene.js").read_text())
        self.assertIn("'brass'", (d / "scene-before.js").read_text())
        self.assertTrue(self.call("/api/project?id=" + pid)["undo"])
        # закриття програми посеред рендера не лишає процесів
        limit.unlink()
        self.call("/api/undo", {"id": pid})
        for _ in range(200):
            if self.call("/api/status")["done"] > 2:
                break
            time.sleep(.1)
        self.call("/api/stop", {})
        self.assertIn("Зупинено", self.wait()["error"])
        time.sleep(.5)
        self.assertNotIn(str(self.tmp), subprocess.run(["ps", "-eo", "args"], capture_output=True, text=True).stdout.replace(str(self.tmp / "lib"), ""))
        for path, code in (("/api/file?id=" + pid + "&name=scene.js", 404), ("/api/file?id=../../x&name=video.mp4", 400)):
            with self.assertRaises(urllib.error.HTTPError) as e:
                self.call(path)
            self.assertEqual(e.exception.code, code)
        with self.assertRaises(urllib.error.HTTPError) as e:
            self.call("/api/stop", {}, {"Origin": "https://evil.example"})
        self.assertEqual(e.exception.code, 403)


class Topics(App):
    PORT = 8764

    def test_topics(self):
        """Теми без справжнього джерела відкидаються, а повторно ті самі не пропонуються."""
        self.assertEqual(self.call("/api/topics")["topics"], [])
        for title in ("Перша тема", "Друга тема"):
            self.call("/api/topics", {"wish": "Машини", "lang": "de", "format": "origin"})
            self.assertEqual(self.wait()["error"], "")
            self.assertEqual([t["title"] for t in self.call("/api/topics")["topics"]], [title])


class News(App):
    PORT = 8763

    def test_rhythm(self):
        """Новини різної довжини, паузи різні, вертикальне відео впізнається."""
        import news, render
        from docstudio import DocMixin
        from studio import ffmpeg_exe
        r = news.rhythm(8, 800)
        self.assertEqual(max(r), r[0])
        self.assertLess(min(r), r[0] / 2)
        self.assertAlmostEqual(sum(r), 800, delta=8)
        say = lambda text: [{"w": w} for w in text.split()]
        p = {"style": "news"}
        self.assertLess(DocMixin.breath(p, say("Verletzt wurde niemand.")), DocMixin.breath(p, say("Was kommt jetzt?")))
        self.assertEqual(DocMixin.breath({"style": "doc"}, say("Was kommt jetzt?")), .24)
        for size, tall in (("90x160", True), ("160x90", False)):
            f = self.tmp / f"{size}.mp4"
            subprocess.run([ffmpeg_exe(), "-v", "error", "-y", "-f", "lavfi", "-i", f"color=red:s={size}:d=0.2", str(f)], check=True)
            self.assertEqual(render.upright(ffmpeg_exe(), f), tall)

    def test_news(self):
        """Лишаються свіжі новини з двох різних сайтів; після ліміту готові країни не шукаються вдруге."""
        with self.assertRaises(urllib.error.HTTPError):
            self.call("/api/news", {"regions": ["xx"]})
        (self.tmp / "state.limit").touch()
        self.call("/api/news", {"regions": ["ua", "de"], "seconds": 300})
        self.assertIn("Ліміт", self.wait()["error"])
        (self.tmp / "state.limit").unlink()
        self.call("/api/news", {"regions": ["ua", "de"], "seconds": 300})
        j = self.wait()
        self.assertEqual(j["error"], "", j["log"])
        self.assertEqual((self.tmp / "state.claude").read_text().split("\n").count("news"), 3)
        r = self.call("/api/news")
        self.assertEqual([s["title"] for s in r["stories"]], ["Germany 0", "Ukraine 0"])
        self.assertEqual({s["title"] for s in r["stories"][0]["sources"]}, {"dw.com", "bbc.co.uk"})
        # три країни передрукували одне агентство: це одне джерело, і вину воно не доводить
        x = r["stories"][0]["press"]
        self.assertEqual((x["origins"], x["status"], [v["title"] for v in x["views"]], x["evidence"]), (1, "disputed", ["tagesschau.de", "polsatnews.pl", "zakon.kz"], []))
        with self.assertRaises(urllib.error.HTTPError):
            self.call("/api/news/write", {"stories": [], "lang": "de"})
        # відео-доказ: підтверджене йде у випуск, без сторінки з цим записом лишається непідтвердженим
        for n, ask in enumerate(({"file": "v.mp4", "source": "Me"}, {"url": "https://t.me/GeneralStaffZSU/3"})):
            (self.tmp / "video" / "tmp").mkdir(parents=True, exist_ok=True)
            shutil.copy(self.tmp / "f.mp4", self.tmp / "video" / "tmp" / "v.mp4")
            self.call("/api/news/proof", {"story": n, **ask})
            j = self.wait()
            self.assertEqual(j["error"], "", j["log"])
        x = [s["proof"] for s in self.call("/api/news")["stories"]]
        self.assertEqual([(y["match"], y["source"], y["length"]) for y in x], [("unclear", "Me", 10), ("yes", "RMF24", 10)])
        # відео служб: чужий канал, старе, переслане й вигадані сторінки відпали
        self.call("/api/news/footage", {"stories": [0, 1]})
        j = self.wait()
        self.assertEqual(j["error"], "", j["log"])
        f = [s["footage"] for s in self.call("/api/news")["stories"]]
        self.assertEqual([[(c["page"], c["who"]) for c in y["clips"]] for y in f], [[("https://t.me/DSNS_Test/7", "DSNS Test")], []], j["log"])
        self.assertEqual([len(y["pages"]) for y in f], [1, 1])
        self.call("/api/news/write", {"stories": [0, 1], "lang": "de", "seconds": 120})
        j = self.wait()
        self.assertEqual(j["error"], "", j["log"])
        s = j["result"]
        self.assertEqual((s["script"].count("# Thema"), s["format"], len(s["sources"])), (2, "news", 7))
        pid = self.call("/api/create", {**s, "text": s["script"], "title": "N1", "voice": "preset:Ryan", "visuals": "", "insert3d": "", "wipe": "map", "captions": True})["id"]
        j = self.wait()
        self.assertEqual(j["error"], "", j["log"])
        p = json.loads((self.tmp / "video" / "projects" / pid / "project.json").read_text())
        self.assertEqual((p["style"], p["video"], p["inserts"]), ("news", "video.mp4", []))
        # перед кожною новиною заставка: окремий відрізок, поки диктор мовчить
        c = [c for c in p["chapters"] if c["title"]]
        self.assertEqual((p["wipe"], [x["where"]["place"] for x in c]), ("map", ["Kyjiw, Ukraine"] * 2))
        self.assertTrue(all(x["words"][0]["s"] - x["start"] > 2.8 for x in c))
        self.assertEqual(len(list((self.tmp / "video" / "projects" / pid / "segs").glob("*.mp4"))), len(p["shots"]) + 2)
        # свіже відео з Telegram: лише сьогоднішнє, не переслане, з підписом джерела; решта посиланнями
        self.assertEqual((p["fresh"]["used"], [x["page"] for x in p["fresh"]["links"]]), (3, ["https://t.me/DSNS_Test/7", "https://t.me/GeneralStaffZSU/3"]), j["log"])
        m = next(s["media"] for s in p["shots"] if (s.get("media") or {}).get("id", "").startswith("tg-GeneralStaffZSU"))
        self.assertTrue(m["credit"].startswith("General Staff of Ukraine, "))
        self.assertIn("General Staff of Ukraine (CC BY 4.0)", (self.tmp / "video" / "projects" / pid / "description.txt").read_text())

        own = [s for s in p["shots"] if (s.get("media") or {}).get("page", "").startswith("https://t.me/DSNS_Test/7")]
        self.assertTrue(len(own) > 1 and sum(s["length"] - s.get("hidden", 0) for s in own) <= 10 and own[0]["media"]["credit"].startswith("DSNS Test, ") and "CC BY" not in own[0]["media"]["author"], j["log"])
        shown = [s for s in p["shots"] if (s.get("media") or {}).get("source") == "Відео-доказ"]  # на екрані до 10 с і лише у своїй новині
        self.assertTrue(shown and shown[0]["media"]["credit"] == "RMF24" and sum(s["length"] - s.get("hidden", 0) for s in shown) <= 10.1, j["log"])
        self.assertIn("Video", shown[0]["text"])
        self.assertEqual(len({s["ch"] for s in shown}), 1)
        # пошук ЄС: лише його власні ролики, у підписі власник і «Archivbild»
        eu = [m for s in p["shots"] for m in [s.get("media") or {}, *s.get("options", [])] if m.get("id", "").startswith("eu-")]
        self.assertTrue(eu, j["log"])
        self.assertTrue(all(m["id"].startswith("eu-I-1-") and m["archival"] and "CC BY 4.0" in m["author"] for m in eu))
        self.assertFalse(any("Agency" in str(s.get("options")) or "P202612152" in str(s.get("options")) for s in p["shots"]))

    def test_one_story(self):
        """Окремий ролик про одну новину: після ліміту триває далі, люди стоять поруч на картці."""
        day = time.strftime("%Y-%m-%d")
        story = {"title": "Eins", "what": "Що", "when": "heute", "facts": ["Eins fact 0 5000 (DW)"], "sides": "", "weight": 5, "region": "de", "sources": [{"title": h, "url": f"https://{h}/1", "published": day} for h in ("dw.com", "bbc.co.uk")]}
        (self.tmp / "video").mkdir(exist_ok=True)
        (self.tmp / "video" / "news.json").write_text(json.dumps({"stories": [story, {**story, "title": "Zwei"}], "at": 1, "regions": ["de"], "count": 2}))
        with self.assertRaises(urllib.error.HTTPError):
            self.call("/api/news/write", {"stories": [0, 1], "deep": True, "lang": "de"})
        ask = {"stories": [0], "deep": True, "lang": "de", "seconds": 480}
        (self.tmp / "state.limit").touch()
        self.call("/api/news/write", ask)
        self.assertIn("Ліміт", self.wait()["error"])
        (self.tmp / "state.limit").unlink()
        self.call("/api/news/write", ask)
        j = self.wait()
        self.assertEqual(j["error"], "", j["log"])
        s = j["result"]
        self.assertEqual((s["format"], s["deep"], s["script"].count("# Part"), (self.tmp / "state.claude").read_text().split("\n").count("outline")), ("news", True, 4, 1))
        self.assertTrue({"https://dw.com/1", "https://navy.mil/x"} <= {x["url"] for x in s["sources"]})
        pid = self.call("/api/create", {**s, "text": s["script"], "title": "E", "voice": "preset:Ryan", "visuals": "", "insert3d": "", "wipe": "map", "captions": True})["id"]
        j = self.wait()
        self.assertEqual(j["error"], "", j["log"])
        d = self.tmp / "video" / "projects" / pid
        p = json.loads((d / "project.json").read_text())
        self.assertEqual((p["deep"], p["wipe"], p["video"], sorted(p["faces"])), (True, "stripes", "video.mp4", ["Ada Eins", "Ben Zwei"]))
        self.assertTrue(all((d / "media" / m["file"]).exists() for m in p["faces"].values() if m), j["log"])
        # обкладинка з вирізаними людьми й штампом
        self.assertEqual([c["look"] for c in self.call("/api/project?id=" + pid)["seo"]["covers"]], ["plates", "clean", "big"])
        was = (d / "cover-1.jpg").read_bytes()
        self.call("/api/cover", {"id": pid, "cover": 0, "look": "issue"})
        self.assertEqual(self.wait()["error"], "")
        self.assertNotEqual((d / "cover-1.jpg").read_bytes(), was)
        self.call("/api/cover", {"id": pid, "cover": 0, "look": "big"})
        self.assertEqual(self.wait()["error"], "")
        c = self.call("/api/project?id=" + pid)["seo"]["covers"][0]
        self.assertEqual(c["tag"], "Stempel", j["log"])
        self.assertEqual(len(list((d / "covers").glob("cut-*.png"))), 2, j["log"])

    def test_channels(self):
        self.addCleanup(lambda: (self.tmp / "video" / "channels.json").unlink(missing_ok=True))
        on = lambda r: [c["id"] for c in r["channels"] if c["on"]]
        self.assertEqual(on(self.call("/api/channels")), ["eu-site", "white-house", "GeneralStaffZSU", "UA_National_Police", "ministry_of_defense_ua"], "без письмового дозволу канал вимкнений")
        for bad in ({"add": "https://t.me/mein_kanal"}, {"add": "https://example.com/x", "allowed": True}):
            with self.assertRaises(urllib.error.HTTPError):
                self.call("/api/channels", bad)
        self.assertIn("mein_kanal", on(self.call("/api/channels", {"add": "https://t.me/s/mein_kanal", "allowed": True})))
        self.assertEqual(on(self.call("/api/channels", {"on": ["dsns_telegram", "mein_kanal"]})), ["dsns_telegram", "mein_kanal"])
        self.assertEqual(on(self.call("/api/channels", {"remove": ["mein_kanal"]})), ["dsns_telegram"])


class Spoken(unittest.TestCase):
    def test_only_numbers_change(self):
        from spoken import sound_copy as ok
        self.assertTrue(ok("Under 1950-talet lade landet 4,7 % av BNP.", "Under femtiotalet lade landet fyra komma sju procent av BNP.", False))
        self.assertTrue(ok("En DC-3 föll 1952.", "En DC-3 föll nittonhundrafemtiotvå.", True))
        for bad in ("En DC-3 föll nittonhundrafemtiotvå.", "Den störtade nittonhundrafemtiotvå.", ""):
            self.assertFalse(ok("Planet DC-3 föll 1952.", bad, False), bad)


class Documentary(App):
    PORT = 8767

    def test_ads(self):
        """Після монтажу кадри перевіряються; ризиковий замінюється одним натисканням, решта вдруге не перевіряється."""
        text = "# One\nThe wing of this aircraft is unusually strong and very long. The crew walks along the deck toward the machine.\n\n# Two\nThe engine starts and the propeller begins to turn slowly."
        pid = self.call("/api/create", {"mode": "doc", "text": text, "title": "V", "lang": "en", "voice": "preset:Ryan", "visuals": "", "insert3d": ""})["id"]
        j = self.wait()
        self.assertEqual(j["error"], "", j["log"])
        view = lambda: self.call("/api/project?id=" + pid)
        a = view()
        red, soft = a["ads"]["items"]
        self.assertEqual(((red["shot"], red["level"], red["kind"]), (soft["level"], soft["own"]), a["ads"]["stale"], a["ads"]["missed"]), ((0, "replace", "водяний знак"), ("look", False), False, 0), j["log"])
        self.assertEqual([x["level"] for x in self.call("/api/ads", {"id": pid, "action": "ok", "shot": soft["shot"]})["ads"]["items"]], ["replace"])
        self.call("/api/ads", {"id": pid, "action": "fix"})
        j = self.wait()
        self.assertEqual(j["error"], "", j["log"])
        b = view()
        self.assertEqual((b["ads"]["items"], b["ads"]["stale"], b["dirty"]), ([], False, False), j["log"])
        ids = lambda p: [s["media"]["id"] for s in p["shots"]]
        self.assertNotIn(ids(a)[0], ids(b))
        self.assertEqual(ids(a)[1:], ids(b)[1:])
        self.assertIn("Перевірка для монетизації: кадрів", " ".join(j["log"]))
        with self.assertRaises(urllib.error.HTTPError):
            self.call("/api/ads", {"id": pid, "action": "fix"})

    def test_revoice(self):
        """Сумнівне речення перезаписується окремо: решта звуку, кадрів і відео лишається тією самою."""
        import numpy as np
        from tts_worker import RATE, read_wav
        text = "# One\nThe wing of this aircraft is unusually strong and very long. Vier Holme sind es. The crew walks along the deck toward the machine.\n\n# Two\nThe engine starts and the propeller begins to turn slowly."
        pid = self.call("/api/create", {"mode": "doc", "text": text, "title": "V", "lang": "en", "voice": "preset:Ryan", "visuals": "", "insert3d": ""})["id"]
        j = self.wait()
        self.assertEqual(j["error"], "", j["log"])
        d = self.tmp / "video" / "projects" / pid
        view = lambda: self.call("/api/project?id=" + pid)
        a, old, segs = view(), read_wav(d / "voice.wav")[0], {f.name for f in (d / "segs").iterdir()}
        bad = [x for x in a["voice"] if x["doubt"]]
        self.assertEqual([x["text"] for x in bad], ["Vier Holme sind es."])
        x = bad[0]
        with self.assertRaises(urllib.error.HTTPError):
            self.call("/api/revoice", {"id": pid, "ch": x["ch"], "n": x["n"], "old": "інше", "text": "x"})
        new = "There are four spars in total inside of it."
        self.call("/api/revoice", {"id": pid, "ch": x["ch"], "n": x["n"], "old": x["text"], "text": new})
        j = self.wait()
        self.assertEqual(j["error"], "", j["log"])
        b, now = view(), read_wav(d / "voice.wav")[0]
        self.assertEqual(([y["text"] for y in b["voice"]][x["n"]], any(y["doubt"] or y["waits"] for y in b["voice"]), b["dirty"]), (new, False, True))
        self.assertIn(new, b["text"])
        self.assertAlmostEqual(len(now) / RATE, b["duration"], delta=.01)
        self.assertEqual(len(a["shots"]), len(b["shots"]))
        self.assertIn(new.split()[-1], " ".join(s["text"] for s in b["shots"]))
        self.assertNotIn("Holme", " ".join(s["text"] for s in b["shots"]))
        shift = b["duration"] - a["duration"]
        self.assertAlmostEqual(shift * 30, round(shift * 30), delta=.05)
        self.assertAlmostEqual(b["shots"][-1]["start"] - a["shots"][-1]["start"], shift, delta=.003)
        tail = int(RATE * 2)
        self.assertTrue(np.allclose(old[-tail:], now[-tail:], atol=1e-4), "решта озвучки не змінилася")
        self.assertTrue(np.allclose(old[:int(x["s"] * RATE) - RATE // 5], now[:int(x["s"] * RATE) - RATE // 5], atol=1e-4))
        # друге виправлення надходить, поки йде монтаж: стає в чергу й потрапляє в те саме відео
        y = b["voice"][-1]
        self.call("/api/resume", {"id": pid})
        self.assertTrue(self.call("/api/revoice", {"id": pid, "ch": y["ch"], "n": y["n"], "old": y["text"], "text": "Now the engine starts and the big propeller begins to turn slowly."})["waits"])
        j = self.wait()
        b = view()
        self.assertEqual((b["voice"][-1]["text"][:3], b["dirty"], any(z["waits"] for z in b["voice"])), ("Now", False, False), j["log"])
        self.assertEqual(j["error"], "", j["log"])
        self.assertGreaterEqual(len(segs & {f.name for f in (d / "segs").iterdir()}), 1, "інші кадри не перемальовано")
        import shutil
        keep = Path(os.environ.get("KEEP_DOC") or "/nonexistent")
        if keep.is_dir():
            shutil.copytree(self.tmp / "video", keep / "video", dirs_exist_ok=True)
        self.assertAlmostEqual(float(self.probe(d / "video.mp4", "format=duration")[-1]), b["duration"], delta=.1)

    def test_reel(self):
        """Спершу плівка: каталог кадрів, текст під нього, ці ж моменти у відео. І переклад виділеного."""
        ask = {"mode": "doc", "topic": "Scrapping a liberty", "lang": "de", "format": "case", "seconds": 300, "reel": True}
        self.call("/api/script", ask)
        j = self.wait()
        self.assertEqual(j["error"], "", j["log"])
        s, said = j["result"], (self.tmp / "state.claude").read_text().split("\n")
        self.assertEqual((s["moments"], s["format"], said.count("reel-log"), said.count("reel-outline")), (3, "case", 1, 1), j["log"])
        self.assertEqual(self.call("/api/translate", {"parts": ["Guten Tag", " ", "Zwei"]}), {"parts": ["УКР Guten Tag", "УКР Zwei"]})
        with self.assertRaises(urllib.error.HTTPError):
            self.call("/api/translate", {"parts": []})
        pid = self.call("/api/create", {**s, "text": s["script"], "title": "R", "voice": "preset:Ryan", "visuals": "mostly", "insert3d": ""})["id"]
        j = self.wait()
        self.assertEqual(j["error"], "", j["log"])
        p = json.loads((self.tmp / "video" / "projects" / pid / "project.json").read_text())
        self.assertTrue(any((x.get("media") or {}).get("id", "").startswith("archive-old-film-") for x in p["shots"]), j["log"])
        self.assertIn("reel-match", (self.tmp / "state.claude").read_text())

    def test_manner(self):
        told = "\n".join(f"0:{n:02d}{n} секундThe keeper opens the {w} door and listens. [музика]" for n, w in enumerate(["first", "iron", "old", "small"] * 6))
        with self.assertRaises(urllib.error.HTTPError):
            self.call("/api/manners/learn", {"text": "too short"})
        self.call("/api/manners/learn", {"text": told + "\nNearly 5000 people wake up below the flight deck."})
        r = self.wait()["result"]
        self.assertEqual((r["manners"][0]["name"], r["manners"][0]["learned"]), ("Тиха манера", ["Починає зі звуку"]))
        self.assertNotIn("source", r["manners"][0])
        for mode, where in ((0, []), (1, [1]), (2, [1, 3]), (3, [0, 3])):
            self.assertEqual([i for i in range(4) if "invites the viewer" in docbrain.craft_for({"riddles": []}, i, 3, mode, "Swedish")], where)
        self.call("/api/script", {"mode": "doc", "topic": "Secret base", "lang": "en", "format": "secret", "seconds": 300, "manner": r["manner"], "subscribe": "two"})
        s = self.wait()["result"]
        self.assertEqual(s["holes"], [{"chapter": 2, "quote": "HOLE two", "why": "Тут нудно"}])
        said = (self.tmp / "state.claude").read_text().split("\n")
        self.assertEqual((said.count("with-manner"), said.count("hole-fixed")), (3, 1))
        self.assertEqual(said.count("copied"), 3)
        self.assertEqual((s["description"], bool(s["plot"]), said.count("cover-checked")), ("CHECKED desc", True, 1))
        self.assertEqual([bool(m.get("ready")) for m in self.call("/api/manners/drop", {"id": r["manner"]})["manners"]], [True] * 4)

    def test_long_video(self):
        limit = self.tmp / "state.limit"
        limit.touch()
        ask = {"mode": "doc", "topic": "Carrier", "lang": "en", "format": "day", "seconds": 300}
        self.call("/api/script", ask)
        self.assertIn("Ліміт", self.wait()["error"])
        limit.unlink()
        self.call("/api/script", ask)
        s = self.wait()["result"]
        said = (self.tmp / "state.claude").read_text().split("\n")
        self.assertEqual((said.count("outline"), said.count("chapter")), (1, 3), "після ліміту продовжує, а не починає спочатку")
        self.assertEqual(s["script"].count("# Part"), 3)
        self.assertEqual((s["script"].count("five thousand"), s["script"].count("5000"), said.count("in-voice")), (3, 0, 0), "у сценарії числа словами")
        self.assertEqual([x["title"] for x in s["sources"]], ["Navy"])

        pid = self.call("/api/create", {**s, "text": s["script"], "title": "Doc", "voice": "preset:Ryan", "captions": True, "insert3d": "one", "aspect": "16:9"})["id"]
        j = self.wait()
        self.assertEqual(j["error"], "", j["log"])
        d, p = self.tmp / "video" / "projects" / pid, self.call("/api/project?id=" + pid)
        self.assertEqual(self.probe(d / "video.mp4", "stream=codec_name,width,height")[:2], ["h264,1920,1080", "aac"])
        for stream in ("v", "a"):
            n = subprocess.run(["ffprobe", "-v", "error", "-select_streams", stream, "-show_entries", "stream=duration", "-of", "csv=p=0", str(d / "video.mp4")], capture_output=True, text=True).stdout
            self.assertAlmostEqual(float(n.strip(",\n")), p["duration"], delta=.1)
        self.assertEqual(sum(bool(x["insert"]) for x in p["shots"]), 2)
        ids = [x["media"]["id"] for x in p["shots"] if x["media"] and not x["weak"]]
        self.assertEqual(len(ids), len(set(ids)), "фото не повторюються, хіба що кадр продовжує попередній")
        self.assertFalse(any(i.endswith("3") for i in ids), "CC BY-SA відкинуто")
        self.assertTrue(any(not x["media"]["photo"] for x in p["shots"] if x["media"]))
        api = sum(c.startswith("/w/api.php") for c in fakes.Media.calls)
        self.assertLess(api, 9, "Wikimedia питаємо раз на весь фільм, а не для кожного кадру")
        about = (d / "description.txt").read_text()
        for part in ("00:00 Part 1", "US Navy (Public domain)", "https://navy.mil/x"):
            self.assertIn(part, about)
        self.assertEqual([x["id"] for x in self.call("/api/projects")], [pid], "3D-вставка не показується окремим відео")

        # субтитри іншими мовами: самі після монтажу, без мови відео, змінюється лише перекладене
        sb, said = p["subs"], lambda: (self.tmp / "state.claude").read_text().split("\n")
        self.assertEqual([x["id"] for x in sb["ready"]], [x for x in ("en", "no", "de", "da", "sv", "nl", "fr", "it") if x != p["lang"]], j["log"])
        self.assertEqual((sb["ready"][0]["title"], sb["ready"][0]["stale"]), ("Titolo x", False))
        text = (d / "subtitles-it.srt").read_text()
        times = [tuple(int(h) * 3600 + int(m) * 60 + float(s.replace(",", ".")) for h, m, s in (x.split(":") for x in l.split(" --> "))) for l in text.splitlines() if " --> " in l]
        self.assertTrue(text.startswith("1\n00:00:0") and "TR " in text and all(a < b for a, b in times) and all(x[1] <= y[0] for x, y in zip(times, times[1:])) and times[-1][1] <= p["duration"] + .1, text[:300])
        n = said().count("subs-Italian")
        self.call("/api/subs", {"id": pid, "langs": ["it", "ja", p["lang"]]})
        self.assertEqual(self.wait()["error"], "")
        self.assertEqual((said().count("subs-Italian"), "subs-Japanese" in said()), (n, True), "перекладене вдруге не питаємо")
        with self.assertRaises(urllib.error.HTTPError):
            self.call("/api/subs", {"id": pid, "langs": [p["lang"]]})

        # матеріали для YouTube готуються самі й лишаються в межах YouTube
        s = p["seo"]
        self.assertTrue(s, j["log"])
        self.assertEqual((len(s["titles"]), s["titles"][0]["text"], s["hashtags"], len(s["covers"])), (5, "Titel 0", ["#Schiff", "#SeeFahrt"], 3), j["log"])
        self.assertEqual([c["look"] for c in s["covers"]], ["big"] * 3)
        import publish
        import studio
        old, studio.VIDEO_DIR = studio.VIDEO_DIR, d.parent.parent
        self.addCleanup(setattr, studio, "VIDEO_DIR", old)
        mind = studio.Studio()
        q = {**json.loads((d / "project.json").read_text()), "id": "20270101-100000-abcdef"}  # наступне відео каналу
        mind.remember(q)  # наступне відео каналу пам'ятає попереднє
        self.assertIn("do not repeat their words", publish.look_rules(q))
        self.assertIn("Größter Verlust; shows", publish.look_rules(q))
        self.assertEqual(mind.cover_past({**q, "lang": "sv"}), [], "інша мова, інший канал")
        self.assertLessEqual(sum(len(t) + 3 for t in s["tags"]), 500)
        self.assertEqual((s["tags"][:2], "<" in s["about"], s["about"].startswith("Der erste Satz.")), (["Schiff", "a b"], False, True))
        self.assertTrue(s["about"].endswith("#Schiff #SeeFahrt"))
        from PIL import Image
        def shape(i):
            with Image.open(d / f"cover-{i}.jpg") as im:
                return im.size

        self.assertEqual((s["titles"][1]["uk"], [c["about"] for c in s["covers"]], s["untranslated"]), ("Переклад: Titel 1", ["Про подію"] * 3, False), j["log"])
        self.assertNotIn("Переклад", (d / "description.txt").read_text())
        self.assertEqual([shape(i) for i in (1, 2, 3)], [(1280, 720)] * 3)
        self.assertLess((d / "cover-1.jpg").stat().st_size, 2_000_000)
        was = [(d / f"cover-{i}.jpg").read_bytes() for i in (1, 2)]
        self.call("/api/cover", {"id": pid, "cover": 0, "text": "Drei Kanonen", "side": "right"})
        self.assertEqual(self.wait()["error"], "")
        self.assertEqual([(d / f"cover-{i}.jpg").read_bytes() == was[i - 1] for i in (1, 2)], [False, True])
        (self.tmp / "video" / "tmp" / "own.jpg").write_bytes(was[1])
        self.call("/api/cover", {"id": pid, "file": "own.jpg"})
        self.assertEqual(self.wait()["error"], "")
        s = self.call("/api/project?id=" + pid)["seo"]
        self.assertEqual(([c["own"] for c in s["covers"]], s["covers"][0]["text"], shape(4)), ([False] * 3 + [True], "Drei Kanonen", (1280, 720)))
        self.assertIn("Drei Kanonen", s["covers"][0]["uk"], "після зміни напису переклад новий")
        for bad in ({"id": pid, "cover": 9}, {"id": pid, "file": "../project.json"}, {"id": pid}):
            with self.assertRaises(urllib.error.HTTPError) as e:
                self.call("/api/cover", bad)
            self.assertEqual(e.exception.code, 400)

        # заміна одного кадру переробляє лише його
        k = next(i for i, x in enumerate(p["shots"]) if x["media"] and x["media"]["photo"])
        before = {f.name: f.stat().st_mtime_ns for f in (d / "segs").iterdir()}
        self.call("/api/shot", {"id": pid, "shot": k, "action": "search", "query": "harbor"})
        self.assertEqual(self.wait()["error"], "")
        opt = self.call("/api/project?id=" + pid)["shots"][k]["options"][1]["id"]
        self.call("/api/shot", {"id": pid, "shot": k, "action": "pick", "option": opt})
        self.assertEqual(self.wait()["error"], "")
        self.assertTrue(self.call("/api/project?id=" + pid)["dirty"])
        self.call("/api/resume", {"id": pid})
        self.assertEqual(self.wait()["error"], "")
        after = {f.name: f.stat().st_mtime_ns for f in (d / "segs").iterdir()}
        self.assertEqual(len(set(after.items()) - set(before.items())), 1)
        # уривок старого фільму: завантажуються лише потрібні 12 секунд
        k, opt = next((i, o["id"]) for i, x in enumerate(self.call("/api/project?id=" + pid)["shots"]) for o in x["options"] if o["source"] == "Internet Archive")
        self.assertGreaterEqual(int(opt.split("-")[-1]), 20, "без титрів")
        self.call("/api/shot", {"id": pid, "shot": k, "action": "pick", "option": opt})
        self.assertEqual(self.wait()["error"], "")
        clip = d / "media" / self.call("/api/project?id=" + pid)["shots"][k]["media"]["file"]
        self.assertAlmostEqual(float(self.probe(clip, "format=duration")[0]), 12, delta=.5)
        # чат: названі кадри міняються, інші ні; написане під час роботи не губиться; «поверни» повертає
        before = self.call("/api/project?id=" + pid)["shots"]
        free = [i for i, x in enumerate(before) if x["media"] and not x["insert"]]
        three = next(i for i, x in enumerate(before) if x["insert"])
        a, b = free[0], free[1]
        mine = {i for i, x in enumerate(json.loads((d / "project.json").read_text())["shots"]) if x.get("own")}
        self.assertTrue(self.call("/api/chat", {"id": pid, "text": f"{a + 1} {three + 1} 999 better"})["started"])
        self.assertFalse(self.call("/api/chat", {"id": pid, "text": f"{b + 1} video"})["started"])
        j = self.wait()
        self.assertEqual(j["error"], "", j["log"])
        p, chat = self.call("/api/project?id=" + pid), self.call("/api/chat?id=" + pid)["messages"]
        diff = [i for i, x in enumerate(p["shots"]) if x["media"] != before[i]["media"]]
        self.assertEqual((diff, p["dirty"]), ([a, b], True), chat)
        self.assertFalse(p["shots"][b]["media"]["photo"])
        self.assertFalse([m for m in chat if m.get("state") == "wait"])
        self.assertIn(f"Змінено кадри: {a + 1}", chat[-2]["text"] + chat[-1]["text"])
        self.call("/api/chat", {"id": pid, "text": f"back {a + 1} {b + 1}"})
        self.assertEqual(self.wait()["error"], "")
        self.assertEqual([x["media"] for x in self.call("/api/project?id=" + pid)["shots"]], [x["media"] for x in before])
        with self.assertRaises(urllib.error.HTTPError):
            self.call("/api/chat", {"id": "none", "text": "1"})
        f = d / "project.json"
        saved = json.loads(f.read_text())
        for i in {a, b} - mine:  # далі перевіряються недоторкані кадри
            saved["shots"][i].pop("own", None)
        f.write_text(json.dumps(saved))
        # «Більше відео»: перше фото Claude лишив, решту замінено, озвучку не чіпаємо
        before = self.call("/api/project?id=" + pid)["shots"]
        photos = [i for i, x in enumerate(before) if x["media"] and x["media"]["photo"]]
        self.assertGreater(len(photos), 1)
        self.call("/api/more-video", {"id": pid})
        j = self.wait()
        self.assertEqual(j["error"], "", j["log"])
        p = self.call("/api/project?id=" + pid)
        self.assertEqual(p["shots"][photos[0]]["media"], before[photos[0]]["media"])
        changed = [i for i in photos if not p["shots"][i]["media"]["photo"]]
        self.assertTrue(changed and p["dirty"], j["log"])
        ids = [x["media"]["id"] for x in p["shots"] if x["media"]]
        self.assertTrue(all(ids.count(p["shots"][i]["media"]["id"]) == 1 for i in changed), "нові відео не повторюються")
        self.assertIn(before[changed[0]]["media"]["id"], [o["id"] for o in p["shots"][changed[0]]["options"]], "фото можна повернути")
        middle = p["shots"][changed[0]]["start"] + .8
        frame = lambda: subprocess.run([ffmpeg_exe(), "-v", "error", "-ss", str(middle), "-i", str(d / "video.mp4"), "-frames:v", "1", "-vf", "scale=32:18", "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True).stdout
        was, built = frame(), p["built"]
        self.call("/api/resume", {"id": pid})
        j = self.wait()
        self.assertEqual(j["error"], "")
        self.assertTrue(any("Змінених кадрів для монтажу: " in x and "монтажу: 0" not in x for x in j["log"]), j["log"])
        now = frame()
        self.assertGreater(sum(abs(a - b) for a, b in zip(was, now)) / len(was), 5, "у зібраному відео справді новий кадр")
        p = self.call("/api/project?id=" + pid)
        self.assertFalse(p["dirty"])
        self.assertGreater(p["built"], built)
        # повторний підбір за текстом: обране вручну лишається, решта має фото
        before = self.call("/api/project?id=" + pid)["shots"]
        own = [i for i, x in enumerate(json.loads((d / "project.json").read_text())["shots"]) if x.get("own")]
        self.assertTrue(own)
        self.call("/api/rematch", {"id": pid})
        j = self.wait()
        self.assertEqual(j["error"], "", j["log"])
        p = self.call("/api/project?id=" + pid)
        self.assertTrue(p["ready"] and p["dirty"])
        self.assertTrue(all(p["shots"][i]["media"] == before[i]["media"] for i in own))
        self.assertTrue(all(x["media"] and x["show"].startswith("meaning") for i, x in enumerate(p["shots"]) if not x["insert"] and i not in own))
        self.call("/api/keys", {"pexels_key": "secret"})
        self.assertEqual((self.call("/api/info")["keys"], oct((self.tmp / "video" / "config.json").stat().st_mode)[-3:]), (["pexels_key"], "600"))


class AllIn3D(App):
    PORT = 8769

    def test_no_photos(self):
        self.call("/api/script", {"mode": "doc", "topic": "Ship", "lang": "en", "format": "day", "seconds": 300, "insert3d": "all"})
        s = self.wait()["result"]
        self.assertEqual(s["script"].count("# Part"), 2, "глави приблизно по 3 хвилини")
        pid = self.call("/api/create", {**s, "text": s["script"], "mode": "doc", "voice": "preset:Ryan", "insert3d": "all", "aspect": "16:9"})["id"]
        j = self.wait()
        self.assertEqual(j["error"], "", j["log"])
        p, d = self.call("/api/project?id=" + pid), self.tmp / "video" / "projects"
        self.assertTrue(all(x["insert"] and not x["media"] for x in p["shots"]))
        self.assertEqual(fakes.Media.calls, [], "жодного запиту до сайтів із фото")
        scenes = sorted({x["insert"] for x in p["shots"]})
        self.assertIn("«Part 2»", json.loads((d / scenes[1] / "project.json").read_text())["notes"])
        self.assertEqual(self.probe(d / pid / "video.mp4", "stream=codec_name,width,height")[:2], ["h264,1920,1080", "aac"])


class ManyScenes(App):
    PORT = 8768

    def test_half_in_3d(self):
        text = "\n\n".join(f"# Part {i}\nDOC part {i} opens on the ship at dawn. Nearly 5000 people wake up below the flight deck. Then the steel doors close behind them." for i in (1, 2))
        pid = self.call("/api/create", {"mode": "doc", "text": text, "title": "Doc", "lang": "en", "voice": "preset:Ryan", "visuals": "video", "insert3d": "half", "aspect": "16:9"})["id"]
        j = self.wait()
        self.assertEqual(j["error"], "", j["log"])
        p, d = self.call("/api/project?id=" + pid), self.tmp / "video" / "projects"
        self.assertFalse(any(x["media"]["photo"] for x in p["shots"] if x["media"]), "лише відео")
        scenes = sorted({x["insert"] for x in p["shots"] if x["insert"]})
        self.assertEqual([bool(x["insert"]) for x in p["shots"]], [False, True, True] * 2, "назва розділу лишається на фото")
        self.assertEqual(len(scenes), 2)
        self.assertNotIn("export default", (d / scenes[0] / "project.json").read_text())
        self.assertIn("export default", (d / scenes[1] / "project.json").read_text(), "друга сцена бачить код першої")
        self.assertFalse((d / scenes[0] / "frames").exists())
        n = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-count_packets", "-show_entries", "stream=nb_read_packets", "-of", "csv=p=0", str(d / pid / "video.mp4")], capture_output=True, text=True).stdout
        self.assertAlmostEqual(int(n.strip(",\n")) / 30, p["duration"], delta=.1)

    def test_cutaway(self):
        """«Машина в розрізі»: одна модель на всі сцени, решта кадрів на морській карті."""
        text = "\n\n".join(f"# Part {i}\nDOC part {i} opens on the ship at dawn. Nearly 5000 people wake up below the flight deck. Then the steel doors close behind them." for i in (1, 2))
        pid = self.call("/api/create", {"mode": "doc", "format": "cutaway", "insert3d": "most", "text": text, "title": "Doc", "lang": "en", "voice": "preset:Ryan", "visuals": "mostly", "aspect": "16:9"})["id"]
        j = self.wait()
        self.assertEqual(j["error"], "", j["log"])
        d = self.tmp / "video" / "projects"
        p = json.loads((d / pid / "project.json").read_text())
        said = lambda x: (self.tmp / "state.claude").read_text().split("\n").count(x)
        self.assertEqual((said("hero"), p["hero"]), (1, True))
        ready = [q for q in p["inserts"] if q["state"] == "ready"]
        self.assertTrue(ready)
        self.assertEqual(said("with-hero"), len(p["inserts"]))
        for q in ready:
            self.assertEqual((d / q["id"] / "hero.js").read_text(), (d / f"{pid}-99999" / "scene.js").read_text())
        inside = {k for q in ready for k in range(q["from"], q["to"] + 1)}
        outside = [s for k, s in enumerate(p["shots"]) if k not in inside]
        self.assertTrue(outside and all([x["name"] for x in s["map"]["places"]] == ["Kiel"] and (bool(s["media"]) is False or s["map"]["photo"]) for s in outside))
        self.assertTrue(p["video"])
        self.assertEqual([x["id"] for x in self.call("/api/projects")].count(pid + "-99999"), 0)

    def test_mostly_video(self):
        """«Переважно відео»: частина фото замінюється ще до монтажу."""
        text = "# Part 1\nDOC part 1 opens on the ship at dawn. Nearly 5000 people wake up below the flight deck. Then the steel doors close behind them."
        pid = self.call("/api/create", {"mode": "doc", "text": text, "title": "Doc", "lang": "en", "voice": "cast:en:host", "speed": 1.1, "visuals": "mostly", "aspect": "16:9"})["id"]
        # чат приймає побажання ще до пошуку й посеред монтажу, відео збирається вже з ними
        self.assertFalse(self.call("/api/chat", {"id": pid, "text": "1 better"})["started"])
        end = time.time() + 90
        while not (job := self.call("/api/status"))["stage"].startswith("Монтую") and job["running"] and time.time() < end:
            time.sleep(.05)
        self.call("/api/chat", {"id": pid, "text": "2 video"})
        j = self.wait()
        self.assertEqual(j["error"], "", j["log"])
        p = self.call("/api/project?id=" + pid)
        self.assertTrue(p["video"] and not p["dirty"])
        self.assertTrue("5000" in " ".join(x["text"] for x in p["shots"]), "у вставленому тексті цифри лишаються")
        self.assertIn("Nearly five thousand people wake up below the flight deck.", json.loads((self.tmp / "video" / "spoken.json").read_text()).values(), "а голос отримує слова")
        self.assertTrue(any("Відео замість фото" in x for x in j["log"]), j["log"])
        self.assertGreater(sum(not x["media"]["photo"] for x in p["shots"]), len(p["shots"]) / 2)
        chat = self.call("/api/chat?id=" + pid)["messages"]
        self.assertFalse([m for m in chat if m.get("state") == "wait"], chat)
        self.assertIn("Врахую під час пошуку, кадри: 1.", chat[1]["text"], chat)
        self.assertIn("Змінено кадри: 2.", chat[3]["text"], chat)
        self.assertEqual(sum("Змінених кадрів для монтажу" in x for x in j["log"]), 2, j["log"])


class Update(unittest.TestCase):
    """Копія програми оновлюється з «Завантажень», а зіпсовані й чужі архіви її не чіпають."""
    PORT = 8762

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.home, self.down = self.tmp / "prog", self.tmp / "down"
        shutil.copytree(ROOT, self.home, ignore=shutil.ignore_patterns(".*", "__pycache__", "tests"))
        self.down.mkdir()
        (self.home / "version.txt").write_text("1700000000\n")
        (self.home / ".venv").mkdir()
        env = {**os.environ, "HOME": str(self.tmp), "VIDEO3D_NO_WINDOW": "1", "VIDEO3D_PORT": str(self.PORT), "VIDEO3D_HOME": str(self.tmp / "video"), "VIDEO3D_DOWNLOADS": str(self.down)}
        self.app = subprocess.Popen([sys.executable, "app.py"], cwd=self.home, env=env, stdout=subprocess.DEVNULL)
        for _ in range(50):
            try:
                self.call()
                break
            except urllib.error.URLError:
                time.sleep(.2)

    def tearDown(self):
        self.app.kill()
        self.app.wait()

    def call(self, data=None, path="/api/update"):
        try:
            with urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{self.PORT}{path}", data), timeout=60) as f:
                return json.loads(f.read())
        except urllib.error.HTTPError as e:
            return json.loads(e.read())

    def pack(self, name, version, change=None, folder=False):
        d = self.tmp / "make" / "Rozriz"
        shutil.rmtree(d, ignore_errors=True)
        shutil.copytree(ROOT, d, ignore=shutil.ignore_patterns(".*", "__pycache__", "tests"))
        (d / "version.txt").write_text(f"{version}\n")
        for k, v in (change or {}).items():
            (d / k).write_text(v)
        if folder:
            return shutil.move(d, self.down / name)
        with zipfile.ZipFile(self.down / name, "w") as z:
            for f in d.rglob("*"):
                z.write(f, f.relative_to(d.parent))
            z.writestr("Rozriz/../../evil.py", "bad")

    def test_update(self):
        self.assertIsNone(self.call()["found"])
        (self.down / "rozriz-photo.zip").write_bytes(b"not a zip")
        self.pack("Rozriz-old.zip", 1600000000)
        self.assertIsNone(self.call()["found"])
        self.assertIn("старіший", self.call((self.down / "Rozriz-old.zip").read_bytes(), "/api/update/file")["error"])
        self.assertIn("error", self.call(b"garbage", "/api/update/file"))
        self.assertIn("error", self.call(b'{"name":"../prog"}'))

        self.pack("Rozriz.zip", 1900000000, {"brain.py": "def broken(:"})
        self.assertEqual(self.call()["found"]["name"], "Rozriz.zip")
        self.assertIn("пошкоджена", self.call(b'{"name":"Rozriz.zip"}')["error"])
        self.assertEqual((self.home / "version.txt").read_text(), "1700000000\n")
        self.assertIsNone(self.app.poll())
        (self.down / "Rozriz.zip").unlink()

        self.pack("Rozriz 2", 1800000000, {"fresh_file.py": "NEW = 1", "style.py": (ROOT / "style.py").read_text() + "\n# NEW\n"}, folder=True)
        self.assertEqual(self.call()["found"], {"name": "Rozriz 2", "version": 1800000000})
        self.assertEqual(self.call(b'{"name":"Rozriz 2"}'), {"version": 1800000000})
        self.assertIn("# NEW", (self.home / "style.py").read_text())
        self.assertNotIn("# NEW", (self.home / ".previous" / "style.py").read_text())
        self.assertTrue((self.home / "fresh_file.py").exists() and (self.home / ".venv").is_dir() and not (self.home / ".update").exists())
        self.assertTrue(os.access(self.home / "Розріз.command", os.X_OK))
        self.assertFalse(list(self.tmp.rglob("evil.py")))
        self.app.wait(timeout=15)  # сама закривається, щоб відкрилася нова

    def test_restart(self):
        """Стара не закривається, open мовчки нічого не робить: нова програма все одно має запуститися, і лише одна."""
        bins, log = self.tmp / "bin", self.tmp / "log"
        bins.mkdir()
        (self.home / ".venv" / "bin").mkdir()
        (self.home / ".venv" / "bin" / "python").write_text(f"#!/bin/bash\n[ \"$1\" = -c ] && exit\necho direct >> '{log}'\ntouch .started\n")
        (self.home / ".venv" / "bin" / "python").chmod(0o755)
        shutil.copy(self.home / "requirements.txt", self.home / ".venv" / "requirements.installed")

        def go(opens, pid):
            log.write_text("")
            (bins / "open").write_text(f"#!/bin/bash\necho \"open $*\" >> '{log}'\n{opens}\n")
            (bins / "open").chmod(0o755)
            subprocess.run(["/bin/bash", "static/restart.sh", str(pid), "/x/R.app"], cwd=self.home, timeout=30, stdout=subprocess.DEVNULL,
                           env={**os.environ, "PATH": f"{bins}:{os.environ['PATH']}", "RESTART_PAUSE": ".05"})
            return log.read_text().split("\n")[:-1]
        stuck = subprocess.Popen(["sleep", "60"])
        threading.Timer(.1, stuck.wait).start()
        self.assertEqual(go("touch .started", stuck.pid), ["open -n /x/R.app"])
        self.assertEqual(stuck.returncode, -9)
        self.assertEqual(go("exit 0", stuck.pid), ["open -n /x/R.app", "direct"])
        self.assertEqual(go("exit 1", stuck.pid), ["open -n /x/R.app", "direct"])
        (self.home / "requirements.txt").write_text("new")
        self.assertEqual(go("exit 0", stuck.pid), ["open Розріз.command"])
        self.assertTrue((self.home / ".started").exists() is False)


class Kit(unittest.TestCase):
    def render(self, scene, lines=5):
        d = Path(tempfile.mkdtemp())
        (d / "scene.js").write_text(scene)
        (d / "timeline.json").write_text(json.dumps({"width": 1920, "height": 1080, "duration": lines * 4 + 1, "lines": [{"start": .3 + i * 4} for i in range(lines)], "captions": []}))
        subprocess.run([sys.executable, str(ROOT / "render.py"), "check", str(d)], check=True)
        return json.loads((d / "check.json").read_text())

    def test_example_is_clean(self):
        r = self.render((ROOT / "kit" / "example.js").read_text())
        self.assertEqual((r["error"], r["issues"]), (None, []))

    def test_every_part_builds(self):
        r = self.render("""export default function create(K) {
          const { root } = K, parts = {}; let x = 0; const at = () => [x += 3, 1.5, 0], put = (n, o) => { parts[n] = o; };
          put('cone', K.cone(root, 1, 2, 'copper', at(), { axis: 'x' })); put('sphere', K.sphere(root, 1, 'glass', at())); put('torus', K.torus(root, 1, .2, 'gold', at(), { arc: .7 }));
          put('pipe', K.pipe(root, 1, .7, 2, 'iron', at(), { arc: .75 })); put('lathe', K.lathe(root, [[0, -1], [1, 0], [.3, 1]], 'white', at()));
          put('disc', K.disc(root, 1, .3, 'dark', at(), { holes: [{ x: .4, y: 0, r: .2 }] })); put('gear', K.gear(root, 1, .3, 'brass', at(), { holes: 5 }));
          put('tube', K.tube(root, [[0, 0, 2], [1, 1, 2], [2, 0, 2]], .1, 'rubber')); put('dial', K.dial(root, 1, at())); put('sign', K.sign(root, 'Привіт', {}, at()));
          put('tree', K.tree(root, at())); put('house', K.building(root, [2, 3, 2], at())); put('arrow', K.arrow(root, [0, 0, 3], [1, 1, 3]));
          for (const pose of ['stand', 'handsup', 'point', 'reach', 'sit']) put(pose, K.person(root, 'blue', at(), { pose, hat: 'helmet' }));
          const flow = K.flow(root, [[0, 0, 4], [3, 2, 4], [6, 0, 4]]), sea = K.sea(root, [20, 20], [0, -1, 0]), fx = ['smoke', 'steam', 'sparks', 'rain', 'snow', 'bubbles'].map(k => K.particles(root, k, [0, 2, 0])); K.lamp(root, [0, 4, 2]);
          return { parts, vars: { k: 0 }, apply(v, t) { flow.set(t, 1); sea.set(t); fx.forEach(f => f.set(t, v.k)); parts.gear.rotation.z = t; },
            shots: ['studio', 'night', 'day', 'paper', 'warm'].map((look, i) => ({ look, view: { on: Object.keys(parts), dir: [i - 2, .5, 2] }, set: { k: 1 }, glide: true, ghost: ['pipe'], hide: ['tree'] })) }; }""")
        self.assertEqual((r["error"], r["issues"]), (None, []))

    def test_problems_are_found(self):
        head = "export default function create(K) { const a = K.box(K.root, [1, 1, 1], 'red', [0, 0, 0]), wall = K.box(K.root, [4, 4, .2], 'stone', [0, 0, 2]); return { parts: { a, wall }, shots: ["
        self.assertIn("не видно", " ".join(self.render(head + "{ view: { on: ['a'], fill: .3 }, glow: ['a'] }] }; }", 1)["issues"]))
        self.assertIn("потрібно рівно 2", self.render(head + "{ view: {} }] }; }", 2)["error"])
        self.assertIn("fetch", self.render(head + "{ view: {} }], apply() { fetchNothing(); } }; }", 1)["error"])

    def test_silent_archive(self):
        """Якщо сайти з фото не відповідають, програма зупиняється, а не збирає порожнє відео."""
        import media
        busy = lambda *a: b'{"error": {"code": "cirrussearch-too-busy-error"}}'
        old, media.http, media.PAUSE = (media.http, media.PAUSE), busy, 0
        try:
            with self.assertRaises(media.MediaError):
                media.search(["aircraft carrier"], False, {}, lambda t: None, lambda: False)
        finally:
            media.http, media.PAUSE = old
            media._busy[0] = 0
            media._rest.clear()

    def test_german_sentences(self):
        from studio import split_sentences
        self.assertEqual(split_sentences("Am 7. Dezember 1941 sank sie. Das Schiff wog ca. 32.600 Tonnen, z. B. mehr als andere. Der 2. Weltkrieg begann. Es waren nur 12. Dann kam Dr. Müller. Wilhelm II. war dort."),
                         ["Am 7. Dezember 1941 sank sie.", "Das Schiff wog ca. 32.600 Tonnen, z. B. mehr als andere.", "Der 2. Weltkrieg begann.", "Es waren nur 12.", "Dann kam Dr. Müller.", "Wilhelm II. war dort."])

    def test_pace(self):
        """Темп голосу запам'ятовується, і наступний сценарій має потрібну довжину."""
        import docstudio
        import studio
        import style
        old, home = dict(style.PACE), studio.VIDEO_DIR
        with tempfile.TemporaryDirectory() as tmp:
            studio.VIDEO_DIR = Path(tmp)
            try:
                docstudio.DocMixin().learn_pace("de", 2218, 1388)
                style.PACE["de"] = 9
                docstudio.DocMixin.load_pace()
                self.assertEqual(style.pace("de"), 1.6)
            finally:
                studio.VIDEO_DIR = home
                style.PACE.clear()
                style.PACE.update(old)

    def test_cut_scenes(self):
        from docstudio import cut_scenes
        for n in range(1, 60):
            shots = [{"length": 3 + k % 5, "text": "x." if k % 3 else "x,"} for k in range(n)]
            cuts = cut_scenes(shots)
            self.assertEqual([k for a, b in cuts for k in range(a, b + 1)], list(range(n)))
            self.assertTrue(all(sum(s["length"] for s in shots[a:b + 1]) <= 60 for a, b in cuts))
            self.assertTrue(len(cuts) == 1 or min(sum(s["length"] for s in shots[a:b + 1]) for a, b in cuts) > 8, cuts)

    def test_contact(self):
        """Контакт бачить лише Wikimedia; сміття в заголовок не потрапляє."""
        import media
        seen, old = [], media.urllib.request.urlopen

        class Page:
            __enter__ = lambda s: s
            __exit__ = lambda s, *a: None
            read = lambda s: b""

        def urlopen(r, timeout):
            seen.append(r.get_header("User-agent"))
            return Page()
        media.urllib.request.urlopen = urlopen
        try:
            self.assertEqual(media.set_contact("x)\r\nEvil: 1"), "")
            media.set_contact("https://www.youtube.com/@Channel1")
            media.http(media.COMMONS + "/f/1.jpg")
            media.http("https://pixabay.com/api/")
            self.assertIn("@Channel1", seen[0])
            self.assertNotIn("Channel1", seen[1])
        finally:
            media.urllib.request.urlopen = old
            media.set_contact("")

    def test_news_captions(self):
        """Повний текст унизу: жодне слово не губиться, частини короткі, коротке речення лишається цілим."""
        from studio import news_captions
        text = "Die Staatsanwaltschaft in Lublin schließt einen Marschflugkörper vom Typ Ch-101 aus und untersucht nun mögliche Spuren einer Explosion in der Umgebung des Dorfes. Verletzt wurde niemand."
        words = [{"w": w, "s": i * .4, "e": i * .4 + .2} for i, w in enumerate(text.split())]
        got = [" ".join(w["w"] for w in g) for g in news_captions(words)]
        self.assertEqual(" ".join(got), text)
        self.assertTrue(all(12 < len(x) <= 90 for x in got) and got[-1] == "Verletzt wurde niemand.", got)

    def test_silent_site(self):
        """Сайт прийняв з'єднання й замовк: ffmpeg зупиняється за часом або кнопкою, а не чекає вічно."""
        import socket
        import studio
        with socket.create_server(("127.0.0.1", 0)) as quiet:
            url = f"http://127.0.0.1:{quiet.getsockname()[1]}/f.mp4"
            for limit in ({"timeout": 1}, {"stopped": lambda: True}):
                start = time.time()
                with self.assertRaises(studio.VideoError):
                    studio.ffmpeg("-i", url, "-frames:v", 1, "-f", "null", "-", **limit)
                self.assertLess(time.time() - start, 5)

    def test_slow_source(self):
        """Одне джерело, що гальмує, не зупиняє пошук: його пропускаємо, решта працює."""
        import media
        asked, logs = [], []

        def http(url, *a):
            asked.append(url)
            if "wikimedia" in url:
                raise urllib.error.HTTPError(url, 429, "slow", {}, None)
            if "archive.org" in url:
                return b'{"response": {"docs": []}}'
            return json.dumps({"hits": [{"id": len(asked), "webformatURL": "t", "largeImageURL": "u", "videos": {"m": {"url": "u", "width": 9, "height": 9, "thumbnail": "t"}}}]}).encode()
        old, media.http = media.http, http
        try:
            for _ in range(3):
                self.assertTrue(media.search(["sea"], False, {"pixabay_key": "x"}, logs.append, lambda: False))
            self.assertEqual((sum("wikimedia" in u for u in asked), len(logs)), (1, 1))
        finally:
            media.http = old
            media._rest.clear()
            media._memo.clear()

    def test_categories(self):
        """Пошук перевантажений: фото беруться з категорії судна, а не вченого; CC BY-SA лише з дозволу."""
        import media
        asked = []

        def file(i, name, lic):
            return {"pageid": i, "title": f"File:{name}.jpg", "imageinfo": [{"width": 1500, "height": 1000, "mime": "image/jpeg", "thumburl": "https://x/1920px-a.jpg", "extmetadata": {"LicenseShortName": {"value": lic}}}]}

        def http(url, *a):
            asked.append(url)
            if "advancedsearch" in url:
                return b'{"response": {"docs": []}}'
            if "generator=search" in url:
                return b'{"error": {"code": "cirrussearch-too-busy-error"}}'
            if "allcategories" in url:
                names = ["Otto Hahn (painter)", "Otto Hahn (ship, 1968)"] if "acprefix=Otto+Hahn&" in url else []
                return json.dumps({"query": {"allcategories": [{"*": n} for n in names]}}).encode()
            assert "ship" in url, url
            return json.dumps({"query": {"pages": {"1": file(1, "At sea", "CC BY 3.0"), "2": file(2, "Bow", "CC BY-SA 3.0 de")}}}).encode()
        old, media.http, media.PAUSE = (media.http, media.PAUSE), http, 0
        try:
            find = lambda keys: [x["name"] for x in media.search(["Otto Hahn nuclear ship"], False, keys, lambda t: None, lambda: False)]
            self.assertEqual(find({}), ["At sea"])
            self.assertEqual(sorted(find({"by_sa": "1"})), ["At sea", "Bow"])
            self.assertEqual(sum("generator=search" in u for u in asked), 1, "перевантажений пошук більше не чіпаємо")
        finally:
            media.http, media.PAUSE = old
            media._busy[0] = 0
            media._rest.clear()
            media._memo.clear()

    def test_spoken_numbers(self):
        """Числа, які Whisper записав цифрами, не є помилкою вимови; чужий текст і далі помітний."""
        from tts_worker import align
        score = lambda text, heard: align(text, [(w, i * .3, i * .3 + .3) for i, w in enumerate(heard.split())], 3)[1]
        self.assertGreater(score("Am zwölften Februar neunzehnhundertzweiundvierzig verlässt sie Bermuda.", "Am 12. Februar 1942 verlässt sie Bermuda."), .95)
        self.assertGreater(score("Kaliber: zweihundertdrei Millimeter.", "Kaliber 203 mm."), .95)
        self.assertLess(score("Er findet niemanden.", "2023"), .5)
        self.assertLess(score("Der Turm dreht 1922 die Rohre zur Seite.", "Der 5 Hund bellt."), .5)

    def test_pick_runs(self):
        from docstudio import pick_runs
        run = lambda a, b: {"from": a, "to": b}
        self.assertEqual(pick_runs([run(0, 5)], [5] * 10, 25), [(1, 5)])
        self.assertEqual(pick_runs([run(4, 30), run(2, 6)], [4] * 20, 100), [(2, 6)], "накладання відкидаються")
        self.assertEqual(pick_runs([run(1, 39)], [5] * 40, 100), [(1, 12)], "сцена не довша за хвилину")
        self.assertEqual(pick_runs([run(1, 5), run(8, 12)], [5] * 20, 25), [(1, 5)])

    def test_chapters(self):
        from docstudio import parse_chapters, split_shots
        from studio import split_sentences
        c = parse_chapters("# One\nFirst here. Second here.\n\n# Two\nThird.", split_sentences)
        self.assertEqual([(x["title"], len(x["sentences"])) for x in c], [("One", 2), ("Two", 1)])
        long = parse_chapters("Five words are in here. " * 200, split_sentences)
        self.assertEqual((sum(len(x["sentences"]) for x in long), len(long) > 1), (200, True))
        for n in range(1, 80):
            cuts = split_shots(" ".join(["слово"] * n))
            self.assertTrue(sum(cuts) == n and all(x <= 13 for x in cuts) and (n < 4 or min(cuts) >= 4), cuts)

    def test_sounds(self):
        import numpy as np
        for k in "thunk click ratchet slide whoosh spring hum steam splash alarm chime boom".split():
            a = effect(k, np.random.default_rng(1))
            self.assertTrue(len(a) > 1000 and np.isfinite(a).all() and .05 < np.abs(a).max() < 2.5, k)
        self.assertTrue(ffmpeg_exe())


if __name__ == "__main__":
    unittest.main()
