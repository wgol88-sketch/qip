"""Оновлення без Термінала: нова версія береться із «Завантажень» або з вибраного архіву й стає на місце старої.

Файли записує сама програма, тому macOS не вважає їх завантаженими з інтернету й не питає дозволу.
Оновлюється лише те, що людина вибрала й підтвердила кнопкою. Сама програма нічого не завантажує.
"""
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import unicodedata
import zipfile
from pathlib import Path, PurePosixPath

HERE = Path(__file__).resolve().parent
NEEDED = {"app.py", "studio.py", "static/index.html", "Розріз.command"}
LIMIT = 300 * 1024 * 1024
lock = threading.Lock()


class UpdateError(Exception):
    pass


def stamp(text):
    """version.txt заповнює git під час пакування. У робочій копії там лишається шаблон, тобто версії немає."""
    m = re.fullmatch(r"(\d{9,11})\s*", text)
    return int(m[1]) if m else 0


def current(root=HERE):
    try:
        return stamp((root / "version.txt").read_text())
    except OSError:
        return 0


def usable(name):
    """Свої файли версії: без прихованих тек, кешу й шляхів назовні."""
    p = PurePosixPath(name)
    return not p.is_absolute() and "\\" not in name and not any(x in ("..", "__pycache__", "__MACOSX") or x.startswith(".") for x in p.parts)


def contents(source):
    """Вміст архіву або вже розпакованої теки: {шлях: як прочитати}. Safari часто розпаковує архіви сам."""
    source, files, size = Path(source), {}, 0
    norm = lambda s: unicodedata.normalize("NFC", s)  # macOS віддає «й» двома знаками
    if source.is_dir():
        for base, dirs, names in os.walk(source):
            dirs[:] = [d for d in dirs if not d.startswith(".") and d != "__pycache__"]
            for n in names:
                f = Path(base, n)
                rel = norm(f.relative_to(source).as_posix())
                if usable(rel) and not f.is_symlink():
                    size += f.stat().st_size
                    files[rel] = f.read_bytes
    else:
        with zipfile.ZipFile(source) as z:
            infos = [i for i in z.infolist() if not i.is_dir()]
            top = next((i.filename.split("/")[0] + "/" for i in infos if i.filename.count("/") == 1 and i.filename.endswith("/app.py")), "")
            for i in infos:
                rel = norm(i.filename[len(top):])
                if i.filename.startswith(top) and usable(rel):
                    size += i.file_size
                    files[rel] = lambda i=i: zipfile.ZipFile(source).read(i)
    if not NEEDED <= files.keys():
        raise UpdateError("Це не архів програми «Розріз».")
    if size > LIMIT:
        raise UpdateError("Архів завеликий.")
    return files


def version(source):
    source = Path(source)
    if source.is_dir():
        return current(source)
    with zipfile.ZipFile(source) as z:
        names = [n for n in z.namelist() if re.fullmatch(r"([^/]+/)?version\.txt", n)]
        return stamp(z.read(names[0]).decode("utf-8", "replace")) if names else 0


def downloads():
    return Path(os.environ.get("VIDEO3D_DOWNLOADS") or Path.home() / "Downloads")


def look():
    """Найновіша версія в «Завантаженнях», якщо вона новіша за встановлену."""
    mine, best, closed = current(), None, False
    try:
        found = [p for p in downloads().iterdir() if p.name.lower().startswith("rozriz") and (p.is_dir() or p.suffix.lower() == ".zip")]
    except OSError:
        found, closed = [], True  # macOS не дала програмі доступу до теки
    for p in found:
        try:
            v = version(p)
            if v > mine and p.resolve() != HERE and v > (best["version"] if best else 0):
                contents(p)
                best = {"name": p.name, "version": v}
        except (OSError, zipfile.BadZipFile, UpdateError):
            continue
    return {"version": mine, "found": best, "closed": closed}


def pick(name):
    """Шлях до знайденого в «Завантаженнях» за його назвою."""
    p = downloads() / Path(name or "").name
    if not name or not p.name.lower().startswith("rozriz") or not p.exists():
        raise UpdateError("Цієї версії вже немає в «Завантаженнях».")
    return p


def put(root, rel, data):
    f = root / rel
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + ".new")
    tmp.write_bytes(data)
    if f.suffix in (".command", ".sh"):
        tmp.chmod(0o755)
    tmp.replace(f)


def install(source, root=HERE):
    """Спершу перевіряє нову версію збоку, потім замінює файли. Якщо щось пішло не так, повертає старі."""
    with lock:
        try:
            files, new = contents(source), version(source)
            if not new:
                raise UpdateError("У цьому архіві немає номера версії. Завантажте новіший.")
            if new < current(root):
                raise UpdateError("Цей архів старіший за встановлену версію.")
            side, old = root / ".update", root / ".previous"
            shutil.rmtree(side, ignore_errors=True)
            for rel, read in files.items():
                put(side, rel, read())
        except (OSError, zipfile.BadZipFile, RuntimeError) as e:
            raise UpdateError(f"Не вдалося прочитати нову версію: {e}")
        try:
            same = (root / "requirements.txt").read_bytes() == (side / "requirements.txt").read_bytes()
            # з новими залежностями код ще не може запуститися, тоді перевіряється лише синтаксис
            check = "import app" if same else "import pathlib; [compile(p.read_bytes(), str(p), 'exec') for p in pathlib.Path('.').glob('*.py')]"
            r = subprocess.run([sys.executable, "-B", "-c", check], cwd=side, capture_output=True, text=True, timeout=90)
            if r.returncode:
                raise UpdateError("Нова версія пошкоджена, лишаю стару. " + (r.stderr.strip().split("\n")[-1:] or [""])[0][:200])
            shutil.rmtree(old, ignore_errors=True)
            before = {rel for rel in files if (root / rel).is_file()}
            for rel in before:
                put(old, rel, (root / rel).read_bytes())
            try:
                for rel in files:
                    put(root, rel, (side / rel).read_bytes())
            except OSError as e:
                for rel in files:
                    if rel in before:
                        put(root, rel, (old / rel).read_bytes())
                    else:
                        (root / rel).unlink(missing_ok=True)
                raise UpdateError(f"Не вдалося замінити файли, лишаю стару версію: {e}")
        except (OSError, subprocess.TimeoutExpired) as e:
            raise UpdateError(f"Не вдалося оновити: {e}")
        finally:
            shutil.rmtree(side, ignore_errors=True)
        return new


def restart(close):
    """Нову версію відкриває окремий процес, щойно ця програма закриється. Перебіг видно в Rozriz-restart.log."""
    def leave():
        time.sleep(1.5)  # сторінка встигає отримати відповідь
        threading.Timer(6, os._exit, (0,)).start()  # вікно не закрилося саме
        close()
    try:
        if sys.platform == "darwin":
            subprocess.run(["/bin/bash", "static/app.sh"], cwd=HERE, check=False, timeout=20)
            app = Path.home() / "Applications" / "Розріз.app"
            home, logs = app / "Contents" / "Resources" / "home", Path.home() / "Library" / "Logs"
            mine = home.is_file() and Path(home.read_text().strip()).resolve() == HERE
            logs.mkdir(parents=True, exist_ok=True)
            with open(logs / "Rozriz-restart.log", "w") as log:
                subprocess.Popen(["/bin/bash", "static/restart.sh", str(os.getpid()), str(app) if mine else ""], cwd=HERE, start_new_session=True,
                                 stdin=subprocess.DEVNULL, stdout=log, stderr=log)
    finally:
        threading.Thread(target=leave, daemon=True).start()


def started(root=HERE):
    """Знак для restart.sh, що нова програма справді відкрилася."""
    try:
        (root / ".started").touch()
    except OSError:
        pass
