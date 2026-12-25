"""Наскрізний тест: python -m unittest discover tests (потрібні espeak-ng і ffmpeg)."""
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import fakes  # noqa: E402
from script_writer import numbers, robotic  # noqa: E402
from tts_worker import align  # noqa: E402
from video_studio import caption_groups, ffmpeg_exe, keywords, pick_file, split_hints, split_scenes, split_sentences  # noqa: E402

TEXT = ("Northfield, Minnesota, 1876. The robbers order a clerk to open the safe, but he quietly says that he cannot do it, "
        "because it is on a time lock. Dr. Smith wasn't there! And the safe was open the whole time.")


class Units(unittest.TestCase):
    def test_sentences(self):
        self.assertEqual(split_sentences(TEXT)[2], "Dr. Smith wasn't there!")
        self.assertEqual(len(split_sentences("Це речення. А це друге? Їхнє третє!")), 3)
        self.assertEqual(split_sentences("¿Qué es? ¡Es 3.5 metros!"), ["¿Qué es?", "¡Es 3.5 metros!"])
        self.assertEqual(split_sentences(" ... "), [])

    def test_hints_and_keywords(self):
        self.assertEqual(split_hints("**Він** мовчав. [bank vault; old safe] Далі тиша. Кінець! [Відео: night street]. Все"),
                         [("Він мовчав.", ["bank vault", "old safe"]), ("Далі тиша.", ["night street"]), ("Кінець!", ["night street"]), ("Все", [])])
        self.assertEqual(split_hints("Без дужок. Зовсім."), [("Без дужок.", []), ("Зовсім.", [])])
        self.assertEqual(keywords("They robbed the bank in Northfield quickly"), ["robbed Northfield quickly", "Northfield quickly", "Northfield"])
        self.assertEqual(keywords("Так."), ["Так."])

    def test_scenes_keep_every_word(self):
        for n in range(1, 80):
            cuts = split_scenes(" ".join(["слово"] * n))
            self.assertEqual(sum(cuts), n)
            self.assertTrue(all(c <= 13 for c in cuts) and (n < 4 or min(cuts) >= 4), cuts)

    def test_align_missing_words(self):
        words, score = align("One two, three four", [(" one", 0, .4), ("four", 1.5, 2)], 2)
        self.assertEqual([w["w"] for w in words], ["One", "two,", "three", "four"])
        self.assertTrue(.4 <= words[1]["s"] <= words[2]["s"] <= 1.5)
        self.assertLess(score, .8)
        self.assertEqual(len(align("a b", [], 1)[0]), 2)

    def test_captions_and_files(self):
        words = [{"w": w, "s": i, "e": i + 1} for i, w in enumerate("a b c d e, f".split())]
        self.assertEqual([len(g) for g in caption_groups(words)], [4, 1, 1])
        self.assertEqual(pick_file([(540, 960, "s"), (1080, 1920, "m"), (2160, 3840, "l")], 1080, 1920)[2], "m")
        self.assertEqual(pick_file([(540, 960, "s"), (720, 1280, "m")], 1080, 1920)[2], "m")


    def test_humanizer_rules(self):
        self.assertTrue(any("штамп" in i for i in robotic("In today’s fast-paced world, we delve into safes.", "en")))
        self.assertTrue(any("однакової" in i for i in robotic("One two three four. " * 8, "en")))
        self.assertTrue(any("розмітка" in i for i in robotic("**Hook** go.", "en")))
        self.assertEqual(robotic("The clerk lied. The safe behind him was open the whole time, and nobody checked.", "en"), [])
        self.assertEqual(numbers("In 1876, 57,000 tons and 2.5 m"), {"1876", "57000", "2.5"})
        self.assertFalse(numbers("57 000 тонн") - numbers("57,000 tons"))


class EndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        (cls.tmp / "web").mkdir()
        fakes.make_mlx(cls.tmp / "lib")
        fake = fakes.serve(str(cls.tmp / "web"), ffmpeg_exe())
        env = {**os.environ, "HOME": str(cls.tmp), "PYTHONPATH": f"{cls.tmp / 'lib'}:{ROOT}", "FAKE_STATE": str(cls.tmp / "state"),
               "FOTOSTUDIO_API_ROOT": fake + "/v1beta", "FOTOSTUDIO_PEXELS_ROOT": fake, "FOTOSTUDIO_PIXABAY_ROOT": fake, "FOTOSTUDIO_COMMONS_ROOT": fake, "FOTOSTUDIO_OPENVERSE_ROOT": fake,
               "FOTOSTUDIO_NO_WINDOW": "1", "FOTOSTUDIO_PORT": "8765", "FOTOSTUDIO_VIDEO": str(cls.tmp / "video")}
        for k in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
            env.pop(k, None)
        cls.app = subprocess.Popen([sys.executable, str(ROOT / "app.py")], env=env, stdout=subprocess.DEVNULL)
        for _ in range(50):
            try:
                cls.call("/api/info")
                break
            except urllib.error.URLError:
                time.sleep(.1)

    @classmethod
    def tearDownClass(cls):
        cls.app.terminate()
        cls.app.wait()

    @staticmethod
    def call(path, body=None, headers=None):
        data = body if isinstance(body, bytes) or body is None else json.dumps(body).encode()
        req = urllib.request.Request("http://127.0.0.1:8765" + path, data=data, headers=headers or {})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                raw = r.read()
                return json.loads(raw) if "json" in r.headers["Content-Type"] else (r.status, raw)
        except urllib.error.HTTPError as e:
            return json.loads(e.read())

    def wait(self, ok=True):
        for _ in range(600):
            j = self.call("/api/video/status")
            if not j["running"]:
                self.assertEqual(bool(j["error"]), not ok, j)
                return j
            time.sleep(.2)
        self.fail("завдання зависло")

    def test_without_stock_keys(self):
        """Без ключів і без квоти на картинки кожна сцена все одно отримує кадр."""
        self.call("/api/settings", {"api_key": "G", "pexels_key": "", "pixabay_key": ""})
        fakes.Fake.no_images = True
        try:
            pid = self.call("/api/video/create", {"text": TEXT, "lang": "en", "voice": "preset:Ryan"})["id"]
            self.wait()
        finally:
            fakes.Fake.no_images = False
        p = self.call(f"/api/video/project?id={pid}")
        self.assertTrue(p["video"])
        media = [s.get("media") for s in p["scenes"]]
        self.assertTrue(all(media), media)
        self.assertEqual((media[0]["type"], media[0]["source"]), ("video", "Wikimedia Commons"))
        self.assertFalse(any("bad" in m["id"] for m in media), "зіпсований файл пропущено")
        self.assertTrue(any("Pixabay" in w for w in p["warnings"]))
        self.call("/api/video/scene", {"id": pid, "scene": 0, "action": "search", "query": "bank"})
        self.wait()
        sources = {o["source"] for o in self.call(f"/api/video/project?id={pid}")["scenes"][0]["options"]}
        self.assertEqual(sources, {"Wikimedia Commons", "Openverse"})
        self.call("/api/settings", {"api_key": ""})

    def test_without_any_keys(self):
        self.call("/api/settings", {"api_key": "", "pexels_key": "", "pixabay_key": ""})
        before = len(fakes.Fake.calls)
        text = "The clerk never touched the lock. [bank vault; old safe] Nobody checked the door."
        pid = self.call("/api/video/create", {"text": text, "lang": "en", "voice": "preset:Ryan"})["id"]
        self.wait()
        p = self.call(f"/api/video/project?id={pid}")
        self.assertTrue(p["video"] and all(s.get("media") for s in p["scenes"]))
        self.assertEqual((p["text"], p["source"]), ("The clerk never touched the lock. Nobody checked the door.", text))
        self.assertEqual(p["scenes"][0]["queries"], ["bank vault", "old safe"])
        self.assertFalse([c for c in fakes.Fake.calls[before:] if "v1beta" in c], "Gemini не викликано")

    def test_whole_flow(self):
        self.assertIn("Gemini", self.call("/api/video/script", {"topic": "x"})["error"])
        self.call("/api/settings", {"api_key": "G", "pexels_key": "PX", "pixabay_key": "PB"})
        self.call("/api/settings", {"api_key": "G2"})
        self.assertTrue(self.call("/api/video/info")["has_pexels"], "ключі не стирають один одного")
        self.call("/api/video/script", {"topic": "Northfield", "lang": "en", "format": "story", "seconds": 60})
        s = self.wait()["result"]
        self.assertEqual(s["script"], "In today's world, safes matter. The raid was in 1876. Nobody tried the door.")
        self.assertEqual((len(s["sources"]), len(s["titles"]), len(s["style_left"]), len(s["checks"])), (1, 3, 1, 1))
        self.assertEqual(self.call("/api/video/script")["script"]["script"], s["script"])
        music = self.call("/api/video/upload?name=m.mp3", (self.tmp / "web/m.mp3").read_bytes())["file"]
        pid = self.call("/api/video/create", {"text": TEXT, "lang": "en", "voice": "preset:Ryan", "music": music,
                                              "image_model": "gemini-3.1-flash-image", "title": "Bluff", "sources": s["sources"]})["id"]
        job = self.wait()
        self.assertTrue(any("пробую ще раз" in l for l in job["log"]), "невдалу озвучку переозвучено")
        p = self.call(f"/api/video/project?id={pid}")
        self.assertEqual(" ".join(s["text"] for s in p["scenes"]), TEXT)
        self.assertEqual(p["scenes"][1]["media"]["type"], "image")
        self.assertEqual(p["scenes"][0]["media"]["type"], "video")
        self.assertEqual((p["title"], p["scenes"][2]["media"]["id"]), ("Bluff", "commons-2"), "лише вільна ліцензія")
        clips = [s["media"]["id"] for s in p["scenes"] if s["media"]["type"] == "video"]
        self.assertEqual(len(clips), len(set(clips)), "кліпи не повторюються")
        d = self.tmp / "video/projects" / pid
        info = subprocess.run([ffmpeg_exe(), "-i", str(d / "video.mp4")], capture_output=True, text=True).stderr
        self.assertIn("1080x1920", info)
        h, m, s = re.search(r"Duration: (\d+):(\d+):([\d.]+)", info).groups()
        self.assertAlmostEqual(int(m) * 60 + float(s), p["duration"], delta=.1)
        self.assertIn("Northfield,", (d / "subtitles.srt").read_text())
        credits = (d / "credits.txt").read_text()
        for part in ("Ann", "Jet Lowe (Public domain)", "https://occ.gov/x"):
            self.assertIn(part, credits)
        status, part = self.call(f"/api/video/file?id={pid}&name=video.mp4", headers={"Range": "bytes=10-19"})
        self.assertEqual((status, len(part)), (206, 10))
        self.assertIn("error", self.call(f"/api/video/file?id={pid}&name=project.json"))
        self.assertIn("error", self.call("/api/video/project?id=../../x"))

        clip = [o["id"] for o in p["scenes"][0]["options"] if "bad" not in o["id"]][-1]
        self.call("/api/video/scene", {"id": pid, "scene": 0, "action": "clip", "clip": clip})
        self.wait()
        self.call("/api/video/scene", {"id": pid, "scene": 2, "action": "image", "prompt": "a vault"})
        self.wait()
        self.call("/api/video/build", {"id": pid, "captions": False})
        self.wait()
        p = self.call(f"/api/video/project?id={pid}")
        self.assertEqual((p["scenes"][0]["media"]["id"], p["scenes"][2]["media"]["type"]), (clip, "image"))

        self.call("/api/video/voice/design", {"description": "calm man", "lang": "en"})
        self.wait()
        v = self.call("/api/video/voice/keep", {"name": "Канал", "lang": "en"})["voice"]
        pid = self.call("/api/video/create", {"text": "One short line.", "aspect": "16:9", "voice": v["id"]})["id"]
        self.wait()
        self.assertTrue(self.call(f"/api/video/project?id={pid}")["video"])
        self.assertIn("українську", (self.call("/api/video/create", {"text": "Так.", "lang": "uk", "voice": v["id"]}), self.wait(ok=False))[1]["error"])


if __name__ == "__main__":
    unittest.main()
