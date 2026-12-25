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
from tts_worker import align  # noqa: E402
from video_studio import caption_groups, ffmpeg_exe, pick_file, split_scenes, split_sentences  # noqa: E402

TEXT = ("Northfield, Minnesota, 1876. The robbers order a clerk to open the safe, but he quietly says that he cannot do it, "
        "because it is on a time lock. Dr. Smith wasn't there! And the safe was open the whole time.")


class Units(unittest.TestCase):
    def test_sentences(self):
        self.assertEqual(split_sentences(TEXT)[2], "Dr. Smith wasn't there!")
        self.assertEqual(len(split_sentences("Це речення. А це друге? Їхнє третє!")), 3)
        self.assertEqual(split_sentences("¿Qué es? ¡Es 3.5 metros!"), ["¿Qué es?", "¡Es 3.5 metros!"])
        self.assertEqual(split_sentences(" ... "), [])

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


class EndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        (cls.tmp / "web").mkdir()
        fakes.make_mlx(cls.tmp / "lib")
        fake = fakes.serve(str(cls.tmp / "web"), ffmpeg_exe())
        env = {**os.environ, "HOME": str(cls.tmp), "PYTHONPATH": f"{cls.tmp / 'lib'}:{ROOT}", "FAKE_STATE": str(cls.tmp / "state"),
               "FOTOSTUDIO_API_ROOT": fake + "/v1beta", "FOTOSTUDIO_PEXELS_ROOT": fake, "FOTOSTUDIO_PIXABAY_ROOT": fake,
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

    def test_whole_flow(self):
        self.assertIn("Gemini", self.call("/api/video/create", {"text": TEXT})["error"])
        self.call("/api/settings", {"api_key": "G", "pexels_key": "PX", "pixabay_key": "PB"})
        self.call("/api/settings", {"api_key": "G2"})
        self.assertTrue(self.call("/api/video/info")["has_pexels"], "ключі не стирають один одного")
        music = self.call("/api/video/upload?name=m.mp3", (self.tmp / "web/m.mp3").read_bytes())["file"]
        pid = self.call("/api/video/create", {"text": TEXT, "lang": "en", "voice": "preset:Ryan", "music": music,
                                              "image_model": "gemini-3.1-flash-image"})["id"]
        job = self.wait()
        self.assertTrue(any("пробую ще раз" in l for l in job["log"]), "невдалу озвучку переозвучено")
        p = self.call(f"/api/video/project?id={pid}")
        self.assertEqual(" ".join(s["text"] for s in p["scenes"]), TEXT)
        self.assertEqual(p["scenes"][1]["media"]["type"], "image")
        self.assertEqual(p["scenes"][0]["media"]["type"], "video")
        clips = [s["media"]["id"] for s in p["scenes"] if s["media"]["type"] == "video"]
        self.assertEqual(len(clips), len(set(clips)), "кліпи не повторюються")
        d = self.tmp / "video/projects" / pid
        info = subprocess.run([ffmpeg_exe(), "-i", str(d / "video.mp4")], capture_output=True, text=True).stderr
        self.assertIn("1080x1920", info)
        h, m, s = re.search(r"Duration: (\d+):(\d+):([\d.]+)", info).groups()
        self.assertAlmostEqual(int(m) * 60 + float(s), p["duration"], delta=.1)
        self.assertIn("Northfield,", (d / "subtitles.srt").read_text())
        self.assertIn("Ann", (d / "credits.txt").read_text())
        status, part = self.call(f"/api/video/file?id={pid}&name=video.mp4", headers={"Range": "bytes=10-19"})
        self.assertEqual((status, len(part)), (206, 10))
        self.assertIn("error", self.call(f"/api/video/file?id={pid}&name=project.json"))
        self.assertIn("error", self.call("/api/video/project?id=../../x"))

        clip = p["scenes"][0]["options"][-1]["id"]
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
