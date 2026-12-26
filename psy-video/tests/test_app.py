"""Наскрізний тест: python -m unittest discover tests (потрібні espeak-ng, ffmpeg і браузер)."""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.parse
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
        env = {**os.environ, "HOME": str(cls.tmp), "PYTHONPATH": f"{cls.tmp / 'lib'}:{ROOT}", "FAKE_STATE": str(cls.tmp / "state"), "PSY_NO_WINDOW": "1",
               "PSY_PORT": str(cls.PORT), "PSY_HOME": str(cls.tmp / "video"), "PSY_VOICES": str(cls.tmp / "voices"), **fakes.make_claude(cls.tmp), **fakes.make_media(cls.tmp, ffmpeg_exe())}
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
    PORT = 8865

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
        for body in ({"voices": ["preset:Ryan"], "lang": "uk"}, {"voices": ["../x"], "lang": "de"}):
            with self.assertRaises(urllib.error.HTTPError) as e:
                self.call("/api/voice/sample", body)
            self.assertEqual(e.exception.code, 400)


class Topics(App):
    PORT = 8866

    def test_topics(self):
        """Питання з готовою відповіддю та вигаданим джерелом відпадають."""
        self.assertIsNone(self.call("/api/topics")["found"])
        self.call("/api/topics", {"lang": "es", "notes": "сон"})
        j = self.wait()
        self.assertEqual(j["error"], "", j["log"])
        self.assertEqual([t["question"] for t in j["result"]["topics"]], ["¿Por qué bostezamos?", "¿Por qué soñamos?"])
        self.assertEqual(self.call("/api/topics")["found"], j["result"])
        with self.assertRaises(urllib.error.HTTPError) as e:
            self.call("/api/stop", {}, {"Origin": "https://evil.example"})
        self.assertEqual(e.exception.code, 403)


class TwoLanguages(App):
    PORT = 8867

    def frames(self, f):
        return int(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-count_packets", "-show_entries", "stream=nb_read_packets", "-of", "csv=p=0", str(f)], capture_output=True, text=True).stdout.strip(",\n"))

    def test_topic_to_two_videos(self):
        limit = self.tmp / "state.limit"
        limit.touch()
        ask = {"topic": "¿Por qué bostezamos?", "lang": "es", "format": "why", "seconds": 300}
        self.call("/api/script", ask)
        self.assertIn("Ліміт", self.wait()["error"])
        limit.unlink()
        self.call("/api/script", ask)
        j = self.wait()
        self.assertEqual(j["error"], "", j["log"])
        s, said = j["result"], (self.tmp / "state.claude").read_text().split("\n")
        self.assertEqual((said.count("outline"), said.count("chapter")), (1, 3), "після ліміту продовжує, а не починає спочатку")
        self.assertEqual((s["script"].count("# Part"), s["status"], [x["title"] for x in s["sources"]]), (3, "open", ["Navy"]))

        pid = self.call("/api/create", {**s, "text": s["script"], "title": "Bostezo", "voice": "preset:Ryan", "insert3d": "half", "aspect": "16:9"})["id"]
        j = self.wait()
        self.assertEqual(j["error"], "", j["log"])
        root = self.tmp / "video" / "projects"
        d, p = root / pid, self.call("/api/project?id=" + pid)
        self.assertEqual(self.probe(d / "video.mp4", "stream=codec_name,width,height")[:2], ["h264,1920,1080", "aac"])
        self.assertAlmostEqual(self.frames(d / "video.mp4") / 30, p["duration"], delta=.1)
        self.assertTrue(p["shots"][0]["insert"], "відео відкриває герой")
        self.assertTrue(all(not next(x for x in p["shots"] if x["ch"] == n)["insert"] for n in (1, 2)), "назва розділу лишається на стоках")
        ids = [x["media"]["id"] for x in p["shots"] if x["media"] and not x["weak"]]
        self.assertEqual(len(ids), len(set(ids)), "кадри не повторюються")
        scenes = list(dict.fromkeys(x["insert"] for x in p["shots"] if x["insert"]))
        self.assertIn("a lift that holds you", json.loads((root / scenes[1] / "project.json").read_text())["notes"], "друга сцена знає метафору першої")
        about = (d / "description.txt").read_text()
        for part in ("00:00 Part 1", "Fuentes:", "https://navy.mil/x", "no sustituye"):
            self.assertIn(part, about)
        self.assertEqual([x["id"] for x in self.call("/api/projects")], [pid], "3D-сцена не показується окремим відео")
        self.assertEqual(self.probe(d / "cover.jpg", "stream=width,height"), ["1280,720"])

        # обкладинка перемальовується окремо
        before = (d / "cover.jpg").read_bytes()
        self.call("/api/cover", {"id": pid, "b": "¿otra vez?", "mood": "scared", "look": "violet"})
        self.assertEqual(self.wait()["error"], "")
        self.assertNotEqual((d / "cover.jpg").read_bytes(), before)

        # заміна одного кадру переробляє лише його
        k = next(i for i, x in enumerate(p["shots"]) if x["media"])
        self.call("/api/shot", {"id": pid, "shot": k, "action": "search", "query": "harbor"})
        self.assertEqual(self.wait()["error"], "")
        was = {f.name for f in (d / "segs").iterdir()}
        self.call("/api/shot", {"id": pid, "shot": k, "action": "pick", "option": self.call("/api/project?id=" + pid)["shots"][k]["options"][1]["id"]})
        self.assertEqual(self.wait()["error"], "")
        self.call("/api/resume", {"id": pid})
        self.assertEqual(self.wait()["error"], "")
        self.assertEqual(len({f.name for f in (d / "segs").iterdir()} - was), 1)

        # німецька версія: ті самі кадри, нові слова й голос
        p, said = self.call("/api/project?id=" + pid), (self.tmp / "state.claude").read_text().split("\n")
        new = self.call("/api/translate", {"id": pid, "lang": "de", "voice": "preset:Serena"})["id"]
        j = self.wait()
        self.assertEqual(j["error"], "", j["log"])
        q, now = self.call("/api/project?id=" + new), (self.tmp / "state.claude").read_text().split("\n")
        for step in ("choose", "plan", "build", "review"):
            self.assertEqual(now.count(step), said.count(step), f"переклад не повторює крок {step}")
        self.assertEqual((now.count("head"), now.count("translate"), now.count("localize")), (1, 4, len(scenes)), "невдалий переклад повторено один раз")
        self.assertEqual([(x["media"] or {}).get("id") for x in q["shots"]], [(x["media"] or {}).get("id") for x in p["shots"]])
        self.assertEqual([bool(x["insert"]) for x in q["shots"]], [bool(x["insert"]) for x in p["shots"]])
        self.assertTrue(all(x["text"].startswith("Auf Deutsch") for x in q["shots"]))
        self.assertGreater(q["duration"], p["duration"] + 5)
        self.assertAlmostEqual(self.frames(root / new / "video.mp4") / 30, q["duration"], delta=.1)
        self.assertIn("AUFZUG", (root / q["shots"][0]["insert"] / "scene.js").read_text())
        self.assertIn("LIFT", (root / scenes[0] / "scene.js").read_text(), "оригінал не змінився")
        self.assertIn("Quellen:", (root / new / "description.txt").read_text())
        self.assertEqual((q["title"], q["cover"]["b"], q["cover_ready"]), ("Titel", "gähnst du?", True))

        # правка однієї 3D-сцени та повернення назад
        self.call("/api/change", {"id": scenes[0], "wish": "RED lift", "shot": 1})
        j = self.wait()
        self.assertEqual(j["error"], "", j["log"])
        self.assertIn("'red'", (root / scenes[0] / "scene.js").read_text())
        self.call("/api/undo", {"id": scenes[0]})
        for _ in range(300):
            if self.call("/api/status")["done"] > 2:
                break
            time.sleep(.1)
        self.call("/api/stop", {})
        self.assertIn("Зупинено", self.wait()["error"])
        self.assertNotIn("'red'", (root / scenes[0] / "scene.js").read_text())
        time.sleep(.5)
        self.assertNotIn(str(self.tmp / "video"), subprocess.run(["ps", "-eo", "args"], capture_output=True, text=True).stdout, "після зупинки не лишається процесів")
        for path, code in (("/api/file?id=" + pid + "&name=scene.js", 404), ("/api/file?id=../../x&name=video.mp4", 400)):
            with self.assertRaises(urllib.error.HTTPError) as e:
                self.call(path)
            self.assertEqual(e.exception.code, code)


class List3D(App):
    PORT = 8868

    def test_vertical_list_without_stock(self):
        text = "\n\n".join(f"# ¿Pregunta {i}?\nDOC part {i} opens on the ship at dawn. Nearly 5000 people wake up below the flight deck. Then the steel doors close behind them." for i in (1, 2, 3))
        pid = self.call("/api/create", {"text": text, "title": "Lista", "lang": "es", "format": "list", "voice": "preset:Ryan", "insert3d": "all", "aspect": "9:16", "captions": True})["id"]
        j = self.wait()
        self.assertEqual(j["error"], "", j["log"])
        p, d = self.call("/api/project?id=" + pid), self.tmp / "video" / "projects"
        self.assertTrue(all(x["insert"] and not x["media"] for x in p["shots"]))
        self.assertEqual(fakes.Media.calls, [], "жодного запиту до сайтів зі стоками")
        scenes = list(dict.fromkeys(x["insert"] for x in p["shots"]))
        second = json.loads((d / scenes[1] / "project.json").read_text())
        self.assertIn("«¿Pregunta 2?»", second["notes"])
        self.assertEqual(second["progress"], {"n": 1, "of": 3})
        self.assertEqual(self.probe(d / pid / "video.mp4", "stream=codec_name,width,height")[:2], ["h264,1080,1920", "aac"])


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
          for (const n of K.people) put(n, K.person(root, n, at())); for (const n of K.propNames) put('p_' + n, K.prop(root, n, at()));
          const flow = K.flow(root, [[0, 0, 4], [3, 2, 4], [6, 0, 4]]), sea = K.sea(root, [20, 20], [0, -1, 0]), fx = ['smoke', 'steam', 'sparks', 'rain', 'snow', 'bubbles'].map(k => K.particles(root, k, [0, 2, 0])); K.lamp(root, [0, 4, 2]);
          return { parts, vars: { k: 0 }, apply(v, t) { flow.set(t, 1); sea.set(t); fx.forEach(f => f.set(t, v.k)); parts.gear.rotation.z = t; K.tint(parts.p_heart, '#00ff00', v.k); K.moods.forEach((m, i) => parts[K.people[i % K.people.length]].feel(m, v.k, { walk: t, stride: 1 })); parts.p_battery.set(v.k); parts.p_scales.tilt(v.k); parts.p_cloud.rain(t, v.k); },
            shots: ['coral', 'night', 'cream', 'dark', 'sea'].map((look, i) => ({ look, view: { on: Object.keys(parts), dir: [i - 2, .5, 2] }, set: { k: 1 }, glide: true, ghost: ['pipe'], hide: ['tree'], title: 'A', plate: 'B', big: '7' })) }; }""")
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

    def test_pick_runs(self):
        from docstudio import pick_runs
        run = lambda a, b: {"from": a, "to": b}
        self.assertEqual(pick_runs([run(0, 5)], [5] * 10, 25), [(1, 5)])
        self.assertEqual(pick_runs([run(4, 30), run(2, 6)], [4] * 20, 100), [(2, 6)], "накладання відкидаються")
        self.assertEqual(pick_runs([run(1, 39)], [5] * 40, 100), [(1, 12)], "сцена не довша за хвилину")
        self.assertEqual(pick_runs([run(1, 5), run(8, 12)], [5] * 20, 25), [(1, 5)])

    def test_opening(self):
        from docstudio import pick_runs
        self.assertEqual(pick_runs([{"from": 0, "to": 5}], [5] * 10, 25, first=0), [(0, 4)], "герой може відкривати відео")

    def test_cover_words(self):
        from docstudio import DocMixin
        self.assertEqual(DocMixin.clean_cover({"a": "a", "b": "b", "mood": "'};evil", "look": 5}, "x"), {"a": "a", "b": "b", "mood": "surprised", "look": "coral"})
        self.assertEqual(DocMixin.clean_cover(None, "¿Por qué bostezamos tanto?")["b"], "bostezamos tanto?")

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
        for k in "thunk click ratchet slide whoosh spring hum steam splash alarm chime boom pop heart".split():
            a = effect(k, np.random.default_rng(1))
            self.assertTrue(len(a) > 1000 and np.isfinite(a).all() and .05 < np.abs(a).max() < 2.5, k)
        self.assertTrue(ffmpeg_exe())


if __name__ == "__main__":
    unittest.main()
