"""Пробна хвилина: голос -> часова шкала -> кадри -> звук -> MP4.
python build.py sheet|frame СЕК|video   (потрібні PSY_WORK, ffmpeg, браузер)"""
import base64, http.server, io, json, os, subprocess, sys, threading, wave
from functools import partial
from pathlib import Path
import numpy as np

HERE, WORK, FPS = Path(__file__).resolve().parent, Path(os.environ["PSY_WORK"]), 30
KIT = HERE.parent / "kit"
LEAD, GAP = .25, .2
WAIT = {5, 6}  # кадри зі стоків рендеряться, коли фото вже завантажено


def voice():
    lines, t, chunks, out = json.loads((HERE / "lines.json").read_text()), LEAD, [], []
    rate = 48000
    chunks.append(np.zeros(int(LEAD * rate)))
    for i, s in enumerate(lines):
        w = wave.open(str(WORK / "voice" / f"{i:02}.wav"))
        a = np.frombuffer(w.readframes(w.getnframes()), np.int16) / 32768
        z = np.where(abs(a) > .008)[0]
        a = a[max(0, z[0] - 300):z[-1] + 900]
        a = np.interp(np.arange(0, len(a), w.getframerate() / rate), np.arange(len(a)), a)
        gap = np.zeros(int({3: .55, 7: .5, 8: .45, 16: 1.6}.get(i, GAP) * rate))
        out.append({"text": s, "start": round(t, 3), "end": round(t + len(a) / rate, 3)})
        chunks += [a * .85 / abs(a).max(), gap]
        t += (len(a) + len(gap)) / rate
    return out, np.concatenate(chunks), round(t, 3), rate


class Files(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        n = self.path.lstrip("/")
        root = WORK if n.startswith("media/") else HERE if n == "film.js" else KIT
        f = (root / n).resolve()
        ok = f.is_file() and root.resolve() in f.parents
        self.send_response(200 if ok else 404)
        self.send_header("Content-Type", {".html": "text/html", ".js": "text/javascript", ".woff2": "font/woff2"}.get(f.suffix, "image/jpeg"))
        self.end_headers()
        if ok: self.wfile.write(f.read_bytes())


class Stage:
    def __init__(self, w=1920, h=1080):
        from playwright.sync_api import sync_playwright
        lines, _, dur, _ = voice()
        tl = dict(width=w, height=h, lines=lines, duration=dur, feto=len(list((WORK / "media/feto").glob("*.jpg"))), media=json.loads((WORK / "media/media.json").read_text()))
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Files)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.p = sync_playwright().start()
        self.b = self.p.chromium.launch(args=["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"], executable_path=os.environ.get("PSY_BROWSER") or None)
        self.page = self.b.new_page()
        self.page.on("pageerror", lambda e: print("JS:", e))
        self.page.goto(f"http://127.0.0.1:{srv.server_address[1]}/stage.html")
        self.page.wait_for_function("() => !!window.boot")
        self.page.evaluate("tl => window.boot('/film.js', tl)", tl)
        self.lines, self.dur = lines, dur

    def shot(self, t):
        return base64.b64decode(self.page.evaluate("t => window.renderAt(t)", t).split(",")[1])


def sheet(which=None):
    from PIL import Image
    s, ims = Stage(640, 360), []
    for i, l in enumerate(s.lines):
        if which and i not in which: continue
        a, b = l["start"] if i else 0, s.lines[i + 1]["start"] if i + 1 < len(s.lines) else s.dur
        for p in (.15, .5, .85) if b - a < 6 else (.15, .3, .5, .7, .85, .95):
            ims.append(Image.open(io.BytesIO(s.shot(a + (b - a) * p))))
    out = Image.new("RGB", (1920, -(-len(ims) // 3) * 360))
    for k, im in enumerate(ims): out.paste(im, (k % 3 * 640, k // 3 * 360))
    for n in range(0, out.height, 1440): out.crop((0, n, 1920, min(out.height, n + 1440))).save(WORK / f"sheet{n // 1440}.jpg", quality=85)


def music(dur, rate, lines):
    """Власна легка мелодія та звуки: без чужих записів."""
    n, out, rng = int(dur * rate), np.zeros(int(dur * rate) + 4 * rate), np.random.default_rng(3)
    def put(at, x, g):
        i = int(at * rate)
        if 0 <= i < n: out[i:i + len(x)] += x[:len(out) - i] * g
    def pluck(f, d=.7):
        x = np.arange(int(d * rate)) / rate
        return (np.sin(2 * np.pi * f * x) + .35 * np.sin(2 * np.pi * 4 * f * x) * np.exp(-x * 22) + .15 * np.sin(4 * np.pi * f * x)) * np.exp(-x * 7) * np.minimum(1, x * 400)
    beat, hz = 60 / 104, lambda m: 440 * 2 ** ((m - 69) / 12)
    chords = [(45, 60, 64, 69), (41, 60, 65, 69), (48, 60, 64, 67), (43, 59, 62, 67)]
    quiet = next(l["start"] for l in lines if l["text"].startswith("Pero queda"))
    for k in range(int(dur / beat)):
        t, c = k * beat, chords[k // 4 % 4]
        if lines[3]["start"] - .1 < t < lines[3]["end"] + .3 or quiet - .6 < t < quiet + 1.4: continue  # пауза перед важливим
        if k % 2 == 0: put(t, pluck(hz(c[0]), .9), .16)
        else: put(t, pluck(hz(c[1]), .4) + pluck(hz(c[2]), .4) + pluck(hz(c[3]), .4), .035)
        for h, m in ((0, c[1 + k % 3] + 12), (.5, c[1 + (k * 2 + 1) % 3] + 12)):
            if (k * 7 + int(h * 2)) % 5 != 2: put(t + h * beat, pluck(hz(m), .5), .045)
    x = np.arange(int(.32 * rate)) / rate
    pop = np.sin(2 * np.pi * (300 * x + 900 * x ** 2)) * np.exp(-x * 26)
    w = np.arange(int(.5 * rate)) / rate; z = np.fft.rfft(rng.normal(size=len(w))); fr = np.fft.rfftfreq(len(w), 1 / rate)
    whoosh = np.fft.irfft(z * np.exp(-((fr - 900) / 700) ** 2), len(w)) * np.sin(np.linspace(0, np.pi, len(w))) ** 2; whoosh /= abs(whoosh).max()
    for i, l in enumerate(lines):
        if i: put(l["start"] - .22, whoosh, .12)
    for i, at in ((2, 1.25), (2, 2.15), (3, .15), (4, .5), (4, 2.7), (5, .15), (6, .15), (7, .15), (8, .15), (8, 1.75), (9, .9), (10, .5), (11, .9), (12, .8), (13, 1.9), (14, .4)):
        put(lines[i]["start"] + at, pop, .2)
    for i, share in ((10, .75), (14, .6), (15, .66), (16, .5)):
        a, b = lines[i]["start"], lines[i + 1]["start"] if i + 1 < len(lines) else dur
        put(a + (b - a) * share, pop, .24)
    out = out[:n]; out[-int(1.2 * rate):] *= np.linspace(1, 0, int(1.2 * rate))
    return out


def srt(t): return f"{int(t // 3600):02}:{int(t // 60 % 60):02}:{int(t % 60):02},{int(t * 1000 % 1000):03}"


def video():
    lines, v, dur, rate = voice()
    total = round(dur * FPS)
    assert len(list((WORK / "frames").glob("*.jpg"))) == total, "не всі кадри готові"
    for name, a in (("voice", v), ("music", music(dur, rate, lines))):
        with wave.open(str(WORK / f"{name}.wav"), "wb") as f:
            f.setnchannels(1); f.setsampwidth(2); f.setframerate(rate); f.writeframes((np.clip(a, -1, 1) * 32767).astype(np.int16).tobytes())
    (WORK / "proba.srt").write_text("\n".join(f"{i + 1}\n{srt(l['start'])} --> {srt(l['end'])}\n{l['text']}\n" for i, l in enumerate(lines)))
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-framerate", str(FPS), "-i", WORK / "frames/%05d.jpg", "-i", WORK / "voice.wav", "-i", WORK / "music.wav", "-filter_complex",
                    "[1]asplit[v][k];[2][k]sidechaincompress=threshold=0.05:ratio=2.5:attack=25:release=300[m];[v][m]amix=inputs=2:duration=longest:normalize=0,loudnorm=I=-14:TP=-1.5,aresample=48000[a]",
                    "-map", "0:v", "-map", "[a]", "-t", f"{total / FPS:.3f}", "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", WORK / "proba.mp4"], check=True)


def frames(w, n):
    s = Stage()
    (WORK / "frames").mkdir(exist_ok=True)
    for k in range(w, round(s.dur * FPS), n):
        f = WORK / "frames" / f"{k:05}.jpg"
        i = max(j for j, l in enumerate(s.lines) if j == 0 or k / FPS >= l["start"])
        if i in WAIT and not (WORK / "media" / "ready").exists(): continue
        if not f.exists():
            f.with_suffix(".tmp").write_bytes(s.shot(k / FPS)); f.with_suffix(".tmp").rename(f)


if __name__ == "__main__":
    c = sys.argv[1]
    if c == "sheet": sheet({int(x) for x in sys.argv[2:]} or None)
    if c == "frame": (WORK / "frame.jpg").write_bytes(Stage().shot(float(sys.argv[2])))
    if c == "frames": frames(int(sys.argv[2]), int(sys.argv[3]))
    if c == "video": video()
    os._exit(0)
