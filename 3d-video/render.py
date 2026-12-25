"""Рендер у прихованому браузері. Окремі процеси малюють кадри паралельно.

python render.py check  <папка>                       -> check.json, sheet-*.jpg
python render.py frames <папка> <воркер> <воркерів>    -> frames/NNNNN.jpg
У папці мають бути scene.js і timeline.json.
"""
import base64
import http.server
import io
import json
import os
import sys
import threading
from functools import partial
from pathlib import Path
from urllib.parse import unquote

KIT = Path(__file__).resolve().parent / "kit"
FPS = 30
SHEET = 12  # кадрів на одному аркуші для перевірки
TYPES = {".html": "text/html", ".js": "text/javascript", ".woff2": "font/woff2"}


class Files(http.server.BaseHTTPRequestHandler):
    """Віддає лише набір деталей і код однієї сцени."""

    def __init__(self, folder, *a):
        self.folder = folder
        super().__init__(*a)

    def log_message(self, *a):
        pass

    def do_GET(self):
        name = unquote(self.path.split("?")[0]).lstrip("/")
        f = self.folder / "scene.js" if name == "scene.js" else (KIT / name).resolve()
        ok = f.is_file() and (name == "scene.js" or KIT in f.parents)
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


class Stage:
    def __init__(self, folder, scale=1.0):
        from playwright.sync_api import sync_playwright
        folder = Path(folder)
        self.tl = json.loads((folder / "timeline.json").read_text(encoding="utf-8"))
        if scale != 1:
            self.tl["width"], self.tl["height"] = (round(self.tl[k] * scale / 2) * 2 for k in ("width", "height"))
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), partial(Files, folder))
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        root = f"http://127.0.0.1:{self.server.server_address[1]}/"
        self.play = sync_playwright().start()
        self.browser = launch(self.play)
        self.page = self.browser.new_page()
        self.page.set_default_timeout(90000)
        # код сцени написав ШІ, тому інтернет для нього закритий
        self.page.route("**/*", lambda r: r.continue_() if r.request.url.startswith((root, "data:", "blob:")) else r.abort())
        self.page.goto(root + "stage.html")
        self.page.wait_for_function("() => !!window.boot")
        self.page.evaluate("tl => window.boot('/scene.js', tl)", self.tl)

    def frame(self, t, quality=.94):
        return base64.b64decode(self.page.evaluate("([t, q]) => window.renderAt(t, q)", [t, quality]).split(",")[1])

    def close(self):
        self.browser.close()
        self.play.stop()
        self.server.shutdown()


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


if __name__ == "__main__":
    try:
        check(sys.argv[2]) if sys.argv[1] == "check" else frames(sys.argv[2], int(sys.argv[3]), int(sys.argv[4]))
    except Exception as e:
        print(error_text(e), file=sys.stderr)
        sys.exit(1)
