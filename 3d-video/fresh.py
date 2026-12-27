"""Свіже відео й фото подій з публічних сторінок Telegram-каналів, які самі дозволили брати їхні матеріали."""
import html
import json
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import media
import official
from brain import BrainError

ROOT = os.environ.get("VIDEO3D_TELEGRAM_ROOT", "https://t.me")
HOURS = 36
STEP = 5          # секунд між кадрами, з яких обирає Claude
PER_STORY = 4     # роликів і фото на одну новину
QUOTE = 10        # секунд з одного ролика, якщо служба не дала відкритої ліцензії
FRAMES = 36       # кадрів на аркуші
# proof: де власник каналу сам написав про ліцензію. Без нього канал вмикає автор, коли перевірить умови
CHANNELS = [
    {"id": "eu-site", "name": "Відео Єврокомісії", "credit": "© European Union", "author": "© European Union (CC BY 4.0)", "site": "https://audiovisual.ec.europa.eu/en/media/video", "search": "europe", "proof": "https://audiovisual.ec.europa.eu/en/conditions-of-use", "hours": 48},
    {"id": "white-house", "name": "Фото Білого дому", "credit": "The White House", "author": "The White House (public domain)", "site": "https://www.whitehouse.gov/gallery/", "search": "whitehouse", "proof": "https://www.whitehouse.gov/copyright/", "free": "без авторського права", "hours": 96},
    {"id": "GeneralStaffZSU", "name": "Генштаб ЗСУ", "credit": "General Staff of Ukraine", "proof": "https://t.me/GeneralStaffZSU"},
    {"id": "UA_National_Police", "name": "Нацполіція України", "credit": "National Police of Ukraine", "proof": "https://t.me/UA_National_Police"},
    {"id": "ministry_of_defense_ua", "name": "Міноборони України", "credit": "Ministry of Defence of Ukraine", "proof": "https://mod.gov.ua/"},
    {"id": "dsns_telegram", "name": "ДСНС: рятувальники", "credit": "DSNS Ukraine", "terms": "https://dsns.gov.ua/"},
    {"id": "V_Zelenskiy_official", "name": "Зеленський", "credit": "President of Ukraine", "terms": "https://www.president.gov.ua/"},
    {"id": "mvs_ukraine", "name": "МВС України", "credit": "Ministry of Internal Affairs of Ukraine", "terms": "https://mvs.gov.ua/"},
    {"id": "synegubov", "name": "Харківська ОВА", "credit": "Kharkiv Regional Administration", "terms": "https://kharkivoda.gov.ua/"},
    {"id": "news_kremlin", "name": "Кремль", "credit": "Kremlin", "terms": "http://en.kremlin.ru/about/copyrights"},
    {"id": "government_rus", "name": "Уряд Росії", "credit": "Government of Russia", "terms": "http://government.ru/en/"},
    {"id": "KZgovernment", "name": "Уряд Казахстану", "credit": "Government of Kazakhstan", "terms": "https://primeminister.kz/en"},
    {"id": "idfofficial", "name": "Армія Ізраїлю", "credit": "Israel Defense Forces", "terms": "https://www.idf.il/en/"},
]
SOURCE = {"de": "Quelle", "en": "Source", "uk": "Джерело", "ru": "Источник", "es": "Fuente", "fr": "Source", "it": "Fonte", "pt": "Fonte", "sv": "Källa"}


def channel_id(text):
    m = re.fullmatch(r"(?:(?:https?://)?t\.me/(?:s/)?|@)?([A-Za-z]\w{3,31})/?", (text or "").strip())
    return m[1] if m else ""


def plain(text):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text))).strip()


def seconds(text):
    out = 0
    for x in text.split(":"):
        out = out * 60 + int(x)
    return out


def posts(page, channel):
    """Дописи з публічної сторінки каналу. Переслані з інших каналів пропускаються: на них дозвіл власника не поширюється."""
    out = []
    for part in re.split(r'(?=<div class="tgme_widget_message_wrap)', page)[1:]:
        head, when = re.search(r'data-post="[^"/]+/(\d+)"', part), re.findall(r'<time datetime="([^"]+)"', part)
        if not head or not when:
            continue
        text = re.search(r'<div class="tgme_widget_message_text[^>]*>(.*?)</div>', part, re.S)
        post = {"n": int(head[1]), "at": datetime.fromisoformat(when[-1]).timestamp(), "text": plain(text[1])[:700] if text else "", "items": []}
        marks = [m.start() for m in re.finditer(r'<a class="tgme_widget_message_(?:video_player|photo_wrap)', part)] + [len(part)]
        for i, (a, b) in enumerate(zip(marks, marks[1:])):
            chunk = part[a:b]
            thumb = re.search(r"background-image:url\('(https?://[^']+)'\)", chunk)
            link = re.search(r'href="(https?://[^"?]+)', chunk)
            if not thumb:
                continue
            item = {"key": f"{channel}-{post['n']}-{i}", "page": link[1] if link else f"https://t.me/{channel}/{post['n']}", "thumb": html.unescape(thumb[1])}
            if "message_video_player" in chunk[:80]:
                src, length = re.search(r'<video[^>]* src="(https?://[^"]+)"', chunk), re.search(r'video_duration[^>]*>([\d:]+)<', chunk)
                item.update(photo=False, duration=seconds(length[1]) if length else 0, url=html.unescape(src[1]) if src else "")
            else:
                item.update(photo=True, duration=0, url=item["thumb"])
            post["items"].append(item)
        post["foreign"] = "tgme_widget_message_forwarded_from" in part
        out.append(post)
    return out


def channel_posts(channel, since, stopped):
    found, before = {}, ""
    for _ in range(8):
        got = posts(media.http(f"{ROOT}/s/{channel}{before}", timeout=25, stopped=stopped, patience=40).decode("utf-8", "replace"), channel)
        new = [x for x in got if x["n"] not in found]
        found.update({x["n"]: x for x in new})
        if not new or min(x["at"] for x in new) < since:
            break
        before = f"?before={min(x['n'] for x in new)}"
    return [x for x in found.values() if x["at"] >= since and x["items"] and not x["foreign"]]


class FreshMixin:
    def channels(self):
        """Усі канали з позначкою, чи їх увімкнено."""
        from studio import VIDEO_DIR
        try:
            saved = json.loads((VIDEO_DIR / "channels.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            saved = {}
        out = [{**c, "on": c["id"] in saved["on"] if "on" in saved and (not c.get("site") or c["id"] in saved.get("seen", [])) else "proof" in c} for c in CHANNELS]
        return out + [{"id": i, "name": "@" + i, "credit": "@" + i, "own": True, "on": i in saved.get("on", [])} for i in saved.get("own", [])]

    def save_channels(self, body):
        from studio import VideoError
        have = self.channels()
        own = [c["id"] for c in have if c.get("own") and c["id"] not in (body.get("remove") or [])]
        on = {str(i) for i in body["on"]} if isinstance(body.get("on"), list) else {c["id"] for c in have if c["on"]}
        if body.get("add"):
            new = channel_id(str(body["add"]))
            if not new:
                raise VideoError("Вставте посилання на публічний канал, наприклад https://t.me/назва.")
            if not body.get("allowed"):
                raise VideoError("Підтвердьте, що власник каналу дозволив брати його відео.")
            own += [new] if new.lower() not in {c["id"].lower() for c in have} else []
            on.add(new)
        self.save_json("channels.json", {"on": [c for c in [x["id"] for x in CHANNELS] + own if c in on], "own": own, "seen": [c["id"] for c in CHANNELS]})
        return {"channels": self.channels()}

    def fresh(self, p):
        """Ставить свіжі кадри подій у випуск ще до пошуку архівних. Збій Telegram випуску не зупиняє."""
        if p.get("fresh") is not None:
            return
        use = [c for c in self.channels() if c["on"]]
        p["fresh"] = {"used": 0, "links": []}
        if not use and not p.get("clips"):
            return self.save(p)
        self.stage("Шукаю свіжі кадри подій", 0, len(use))
        since, brain = lambda c: (datetime.fromtimestamp(p["created"], timezone.utc) - timedelta(hours=c.get("hours", HOURS))).timestamp(), self.doc_brain(p["model"])
        get = lambda u, h=None: media.http(u, h, 25, self.cancelled.is_set, 40)

        def one(c):
            try:
                got = {"eu-site": official.eu_posts, "white-house": official.wh_posts}[c["id"]](since(c), get) if c.get("site") else channel_posts(c["id"], since(c), self.cancelled.is_set)
                return [{**x, "channel": c} for x in got]
            except Exception as e:
                if not self.cancelled.is_set():
                    self.log(f"⚠️ {c['name']}: сайт не відповів ({str(e)[:80] or type(e).__name__}).")
                return []
        with ThreadPoolExecutor(3) as pool:
            found = [x for xs in pool.map(one, use) for x in xs]
        self.stage("Claude звіряє свіже відео з новинами")
        self.log(f"Свіжих дописів із відео чи фото: {len(found)}.")
        found = sorted(found, key=lambda x: (all(i["photo"] for i in x["items"]), -x["at"]))[:200]
        inside, picked = self.inserted(p), self.ordered(p)
        try:
            pairs = brain.same_event([(i, c["title"], " ".join(c["sentences"])) for i, c in enumerate(p["chapters"]) if c["title"]],
                                     [(n, x["channel"]["name"], f"{datetime.fromtimestamp(x['at'], timezone.utc):%d.%m %H:%M} UTC", "video" if any(not i["photo"] for i in x["items"]) else "photo", x["text"]) for n, x in enumerate(found)]) if found else []
            jobs = []
            for i, c in enumerate(p["chapters"]):
                mine = picked.get(i, [])
                have = {x["items"][0]["page"] for x in mine}
                mine = mine + [found[n] for x in pairs if x["story"] == i for n in dict.fromkeys(x["posts"]) if 0 <= n < len(found) and found[n]["items"][0]["page"] not in have]
                items = [it for _, it in sorted(((j, {**it, "post": x}) for x in mine for j, it in enumerate(sorted(x["items"], key=lambda it: it["photo"]))), key=lambda t: (t[0], t[1]["photo"]))]  # по черзі з кожного допису, щоб один альбом не забрав усе місце
                p["fresh"]["links"] += [{"chapter": c["title"], "page": it["page"], "duration": it["duration"], "name": it["post"]["channel"]["name"], "text": it["post"]["text"][:140]} for it in items if not it["url"]]
                shots = [k for k, s in enumerate(p["shots"]) if s["ch"] == i and k not in inside and "media" not in s]
                if shots and (ready := [it for it in items if it["url"]][:max(PER_STORY, min(12, len(shots)) if picked.get(i) else 0)]):
                    jobs.append((i, shots, ready))
            for n, job in enumerate(jobs):
                self.stage("Ставлю свіжі кадри подій", n, len(jobs))
                p["fresh"]["used"] += self.place(p, brain, *job)
                self.save(p)
        except BrainError:
            p["fresh"] = None  # після ліміту Claude спробуємо знову
            self.save(p)
            raise
        self.log(f"Свіжих кадрів подій у випуску: {p['fresh']['used']}." + (f" Ще роликів, які Telegram віддає лише в застосунку: {len(p['fresh']['links'])}." if p["fresh"]["links"] else ""))
        self.save(p)

    def place(self, p, brain, chapter, shots, items):
        """Завантажує матеріали однієї новини, показує Claude кадри й ріже вибрані уривки."""
        get = lambda u, h=None: media.http(u, h, 40, self.cancelled.is_set, 60)
        from PIL import Image, ImageDraw, ImageOps
        from studio import ffmpeg
        folder = self.dir(p["id"]) / "media"
        folder.mkdir(exist_ok=True)
        frames = []
        for it in items:
            src = folder / f"tg-{it['key']}{'.jpg' if it['photo'] else '.src.mp4'}"
            try:
                if it.get("parts"):  # ролик ЄС лишається на їхньому сервері, береться тільки кадр
                    for t in official.moments(it["duration"], 8):
                        frames.append((it, it["files"], t, official.frame(it, t + 1, folder / f"tg-{it['key']}-{t}-look.jpg", get)))
                    continue
                if not src.exists():
                    part = src.with_suffix(".part")
                    part.write_bytes(media.http(it["url"], timeout=90, stopped=self.cancelled.is_set, patience=60))
                    it["duration"] = self.prepare(part, src) or it["duration"]
                times = [0] if it["photo"] else [t + 1 for t in range(0, max(1, int(it["duration"]) - 4), STEP)]
                room = max(2, min(16, FRAMES // len(items)))  # кожен ролик має місце на аркуші, кадри беруться з усієї його довжини
                times = times if len(times) <= room else [times[round(i * (len(times) - 1) / (room - 1))] for i in range(room)]
                for t in times:
                    look = src if it["photo"] else folder / f"tg-{it['key']}-{t}-look.jpg"
                    if not look.exists():
                        ffmpeg("-ss", t + 1, "-i", src, "-frames:v", 1, "-vf", "scale=640:-2,format=yuvj420p", look)
                    if look.exists():
                        frames.append((it, src, t, look))
            except Exception as e:
                if self.cancelled.is_set():
                    raise
                self.log(f"⚠️ Не вдалося взяти {it['page']}: {str(e)[:80]}")
        frames = frames[:FRAMES]
        if not frames:
            return 0
        w, h, top, cols = 310, 200, 24, 6
        sheet = Image.new("RGB", (w * min(cols, len(frames)), (h + top) * ((len(frames) - 1) // cols + 1)), "#202020")
        draw = ImageDraw.Draw(sheet)
        for n, (it, _, t, look) in enumerate(frames):
            x, y = n % cols * w, n // cols * (h + top)
            draw.text((x + 6, y + 6), f"No {n}", fill="white")
            with Image.open(look) as im:
                sheet.paste(ImageOps.contain(im.convert("RGB"), (w - 6, h - 6)), (x + 3, y + top + 3))
        f = folder.parent / "fresh.jpg"
        sheet.save(f, quality=82)
        try:
            picks = brain.fresh_shots(p["chapters"][chapter]["title"], [(k, p["shots"][k]["text"]) for k in shots],
                                      [(n, f"{'photo' if it['photo'] else f'video at {t} s'}, {it['post']['channel']['name']}: {it['post']['text'][:220]}") for n, (it, _, t, _) in enumerate(frames)], f)
        finally:
            f.unlink(missing_ok=True)
        taken, count, quoted = set(), 0, {}

        def option(n):
            it, src, t, look = frames[n]
            c, day = it["post"]["channel"], time.strftime("%d.%m.%Y", time.localtime(it["post"]["at"]))
            author = c.get("author") or c["credit"] + (" (CC BY 4.0)" if "proof" in c else "")
            return {"id": f"tg-{it['key']}" + ("" if it["photo"] else f"-{t}"), "photo": it["photo"], "duration": 0 if it["photo"] else STEP + 1, **({} if it["photo"] else {"start": t}), **({"parts": True} if it.get("parts") else {}), "source": c["name"] if c.get("site") else "Telegram", "author": author, "page": it["page"],
                    "name": it["post"]["text"][:140], "thumb": f"/api/file?id={p['id']}&name=media/{look.name}", "files": src if it.get("parts") else [(1280, 720, str(src))], "credit": f"{c['credit']}, {day}"}
        for x in picks:
            k, n = x["shot"], x["frame"]
            if k in shots and 0 <= n < len(frames) and n not in taken and "media" not in p["shots"][k]:
                s, it = p["shots"][k], frames[n][0]
                if it["post"]["channel"].get("quote") and not it["photo"] and quoted.get(it["key"], 0) + s["length"] - s.get("hidden", 0) > QUOTE:
                    continue  # без відкритої ліцензії беремо з ролика лише коротку цитату
                if self.take(p, s, option(n), x["x"], x["y"]):
                    taken.add(n)
                    count += 1
                    quoted[it["key"]] = quoted.get(it["key"], 0) + s["length"] - s.get("hidden", 0)
                    s.update(own=True, video=not frames[n][0]["photo"], options=[option(m) for m in dict.fromkeys([n, *range(len(frames))])][:12])
        return count
