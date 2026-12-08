"""Режим «Flow»: керує вашим Chrome, вставляє промпти в Google Flow і зберігає нові фото.

Chrome запускається звичайним способом з окремим профілем і портом налагодження,
ви один раз входите в Google вручну, далі Playwright підключається до цього Chrome.
"""
import base64
import hashlib
import json
import os
import queue
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

FLOW_URL = os.environ.get("FOTOSTUDIO_FLOW_URL", "https://labs.google/fx/tools/flow")
CDP_PORT = int(os.environ.get("FOTOSTUDIO_CDP_PORT", 9333))
CHROME_CANDIDATES = [
    os.environ.get("FOTOSTUDIO_CHROME", ""),
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    str(Path.home() / "Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
]

# Пошук поля вводу: найбільше видиме текстове поле на сторінці.
JS_MARK_INPUT = r"""
(sel) => {
  document.querySelectorAll('[data-fs-input]').forEach(e => e.removeAttribute('data-fs-input'));
  let els = sel ? [...document.querySelectorAll(sel)]
                : [...document.querySelectorAll('textarea, [contenteditable="true"], [role="textbox"], input[type="text"]')];
  els = els.filter(e => { const r = e.getBoundingClientRect(); const s = getComputedStyle(e);
    return r.width > 150 && r.height > 12 && s.visibility !== 'hidden' && s.display !== 'none' && !e.disabled; });
  if (!els.length) return false;
  els.sort((a, b) => { const A = a.getBoundingClientRect(), B = b.getBoundingClientRect(); return B.width*B.height - A.width*A.height; });
  els[0].setAttribute('data-fs-input', '1');
  return true;
}
"""

# Кнопка відправки: найближча до поля кнопка зі «створити/надіслати/стрілка».
JS_MARK_SUBMIT = r"""
(sel) => {
  document.querySelectorAll('[data-fs-submit]').forEach(e => e.removeAttribute('data-fs-submit'));
  const input = document.querySelector('[data-fs-input]');
  let btns = sel ? [...document.querySelectorAll(sel)] : [...document.querySelectorAll('button, [role="button"]')].filter(b => {
    const t = ((b.getAttribute('aria-label') || '') + ' ' + (b.innerText || '') + ' ' + (b.title || '')).toLowerCase();
    return /(create|generate|send|submit|arrow_forward|arrow_upward|створ|згенер|надісл|созд|сгенер|отправ)/.test(t);
  });
  btns = btns.filter(b => { const r = b.getBoundingClientRect(); return r.width > 0 && r.height > 0 && !b.disabled && b.getAttribute('aria-disabled') !== 'true'; });
  if (!btns.length) return false;
  if (input) {
    const ir = input.getBoundingClientRect(), cx = ir.right, cy = ir.bottom;
    btns.sort((a, b) => { const A = a.getBoundingClientRect(), B = b.getBoundingClientRect();
      return Math.hypot(A.x - cx, A.y - cy) - Math.hypot(B.x - cx, B.y - cy); });
  }
  btns[0].setAttribute('data-fs-submit', '1');
  return true;
}
"""

# Усі великі зображення на сторінці.
JS_IMAGES = r"""
() => [...document.querySelectorAll('img')]
  .filter(i => i.naturalWidth >= 256 && i.naturalHeight >= 256 && i.getBoundingClientRect().width >= 60)
  .map(i => i.currentSrc || i.src).filter(Boolean)
"""

JS_DIAGNOSE = r"""
() => {
  const info = e => { const r = e.getBoundingClientRect();
    return { tag: e.tagName.toLowerCase(), aria: e.getAttribute('aria-label'), text: (e.innerText || e.value || '').slice(0, 60),
             placeholder: e.getAttribute('placeholder'), cls: (e.className && e.className.baseVal === undefined ? e.className : '').slice(0, 80),
             x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height), disabled: !!e.disabled }; };
  const vis = e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  return {
    url: location.href, title: document.title,
    inputs: [...document.querySelectorAll('textarea, [contenteditable="true"], [role="textbox"], input')].filter(vis).map(info),
    buttons: [...document.querySelectorAll('button, [role="button"]')].filter(vis).map(info).slice(0, 120),
    images: [...document.querySelectorAll('img')].filter(vis).map(i => ({ src: (i.currentSrc || i.src).slice(0, 120), nw: i.naturalWidth, nh: i.naturalHeight })).slice(0, 60),
  };
}
"""


class FlowBot:
    def __init__(self, profile_dir: Path, output_dir: Path, save_images, get_config):
        self.profile_dir = profile_dir
        self.output_dir = output_dir
        self.save_images = save_images  # (list[(bytes, mime)], meta) -> list
        self.get_config = get_config
        self.cmds = queue.Queue()
        self.stop_flag = threading.Event()
        self.state = {"running": False, "done": 0, "total": 0, "saved": 0, "log": [], "chrome": False}
        self.lock = threading.Lock()
        self.chrome_proc = None
        threading.Thread(target=self._worker, daemon=True).start()

    # ---------- публічне API ----------
    def status(self):
        with self.lock:
            s = dict(self.state)
            s["log"] = list(self.state["log"][-200:])
        s["chrome"] = self._cdp_alive()
        return s

    def open_chrome(self):
        self.cmds.put(("open", None))

    def start(self, prompts, delay, per_prompt, timeout):
        if self.state["running"]:
            raise RuntimeError("Вже виконується.")
        self.stop_flag.clear()
        with self.lock:
            self.state.update(running=True, done=0, total=len(prompts), saved=0)
        self.cmds.put(("run", (prompts, delay, per_prompt, timeout)))

    def stop(self):
        self.stop_flag.set()
        self.log("⏹ Зупинка після поточного кроку…")

    def diagnose(self):
        self.cmds.put(("diagnose", None))

    def log(self, msg):
        line = time.strftime("%H:%M:%S ") + msg
        print("[flow]", line, flush=True)
        with self.lock:
            self.state["log"].append(line)

    # ---------- Chrome ----------
    def _cdp_alive(self):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{CDP_PORT}/json/version", timeout=1) as r:
                return r.status == 200
        except Exception:
            return False

    def _launch_chrome(self):
        if self._cdp_alive():
            self.log("Chrome уже відкритий.")
            return True
        exe = next((c for c in CHROME_CANDIDATES if c and Path(c).exists()), None)
        if not exe:
            self.log("❌ Не знайдено Google Chrome. Встановіть його з google.com/chrome.")
            return False
        self.profile_dir.mkdir(parents=True, exist_ok=True)
        args = [exe, f"--remote-debugging-port={CDP_PORT}", f"--user-data-dir={self.profile_dir}",
                "--no-first-run", "--no-default-browser-check", FLOW_URL]
        if os.environ.get("FOTOSTUDIO_CHROME_ARGS"):
            args[1:1] = os.environ["FOTOSTUDIO_CHROME_ARGS"].split()
        self.chrome_proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(40):
            if self._cdp_alive():
                self.log("✅ Chrome відкрито. Увійдіть у Google (лише перший раз), відкрийте/створіть проєкт у Flow "
                         "і виберіть режим генерації зображень.")
                return True
            time.sleep(0.5)
        self.log("❌ Chrome не відповідає. Закрийте всі вікна Chrome «Фото-студії» і спробуйте ще раз.")
        return False

    # ---------- робочий потік ----------
    def _worker(self):
        pw = browser = None
        while True:
            cmd, arg = self.cmds.get()
            try:
                if cmd == "open":
                    self._launch_chrome()
                    continue
                if not self._cdp_alive():
                    self.log("❌ Спочатку натисніть «Відкрити Chrome».")
                    continue
                if pw is None:
                    from playwright.sync_api import sync_playwright
                    pw = sync_playwright().start()
                if browser is None or not browser.is_connected():
                    browser = pw.chromium.connect_over_cdp(f"http://127.0.0.1:{CDP_PORT}")
                page = self._flow_page(browser)
                if page is None:
                    self.log("❌ Не знайдено вкладку Google Flow. Відкрийте проєкт Flow у цьому Chrome.")
                    continue
                if cmd == "diagnose":
                    self._diagnose(page)
                elif cmd == "run":
                    self._run(page, *arg)
            except ImportError:
                self.log("❌ Не встановлено playwright. Перезапустіть програму через «Запустити.command».")
            except Exception as e:
                self.log(f"❌ Помилка: {e}")
                browser = None
            finally:
                if cmd == "run":
                    with self.lock:
                        self.state["running"] = False

    def _flow_page(self, browser):
        pages = [p for c in browser.contexts for p in c.pages]
        host = FLOW_URL.split("/")[2]
        flow = [p for p in pages if host in p.url and "/flow" in p.url] or [p for p in pages if host in p.url]
        if not flow:
            return None
        page = flow[-1]
        page.bring_to_front()
        return page

    def _diagnose(self, page):
        self.output_dir.mkdir(parents=True, exist_ok=True)
        shot = self.output_dir / "flow-diagnose.png"
        page.screenshot(path=str(shot))
        data = page.evaluate(JS_DIAGNOSE)
        (self.output_dir / "flow-diagnose.json").write_text(json.dumps(data, ensure_ascii=False, indent=1))
        self.log(f"🩺 Діагностику збережено: {shot} та flow-diagnose.json — надішліть ці файли розробнику.")
        if sys.platform == "darwin":
            subprocess.Popen(["open", "-R", str(shot)])

    def _images(self, page):
        try:
            return page.evaluate(JS_IMAGES)
        except Exception:
            return []

    def _download(self, page, src):
        if src.startswith("data:"):
            head, b64 = src.split(",", 1)
            return base64.b64decode(b64), head[5:].split(";")[0]
        if src.startswith("blob:"):
            res = page.evaluate("""async (u) => { const b = await (await fetch(u)).blob();
                return await new Promise(r => { const f = new FileReader(); f.onload = () => r(f.result); f.readAsDataURL(b); }); }""", src)
            head, b64 = res.split(",", 1)
            return base64.b64decode(b64), head[5:].split(";")[0]
        r = page.context.request.get(src)
        if not r.ok:
            raise RuntimeError(f"HTTP {r.status}")
        return r.body(), r.headers.get("content-type", "image/jpeg").split(";")[0]

    def _submit(self, page, prompt):
        cfg = self.get_config()
        if not page.evaluate(JS_MARK_INPUT, cfg.get("flow_input_selector") or None):
            raise RuntimeError("не знайдено поле для промпту (натисніть «Діагностика»)")
        box = page.locator('[data-fs-input="1"]')
        box.click()
        box.press("Meta+A" if sys.platform == "darwin" else "Control+A")
        box.press("Backspace")
        box.fill(prompt)
        page.wait_for_timeout(600)
        if page.evaluate(JS_MARK_SUBMIT, cfg.get("flow_submit_selector") or None):
            page.locator('[data-fs-submit="1"]').click()
        else:
            box.press("Enter")

    def _run(self, page, prompts, delay, per_prompt, timeout):
        seen, hashes = set(self._images(page)), set()
        self.log(f"▶ Старт: {len(prompts)} промпт(ів). На сторінці вже {len(seen)} фото — їх пропускаю.")
        for i, prompt in enumerate(prompts, 1):
            if self.stop_flag.is_set():
                break
            self.log(f"[{i}/{len(prompts)}] {prompt[:70]}")
            try:
                self._submit(page, prompt)
            except Exception as e:
                self.log(f"   ❌ Не вдалося вставити промпт: {e}")
                break
            # чекаємо нові фото
            t0, new, last_change = time.time(), [], time.time()
            while time.time() - t0 < timeout and not self.stop_flag.is_set():
                page.wait_for_timeout(2000)
                cur = [s for s in self._images(page) if s not in seen and s not in new]
                if cur:
                    new += cur
                    last_change = time.time()
                if new and (per_prompt and len(new) >= per_prompt or time.time() - last_change > 8):
                    break
            if not new:
                self.log("   ⚠️ Нових фото не з'явилось (таймаут). Можливо, ліміт Flow або інший режим.")
            saved = 0
            for src in new:
                seen.add(src)
                try:
                    data, mime = self._download(page, src)
                    h = hashlib.sha1(data).hexdigest()
                    if h in hashes or len(data) < 5000:
                        continue
                    hashes.add(h)
                    self.save_images([(data, mime)], {"prompt": prompt, "model": "Google Flow", "aspect": "",
                                                      "created": time.time()})
                    saved += 1
                except Exception as e:
                    self.log(f"   ⚠️ Не вдалося зберегти фото: {e}")
            with self.lock:
                self.state["done"] = i
                self.state["saved"] += saved
            if new:
                self.log(f"   ✅ Збережено {saved} фото")
            if i < len(prompts) and not self.stop_flag.is_set():
                time.sleep(delay)
        self.log(f"■ Готово. Збережено фото: {self.state['saved']}.")
