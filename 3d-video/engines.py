"""ChatGPT і Gemini замість Claude.

ChatGPT працює через офіційну програму Codex і ваш акаунт ChatGPT, без ключа.
Gemini: Google закрив вхід звичайним акаунтом для сторонніх запусків, тому потрібен ключ Google AI Studio.
"""
import base64
import ipaddress
import json
import os
import re
import shutil
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

MODELS = {"chatgpt": "ChatGPT: ваш акаунт ChatGPT", "gemini-pro": "Gemini Pro: платний ключ Google", "gemini-flash": "Gemini Flash: ключ Google, дешевше"}
NAMES = {"claude": "Claude", "chatgpt": "ChatGPT", "gemini": "Gemini"}
# модель працює лише з текстом, картинками й пошуком: команди, файли й доповнення вимкнено
OFF = ("shell_tool", "unified_exec", "view_image", "apps", "plugins", "image_generation", "browser_use", "computer_use", "hooks", "goals")


def engine(model):
    return "chatgpt" if model == "chatgpt" else "gemini" if str(model).startswith("gemini") else "claude"


# ---------- ChatGPT ----------
def find_codex():
    home = Path.home()
    for c in (os.environ.get("VIDEO3D_CODEX"), shutil.which("codex"), home / ".local/bin/codex", "/opt/homebrew/bin/codex", "/usr/local/bin/codex", "/Applications/Codex.app/Contents/Resources/codex"):
        if c and Path(c).is_file():
            return str(c)
    return None


def codex_command(exe, box, system, schema, images, search, light):
    """Картинки, формат відповіді й сама відповідь лежать в окремій теці одного запиту."""
    cmd = [exe, "exec"]
    for n, i in enumerate(images):
        shutil.copy(i, box / f"{n}.jpg")
        cmd += ["-i", str(box / f"{n}.jpg")]
    cmd += ["--ephemeral", "--ignore-user-config", "--ignore-rules", "--skip-git-repo-check", "-s", "read-only", "--color", "never", "--json", "--no-subagents",
            "--web-search", "live" if search else "disabled", "--effort", "low" if light else "high", "--verbosity", "medium", "-C", str(box),
            "-c", 'approval_policy="never"', "-c", "developer_instructions=" + json.dumps(system + " Answer directly from the message, the pictures and, when available, web search. Do not run code or commands.")]
    for x in OFF:
        cmd += ["--disable", x]
    if schema:
        (box / "schema.json").write_text(json.dumps(schema), encoding="utf-8")
        cmd += ["--output-schema", str(box / "schema.json")]
    return cmd + ["-"]


def codex_events(lines):
    """(відповідь, токени, відкриті сторінки, помилка)"""
    text, tokens, urls, error = "", 0, [], ""
    for line in lines:
        try:
            e = json.loads(line)
        except ValueError:
            continue
        kind, item = e.get("type"), e.get("item") or {}
        if kind == "item.completed" and item.get("type") == "agent_message":
            text = item.get("text") or text
        elif kind == "item.completed" and item.get("type") == "web_search":
            urls += re.findall(r'"url":\s*"(https?://[^"]+)"', json.dumps(item))
        elif kind == "turn.completed":
            tokens, error = (e.get("usage") or {}).get("output_tokens", 0), ""
        elif kind in ("error", "turn.failed"):
            error = str(e.get("message") or (e.get("error") or {}).get("message") or "невідома")
    return text, tokens, urls, error


# ---------- Gemini ----------
def api():
    return os.environ.get("VIDEO3D_GEMINI_ROOT", "https://generativelanguage.googleapis.com") + "/v1beta/"


def key_file():
    from studio import VIDEO_DIR
    return VIDEO_DIR / "gemini.key"


def key():
    try:
        return key_file().read_text(encoding="utf-8").strip()
    except OSError:
        return ""


class GeminiError(Exception):
    def __init__(self, code, text):
        super().__init__(text)
        self.code = code


def call(path, body=None, secret=None, timeout=600):
    """Ключ іде лише в заголовку, тому не потрапляє в адреси й журнали."""
    r = urllib.request.Request(api() + path, json.dumps(body).encode() if body is not None else None, {"x-goog-api-key": secret or key(), "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=timeout) as f:
            return json.load(f)
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        try:
            raw = json.loads(raw)["error"]["message"]
        except (ValueError, KeyError, TypeError):
            pass
        raise GeminiError(e.code, str(raw)[:400]) from None
    except (OSError, ValueError) as e:
        raise GeminiError(0, str(e)[:200]) from None


def save_key(text):
    """Ключ спершу перевіряється, а тоді зберігається лише на цьому комп'ютері."""
    text = str(text or "").strip()
    if not re.fullmatch(r"[\w.-]{20,200}", text):
        raise GeminiError(400, "Це не схоже на ключ Google AI Studio.")
    _names.clear()
    call("models?pageSize=1", secret=text, timeout=30)
    f = key_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.unlink(missing_ok=True)
    with os.fdopen(os.open(f, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as out:
        out.write(text)


_names = {}


def gemini_name(kind):
    """Найновіша звичайна модель із тих, що дає Google: назви змінюються кілька разів на рік."""
    if not _names:
        found, page = {}, ""
        for _ in range(5):
            got = call("models?pageSize=200" + (f"&pageToken={urllib.parse.quote(page)}" if page else ""), timeout=30)
            for m in got.get("models", []):
                n = re.fullmatch(r"models/(gemini-(\d+(?:\.\d+)?)-(pro|flash))", m.get("name", ""))
                if n and "generateContent" in m.get("supportedGenerationMethods", ["generateContent"]):
                    found.setdefault(n[3], []).append((tuple(map(int, n[2].split("."))), n[1]))
            page = got.get("nextPageToken")
            if not page:
                break
        _names.update({k: max(v)[1] for k, v in found.items()})
    return _names.get(kind, f"gemini-{kind}-latest")


def gemini_ask(model, system, prompt, schema, images, search, timeout):
    """(відповідь, токени, сторінки). Пошук і суворий формат разом працюють не в усіх моделях, тому з пошуком формат описано словами."""
    parts = [{"inlineData": {"mimeType": "image/jpeg", "data": base64.b64encode(Path(i).read_bytes()).decode()}} for i in images]
    told = f"\n\nAnswer with one JSON value only, no explanations and no code fence. It must match this JSON Schema exactly:\n{json.dumps(schema)}"
    strict, tokens = bool(schema) and not search, 0
    body = lambda: {"systemInstruction": {"parts": [{"text": system}]}, "contents": [{"role": "user", "parts": parts + [{"text": prompt + (told if schema and not strict else "")}]}],
                    **({"tools": [{"googleSearch": {}}]} if search else {}), "generationConfig": {"responseMimeType": "application/json", "responseJsonSchema": schema} if strict else {}}
    for n in range(3):
        try:
            got = call(f"models/{gemini_name(model.split('-')[1])}:generateContent", body(), timeout=timeout)
        except GeminiError as e:
            if e.code == 400 and strict and "schema" in str(e).lower():  # надто складний формат
                strict = False
                continue
            if e.code in (500, 503) and n < 2:
                time.sleep(4 * (n + 1))
                continue
            raise
        tokens += sum((got.get("usageMetadata") or {}).get(k) or 0 for k in ("candidatesTokenCount", "thoughtsTokenCount"))
        c = (got.get("candidates") or [{}])[0]
        text = "".join(x.get("text", "") for x in (c.get("content") or {}).get("parts", []) if not x.get("thought")).strip()
        urls = [x["web"]["uri"] for x in (c.get("groundingMetadata") or {}).get("groundingChunks", []) if (x.get("web") or {}).get("uri")]
        if not schema:
            if text:
                return text, tokens, urls
        else:
            out = read_json(text)
            if out is not None and fits(out, schema):
                return out, tokens, urls
    raise GeminiError(0, "відповідь порожня або не в тому форматі" + (f" ({c.get('finishReason')})" if c.get("finishReason") not in (None, "STOP") else ""))


def read_json(text):
    text = re.sub(r"^```\w*\s*|\s*```$", "", text.strip())
    for t in (text, text[text.find("{"):text.rfind("}") + 1]):
        try:
            return json.loads(t)
        except ValueError:
            continue
    return None


def fits(v, s):
    kind = s.get("type")
    if kind == "object":
        return isinstance(v, dict) and all(k in v for k in s.get("required", [])) and all(fits(v[k], x) for k, x in s.get("properties", {}).items() if k in v)
    if kind == "array":
        return isinstance(v, list) and all(fits(x, s.get("items", {})) for x in v)
    if kind == "string":
        return isinstance(v, str) and ("enum" not in s or v in s["enum"])
    if kind in ("integer", "number"):
        return isinstance(v, int if kind == "integer" else (int, float)) and not isinstance(v, bool)
    return not isinstance(v, str) if kind == "boolean" else True


# ---------- джерела ----------
def links(out):
    """Усі адреси з відповіді."""
    if isinstance(out, dict):
        return [u for v in out.values() for u in links(v)]
    if isinstance(out, list):
        return [u for v in out for u in links(v)]
    return [out] if isinstance(out, str) and re.fullmatch(r"https?://\S+", out) else []


def opens(url):
    """Куди веде адреса, або None, якщо сторінки немає. Вигадане посилання часто перекидає на головну."""
    try:
        host = urllib.parse.urlsplit(url).hostname or ""
        if "." not in host or host.endswith((".local", ".internal")):
            return None
        try:
            ipaddress.ip_address(host)
            return None
        except ValueError:
            pass
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; Video3D/1.0)"}), timeout=12) as r:
            to = r.geturl()
        return None if len(urllib.parse.urlsplit(url).path) > 1 and len(urllib.parse.urlsplit(to).path) < 2 else to
    except Exception:
        return None


def confirm(out, seen):
    """Claude показує, які сторінки знайшов. Ці двоє показують не все, тому решту адрес програма відкриває сама."""
    known = {u.rstrip("/") for u in seen}
    todo = [u for u in dict.fromkeys(links(out)) if u.rstrip("/") not in known][:80]
    with ThreadPoolExecutor(12) as pool:
        good = [u for u, to in zip(todo, pool.map(opens, todo)) if to]
    return [*dict.fromkeys(seen), *good] or ["-"]  # «-»: нічого не підтверджено, тож і джерел немає


def ask(brain, model, system, prompt, schema, images, search, timeout, light):
    """Те саме, що Brain.ask, але через ChatGPT або Gemini."""
    from brain import BrainError
    who = engine(model)
    if who == "chatgpt":
        exe = find_codex()
        if not exe:
            raise BrainError("Не знайдено Codex, програму ChatGPT. Відкрийте вікно «ШІ» і натисніть «Встановити».")
        box = brain.workdir / uuid.uuid4().hex
        box.mkdir(parents=True)
        try:
            lines, errors = brain.run(codex_command(exe, box, system, schema, images, search, light), prompt, timeout, "ChatGPT")
        finally:
            shutil.rmtree(box, ignore_errors=True)
        text, tokens, seen, error = codex_events(lines)
        if error or not text:
            raise BrainError(explain(who, error or "".join(errors[-5:])))
        out = read_json(text) if schema else text
        if schema and (out is None or not fits(out, schema)):
            raise BrainError("ChatGPT відповів не в тому форматі. Натисніть «Продовжити».")
    else:
        if not key():
            raise BrainError("Немає ключа Gemini. Відкрийте вікно «ШІ» і вставте ключ.")
        got = {}

        def work():
            try:
                got["ok"] = gemini_ask("gemini-flash" if light else model, system, prompt, schema, images, search, timeout)
            except Exception as e:
                got["bad"] = e
        t, start = threading.Thread(target=work, daemon=True), time.time()
        t.start()
        while t.is_alive():
            t.join(.3)
            if brain.stopped():
                raise BrainError("Зупинено.")
            if time.time() - start > timeout:
                raise BrainError("Gemini не відповів вчасно. Натисніть «Продовжити».")
        if "bad" in got:
            raise BrainError(explain(who, str(got["bad"]), getattr(got["bad"], "code", 0)))
        out, tokens, seen = got["ok"]
    brain.tokens += tokens
    return (out, confirm(out, seen)) if search else out


def explain(who, msg, code=0):
    low, name = msg.lower(), NAMES[who]
    if code == 429 or "limit" in low or "quota" in low:
        return f"Ліміт {name} вичерпано. Зроблене збережено: зачекайте або оберіть інший ШІ й натисніть «Продовжити».\n{msg[:300]}"
    if code in (401, 403) or "api key" in low or "401" in low or "not logged in" in low or "login" in low or "unauthorized" in low:
        return f"{name} не приймає вхід. Відкрийте вікно «ШІ» і " + ("натисніть «Увійти»." if who == "chatgpt" else "вставте ключ ще раз.")
    return f"Помилка {name}: {msg[:400] or 'невідома'}"
