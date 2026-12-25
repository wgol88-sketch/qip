"""Наскрізний тест: python -m unittest discover tests (потрібні espeak-ng, ffmpeg і браузер)."""
import json
import os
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
from sound import effect  # noqa: E402
from studio import ffmpeg_exe  # noqa: E402

class App(unittest.TestCase):
    PORT = 0

    @classmethod
    def setUpClass(cls):
        if cls is App:
            raise unittest.SkipTest("спільна основа")
        cls.tmp = Path(tempfile.mkdtemp())
        fakes.make_mlx(cls.tmp / "lib")
        env = {**os.environ, "HOME": str(cls.tmp), "PYTHONPATH": f"{cls.tmp / 'lib'}:{ROOT}", "FAKE_STATE": str(cls.tmp / "state"), "VIDEO3D_NO_WINDOW": "1",
               "VIDEO3D_PORT": str(cls.PORT), "VIDEO3D_HOME": str(cls.tmp / "video"), "VIDEO3D_VOICES": str(cls.tmp / "voices"), **fakes.make_claude(cls.tmp), **fakes.make_media(cls.tmp, ffmpeg_exe())}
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
        for _ in range(900):
            j = self.call("/api/status")
            if not j["running"]:
                return j
            time.sleep(.2)
        self.fail("завдання не завершилося: " + j["stage"])

    def probe(self, f, what):
        return subprocess.run(["ffprobe", "-v", "error", "-show_entries", what, "-of", "csv=p=0:nk=1", str(f)], capture_output=True, text=True).stdout.replace(",\n", "\n").split()

class EndToEnd(App):
    PORT = 8766

    def test_topic_to_video(self):
        self.assertEqual(self.call("/api/claude"), {"installed": True, "signed": True})
        self.call("/api/script", {"topic": "Lift", "lang": "en", "format": "how", "seconds": 30})
        j = self.wait()
        self.assertEqual(j["error"], "")
        s = j["result"]
        self.assertEqual(s["script"], "In today's world, lifts hold you up. It was shown in 1854. The platform stayed exactly where it was, high above the crowd.")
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


class Documentary(App):
    PORT = 8767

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
        self.assertEqual([x["title"] for x in s["sources"]], ["Navy"])

        pid = self.call("/api/create", {**s, "text": s["script"], "title": "Doc", "voice": "preset:Ryan", "captions": True, "insert3d": True, "aspect": "16:9"})["id"]
        j = self.wait()
        self.assertEqual(j["error"], "", j["log"])
        d, p = self.tmp / "video" / "projects" / pid, self.call("/api/project?id=" + pid)
        self.assertEqual(self.probe(d / "video.mp4", "stream=codec_name,width,height")[:2], ["h264,1920,1080", "aac"])
        for stream in ("v", "a"):
            n = subprocess.run(["ffprobe", "-v", "error", "-select_streams", stream, "-show_entries", "stream=duration", "-of", "csv=p=0", str(d / "video.mp4")], capture_output=True, text=True).stdout
            self.assertAlmostEqual(float(n.strip(",\n")), p["duration"], delta=.1)
        self.assertEqual(sum(bool(x["insert"]) for x in p["shots"]), 3)
        ids = [x["media"]["id"] for x in p["shots"] if x["media"]]
        self.assertEqual(len(ids), len(set(ids)), "фото не повторюються")
        self.assertFalse(any(i.endswith("3") for i in ids), "CC BY-SA відкинуто")
        self.assertTrue(any(not x["media"]["photo"] for x in p["shots"] if x["media"]))
        about = (d / "description.txt").read_text()
        for part in ("00:00 Part 1", "US Navy (Public domain)", "https://navy.mil/x"):
            self.assertIn(part, about)
        self.assertEqual([x["id"] for x in self.call("/api/projects")], [pid], "3D-вставка не показується окремим відео")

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
        self.call("/api/keys", {"pexels_key": "secret"})
        self.assertEqual((self.call("/api/info")["keys"], oct((self.tmp / "video" / "config.json").stat().st_mode)[-3:]), (["pexels_key"], "600"))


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
                media.search(["ship"], False, {}, lambda t: None, lambda: False)
        finally:
            media.http, media.PAUSE = old

    def test_german_sentences(self):
        from studio import split_sentences
        self.assertEqual(split_sentences("Am 7. Dezember 1941 sank sie. Das Schiff wog ca. 32.600 Tonnen, z. B. mehr als andere. Der 2. Weltkrieg begann. Es waren nur 12. Dann kam Dr. Müller. Wilhelm II. war dort."),
                         ["Am 7. Dezember 1941 sank sie.", "Das Schiff wog ca. 32.600 Tonnen, z. B. mehr als andere.", "Der 2. Weltkrieg begann.", "Es waren nur 12.", "Dann kam Dr. Müller.", "Wilhelm II. war dort."])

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
