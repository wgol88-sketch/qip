"""Голос готового відео по реченнях: послухати, виправити, перезаписати одне речення. Кадри лишаються на місці."""
import json
import shutil
import subprocess
import threading
import time

from tts_worker import GOOD_MATCH, RATE, read_wav, take_key, write_wav

FASTEST = 1.18  # швидше речення звучить поспіхом


def quiet(audio, a, b):
    """Найдовша тиша між секундами a і b: (кінець звуку, початок наступного)."""
    import numpy as np
    lo, hi = max(0, int(a * RATE)), min(len(audio), int(b * RATE))
    still = np.concatenate([[0], (np.abs(audio[lo:hi]) < 1e-4).astype(np.int8), [0]])
    turns = np.flatnonzero(np.diff(still))
    runs = [(y - x, x, y) for x, y in zip(turns[::2], turns[1::2])]
    n, x, y = max(runs, default=(0, 0, 0))
    return (lo + int(x), lo + int(y)) if n >= .08 * RATE else None


class RevoiceMixin:
    def lines(self, p):
        """Речення відео з часом і тим, наскільки голос збігся з текстом."""
        from studio import VIDEO_DIR
        try:
            v = self.speaker(p)
        except Exception:
            v = None
        with self.fix_lock:
            waiting = {(x["ch"], x["n"]) for x in self.fixes.get(p["id"], [])}
        out, known = [], self.spoken_all()
        for i, c in enumerate(p["chapters"]):
            k = 0
            for n, s in enumerate(c["sentences"]):
                size, words = len(s.split()), c.get("words") or []
                score = None
                if v:
                    try:
                        score = json.loads((VIDEO_DIR / "takes" / (take_key(self.spoken(s, p["lang"], known), v, p["lang"]) + ".json")).read_text(encoding="utf-8"))["score"]
                    except (OSError, ValueError, KeyError):
                        pass
                if size and k + size <= len(words):
                    out.append({"ch": i, "n": n, "text": s, "s": words[k]["s"], "e": words[k + size - 1]["e"], "score": score,
                                "doubt": score is not None and score < GOOD_MATCH and s not in p.get("voice_ok", []), "waits": (i, n) in waiting})
                k += size
        return out

    def revoice(self, body):
        """Зайнята цим відео програма перезапише речення між кроками, вільна береться одразу."""
        from studio import VideoError
        p = self.load(body.get("id"))
        if p.get("mode") != "doc" or not p.get("shots"):
            raise VideoError("Спершу дочекайтеся кінця озвучки.")
        pid = p["id"]
        if "ch" in body:
            i, n, text = int(body["ch"]), int(body.get("n", -1)), " ".join(str(body.get("text") or "").split())[:400]
            if not (0 <= i < len(p["chapters"]) and 0 <= n < len(p["chapters"][i]["sentences"])) or p["chapters"][i]["sentences"][n] != body.get("old"):
                raise VideoError("Речення вже змінилося. Закрийте список і відкрийте знову.")
            if not text:
                raise VideoError("Речення порожнє.")
            job = {"ch": i, "n": n, "old": body["old"], "text": text, "ok": bool(body.get("ok"))}
            with self.fix_lock:
                self.fixes[pid] = [x for x in self.fixes.get(pid, []) if (x["ch"], x["n"]) != (i, n)] + [job]
        with self.lock:
            busy = self.job["running"]
            if busy and self.job["project"] != pid:
                with self.fix_lock:
                    self.fixes.pop(pid, None)
                raise VideoError("Програма зараз робить інше відео. Зачекайте, поки воно закінчиться.")
        if not busy and self.fixes.get(pid):
            self.start(pid, lambda: self.apply_voice(self.load(pid), True))
        return {"waits": busy}

    def apply_voice(self, p, alone=False):
        """Виконує чергу виправлень. Викликається там, де проєкт можна безпечно змінювати."""
        from studio import VideoError
        changed = False
        while p.get("shots"):
            with self.fix_lock:
                queue = self.fixes.get(p["id"]) or []
                x = queue[0] if queue else None
            if not x:
                break
            try:
                if x["ok"]:
                    p["voice_ok"] = p.get("voice_ok", []) + [x["old"]]
                else:
                    self.say_again(p, x)
                    changed = p["dirty"] = True
                self.save(p)
            except VideoError as e:
                if self.cancelled.is_set():
                    raise
                if alone:
                    with self.fix_lock:
                        queue.remove(x)
                    raise
                self.log(f"⚠️ Речення «{x['old'][:50]}»: {e}")
            with self.fix_lock:
                if x in self.fixes.get(p["id"], []):
                    self.fixes[p["id"]].remove(x)
        if changed and alone:
            self.log("Голос виправлено. Послухайте й натисніть «Зібрати відео».")
        return changed

    def say_again(self, p, x):
        import numpy as np
        from studio import FPS, VideoError, ffmpeg_exe
        i, n, c = x["ch"], x["n"], p["chapters"][x["ch"]]
        if c["sentences"][n] != x["old"]:
            raise VideoError("Текст уже інший.")
        d, words, shots = self.dir(p["id"]), c["words"], p["shots"]
        k = sum(len(s.split()) for s in c["sentences"][:n])
        size, new_size = len(x["old"].split()), len(x["text"].split())
        flat = [w for ch in p["chapters"] for w in ch["words"]]
        g = sum(len(ch["words"]) for ch in p["chapters"][:i]) + k  # номер першого слова в усьому відео
        first, last = flat[g], flat[g + size - 1]

        # з якого слова починається кожен кадр цього речення
        mine = [j for j, s in enumerate(shots) if s["ch"] == i]
        begin = {j: 0 if j == mine[0] else next((m for m, w in enumerate(words) if w["s"] >= shots[j]["start"] - .002), len(words)) for j in mine}
        cut = {j: m - k for j, m in begin.items() if 0 < m - k < size}
        spread, at = {}, 0
        for j in sorted(cut):
            at = spread[j] = max(at + 1, round(cut[j] * new_size / size))
            if at > new_size - 1:
                raise VideoError("Надто коротко: на це речення припадає кілька кадрів. Напишіть довше.")
        ends = {j: begin.get(j + 1, len(words)) for j in mine}
        inside = self.inserted(p)
        locked = any(j in inside for j in mine if begin[j] < k + size and ends[j] > k)
        if locked and p.get("captions") and x["text"] != x["old"]:
            raise VideoError("Це речення звучить у готовій 3D-сцені з титрами. Його можна лише перезаписати без зміни тексту.")

        part = d / "voice-fix"
        part.mkdir(exist_ok=True)
        try:
            r = self.speak(p, [x["text"]], part, "Перезаписую речення", x["text"] == x["old"])[0]
            say, _ = read_wav(part / r["file"])
            track, _ = read_wav(d / "voice.wav")
            before = quiet(track, flat[g - 1]["s"] if g else 0, first["e"])
            after = quiet(track, last["s"], flat[g + size]["e"] if g + size < len(flat) else p["duration"])
            a = before[1] if before else int(first["s"] * RATE)
            b, following = after or (int(last["e"] * RATE), int(last["e"] * RATE))
            said = r["words"]
            if locked:  # 3D-сцена вже знята під цей час, тому речення має вміститися
                room = max(b - a, following - a - int(.08 * RATE))
                rate = len(say) / room
                if rate > FASTEST:
                    raise VideoError("Речення не вміщується у готову 3D-сцену. Напишіть коротше.")
                if rate > 1:
                    q = subprocess.run([ffmpeg_exe(), "-v", "error", "-y", "-i", str(part / r["file"]), "-af", f"atempo={rate * 1.005:.5f}", "-ac", "1", "-ar", str(RATE), "-c:a", "pcm_s16le", str(part / "fit.wav")], capture_output=True)
                    if q.returncode:
                        raise VideoError("Не вдалося припасувати речення.")
                    k2 = len(say)
                    say, _ = read_wav(part / "fit.wav")
                    say = say[:room]
                    said = [{**w, "s": w["s"] * len(say) / k2, "e": w["e"] * len(say) / k2} for w in said]
                keep = max(b - a, len(say))
                b, delta = a + keep, 0.0
            else:  # зсув на цілі кадри: решта відео не перемальовується
                frames = int(np.ceil((len(say) - (b - a)) / RATE * FPS))
                delta = frames / FPS
                keep = (b - a) + round(delta * RATE)
        finally:
            shutil.rmtree(part, ignore_errors=True)
        peak = float(np.abs(say).max()) if len(say) else 0
        say = say * (.85 / peak) if peak else say
        room = np.zeros(max(keep, len(say)), np.float32)
        room[:len(say)] = say
        track = np.concatenate([track[:a], room, track[b:]])

        t0 = a / RATE
        fresh = [{**w, "s": round(w["s"] + t0, 3), "e": round(w["e"] + t0, 3)} for w in said]
        for w in flat[g + size:]:
            w["s"], w["e"] = round(w["s"] + delta, 3), round(w["e"] + delta, 3)
        c["words"] = words[:k] + fresh + words[k + size:]
        c["sentences"][n] = x["text"]
        c["length"] = c.get("length", 0) + delta
        p["text"] = p.get("text", "").replace(x["old"], x["text"], 1)
        p["duration"] = round(p["duration"] + delta, 3)
        for ch in p["chapters"][i + 1:]:
            if ch.get("start") is not None:
                ch["start"] = round(ch["start"] + delta, 3)
        for j, s in enumerate(shots):
            if s["ch"] > i or j in begin and begin[j] >= k + size:
                s["start"] = round(s["start"] + delta, 3)
                if j in begin:
                    begin[j] += new_size - size
            elif j in spread:
                begin[j] = k + spread[j]
                if not locked:
                    s["start"] = fresh[spread[j]]["s"]
        for j in mine:
            end = begin.get(j + 1, len(c["words"]))
            if begin[j] < k + new_size and end > k:
                shots[j]["text"] = " ".join(w["w"] for w in c["words"][begin[j]:end])
        for s, z in zip(shots, shots[1:] + [{"start": p["duration"]}]):
            s["length"] = round(z["start"] - s["start"], 3)
        tmp = d / "voice.new.wav"
        write_wav(tmp, track)
        tmp.replace(d / "voice.wav")
        p["voiced"] = time.time()
