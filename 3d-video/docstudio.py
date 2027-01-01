"""Документальний режим: довге відео зі справжніх фото й відео, інфографіки та 3D-вставок."""
import hashlib
import json
import os
import re
import shutil
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import footage
import media
import reel
import official
from brain import BrainError
from docbrain import DocBrain
from manners import SUBSCRIBE
from render import ENCODE
from style import PACE
from sound import write_bed  # noqa: F401  (потрібен студії)
from tts_worker import RATE, read_wav, write_wav

KEYS = ("pexels_key", "pixabay_key", "by_sa", "contact")
CHAPTER_PAUSE = 0.8
WIPES = {"map": 2.3, "stripes": 1.9, "fast": .12}  # переходи між новинами: секунд заставки, поки диктор мовчить; ще .45 відкривається кадр
ROWS, COLS = 6, 6
STALL = float(os.environ.get("VIDEO3D_STALL", 120))  # довше уривок із сайту не чекаємо  # кадрів і кандидатів на одному аркуші для вибору


def split_shots(sentence, most=13, least=4):
    """Ділить довге речення на кадри по 4–13 слів, бажано на розділових знаках."""
    words = sentence.split()
    if len(words) <= most:
        return [len(words)]
    cuts, start = [], 0
    while len(words) - start > most:
        window = range(start + least, min(start + most, len(words) - least) + 1)
        soft = [i for i in window if re.search(r"[,;:—–]$", words[i - 1]) or words[i - 1] in "—–-"]
        middle = start + min(most, (len(words) - start) / 2)
        cut = min(soft or window, key=lambda i: abs(i - middle))
        cuts.append(cut - start)
        start = cut
    return cuts + [len(words) - start]


def parse_chapters(text, split):
    """Рядки «# Назва» починають розділ. Текст без назв ділиться на частини сам."""
    chapters = []
    for block in re.split(r"(?m)^(?=#\s*\S)", text.strip()):
        m = re.match(r"#+\s*(.+)\n?", block)
        body = split(block[m.end():] if m else block)
        if body:
            chapters.append({"title": m.group(1).strip()[:80] if m else "", "sentences": body})
    out = []
    for c in chapters:  # великий шматок без назв: частини приблизно по 250 слів, щоб перерва губила мало
        part, n, first = [], 0, True
        for s in c["sentences"]:
            part.append(s)
            n += len(s.split())
            if n >= 700:
                out.append({"title": c["title"] if first else "", "sentences": part})
                part, n, first = [], 0, False
        if part:
            out.append({"title": c["title"] if first else "", "sentences": part})
    return out


def pick_runs(runs, lengths, want, longest=60, first=1):
    """Відрізки для 3D без накладань. Перший кадр розділу лишається для його назви, довгі сцени обрізаються."""
    out, busy, total = [], set(), 0
    for r in sorted(runs, key=lambda r: r["from"]):
        a, b, size = max(first, r["from"]), min(r["to"], len(lengths) - 1), 0
        run = []
        for k in range(a, b + 1):
            if k in busy or size + lengths[k] > longest or total + size >= want:
                break
            run.append(k)
            size += lengths[k]
        if len(run) >= 2 and size >= 4:
            out.append((run[0], run[-1]))
            busy.update(run)
            total += size
    return out


def cut_scenes(shots, longest=60):
    """Ділить розділ на рівні сцени до хвилини, бажано на кінцях речень."""
    total, out, start = sum(s["length"] for s in shots), [], 0
    n = max(1, -(-total // 52))
    while start < len(shots):
        size, best, goal = 0, None, total / n
        left = sum(s["length"] for s in shots[start:])
        if left <= min(longest, goal * 1.35):  # решта вміщається в одну сцену
            out.append((start, len(shots) - 1))
            break
        for k in range(start, len(shots)):
            size += shots[k]["length"]
            if size > longest and k > start:
                break
            cost = abs(size - goal) + (0 if re.search(r"[.!?…][\"»”“')]*$", shots[k]["text"]) else 8)
            if best is None or cost <= best[0]:
                best = (cost, k)
        out.append((start, best[1]))
        start = best[1] + 1
    return out


def same_graphic(a, b):
    return bool(a and b and a["type"] == b["type"] != "none" and a["title"] == b["title"] and [i["text"] for i in a["items"]] == [i["text"] for i in b["items"]])


class DocMixin:
    # --- ключі стоків
    def config_file(self):
        from studio import VIDEO_DIR
        return VIDEO_DIR / "config.json"

    def sources(self, p):
        """Ключі стоків, а для новин ще й увімкнені офіційні сайти."""
        on = [c["search"] for c in self.channels() if c["on"] and c.get("search")] if p.get("style") == "news" else []
        return {**self.keys(), **({"official": on} if on else {})}

    def keys(self):
        """Власні ключі, а якщо їх немає, то збережені в програмі «Відео з тексту»."""
        out = {}
        for f in (Path.home() / "Library/Application Support/FotoStudio/config.json", self.config_file()):
            try:
                out.update({k: v for k, v in json.loads(f.read_text(encoding="utf-8")).items() if k in KEYS and v})
            except (OSError, ValueError):
                continue
        media.set_contact(out.get("contact"))
        return out

    def learn_pace(self, lang, words, seconds):
        """Запам'ятовує справжній темп голосу, щоб наступний сценарій мав потрібну довжину."""
        from studio import VIDEO_DIR
        if words < 150:
            return
        PACE[lang] = round(min(3.2, max(1.2, words / seconds)), 2)
        (VIDEO_DIR / "pace.json").write_text(json.dumps(PACE))

    @staticmethod
    def load_pace():
        from studio import VIDEO_DIR
        try:
            PACE.update({k: float(v) for k, v in json.loads((VIDEO_DIR / "pace.json").read_text()).items()})
        except (OSError, ValueError):
            pass

    def save_keys(self, body):
        try:
            cfg = json.loads(self.config_file().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            cfg = {}
        if "by_sa" in body:
            cfg["by_sa"] = "1" if body["by_sa"] else ""
        if str(body.get("contact") or "").strip():
            from studio import VideoError
            if not media.set_contact(body["contact"]):
                raise VideoError("Контакт має бути поштою або адресою, що починається з https://")
            cfg["contact"] = media.contact[0]
        cfg.update({k: str(body[k]).strip() for k in KEYS[:2] if str(body.get(k) or "").strip()})
        self.config_file().parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.config_file(), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(cfg, f)

    def doc_brain(self, model):
        import engines
        from studio import VIDEO_DIR
        self.who = engines.NAMES[engines.engine(model)]
        return DocBrain(model, self.log, self.cancelled.is_set, VIDEO_DIR / "tmp" / "claude")

    # --- теми
    def topics(self):
        from studio import VIDEO_DIR
        try:
            return json.loads((VIDEO_DIR / "topics.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"wish": "", "topics": [], "past": []}

    def find_topics(self, body):
        from docbrain import ALLOWED
        from studio import LANGS, VIDEO_DIR
        old, lang = self.topics(), body.get("lang") if body.get("lang") in LANGS else "en"
        wish, shape = (body.get("wish") or "").strip()[:500], ALLOWED.get(body.get("format"))
        self.stage("Claude шукає теми")
        past = (old["past"] + [t["title"] for t in old["topics"]])[-60:]
        found = self.doc_brain(body.get("model")).topics(wish, shape and f"{shape[0]}, {shape[1]}", LANGS[lang][0], ALLOWED, past + [p["title"] for p in self.projects()][:30])
        if not found:
            raise BrainError("Не знайшлося тем зі справжніми джерелами. Спробуйте ширший напрямок.")
        VIDEO_DIR.mkdir(parents=True, exist_ok=True)
        new = {"wish": wish, "topics": found, "past": past}
        (VIDEO_DIR / "topics.json").write_text(json.dumps(new, ensure_ascii=False), encoding="utf-8")
        return new

    # --- сценарій
    def write_long(self, body):
        from studio import LANGS, VIDEO_DIR
        VIDEO_DIR.mkdir(parents=True, exist_ok=True)
        want = [body["topic"].strip()[:500], body["lang"], body["seconds"], body.get("format"), (body.get("notes") or "").strip()[:1000], body.get("insert3d") == "all"]
        first = bool(body.get("reel")) and not want[5]  # спершу плівка, потім текст
        want += ["reel"] if first else []
        manner, subscribe = self.manner(body.get("manner")), SUBSCRIBE.get(body.get("subscribe"), 0)
        want += [f"manner {manner['id']}"] if manner else []
        want += [f"subscribe {subscribe}"] if subscribe else []
        f = VIDEO_DIR / "draft_doc.json"
        try:
            draft = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            draft = {}
        if draft.get("want") != want:
            draft = {"want": want}

        def save():
            with self.lock:
                tmp = f.with_suffix(".tmp")
                tmp.write_text(json.dumps(draft, ensure_ascii=False), encoding="utf-8")
                tmp.replace(f)
        brain, items = self.doc_brain(body.get("model")), []
        if first:
            items = reel.gather(brain, want[0], VIDEO_DIR / "tmp" / "reel", self.stage, self.log, self.cancelled.is_set, draft, save)
            if self.cancelled.is_set():
                from studio import VideoError
                raise VideoError("Зупинено.")
        s = brain.write_doc(want[0], want[1], LANGS[want[1]][0], want[2] / 60, want[3], want[4], self.stage, draft, save, want[5], reel=reel.listing(items), manner=manner, subscribe=subscribe)
        s["format"] = want[3] or ""
        s["reel"], s["moments"] = reel.keep(items, VIDEO_DIR / "reels"), len(items)
        (VIDEO_DIR / "last_script.json").write_text(json.dumps(s, ensure_ascii=False), encoding="utf-8")
        f.unlink(missing_ok=True)
        return s

    def create_doc(self, body):
        from studio import LANGS, MODELS, SIZES, VIDEO_DIR, VideoError, pitch_of, speed_of, split_sentences
        text, lang = (body.get("text") or "").strip(), body.get("lang") if body.get("lang") in LANGS else "en"
        chapters = parse_chapters(text, split_sentences)
        if not chapters:
            raise VideoError("Спершу потрібен сценарій.")
        if len(text) > (50000 if body.get("format") == "news" else 30000):
            raise VideoError("Текст задовгий: до 30 000 знаків, це приблизно 25 хвилин. Для новин до 50 000 знаків.")
        with self.lock:
            if self.job["running"]:
                raise VideoError("Зачекайте: ще виконується попереднє завдання.")
        p = {"id": time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6], "mode": "doc", "created": time.time(), "title": (body.get("title") or chapters[0]["sentences"][0]).strip()[:90],
             "text": text, "lang": lang, "aspect": body.get("aspect") if body.get("aspect") in SIZES else "16:9", "voice": self.voice(body.get("voice")),
             "voice_style": (body.get("voice_style") or "").strip()[:300], "speed": speed_of(body), "pitch": pitch_of(body), "mostly": body.get("visuals") == "mostly", "model": body.get("model") if body.get("model") in MODELS else "opus",
             "captions": bool(body.get("captions")), "notes": (body.get("look") or "").strip()[:1000], "chapters": chapters, "facts": str(body.get("facts") or "")[:80000],
             "description": str(body.get("description") or "")[:3000], "mechanism": int(body.get("mechanism", -1)) if body.get("insert3d") == "one" else -1,
             "footage": body.get("visuals") == "video", "share": {"third": .35, "half": .5, "most": .8, "all": 1}.get(body.get("insert3d"), 0), "inserts": [], "style": body["format"] if body.get("format") in ("cutaway", "news") else "",
             "sources": [{"title": str(x.get("title", ""))[:200], "url": str(x.get("url", ""))[:1000]} for x in body.get("sources") or [] if isinstance(x, dict)][:80]}
        if reel.load(body.get("reel"), VIDEO_DIR / "reels"):
            p["reel"] = body["reel"]
        if p["style"] == "news":
            p["clips"] = footage.clean(body.get("clips"))
            num = lambda v: float(v) if isinstance(v, (int, float)) else 0
            p["brand"] = re.sub(r"\s+", " ", str(body.get("brand") or "")).strip()[:24]
            p["deep"] = bool(body.get("deep"))
            p["wipe"] = body.get("wipe") if body.get("wipe") in WIPES else ""
            if p["deep"] and p["wipe"] == "map":  # один сюжет: місць для карти немає
                p["wipe"] = "stripes"
            for c, x in zip([c for c in chapters if c["title"]], body.get("wheres") or []):
                if isinstance(x, dict) and -180 <= num(x.get("lon")) <= 180 and -80 <= num(x.get("lat")) <= 80:
                    c["where"] = {"place": str(x.get("place") or "").strip()[:40], "lon": num(x.get("lon")), "lat": num(x.get("lat"))}
            p["proofs"] = [{"story": int(num(x.get("story"))), "id": x["id"], "source": str(x.get("source", ""))[:80], "page": str(x.get("page", ""))[:500], "start": max(0, num(x.get("start"))), "length": min(10, num(x.get("length")))}
                           for x in body.get("proofs") or [] if isinstance(x, dict) and re.fullmatch(r"[0-9a-f]{10}", str(x.get("id")))][:30]
        if body.get("insert3d") == "one" and not 0 <= p["mechanism"] < len(chapters):
            p["mechanism"] = min(1, len(chapters) - 1)
        (self.dir(p["id"]) / "media").mkdir(parents=True, exist_ok=True)
        src = VIDEO_DIR / "tmp" / Path(body["music"]).name if body.get("music") else None
        if src and src.is_file():
            p["music"] = "music" + src.suffix
            shutil.move(src, self.dir(p["id"]) / p["music"])
        if p["style"] == "cutaway":  # замість стокових кадрів тут морська карта з фото
            p["mostly"] = p["footage"] = False
        self.save(p)
        self.start(p["id"], self.run_all, p)
        return p["id"]

    def run_doc(self, p):
        if "shots" not in p:
            self.narrate_doc(p)
        if any("planned" not in c for c in p["chapters"]):
            self.plan_doc(p)
        if any(q["state"] == "todo" for q in p["inserts"]):
            size = sum(p["shots"][k]["length"] for q in p["inserts"] for k in range(q["from"], q["to"] + 1))
            self.log(f"3D-сцен: {len(p['inserts'])}, разом {int(size // 60)} хв {int(size % 60)} с.")
            if p.get("style") == "cutaway" and "hero" not in p:
                self.build_hero(p)
        for n, q in enumerate(p["inserts"]):
            self.heed(p)
            if q["state"] == "todo":
                self.prefix = f"3D-сцена {n + 1} з {len(p['inserts'])}. " if len(p["inserts"]) > 1 else ""
                try:
                    self.build_insert(p, q)
                finally:
                    self.prefix = ""
        if p.get("style") == "news":
            self.place_proofs(p)
            self.fresh(p)
        self.pictures(p)
        self.portraits(p)
        if p.get("mostly"):
            self.swap(p)
            p["mostly"] = False
            self.save(p)
        self.heed(p)
        result = self.montage(p)
        while self.heed(p) and p["dirty"]:  # просили змінити, поки йшов монтаж: перероблюються лише ці кадри
            result = self.montage(p)
        return result

    # --- голос за розділами
    def narrate_doc(self, p):
        import numpy as np
        d, n = self.dir(p["id"]), len(p["chapters"])
        for i, c in enumerate(p["chapters"]):
            if "words" in c:
                continue
            part = d / f"voice-{i:02}"
            part.mkdir(exist_ok=True)
            res = self.speak(p, c["sentences"], part, f"Озвучую розділ {i + 1} з {n}:")
            t, chunks, c_words = 0.0, [], []
            for r in res:
                audio, _ = read_wav(part / r["file"])
                peak = float(np.abs(audio).max()) if len(audio) else 0
                chunks += [audio * (0.85 / peak) if peak else audio, np.zeros(int(self.breath(p, r["words"]) * RATE), np.float32)]
                c_words += [{**w, "s": round(w["s"] + t, 3), "e": round(w["e"] + t, 3)} for w in r["words"]]
                t += (len(chunks[-2]) + len(chunks[-1])) / RATE
            write_wav(d / f"voice-{i:02}.wav", np.concatenate(chunks))
            shutil.rmtree(part)
            c["words"], c["length"] = c_words, t
            self.save(p)
        t, chunks, shots = 0.0, [], []
        for i, c in enumerate(p["chapters"]):
            pause = np.zeros(int((WIPES[p["wipe"]] + .6 if i and c["title"] and p.get("wipe") in WIPES else CHAPTER_PAUSE if i else .4) * RATE), np.float32)
            audio, _ = read_wav(d / f"voice-{i:02}.wav")
            chunks += [pause, audio]
            c["start"] = round(t, 3)
            t += len(pause) / RATE
            for w in c["words"]:
                w["s"], w["e"] = round(w["s"] + t, 3), round(w["e"] + t, 3)
            k = 0
            for s in c["sentences"]:
                for n in split_shots(s, 20 if p.get("share") == 1 else 13):
                    shots.append({"ch": i, "text": " ".join(w["w"] for w in c["words"][k:k + n]), "start": c["words"][k]["s"] if k else c["start"]})
                    k += n
            t += len(audio) / RATE
        chunks.append(np.zeros(int(1.4 * RATE), np.float32))
        write_wav(d / "voice.wav", np.concatenate(chunks))
        p["duration"] = round(t + 1.4, 3)
        self.learn_pace(p["lang"], sum(len(c["words"]) for c in p["chapters"]), t * p.get("speed", 1))
        merged = []
        for s in shots:  # кадр коротший за 1,4 с не встигає прочитатися
            if merged and merged[-1]["ch"] == s["ch"] and s["start"] - merged[-1]["start"] < 1.4:
                merged[-1]["text"] += " " + s["text"]
            else:
                merged.append(s)
        for a, b in zip(merged, merged[1:] + [{"start": p["duration"]}]):
            a["length"] = round(b["start"] - a["start"], 3)
        for k, s in enumerate(merged):
            if p.get("wipe") in WIPES and s["ch"] and p["chapters"][s["ch"]]["title"] and merged[k - 1]["ch"] != s["ch"]:
                s["hidden"] = WIPES[p["wipe"]]  # стільки секунд кадр закрито заставкою
        p["shots"] = merged
        self.save(p)
        for i in range(len(p["chapters"])):
            (d / f"voice-{i:02}.wav").unlink(missing_ok=True)

    @staticmethod
    def breath(p, words):
        """Пауза після речення. У новинах вона різна: рівні паузи звучать як машина."""
        if p.get("style") != "news" or not words:
            return .24
        last = words[-1]["w"].rstrip("\"»“”)")
        return .46 if last.endswith("?") else .36 if len(words) > 15 else .16 if len(words) < 6 else .25

    # --- план кадрів
    def plan_doc(self, p):
        from studio import LANGS
        if p.get("share") == 1:  # усе в 3D: фото не шукаються, розділ ділиться на сцени без Claude
            for i, c in enumerate(p["chapters"]):
                idx = [k for k, s in enumerate(p["shots"]) if s["ch"] == i]
                for n, (a, b) in enumerate(cut_scenes([p["shots"][k] for k in idx])):
                    p["inserts"].append({"id": f"{p['id']}-{i:02}{n}", "from": idx[a], "to": idx[b], "state": "todo", "opens": c["title"] if not n and i else ""})
                c["planned"] = True
            return self.save(p)
        brain, total = self.doc_brain(p["model"]), len(p["chapters"])
        todo = [i for i, c in enumerate(p["chapters"]) if "planned" not in c]
        self.stage("Claude планує кадри", total - len(todo), total)

        def one(i):
            if self.cancelled.is_set():
                return
            c, idx = p["chapters"][i], [k for k, s in enumerate(p["shots"]) if s["ch"] == i]
            lengths = [p["shots"][k]["length"] for k in idx]
            want = 25 if i == p["mechanism"] else max(12, sum(lengths) * p["share"]) if p.get("share") else 0
            chart = p.get("style") == "cutaway"
            out = brain.plan_shots(p["title"], c["title"], [p["shots"][k] for k in idx], LANGS[p["lang"]][0], p["notes"], want, p.get("footage", False), chart, chart and not i, p.get("style") == "news")
            if chart:  # довгий уривок стає кількома сценами
                want *= 1.1
                out["models"] = [{"from": a + r["from"], "to": b + r["from"]} for r in out["models"] if 0 <= r["from"] <= r["to"] for a, b in cut_scenes([p["shots"][k] for k in idx[r["from"]:r["to"] + 1]], 55)]
            plan = out["shots"] + [{"show": p["shots"][k]["text"], "video": False, "queries": [], "graphic": None, "subject": "", "map": None} for k in idx[len(out["shots"]):]]
            with self.lock:
                for k, x in zip(idx, plan):
                    p["shots"][k].update(show=x["show"][:400], video=x["video"] or p.get("footage", False), queries=[q[:120] for q in x["queries"]][:3], graphic=self.clean_graphic(x["graphic"]), subject=x.get("subject", "")[:80])
                    if chart:
                        s, m = p["shots"][k], self.clean_map(x.get("map"))
                        s["map"], s["video"] = m, False
                        if m and s["graphic"] and s["graphic"]["type"] in ("place", "person"):
                            s["graphic"] = None  # назви вже стоять на карті
                        if m and not m["photo"]:
                            s["media"] = None
                for n, (a, b) in enumerate(pick_runs(out["models"], lengths, want, first=0 if chart and not i else 1)[:1 if i == p["mechanism"] else None] if want else []):
                    p["inserts"].append({"id": f"{p['id']}-{i:02}{n}", "from": idx[a], "to": idx[b], "state": "todo"})
                p["inserts"].sort(key=lambda q: q["from"])
                c["planned"] = True
                self.save(p)
            self.stage("Claude планує кадри", sum("planned" in c for c in p["chapters"]), total)
        with ThreadPoolExecutor(3) as pool:
            list(pool.map(one, todo))
        self.stage("")

    @staticmethod
    def clean_map(m):
        """Лише справжні координати. Без місць карта не малюється."""
        good = lambda q: -80 <= q["lat"] <= 83 and -180 <= q["lon"] <= 180
        places = [{**q, "name": q["name"][:40]} for q in (m or {}).get("places", []) if good(q) and q["name"].strip()][:5]
        route = [q for q in (m or {}).get("route", []) if good(q)][:12]
        return {"photo": bool(m["photo"]), "places": places, "route": route if len(route) > 1 else []} if places else None

    @staticmethod
    def clean_graphic(g):
        """Порожня чи неповна інфографіка гірша за її відсутність."""
        if not g or g["type"] == "none":
            return None
        items, kind = g["items"][:7], g["type"]
        need = {"place": bool(g["title"]), "person": bool(g["title"]), "stat": bool(items and items[0]["value"] and g["title"]), "quote": bool(g["title"]), "chips": len(items) > 1,
                "timeline": bool(items) and g["end"] > g["start"] and 0 <= g["active"] < len(items), "compare": len(items) > 1 and any(i["value"] > 0 for i in items), "list": len(items) > 1, "faces": 1 < len(items) < 5 and all(i["text"].strip() for i in items)}
        return {**g, "items": items} if need.get(kind) else None

    # --- спільна модель
    def build_hero(self, p):
        """Модель машини будується один раз, усі сцени беруть її готовою."""
        from studio import VideoError
        views = ["The whole machine from the side, closed. Proportions and outline are right, it is recognisable at once.", "The whole machine from three-quarter above, closed. The shell is smooth, deck details are in place.",
                 "The part that makes this machine strange, close.", "The whole machine from the side with its near shell open: every compartment in its place, nothing sticks out."]
        views += [f"Compartments, group {n} of 4 from bow to stern, open: each is recognisable by its own equipment, crew stand on the floor, nothing floats." for n in range(1, 5)]
        d = self.dir(p["id"] + "-99999")
        d.mkdir(parents=True, exist_ok=True)
        sub = {"id": p["id"] + "-99999", "parent": p["id"], "created": time.time(), "title": p["title"], "lang": "en", "aspect": "16:9", "model": p["model"], "captions": False, "notes": p["notes"], "model3d": True,
               "facts": (p["facts"] + "\n\nNarration of the film:\n" + p["text"])[:40000], "duration": 16.0, "words": [], "lines": [{"text": v, "start": n * 2.0, "length": 2.0} for n, v in enumerate(views)]}
        self.log("Будую одну модель на весь фільм. Це найдовша сцена, зате далі машина всюди однакова.")
        self.prefix = "Спільна модель. "
        try:
            self.scene(sub)
            p["hero"] = True
        except (BrainError, VideoError) as e:
            if self.cancelled.is_set() or "Ліміт" in str(e) or "Google Chrome" in str(e):
                raise
            self.log(f"⚠️ Спільна модель не вдалася, кожна сцена збудує машину сама. {e}")
            p["hero"] = False
        finally:
            self.prefix = ""
        self.save(p)

    # --- 3D-вставка
    def build_insert(self, p, q):
        from studio import VideoError
        shots, t0 = p["shots"][q["from"]:q["to"] + 1], p["shots"][q["from"]]["start"]
        end = shots[-1]["start"] + shots[-1]["length"]
        words = [{**w, "s": w["s"] - t0, "e": w["e"] - t0} for c in p["chapters"] for w in c["words"] if t0 - .01 <= w["s"] < end - .01]
        sub = {"id": q["id"], "parent": p["id"], "created": time.time(), "title": p["title"], "lang": p["lang"], "aspect": p["aspect"], "model": p["model"], "captions": p["captions"],
               "notes": (f"This is one of {len(p['inserts'])} consecutive scenes of a long 3D film about: {p['title']}. " if p.get("share") == 1 else f"This animation is an insert in a photographic documentary about: {p['title']}. ") + p["notes"],
               "final": q["to"] == len(p["shots"]) - 1, "facts": p["facts"][:20000], "duration": round(end - t0, 3), "words": words,
               "lines": [{"text": s["text"], "start": round(s["start"] - t0, 3), "length": s["length"]} for s in shots]}
        self.dir(sub["id"]).mkdir(parents=True, exist_ok=True)
        if q.get("opens"):
            sub["notes"] += f"\nshots[0] opens a new chapter: its on-screen title is «{q['opens']}»."
        if p.get("share") == 1:
            sub["notes"] += ("\nChapters of the film: " + "; ".join(f"{n + 1}. {c['title']}" for n, c in enumerate(p["chapters"])) + f". This scene belongs to chapter {shots[0]['ch'] + 1}."
                             "\nIf the film is set inside one vehicle, ship or building, it is a cutaway open on the side that faces the camera, with the compartments in their real order. "
                             "Show the whole of it for a moment with the compartment of this chapter lit, then move in and stay close. Build only this compartment in detail; the others stay simple. "
                             "The crew are the same few figures in the same colours in every scene, at their stations and with something in their hands, never standing idle.")
        # той самий корабель має виглядати однаково в усіх сценах: перша сцена є зразком, остання показує, до чого дійшли
        if p.get("hero"):
            code = self.dir(p["id"] + "-99999") / "scene.js"
            shutil.copy(code, self.dir(sub["id"]) / "hero.js")
            sub["hero"] = True
            sub["notes"] += ("\nThe master model of the machine is ready. `const h = K.hero(parent)` builds it and returns { group, parts, compartments, key, length, vars, apply }. Always use it for this machine; never rebuild, restyle or rescale it. "
                             "Return `parts: { ...h.parts, hero: h.group, ...yours }`, `vars: { ...h.vars, ...yours }` and call `h.apply(v, t)` first in your apply. `open: 1` removes its near shell; move or tilt the whole with h.group. "
                             "Build only what this scene adds: the sea around it, other ships, crew actions, shells, smoke, the enlarged detail being explained. Under water hide the sea surface or keep it above. "
                             "Alternate between the machine whole, one compartment and one detail; when a number is spoken, show it with `big` including its unit, at most twice per scene."
                             f"\nIts source, for names, sizes and positions:\n```js\n{code.read_text(encoding='utf-8')}```")
        ready = [f for x in p["inserts"] if x["state"] == "ready" and (f := self.dir(x["id"]) / "scene.js").exists()]
        if ready:
            sub["notes"] += ("\nEarlier scenes of the same film are below; the first one is the master. When the same object, room or person appears again, reuse its builder functions, proportions, colours and light, so viewers recognise it. "
                             "Build new sets, camera moves and events for these lines; do not repeat earlier shots.")
            for f in dict.fromkeys([ready[-1]] if p.get("hero") else [ready[0], ready[-1]]):
                sub["notes"] += f"\n```js\n{f.read_text(encoding='utf-8')}```"
        try:
            self.scene(sub)
            q["state"] = "ready"
        except (BrainError, VideoError) as e:
            if self.cancelled.is_set() or "Ліміт" in str(e) or "Google Chrome" in str(e):
                raise
            if p.get("share") == 1:
                raise VideoError(f"Ця 3D-сцена не вдалася. Натисніть «Продовжити», програма спробує ще раз: готові сцени збережено. {str(e)[:300]}")
            self.log(f"⚠️ 3D-вставка не вдалася, ставлю фото. {e}")
            q["state"] = "failed"
        self.save(p)

    def inserted(self, p):
        return {k: q for q in p["inserts"] if q["state"] == "ready" for k in range(q["from"], q["to"] + 1)}

    # --- фото й відео
    def library(self, p, brain):
        """Одна бібліотека Wikimedia на весь фільм замість сотень окремих запитів. None, якщо сайт зовсім не відповів."""
        self.offered = {}
        f = self.dir(p["id"]) / "library.json"
        if f.exists():
            lib = json.loads(f.read_text(encoding="utf-8"))
        else:
            self.stage("Claude складає список фото для фільму")
            lib = {"queries": [q.strip()[:80] for q in brain.shelf(p["title"], [s.get("show", "")[:120] for s in p["shots"] if "media" not in s], list(dict.fromkeys(s["subject"] for s in p["shots"] if s.get("subject") and "media" not in s))[:30]) if q.strip()][:40], "items": {}}
            for s in p["shots"]:  # раніше тут стояли випадкові найближчі фото
                if s.pop("weak", None):
                    s.pop("media", None)

        if p.get("reel") and not lib.get("reel"):  # моменти з плівок ідуть першими: текст писався під них
            from studio import VIDEO_DIR
            lib["items"] = {**{x["id"]: {**x, "about": x["film"], "found": ""} for x in reel.load(p["reel"], VIDEO_DIR / "reels")}, **lib["items"]}
            lib["reel"] = True

        def save():
            f.write_text(json.dumps(lib, ensure_ascii=False), encoding="utf-8")
        save()
        if lib.get("todo", True):
            media.collect(lib, True, not p.get("footage"), bool(self.keys().get("by_sa")), self.log, self.cancelled.is_set, lambda a, b: self.stage("Збираю фото з Wikimedia", a, b), save)
        return lib if lib["items"] else None

    def match(self, p, todo, library, brain):
        """Claude читає озвучку поруч зі списком бібліотеки й обирає файли за змістом."""
        items = [f for f in library["items"].values() if not (p.get("footage") and f["photo"])][:900]
        tidy = lambda t: " ".join(t.split())[:90]
        names = [tidy(f["name"]) + ("" if f["photo"] else " (video)") + ". " + tidy(f.get("about", "")) for f in items]
        left = [k for k in todo if "picks" not in p["shots"][k]]
        parts = []
        for k in left:  # один розділ, щонайбільше 40 кадрів за раз
            if parts and len(parts[-1]) < 40 and p["shots"][parts[-1][0]]["ch"] == p["shots"][k]["ch"]:
                parts[-1].append(k)
            else:
                parts.append([k])
        done = 0
        for part in parts:
            self.heed(p)
            part = [k for k in part if "picks" not in p["shots"][k]]  # решту змінив чат
            if not part:
                continue
            self.stage("Claude звіряє фото з текстом", done, len(left))
            out = {x["shot"]: x for x in brain.match(p["title"], p["chapters"][p["shots"][part[0]]["ch"]]["title"], [(k, p["shots"][k]["text"], p["shots"][k].get("show", "")) for k in part], names, p.get("footage", False), p.get("rule", ""))}
            for k in part:
                s, x = p["shots"][k], out.get(k)
                s["picks"] = [items[n]["id"] for n in x["picks"] if 0 <= n < len(items)][:4] if x else []
                if x and x["queries"]:
                    s["show"], s["queries"] = x["show"][:400] or s.get("show", ""), [q[:120] for q in x["queries"]][:3]
            done += len(part)
            self.save(p)

    def rematch(self, pid):
        """Підбирає всі кадри заново за змістом. Теперішнє фото змагається з новими; обране вручну не чіпаємо."""
        from studio import VideoError
        p = self.load(pid)
        if p.get("mode") != "doc" or not self.view_doc(p)["ready"]:
            raise VideoError("Спершу дочекайтеся, поки знайдуться всі фото.")
        inside = self.inserted(p)

        def go():
            old = {}
            for k, s in enumerate(p["shots"]):
                if k in inside or s.get("own") or s.get("map") and not s["map"]["photo"] or not s.get("media") and "media" not in s:
                    continue
                now = s.pop("media") or {}
                old[k] = now.get("id")
                for x in ("weak", "picks", "moving"):
                    s.pop(x, None)
                s["was"] = next((o for o in s.get("options", []) if o["id"] == now.get("id")), None)
            p["dirty"] = True
            self.save(p)
            self.pictures(p)
            changed = sum((p["shots"][k].get("media") or {}).get("id") != i for k, i in old.items())
            self.log(f"Готово: змінено кадрів {changed} з {len(old)}, решту Claude залишив. Перегляньте їх і натисніть «Зібрати відео».")
        self.start(p["id"], go)

    def pictures(self, p):
        inside = self.inserted(p)
        brain, open_ = self.doc_brain(p["model"]), lambda: [k for k, s in enumerate(p["shots"]) if "media" not in s and k not in inside]
        if not open_() and not any(s.get("weak") for s in p["shots"]):
            return
        library = self.library(p, brain)
        todo = open_()
        total = len(todo)
        if library:
            self.match(p, todo, library, brain)
        spare = {}
        for at in range(0, total, ROWS):
            self.heed(p)
            batch = [k for k in todo[at:at + ROWS] if "media" not in p["shots"][k]]
            if not batch:
                continue
            self.stage("Шукаю фото й відео", at, total)
            t = time.time()
            self.find(p, batch, brain, spare, library)
            self.log(f"Кадри {at + 1}–{at + len(batch)} з {total}: знайдено {sum(bool(p['shots'][k].get('media')) and not p['shots'][k].get('weak') for k in batch)}, {time.time() - t:.0f} с.")
            self.save(p)
        left = [k for k in todo if "media" not in p["shots"][k]]
        if len(left) > max(5, total * .3) and not p.get("waited"):  # один раз пропонуємо зачекати
            p["waited"] = True
            self.save(p)
            raise media.MediaError(f"Знайдено фото для {total - len(left)} кадрів із {total}. Пошук Wikimedia перевантажений. Зачекайте або додайте ключ Pixabay у «Стоки», потім натисніть «Продовжити»: "
                                   "решту кадрів програма дошукає, а чого не знайде, заповнить найближчими фото.")
        if left:
            p["waited"] = True
            for at in range(0, len(left), ROWS):
                self.stage("Дошукую решту фото", at, len(left))
                self.find(p, left[at:at + ROWS], brain, spare, library)
                self.save(p)
        weak = sum(1 for s in p["shots"] if s.get("weak"))
        if weak:
            self.log(f"⚠️ Точного фото не знайшлося для кадрів: {weak}. Вони позначені, замініть їх вручну.")

    def find(self, p, batch, brain, spare, library=None):
        """Два кола пошуку; Claude дивиться на кандидатів і лишає тільки доречні."""
        keys, portrait = self.sources(p), p["aspect"] == "9:16"
        used = self.refused(p) | {s["media"]["id"] for s in p["shots"] if s.get("media")}
        look, queries = list(batch), {k: p["shots"][k].get("queries", []) for k in batch}
        def first(k):
            s = p["shots"][k]
            own = [library["items"][i] for i in s.get("picks", []) if i in library["items"]] if library else []
            return [x for x in ([s["was"]] if s.get("was") else []) + own if x["id"] not in used]
        for turn in range(2):
            with ThreadPoolExecutor(4) as pool:
                got = list(pool.map(lambda k: media.search(queries[k], p["shots"][k].get("video"), keys, self.log, self.cancelled.is_set, portrait, COLS, used, p.get("footage", False), library, self.offered, 8, first(k) if turn == 0 else ()), look))
            self.stage("Claude обирає фото й відео", self.job["done"], self.job["total"])
            for k, items in zip(look, got):
                p["shots"][k]["options"] = (items + p["shots"][k].get("options", []))[:COLS * 2]
            rows = {r["row"]: r for r in self.look_at(p, dict(zip(look, got)), brain, turn > 0)}
            missing = []
            for k, items in zip(look, got):
                s, r = p["shots"][k], rows.get(k) or {"best": [], "x": .5, "y": .45, "retry": []}
                fits = [items[i] for i in r["best"] if 0 <= i < len(items) and items[i]["id"] not in used]
                for it in fits:
                    if self.take(p, s, it, r["x"] if it is fits[0] else .5, r["y"] if it is fits[0] else .45):
                        used.add(it["id"])
                        self.stage("Завантажую фото й відео", self.job["done"] + 1, self.job["total"])
                        spare.setdefault(s["ch"], []).extend(x for x in fits if x is not it)
                        break
                else:
                    missing.append(k)
                    queries[k] = r["retry"][:3] or [s.get("show", "")[:60]]
            look = missing
            if not look:
                return
        for k in look:
            s = p["shots"][k]
            if not library and media.busy() and not p.get("waited"):
                continue  # повернемося, коли пошук оживе
            s["weak"] = True
            pool = [x for x in spare.get(s["ch"], []) if x["id"] not in used]
            pool = first(k) + pool
            if library:  # краще ще не показане фото про те саме, ніж повтор
                pool += media.shelf(library, " ".join(s.get("queries", [])), p.get("footage", False), used, self.offered)
            it = next((x for x in pool[:3] if self.take(p, s, x)), None)
            if it:
                used.add(it["id"])
                s["weak"] = True
                continue
            # запис події стоїть лише на своєму реченні: на чужому він показував би неправду
            near = next((m for j in range(k - 1, -1, -1) if (m := p["shots"][j].get("media")) and m["source"] not in ("Відео-доказ", "Telegram")), None)
            s["media"] = dict(near) if near else None

    def portraits(self, p):
        """Портрети для кадрів, де поруч стоять кілька людей. Кого не знайдено, того на картці не буде."""
        have = p.setdefault("faces", {}) if p.get("style") == "news" else None
        if have is None:
            return
        who = {i["text"]: i["sub"] for s in p["shots"] if (s.get("graphic") or {}).get("type") == "faces" for i in s["graphic"]["items"]}
        todo = [n for n in who if n not in have]
        if not todo:
            return
        brain, keys = self.doc_brain(p["model"]), self.sources(p)
        for at in range(0, len(todo), ROWS):
            self.heed(p)
            self.stage("Шукаю портрети", at, len(todo))
            names = todo[at:at + ROWS]
            try:
                with ThreadPoolExecutor(3) as pool:
                    got = list(pool.map(lambda n: media.search([n, f"{n} portrait"], False, keys, self.log, self.cancelled.is_set, True, COLS, (), False, None, None, 40), names))
            except media.MediaError as e:
                self.log(f"⚠️ Портрети не знайдено: {e}")
                return
            box = {**p, "shots": {k: {"text": n, "show": f"a portrait of {n} ({who[n]}): this very person, named in the file name, one face, clearly visible. x and y are the centre of the face"} for k, n in enumerate(names)}}
            rows = {r["row"]: r for r in self.look_at(box, dict(enumerate(got)), brain, heads=True)}
            for k, n in enumerate(names):
                r, spot = rows.get(k) or {"best": []}, {}
                good = [got[k][i] for i in r["best"] if 0 <= i < len(got[k]) and got[k][i]["photo"]]
                took = next((it for it in good[:2] if self.take(p, spot, it, r["x"], r["y"])), None)
                have[n] = {**spot["media"], "head": min(1, max(0, float(r.get("head") or 0))) if took is good[0] else 0} if took else None
            self.save(p)
        if lost := [n for n in todo if not have.get(n)]:
            self.log(f"⚠️ Не знайдено вільного портрета: {', '.join(lost)}.")

    @staticmethod
    def with_faces(p, g):
        """Картка лише з тими, чий портрет є. Менше двох людей: картки немає."""
        if not g or g["type"] != "faces":
            return g
        keep = [n for n, i in enumerate(g["items"]) if (p.get("faces") or {}).get(i["text"])]
        return {**g, "items": [{**g["items"][n], **{k: p["faces"][g["items"][n]["text"]][k] for k in ("file", "x", "y", "head")}} for n in keep], "active": keep.index(g["active"]) if g["active"] in keep else -1} if len(keep) > 1 else None

    def look_at(self, p, found, brain, loose=False, heads=False):
        """Збирає мініатюри в один аркуш: ряд на кожен кадр."""
        from PIL import Image, ImageDraw, ImageOps
        found = {k: v for k, v in found.items() if v}
        if not found:
            return []
        w, h, top = 310, 200, 24

        def thumb(it):
            f = small / (re.sub(r"[^\w-]", "", it["id"]) + ".jpg")
            try:
                if it.get("parts"):
                    look = self.dir(p["id"]) / "media" / f"{it['id']}-look.jpg"
                    official.frame(it, it["start"] + 1, look, lambda u, h=None: media.http(u, h, 20, self.cancelled.is_set, 25))
                    it["thumb"] = f"/api/file?id={p['id']}&name=media/{look.name}"
                    return ImageOps.contain(Image.open(look).convert("RGB"), (w - 6, h - 6))
                if not f.exists():
                    f.write_bytes(media.http(it["thumb"], timeout=15, stopped=self.cancelled.is_set, patience=25))
                return ImageOps.contain(Image.open(f).convert("RGB"), (w - 6, h - 6))
            except Exception:
                return None
        sheet = Image.new("RGB", (w * COLS, (h + top) * len(found)), "#202020")
        draw = ImageDraw.Draw(sheet)
        small = self.dir(p["id"]) / "thumbs"
        small.mkdir(exist_ok=True)
        rows = []
        with ThreadPoolExecutor(12) as pool:
            flat = list(pool.map(thumb, [it for items in found.values() for it in items]))
        got = {k: [flat.pop(0) for _ in items] for k, items in found.items()}
        for r, (k, items) in enumerate(found.items()):
            y = r * (h + top)
            draw.rectangle((0, y, w * COLS, y + top), fill="white")
            thumbs = got[k]
            for i, t in enumerate(thumbs):
                draw.text((i * w + 6, y + 6), f"ROW {k}   No {i}{'' if items[i]['photo'] else '  (video)'}", fill="black")
                if t:
                    sheet.paste(t, (i * w + 3, y + top + 3))
            rows.append((k, p["shots"][k]["text"], p["shots"][k].get("show", ""), [x.get("name", "") for x in items]))
        f = self.dir(p["id"]) / "choose.jpg"
        sheet.save(f, quality=80)
        try:
            out = brain.choose(p["title"], rows, f, loose, p.get("rule", ""), heads)
            blank = sum(t is None for ts in got.values() for t in ts)
            if blank > len(rows):
                self.log(f"⚠️ Не завантажилося мініатюр: {blank}.")
            for r in out:  # чого Claude не бачив, того не беремо
                r["best"] = [i for i in r["best"] if 0 <= i < len(got.get(r["row"], [])) and got[r["row"]][i]]
            return out
        finally:
            f.unlink(missing_ok=True)

    def take(self, p, s, it, x=.5, y=.45):
        """Завантажує файл. False, якщо він не відкривається."""
        from studio import SIZES
        w, h = SIZES[p["aspect"]]
        url = it["files"][0][2] if it["photo"] else media.pick_file(it["files"], w, h)[2]
        ext = ".jpg" if it["photo"] else ".webm" if ".webm" in url else ".mp4"
        f = self.dir(p["id"]) / "media" / (it["id"] + ext)
        try:
            if not f.exists():
                tmp = f.with_suffix(".part")
                if "start" in it:  # уривок довгого фільму: завантажується тільки він
                    from studio import ffmpeg
                    at, piece = it["start"], None
                    if it.get("parts"):
                        url, at = official.part(url, at, it["duration"], f.parent, lambda u, h=None: media.http(u, h, 60, self.cancelled.is_set, 75))
                        piece = url
                    try:
                        ffmpeg("-ss", at, "-i", url, "-t", it["duration"], "-an", "-c:v", "libx264", "-crf", 18, "-preset", "veryfast", "-pix_fmt", "yuv420p", "-f", "mp4", tmp, timeout=STALL, stopped=self.cancelled.is_set)
                    finally:
                        piece and piece.unlink(missing_ok=True)
                else:
                    tmp.write_bytes(media.http(url, timeout=60, stopped=self.cancelled.is_set, patience=75))
                length = self.prepare(tmp, f)
            else:
                length = it.get("duration", 0)
        except Exception as e:
            if self.cancelled.is_set():
                raise
            self.log(f"⚠️ Не вдалося завантажити {it['id']}: {str(e)[:100]}")
            return False
        s["media"] = {"id": it["id"], "file": f.name, "photo": it["photo"], "duration": it.get("duration") or length, "x": min(1, max(0, x)), "y": min(1, max(0, y)),
                      "source": it["source"], "author": it["author"], "page": it["page"], **{k: it[k] for k in ("credit", "archival") if it.get(k)}}
        s.pop("weak", None)
        return True

    @staticmethod
    def prepare(tmp, f):
        """Фото приводиться до JPEG без зайвих мегапікселів. Повертає тривалість відео, якщо її можна дізнатися."""
        if f.suffix == ".jpg":
            from PIL import Image, ImageOps
            img = ImageOps.exif_transpose(Image.open(tmp)).convert("RGB")
            img.thumbnail((2880, 2880), Image.LANCZOS)
            img.save(f, quality=92)
            tmp.unlink()
            return 0
        import subprocess
        from studio import VideoError, ffmpeg_exe
        r = subprocess.run([ffmpeg_exe(), "-hide_banner", "-i", str(tmp)], capture_output=True, text=True, errors="replace")
        m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", r.stderr)
        if "Video:" not in r.stderr:
            tmp.unlink()
            raise VideoError("Це не відео.")
        tmp.replace(f)
        return int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3]) if m else 0

    # --- монтаж
    def montage(self, p):
        from studio import BASE_DIR, FPS, SIZES, caption_groups, ffmpeg, ffmpeg_exe, news_captions
        d, (w, h), inside = self.dir(p["id"]), SIZES[p["aspect"]], self.inserted(p)
        segs = d / "segs"
        segs.mkdir(exist_ok=True)
        shots, words = p["shots"], [x for c in p["chapters"] for x in c["words"]]
        total = round(p["duration"] * FPS)
        edges = [round(s["start"] * FPS) for s in shots] + [total]
        style = hashlib.sha256(b"".join((BASE_DIR / "kit" / n).read_bytes() for n in ("doc.js", "map.js", "wipe.js"))).hexdigest()
        caps = []
        for g in (news_captions(words) if p.get("style") == "news" else caption_groups(words)) if p["captions"] else []:
            caps.append({"s": g[0]["s"], "e": g[-1]["e"] + .4, "words": g})
        for a, b in zip(caps, caps[1:]):
            a["e"] = min(a["e"], b["s"])
        first = {c: next(k for k, s in enumerate(shots) if s["ch"] == c) for c in {s["ch"] for s in shots}}
        titles = {c["title"]: n + 1 for n, c in enumerate([c for c in p["chapters"] if c["title"]])}
        jobs, sounds, k = [], [], 0
        while k < len(shots):
            s, start = shots[k], edges[k]
            q = inside.get(k)
            if q:
                sub = self.load(q["id"])
                scene = hashlib.sha256(self.scene_code(q["id"])).hexdigest()
                spec = {"inserted": q["id"], "frames": edges[q["to"] + 1] - start, "scene": scene, "captions": p["captions"]}
                sounds += [{"kind": x["kind"], "at": x["at"] + start / FPS} for x in sub.get("sounds", [])]
                k = q["to"]
            else:
                m, g, c = s.get("media"), self.with_faces(p, s.get("graphic")), p["chapters"][s["ch"]]
                opens = first[s["ch"]] == k and c["title"] and s["ch"] and len(titles) > 1
                lower = None
                if opens and p.get("wipe") in WIPES:
                    hold = round(WIPES[p["wipe"]] * FPS)
                    if edges[k + 1] - start - hold >= FPS * .7:
                        lower = {"title": c["title"], "place": (c.get("where") or {}).get("place", "")}
                        card = {"frames": hold, "video": False, "wipe": {**lower, **{x: (c.get("where") or {}).get(x) for x in ("lon", "lat")}, "style": p["wipe"], "n": titles[c["title"]], "of": len(titles)}}
                        jobs.append({**card, "out": hashlib.sha256((json.dumps([card, w, h], ensure_ascii=False, sort_keys=True) + style).encode()).hexdigest()[:20] + ".mp4"})
                        sounds += [{"kind": "whoosh", "at": start / FPS - .5}, {"kind": "whoosh", "at": (start + hold) / FPS - .15}] + ([{"kind": "sting", "at": start / FPS}] if p["wipe"] != "fast" else [])
                        start += hold
                t0 = start / FPS
                before, after = shots[k - 1] if k else {}, shots[k + 1] if k + 1 < len(shots) else {}
                spec = {"frames": edges[k + 1] - start, **({"lower": lower} if lower else {}), "file": m and m["file"], "video": bool(m and not m["photo"]), "duration": m and m.get("duration"), "x": m and m["x"], "y": m and m["y"],
                        "move": k, "lang": p["lang"], "graphic": g, "fade": k == len(shots) - 1}
                if g and g["type"] == "faces":
                    m = None  # картка закриває весь кадр, фото під нею не потрібне
                    spec.update(file=None, video=False, duration=None)
                if s.get("map"):
                    was = before.get("map") if k - 1 not in inside and before.get("ch") == s["ch"] else None
                    spec["map"] = {"places": s["map"]["places"], "route": s["map"]["route"], **({"from": {**was, "photo": bool(before.get("media"))}} if was else {})}
                if p.get("style") == "news" and (tag := self.news_label(p, m)):
                    spec["tag"] = tag
                if g and k - 1 not in inside and same_graphic(before.get("graphic"), s["graphic"]):
                    spec["prev"] = {"active": before["graphic"]["active"]}
                elif g:
                    sounds.append({"kind": "click", "at": t0 + .2})
                spec["next"] = bool(g and k + 1 not in inside and same_graphic(s["graphic"], after.get("graphic")))
                if p.get("wipe") in WIPES and k + 1 < len(shots) and k + 1 not in inside and first.get(after["ch"]) == k + 1 and p["chapters"][after["ch"]]["title"] and len(titles) > 1:
                    spec["leave"] = True
                if p.get("style") == "news":
                    spec["news"] = True
                    if p.get("brand"):
                        spec["brand"] = p["brand"]
                if p.get("style") == "news" and p["captions"]:
                    spec["subs"] = True
                if opens and not lower:  # на першому кадрі відео напис заважав би гачку
                    spec["chapter"] = {"n": titles[c["title"]], "title": c["title"]}
                    sounds.append({"kind": "whoosh", "at": t0})
                spec["captions"] = [{**x, "s": x["s"] - t0, "e": x["e"] - t0, "words": [{**y, "s": y["s"] - t0, "e": y["e"] - t0} for y in x["words"]]}
                                    for x in caps if x["e"] > t0 and x["s"] < edges[k + 1] / FPS]
            k += 1
            if spec["frames"] < 1:
                continue
            key = hashlib.sha256((json.dumps([spec, w, h], ensure_ascii=False, sort_keys=True) + style).encode()).hexdigest()[:20]
            jobs.append({**spec, "out": key + ".mp4"})
        outs = {j["out"] for j in jobs}
        for f in segs.iterdir():
            if f.is_file() and f.name not in outs:
                f.unlink()
        new = sum(not (segs / o).exists() for o in outs)
        self.log(f"Змінених кадрів для монтажу: {new} з {len(outs)}.")
        fresh = [j for j in jobs if j.get("inserted") and not (segs / j["out"]).exists()]
        for j in fresh:
            frames, _ = self.frames(self.load(j["inserted"]))
            part = segs / (j["out"] + ".part")
            ffmpeg("-framerate", FPS, "-i", frames / "%05d.jpg", "-frames:v", j["frames"], *ENCODE, part)
            part.replace(segs / j["out"])
            shutil.rmtree(frames, ignore_errors=True)  # кадри однієї хвилини займають сотні мегабайтів
        (d / "doc.json").write_text(json.dumps({"width": w, "height": h, "ffmpeg": ffmpeg_exe(), "shots": jobs}, ensure_ascii=False), encoding="utf-8")
        self.workers("Монтую кадри", "doc", d, lambda: sum((segs / o).exists() for o in outs), len(outs))

        self.stage("Звук і збірка")
        (d / "list.txt").write_text("".join(f"file segs/{j['out']}\n" for j in jobs))
        inputs, graph = self.soundtrack(p, sounds)
        ffmpeg("-f", "concat", "-safe", 0, "-i", d / "list.txt", *inputs, "-filter_complex", graph, "-map", "0:v", "-map", "[a1]", "-t", f"{total / FPS:.3f}",
               "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", d / "video.part.mp4")
        (d / "video.part.mp4").replace(d / "video.mp4")
        for f in ("bed.wav", "list.txt", "doc.json"):
            (d / f).unlink(missing_ok=True)
        self.subtitles(p, words)
        self.describe(p)
        p["video"], p["built"], p["dirty"] = "video.mp4", time.time(), False
        self.save(p)
        return {"video": p["video"]}

    # --- заміна кадру
    def more_video(self, pid):
        """Замінює частину фото на відео. Де доречного відео немає, фото лишається."""
        from studio import VideoError
        p = self.load(pid)
        if p.get("mode") != "doc" or not self.view_doc(p)["ready"]:
            raise VideoError("Спершу дочекайтеся, поки знайдуться всі фото.")

        def go():
            self.swap(p)
            self.log("Перегляньте кадри й натисніть «Зібрати відео».")
        self.start(p["id"], go)

    def swap(self, p):
        """Сама заміна фото на відео; після зупинки продовжується з того самого кадру."""
        brain, inside, shots = self.doc_brain(p["model"]), self.inserted(p), p["shots"]
        photos = [k for k, s in enumerate(shots) if k not in inside and not s.get("own") and not s.get("map") and (not s.get("media") or s["media"]["photo"] and s["media"]["source"] != "Свій файл")]
        if "moving" not in p:
            plan = {}
            for at in range(0, len(photos), 60):
                self.stage("Claude вирішує, де потрібне відео", at, len(photos))
                part = photos[at:at + 60]
                for x in brain.moving(p["title"], [(k, shots[k]["text"], shots[k].get("show", "")) for k in part]):
                    if x["shot"] in part and x["queries"]:
                        plan[str(x["shot"])] = {"show": x["show"][:400], "queries": [q[:120] for q in x["queries"]][:3]}
            p["moving"], p["moved"] = plan, 0
            self.save(p)
        todo = [k for k in photos if str(k) in p["moving"]]  # після зупинки продовжуємо з того самого місця
        library = self.library(p, brain)
        for at in range(0, len(todo), ROWS):
            self.heed(p)
            self.stage("Шукаю відео замість фото", at, len(todo))
            batch, used = [k for k in todo[at:at + ROWS] if not shots[k].get("own")], self.refused(p) | {s["media"]["id"] for s in shots if s.get("media")}
            want = {k: p["moving"][str(k)] for k in batch}
            with ThreadPoolExecutor(4) as pool:
                got = dict(zip(batch, pool.map(lambda k: media.search(want[k]["queries"], True, self.sources(p), self.log, self.cancelled.is_set, p["aspect"] == "9:16", COLS, used, True, library, self.offered), batch)))
            seen = {**p, "shots": [{**s, **want.get(k, {})} for k, s in enumerate(shots)]}
            rows = {r["row"]: r for r in self.look_at(seen, got, brain)}
            for k in batch:
                s, r = shots[k], rows.get(k) or {"best": []}
                now = (s.get("media") or {}).get("id")
                old = sorted(s.get("options", []), key=lambda o: o["id"] != now)  # теперішнє фото лишається серед варіантів
                for it in [got[k][i] for i in r["best"] if 0 <= i < len(got[k])]:
                    if it["id"] not in used and self.take(p, s, it, r["x"], r["y"]):
                        used.add(it["id"])
                        s["options"], s["video"] = (old[:1] + got[k] + old[1:])[:COLS * 2], True
                        p["dirty"], p["moved"] = True, p["moved"] + 1
                        break
                del p["moving"][str(k)]
            self.save(p)
        self.log(f"Відео замість фото: {p['moved']}.")
        del p["moving"]
        self.save(p)

    def edit_shot(self, body):
        from studio import VIDEO_DIR, VideoError
        p, k, act = self.load(body.get("id")), int(body.get("shot", -1)), body.get("action")
        if p.get("mode") != "doc" or not 0 <= k < len(p.get("shots", [])):
            raise VideoError("Немає такого кадру.")
        s = p["shots"][k]

        def go():
            self.stage("Змінюю кадр")
            if act == "pick":
                it = next((o for o in s.get("options", []) if o["id"] == body.get("option")), None)
                if not it or not self.take(p, s, it):
                    raise VideoError("Не вдалося взяти цей файл.")
            elif act == "search":
                q = str(body.get("query") or "").strip()[:120]
                if not q:
                    raise VideoError("Напишіть, що шукати.")
                s["options"] = media.search([q], bool(body.get("video")), self.sources(p), self.log, self.cancelled.is_set, p["aspect"] == "9:16", 12, (), p.get("footage", False) and bool(body.get("video")), None, None, 60)
                if not s["options"]:
                    raise VideoError("Нічого не знайдено. Спробуйте інші слова англійською.")
            elif act == "upload":
                src = VIDEO_DIR / "tmp" / Path(body.get("file") or "").name
                if not src.is_file():
                    raise VideoError("Файл не завантажився.")
                photo = src.suffix in (".jpg", ".jpeg", ".png", ".webp")
                f = self.dir(p["id"]) / "media" / (f"own-{uuid.uuid4().hex[:10]}" + (".jpg" if photo else ".mp4"))
                length = self.prepare(src, f)
                s["media"] = {"id": f.stem, "file": f.name, "photo": photo, "duration": length, "x": .5, "y": .45, "source": "Свій файл", "author": "", "page": ""}
            elif act == "nographic":
                s["graphic"] = None
            else:
                raise VideoError("Невідома дія.")
            if act != "search":
                s.pop("weak", None)
                if act != "nographic":
                    s["own"] = True
                p["dirty"] = True
            self.save(p)
        self.start(p["id"], go)

    def view_doc(self, p):
        inside = self.inserted(p)
        out = {k: p.get(k) for k in ("id", "model", "mode", "title", "text", "lang", "aspect", "duration", "video", "built", "dirty", "sources", "description")}
        out["chapters"] = [{"title": c["title"], "start": c.get("start")} for c in p["chapters"]]
        out["ready"] = "shots" in p and all("media" in s or k in inside for k, s in enumerate(p["shots"])) and all("planned" in c for c in p["chapters"])
        out["shots"] = [{"ch": s["ch"], "text": s["text"], "start": s["start"], "media": s.get("media"), "weak": bool(s.get("weak")), "show": s.get("show"), "query": (s.get("queries") or [""])[0],
                         "graphic": s["graphic"]["type"] if s.get("graphic") else None, "map": bool(s.get("map")), "insert": inside[k]["id"] if k in inside else None,
                         "options": [{x: o.get(x) for x in ("id", "thumb", "photo", "source", "name")} for o in s.get("options", [])]} for k, s in enumerate(p.get("shots", []))]
        for q in p["inserts"]:
            if q["state"] == "ready":
                d = self.dir(q["id"])
                stills = sorted(f.name for f in d.glob("still-*.jpg"))
                for n, k in enumerate(range(q["from"], q["to"] + 1)):
                    out["shots"][k]["still"] = stills[n] if n < len(stills) else None
                out["shots"][q["from"]]["undo"] = (d / "scene-before.js").exists()
        out["voice"], out["voiced"] = self.lines(p) if p.get("shots") else [], p.get("voiced", 0)
        out["ads"], out["subs"] = self.ad_view(p), self.subs_view(p)
        out["fresh"], out["seo"] = p.get("fresh"), self.view_seo(p)
        return out
