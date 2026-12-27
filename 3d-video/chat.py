"""Чат біля відео: зауваження до кадрів приймаються будь-коли, навіть поки програма шукає чи монтує."""
import json
import threading
import time

import media
from brain import BrainError
from docstudio import COLS, ROWS

MOST = 60  # стільки кадрів змінює одне повідомлення


class ChatMixin:
    chat_lock = threading.RLock()

    def chat(self, pid):
        try:
            return json.loads((self.dir(pid) / "chat.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []

    def chat_save(self, pid, messages):
        f = self.dir(pid) / "chat.json"
        part = f.with_suffix(".part")
        part.write_text(json.dumps(messages[-200:], ensure_ascii=False), encoding="utf-8")
        part.replace(f)

    def view_chat(self, pid):
        self.load(pid)
        return {"messages": self.chat(pid)}

    def say(self, body):
        """Зберігає повідомлення. Вільна програма береться за нього одразу, зайнята прочитає між кроками."""
        from studio import VideoError
        pid, text = body.get("id"), str(body.get("text") or "").strip()[:2000]
        p = self.load(pid)
        if p.get("mode") != "doc":
            raise VideoError("Чат працює для відео з фото й відеокадрами.")
        with self.chat_lock:
            messages = self.chat(pid)
            if text:
                messages.append({"who": "me", "text": text, "at": time.time(), "state": "wait"})
                self.chat_save(pid, messages)
        started = False
        if any(m.get("state") == "wait" for m in messages) and self.planned(p) and not self.job["running"]:
            try:
                self.start(pid, self.chat_job, pid)
                started = True
            except VideoError:  # щойно почалося інше завдання
                pass
        return {"messages": messages, "started": started}

    @staticmethod
    def planned(p):
        return bool(p.get("shots")) and all("planned" in c for c in p["chapters"])

    def chat_job(self, pid):
        self.chat_turn(self.load(pid))

    def heed(self, p):
        """Те саме посеред іншої роботи: ліміт Claude не зупиняє її, повідомлення чекає далі."""
        spoken = self.apply_voice(p)
        try:
            return self.chat_turn(p) or spoken
        except BrainError as e:
            if self.cancelled.is_set():
                raise
            self.log(f"⚠️ Чат відповість пізніше: {e}")
            return spoken

    def chat_turn(self, p):
        """Виконує все, що назбиралося в чаті. Викликається там, де проєкт можна безпечно змінювати. True, якщо кадри змінилися."""
        changed = False
        while self.planned(p):
            with self.chat_lock:
                messages = self.chat(p["id"])
                waiting = [m for m in messages if m.get("state") == "wait"]
            if not waiting:
                break
            self.stage("Claude читає ваше повідомлення")
            try:
                reply, done = self.obey(p, "\n".join(m["text"] for m in waiting), [m for m in messages if m.get("state") != "wait"][-8:])
            except media.MediaError:
                reply, done = "Сайти з фото й відео зараз не відповідають, тому ці кадри лишилися як були. Повторіть прохання за кілька хвилин.", []
            changed |= bool(done)
            ids = {m["at"] for m in waiting}
            with self.chat_lock:  # за цей час могли написати ще
                messages = self.chat(p["id"])
                for m in messages:
                    if m["at"] in ids and m.get("state") == "wait":
                        m["state"] = "done"
                self.chat_save(p["id"], messages + [{"who": "claude", "text": reply, "at": time.time(), "shots": [k + 1 for k in done]}])
        return changed

    def obey(self, p, text, history):
        shots, inside, brain = p["shots"], self.inserted(p), self.doc_brain(p["model"])

        def now(k):
            s, m = shots[k], shots[k].get("media")
            if k in inside:
                return "3D scene, cannot be changed here"
            if not m:
                return "map" if s.get("map") else "not searched yet" if "media" not in s else "no picture"
            name = next((o.get("name", "") for o in s.get("options", []) if o["id"] == m["id"]), "")
            return f"{'photo' if m['photo'] else 'video'}, {m['source']}{', ' + ' '.join(name.split())[:80] if name else ''}"
        out = brain.desk(p["title"], [(k + 1, s["text"], s.get("show", "")[:120], now(k), (s.get("graphic") or {}).get("type", "")) for k, s in enumerate(shots)],
                   [(m["who"], m["text"]) for m in history], text, p.get("rule", ""))
        if out["rule"].strip() != p.get("rule", ""):
            p["rule"] = out["rule"].strip()[:400]
        todo, want, done, later = [], {}, [], []
        for x in out["shots"][:MOST]:
            k = x["shot"] - 1
            if not 0 <= k < len(shots) or k in inside or k in want or k in done:
                continue
            s = shots[k]
            if x["action"] == "nographic":
                if s.get("graphic"):
                    s["graphic"] = None
                    done.append(k)
            elif x["action"] == "back":
                if s.get("back"):
                    s["media"], s["back"], s["own"] = s["back"], s.get("media"), True
                    s["no"] = [i for i in s.get("no", []) if i != s["media"]["id"]]
                    s.pop("weak", None)
                    done.append(k)
            elif queries := [q.strip()[:120] for q in x["queries"] if q.strip()][:4]:
                plan = {"show": x["show"][:400] or s.get("show", ""), "queries": queries, "kind": x["kind"]}
                if "media" not in s:  # ще не шукали: просто міняємо план
                    if not s.get("map"):
                        s.update(show=plan["show"], queries=queries, picks=[])
                        if x["kind"] != "any":
                            s["video"] = x["kind"] == "video"
                        s.pop("was", None)
                        later.append(k)
                else:
                    want[k] = plan
                    todo.append(k)
        if done:
            p["dirty"] = True
        self.save(p)
        got = []
        for at in range(0, len(todo), ROWS):
            self.stage("Міняю кадри за вашим проханням", at, len(todo))
            got += self.exchange(p, todo[at:at + ROWS], want, brain)
            self.save(p)
        done = sorted(done + got)
        kept = [k for k in todo if k not in got]
        say = lambda ks: ", ".join(str(k + 1) for k in ks)
        lines = [out["reply"].strip()]
        if done:
            lines.append(f"Змінено кадри: {say(done)}.")
        if later:
            lines.append(f"Врахую під час пошуку, кадри: {say(sorted(later))}.")
        if kept:
            lines.append(f"Нічого кращого не знайшлося, лишив як було: {say(kept)}. Опишіть, що там має бути, або поставте свій файл через «Замінити».")
        return "\n".join(x for x in lines if x), done

    def exchange(self, p, batch, want, brain):
        """Два кола пошуку. Старий кадр лишається, якщо доречної заміни немає. Повертає змінені кадри."""
        shots, look, changed = p["shots"], list(batch), []
        queries = {k: want[k]["queries"] for k in batch}
        for turn in range(2):
            used = self.refused(p) | {s["media"]["id"] for s in shots if s.get("media")}

            def search(k):
                kind = want[k]["kind"]
                only = kind == "video" or kind == "any" and p.get("footage", False)
                found = media.search(queries[k], kind == "video" or only, self.sources(p), self.log, self.cancelled.is_set, p["aspect"] == "9:16", COLS, used, only)
                return [x for x in found if kind != "photo" or x["photo"]]
            got = {k: search(k) for k in look}
            seen = {**p, "shots": [{**s, "show": want[k]["show"]} if k in want else s for k, s in enumerate(shots)]}
            rows = {r["row"]: r for r in self.look_at(seen, got, brain)}
            missing = []
            for k in look:
                s, r = shots[k], rows.get(k) or {"best": [], "retry": []}
                old = s.get("media")
                for it in [got[k][i] for i in r["best"] if 0 <= i < len(got[k])]:
                    if it["id"] not in used and self.take(p, s, it, r["x"], r["y"]):
                        used.add(it["id"])
                        s.update(show=want[k]["show"], queries=queries[k], video=not it["photo"], own=True)
                        if old:
                            s["back"], s["no"] = old, (s.get("no", []) + [old["id"]])[-20:]
                        s["options"] = (got[k] + [o for o in s.get("options", []) if o["id"] not in {x["id"] for x in got[k]}])[:COLS * 2]
                        p["dirty"] = True
                        changed.append(k)
                        break
                else:
                    missing.append(k)
                    queries[k] = r["retry"][:3] or queries[k][::-1]
            look = missing
            if not look:
                break
        return changed

    @staticmethod
    def refused(p):
        """Відхилене автором не повертається в жоден кадр."""
        return {i for s in p["shots"] for i in s.get("no", [])}
