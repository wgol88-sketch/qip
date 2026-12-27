"""Рендер у прихованому браузері. Окремі процеси малюють кадри паралельно.

python render.py check  <папка>                       -> check.json, sheet-*.jpg
python render.py frames <папка> <воркер> <воркерів>    -> frames/NNNNN.jpg
python render.py cover  <папка>                       -> cover-N.jpg за списком cover.json
python render.py doc    <папка> <воркер> <воркерів>    -> segs/*.mp4 за списком doc.json
У папці мають бути scene.js і timeline.json.
"""
import re
import base64
import http.server
import io
import json
import os
import shutil
import subprocess
import sys
import threading
from functools import partial
from pathlib import Path
from urllib.parse import unquote

KIT = Path(__file__).resolve().parent / "kit"
FPS = 30
SHEET = 12  # кадрів на одному аркуші для перевірки
TYPES = {".html": "text/html", ".js": "text/javascript", ".woff2": "font/woff2", ".jpg": "image/jpeg"}


class Files(http.server.BaseHTTPRequestHandler):
    """Віддає лише набір деталей і код однієї сцени."""

    def __init__(self, folder, *a):
        self.folder = folder
        super().__init__(*a)

    def log_message(self, *a):
        pass

    def do_GET(self):
        name = unquote(self.path.split("?")[0]).lstrip("/")
        own = name in ("scene.js", "hero.js") or name.startswith(("media/", "segs/", "covers/"))
        f = (self.folder / name if own else KIT / name).resolve()
        ok = f.is_file() and (self.folder.resolve() if own else KIT) in f.parents
        body = f.read_bytes() if ok else b""
        self.send_response(200 if ok else 404)
        self.send_header("Content-Type", TYPES.get(f.suffix, "text/plain") + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def launch(p):
    mac = sys.platform == "darwin"
    args = ["--use-angle=metal", "--enable-gpu"] if mac else [
        "--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"]
    last, own = None, os.environ.get("VIDEO3D_BROWSER")
    if own:
        return p.chromium.launch(args=args, executable_path=own)
    for channel in (["chrome", "chromium"] if mac else [None]):
        try:
            return p.chromium.launch(args=args, **({"channel": channel} if channel else {}))
        except Exception as e:
            last = e
    raise RuntimeError(f"Не вдалося запустити браузер для рендера. Встановіть Google Chrome. ({str(last)[:200]})")


# однакові налаштування для всіх відрізків, інакше їх не склеїти без перекодування
ENCODE = ["-r", str(FPS), "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", "-video_track_timescale", "15360", "-f", "mp4"]


class Page:
    """Сторінка в прихованому браузері, відрізана від інтернету."""

    def __init__(self, folder, name):
        from playwright.sync_api import sync_playwright
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), partial(Files, folder))
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        root = f"http://127.0.0.1:{self.server.server_address[1]}/"
        self.play = sync_playwright().start()
        self.browser = launch(self.play)
        self.page = self.browser.new_page()
        self.page.set_default_timeout(90000)
        # код сцени написав ШІ, тому інтернет для нього закритий
        self.page.route("**/*", lambda r: r.continue_() if r.request.url.startswith((root, "data:", "blob:")) else r.abort())
        self.page.goto(root + name)
        self.page.wait_for_function("() => !!window.boot")

    def close(self):
        self.browser.close()
        self.play.stop()
        self.server.shutdown()


class Stage(Page):
    def __init__(self, folder, scale=1.0):
        folder = Path(folder)
        self.tl = json.loads((folder / "timeline.json").read_text(encoding="utf-8"))
        if scale != 1:
            self.tl["width"], self.tl["height"] = (round(self.tl[k] * scale / 2) * 2 for k in ("width", "height"))
        super().__init__(folder, "stage.html")
        self.page.evaluate("tl => window.boot('/scene.js', tl)", self.tl)

    def frame(self, t, quality=.94):
        return base64.b64decode(self.page.evaluate("([t, q]) => window.renderAt(t, q)", [t, quality]).split(",")[1])


def error_text(e):
    lines = [l.strip() for l in str(e).splitlines() if l.strip()]
    keep = [l for l in lines if "stage.js" not in l and "UtilityScript" not in l and "<anonymous>" not in l]
    return "\n".join(keep[:6])[:900]


def check(folder):
    from PIL import Image, ImageDraw
    folder, out = Path(folder), {"error": None, "issues": [], "sheets": [], "sounds": []}
    for f in folder.glob("sheet-*.jpg"):
        f.unlink()
    stage = None
    try:
        tl = json.loads((folder / "timeline.json").read_text(encoding="utf-8"))
        stage = Stage(folder, 560 / max(tl["width"], tl["height"]))
        lines, cells = tl["lines"], []
        out["sounds"] = stage.page.evaluate("window.sounds")
        for i, line in enumerate(lines):
            end = lines[i + 1]["start"] if i + 1 < len(lines) else tl["duration"]
            start = 0 if i == 0 else line["start"]
            for p in (.12, .5, .88):
                t = start + (end - start) * p
                for issue in stage.page.evaluate("t => window.inspect(t)", t):
                    if issue not in out["issues"]:
                        out["issues"].append(issue)
                cells.append((f"shots[{i}] p={p}", Image.open(io.BytesIO(stage.frame(t, .85)))))
        for i in range(len(lines)):
            cells[i * 3 + 1][1].save(folder / f"still-{i:03}.jpg", quality=85)
        w, h = cells[0][1].size
        cols = 3 if w > h else 6
        for n in range(0, len(cells), SHEET):
            part = cells[n:n + SHEET]
            sheet = Image.new("RGB", (cols * w, -(-len(part) // cols) * (h + 18)), "white")
            for k, (name, im) in enumerate(part):
                x, y = k % cols * w, k // cols * (h + 18)
                sheet.paste(im, (x, y + 18))
                ImageDraw.Draw(sheet).text((x + 4, y + 3), name, fill="black")
            f = folder / f"sheet-{n // SHEET}.jpg"
            sheet.save(f, quality=82)
            out["sheets"].append(f.name)
    except Exception as e:
        out["error"] = error_text(e)
    finally:
        if stage:
            stage.close()
    (folder / "check.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")


def frames(folder, worker, workers):
    folder = Path(folder)
    stage = Stage(folder)
    total = round(stage.tl["duration"] * FPS)
    for n in range(worker, total, workers):
        f = folder / "frames" / f"{n:05}.jpg"
        if not f.exists():
            tmp = f.with_suffix(".tmp")
            tmp.write_bytes(stage.frame(n / FPS))
            os.replace(tmp, f)
    stage.close()


def upright(ffmpeg, src):
    """Чи відео зняте вертикально, як телефоном."""
    said = subprocess.run([ffmpeg, "-hide_banner", "-i", str(src)], capture_output=True, text=True, errors="replace").stderr
    size = re.search(r"Video:.*?[ ,](\d{2,5})x(\d{2,5})", said)
    if not size:
        return False
    w, h = int(size[1]), int(size[2])
    return w > h if re.search(r"rotation of -?(90|270)", said) else h > w


def doc(folder, worker, workers):
    """Кожен кадр документального відео стає окремим відрізком, тому заміна одного фото не перероблює все."""
    folder = Path(folder)
    job = json.loads((folder / "doc.json").read_text(encoding="utf-8"))
    w, h, page = job["width"], job["height"], None
    run = lambda *a: subprocess.run([job["ffmpeg"], "-hide_banner", "-loglevel", "error", "-y", *map(str, a)], check=True, capture_output=True)
    for s in job["shots"][worker::workers]:
        if (folder / "segs" / s["out"]).exists():
            continue
        final, n = folder / "segs" / s["out"], s["frames"]
        part = final.with_suffix(".part")
        grab, src = None, folder / "media" / s["file"] if s.get("file") else None
        try:
            if s["video"]:
                length, need = s.get("duration") or 0, n / FPS
                slow = min(1.6, max(1, need / length)) if length else 1
                at = max(0, min((length - need) * .3, 8)) if length > need else 0
                look = f"setpts={slow:.3f}*PTS,scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,crop={w}:{h},fps={FPS},setsar=1,format=yuv420p"
                if w > h and upright(job["ffmpeg"], src):  # вертикальний ролик показуємо цілком, а не вирізаною смужкою
                    look = (f"setpts={slow:.3f}*PTS,split[a][b];[a]scale={w // 8}:{h // 8}:force_original_aspect_ratio=increase,crop={w // 8}:{h // 8},boxblur=6:2,eq=brightness=-0.12,scale={w}:{h}[bg];"
                            f"[b]scale=-2:{h}:flags=lanczos[fg];[bg][fg]overlay=(W-w)/2:0,fps={FPS},setsar=1,format=yuv420p")
                source = ["-stream_loop", 3, "-ss", f"{at:.2f}", "-i", src]
                if not (s.get("graphic") or s.get("tag") or s.get("chapter") or s.get("captions") or s.get("fade") or s.get("leave") or s.get("brand") or s.get("lower")):
                    run(*source, "-vf", look, "-frames:v", n, *ENCODE, part)
                    os.replace(part, final)
                    continue
                grab = folder / "segs" / f"tmp-{worker}"
                shutil.rmtree(grab, ignore_errors=True)
                grab.mkdir()
                run(*source, "-vf", look, "-frames:v", n, "-q:v", 2, grab / "%05d.jpg")
            if page is None:
                page = Page(folder, "doc.html")
                page.page.evaluate("([w, h]) => window.boot(w, h)", [w, h])
            got = sorted(grab.glob("*.jpg")) if grab else []
            if grab and not got:
                raise RuntimeError(f"Відео {s['file']} не читається.")
            url = lambda k: f"/segs/{grab.name}/{got[min(k, len(got) - 1)].name}"
            page.page.evaluate("s => window.load(s)", {**s, "fps": FPS, "src": url(0) if grab else f"/media/{s['file']}" if src else None})
            pipe = subprocess.Popen([job["ffmpeg"], "-hide_banner", "-loglevel", "error", "-y", "-f", "image2pipe", "-c:v", "mjpeg", "-framerate", str(FPS), "-i", "-",
                                     *ENCODE, str(part)], stdin=subprocess.PIPE)
            for k in range(0, n, 15):
                for data in page.page.evaluate("async jobs => { const r = []; for (const [n, u] of jobs) r.push(await window.frame(n, u)); return r; }",
                                               [[f, url(f) if grab else None] for f in range(k, min(n, k + 15))]):
                    pipe.stdin.write(base64.b64decode(data.split(",")[1]))
            pipe.stdin.close()
            if pipe.wait():
                raise RuntimeError("ffmpeg не зберіг відрізок відео.")
            os.replace(part, final)
        except subprocess.CalledProcessError as e:
            raise RuntimeError(f"{s.get('file') or s['out']}: {e.stderr.decode(errors='replace')[-300:]}")
        finally:
            if grab:
                shutil.rmtree(grab, ignore_errors=True)
    if page:
        page.close()


def cover(folder):
    """Обкладинки: спершу чисті кадри зі сцен, потім напис і світло поверх них."""
    folder = Path(folder)
    job = json.loads((folder / "cover.json").read_text(encoding="utf-8"))
    for s in job["scenes"]:
        stage = Stage(s["folder"])
        for t, name in s["frames"]:
            (folder / "covers" / name).write_bytes(base64.b64decode(stage.page.evaluate("t => window.cleanAt(t)", t).split(",")[1]))
        stage.close()
    page = Page(folder, "cover.html")
    for c in job["covers"]:
        data = page.page.evaluate("s => window.cover(s)", {**c, "width": job["width"], "height": job["height"]})
        part = folder / (c["out"] + ".part")
        part.write_bytes(base64.b64decode(data.split(",")[1]))
        os.replace(part, folder / c["out"])
    page.close()


if __name__ == "__main__":
    try:
        {"check": check, "cover": cover}[sys.argv[1]](sys.argv[2]) if sys.argv[1] in ("check", "cover") else {"frames": frames, "doc": doc}[sys.argv[1]](sys.argv[2], int(sys.argv[3]), int(sys.argv[4]))
    except Exception as e:
        print(error_text(e), file=sys.stderr)
        sys.exit(1)
