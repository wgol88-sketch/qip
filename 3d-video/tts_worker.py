"""Окремий процес для голосу: Qwen3-TTS + Whisper через mlx-audio (Mac на чипах Apple).

Запуск: python tts_worker.py job.json
Прогрес і результат друкуються рядками JSON із префіксом @@.
Окремий процес звільняє пам'ять Mac, щойно озвучка готова.
"""
import difflib
import gc
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import wave
from pathlib import Path

import numpy as np

MODELS = {
    "preset": "mlx-community/Qwen3-TTS-12Hz-1.7B-CustomVoice-6bit",
    "design": "mlx-community/Qwen3-TTS-12Hz-1.7B-VoiceDesign-bf16",
    "clone": "mlx-community/Qwen3-TTS-12Hz-1.7B-Base-bf16",
    "multi": "mlx-community/chatterbox-multilingual-v3",  # шведська: Qwen3-TTS її не знає
    "parambe": ("Parambe/Chatterbox-Swedish-Parambe-V1", "parambe_swedish_v1.safetensors"),  # шведське донавчання Chatterbox v2
    "vox": "mlx-community/VoxCPM2-8bit",
    "whisper": "mlx-community/whisper-large-v3-turbo-asr-fp16",
}
RATE = 48000  # VoxCPM2 говорить у 48 кГц; решта моделей у 24 кГц, їхній звук перераховується
GOOD_MATCH = 0.8
MAX_TRIES = 3


def emit(kind, **data):
    print("@@" + json.dumps({"type": kind, **data}, ensure_ascii=False), flush=True)


def norm(word):
    return re.sub(r"[^\w]", "", word.lower().replace("ё", "е"))


def resample(audio, rate):
    if rate == RATE or not len(audio):
        return audio
    n, m = len(audio), round(len(audio) * RATE / rate)
    f = np.fft.rfft(audio)
    out = np.zeros(m // 2 + 1, f.dtype)
    k = min(len(f), len(out))
    out[:k] = f[:k]
    return (np.fft.irfft(out, m) * (m / n)).astype(np.float32)


def sound(results, name):
    """Збирає відповідь моделі в один запис зі спільною частотою."""
    parts = [resample(np.array(r.audio, dtype=np.float32).reshape(-1), getattr(r, "sample_rate", None) or 24000) for r in results]
    if not parts:
        raise RuntimeError(f"{name} не повернув звук.")
    return trim(np.concatenate(parts))


def read_wav(path):
    with wave.open(str(path), "rb") as w:
        data = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
        if w.getnchannels() > 1:
            data = data.reshape(-1, w.getnchannels()).mean(axis=1)
        return resample(data, w.getframerate()), RATE


def write_wav(path, audio, rate=RATE):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes((np.clip(audio, -1, 1) * 32767).astype(np.int16).tobytes())


def trim(audio, rate=RATE, pad=0.04):
    """Прибирає тишу на краях."""
    if not len(audio):
        return audio
    loud = np.where(np.abs(audio) > max(0.008, np.abs(audio).max() * 0.02))[0]
    if not len(loud):
        return audio
    p = int(pad * rate)
    return audio[max(0, loud[0] - p): loud[-1] + p]


def align(text, heard, duration):
    """Час для кожного слова оригінального тексту. heard: [(слово, початок, кінець)] від Whisper.

    Повертає (слова, збіг 0..1). Слова, яких Whisper не почув так само, отримують час між сусідами.
    """
    words = text.split()
    a = [norm(w) for w in words]
    pairs = [(norm(w), s, e) for w, s, e in heard if norm(w)]
    b = [p[0] for p in pairs]
    match = difflib.SequenceMatcher(None, a, b, autojunk=False)
    times = [None] * len(words)
    for i, j, n in match.get_matching_blocks():
        for k in range(n):
            times[i + k] = (pairs[j + k][1], pairs[j + k][2])
    i = 0
    while i < len(words):
        if times[i] is not None:
            i += 1
            continue
        j = i
        while j < len(words) and times[j] is None:
            j += 1
        left = times[i - 1][1] if i else 0.0
        right = max(left, times[j][0] if j < len(words) else duration)
        size = [len(w) + 1 for w in words[i:j]]
        t = left
        for k, n in enumerate(size):
            step = (right - left) * n / sum(size)
            times[i + k] = (t, t + step)
            t += step
        i = j
    out, last = [], 0.0
    for w, (s, e) in zip(words, times):
        s = min(max(s, last), duration)
        e = min(max(e, s), duration)
        out.append({"w": w, "s": round(s, 3), "e": round(e, 3)})
        last = s
    # Whisper пише числа цифрами («1942»), а в тексті вони словами: таке місце не є помилкою вимови
    x, y, spoken = [], [], 0
    digits = lambda ws: any(c.isdigit() for w in ws for c in w)
    for op, i, j, k, n in match.get_opcodes():
        if op == "replace" and digits(a[i:j]) != digits(b[k:n]) and j - i <= 6 and n - k <= 6:
            spoken += j - i
        else:
            x, y = x + a[i:j], y + b[k:n]
    ratio = lambda p, q: difflib.SequenceMatcher(None, "".join(p), "".join(q), autojunk=False).ratio()
    score = ratio(a, b)
    if spoken and x and y:  # решта речення має збігтися сама
        score = max(score, ratio(x, y))
    return out, score


class Whisper:
    def __init__(self):
        emit("log", text="Завантажую Whisper (першого разу близько 1,6 ГБ)…")
        from mlx_audio.stt.utils import load
        self.model = load(MODELS["whisper"])

    def words(self, path, lang):
        result = self.model.generate(str(path), language=lang, word_timestamps=True)
        return [(w["word"], float(w["start"]), float(w["end"]))
                for seg in (result.segments or []) for w in seg.get("words", [])]

    def text(self, path, lang):
        return self.model.generate(str(path), language=lang).text.strip()


class Qwen:
    def __init__(self, kind):
        emit("log", text="Завантажую Qwen3-TTS (першого разу кілька гігабайтів)…")
        from mlx_audio.tts.utils import load_model
        self.model = load_model(MODELS[kind])

    def speak(self, text, language, **kw):
        kw = {k: v for k, v in kw.items() if v}
        return sound(self.model.generate(text, lang_code=language, **kw), "Qwen3-TTS")


class Chatterbox:
    def __init__(self):
        emit("log", text="Завантажую Chatterbox (першого разу близько 2,7 ГБ)…")
        from mlx_audio.tts.utils import load_model
        self.model = load_model(MODELS["multi"])

    def speak(self, text, lang, ref, native):
        # зразок іншою мовою лишив би її акцент, тому вплив зразка на вимову вимикаємо
        return sound(self.model.generate(text, lang_code=lang, ref_audio=ref, exaggeration=0.5, cfg_weight=0.5 if native else 0.0), "Chatterbox")


class Parambe(Chatterbox):
    """Chatterbox, у якого мовна частина (T3) навчена на сотнях годин шведської. Решта моделі та сама."""

    def __init__(self):
        super().__init__()
        emit("log", text="Завантажую шведську модель Parambe (першого разу близько 3,2 ГБ)…")
        import mlx.core as mx
        from huggingface_hub import hf_hub_download
        from mlx.utils import tree_flatten
        weights = {k[3:]: v for k, v in mx.load(hf_hub_download(*MODELS["parambe"])).items() if k.startswith("t3.")}
        t3 = self.model.t3
        weights, want = t3.sanitize(weights), dict(tree_flatten(t3.parameters()))
        # lm_head у цій моделі не вживається, його немає і в основній
        wrong = [k for k in want if k != "tfmr.lm_head.weight" and (k not in weights or weights[k].shape != want[k].shape)]
        if wrong:
            raise RuntimeError(f"Модель Parambe не підходить до цієї версії Chatterbox: {wrong[0]}.")
        t3.load_weights(list(weights.items()), strict=False)
        mx.eval(t3.parameters())
        # її вчили на тексті малими літерами, як у Chatterbox v2; основна модель версії 3 розрізняє великі
        self.model.config.text_preprocessing = self.model.mtl_tokenizer.text_preprocessing = "legacy"


CLONERS = {"chatterbox": Chatterbox, "parambe": Parambe}


class Vox:
    def __init__(self):
        emit("log", text="Завантажую VoxCPM2 (першого разу близько 3,2 ГБ)…")
        from mlx_audio.tts.utils import load_model
        self.model = load_model(MODELS["vox"])

    def speak(self, text, ref):
        return sound(self.model.generate(text, ref_audio=str(ref), inference_timesteps=10, cfg_value=2.0), "VoxCPM2")


def louder(audio):
    peak = float(np.abs(audio).max()) if len(audio) else 0
    return audio * (0.85 / peak) if peak else audio


def shape(path, speed, pitch, ffmpeg):
    """Змінює швидкість і висоту голосу незалежно одне від одного."""
    if speed == 1 and pitch == 1:
        return
    out = Path(path).with_suffix(".tempo.wav")
    r = subprocess.run([ffmpeg, "-v", "error", "-y", "-i", str(path), "-af", f"asetrate={round(RATE * pitch)},aresample={RATE},atempo={speed / pitch:.5f}", "-ac", "1", "-ar", str(RATE), "-c:a", "pcm_s16le", str(out)],
                       capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError("Не вдалося змінити звучання: " + r.stderr[-200:])
    out.replace(path)


def take_key(text, voice, lang):
    """Ім'я запису одного речення: той самий текст тим самим голосом записується один раз."""
    return hashlib.sha1(json.dumps([text, lang] + [voice.get(k) or "" for k in ("kind", "speaker", "style", "ref_audio", "ref_text")] + ([voice["engine"]] if voice.get("engine") else []), ensure_ascii=False).encode()).hexdigest()[:24]


def say(text, voice, path):
    """Системний голос macOS: запасний варіант і для мов, яких немає в Qwen3-TTS."""
    cmd = ["say", "--file-format=WAVE", f"--data-format=LEI16@{RATE}", "-o", str(path)]
    if voice:
        cmd += ["-v", voice]
    r = subprocess.run(cmd + ["--", text], capture_output=True, text=True)
    if r.returncode or not Path(path).exists():
        raise RuntimeError(f"Голос macOS «{voice}» недоступний. Додайте його: Системні налаштування → "
                           "Доступність → Озвучення вмісту → Системний голос.")
    return trim(read_wav(path)[0])


def job_speak(job):
    out, voice = Path(job["out"]), job["voice"]
    lang, sentences = job["lang"], job["sentences"]
    said = job.get("said") or {}  # речення з цифрами, записані так, як їх вимовляють
    takes = Path(job["takes"])
    takes.mkdir(parents=True, exist_ok=True)
    make = whisper = None

    def load():  # моделі потрібні, лише коли є що записувати
        nonlocal make, whisper
        if voice["kind"] == "say":
            make = lambda text, path: say(text, voice.get("speaker"), path)
        elif job.get("engine") in CLONERS:
            multi = CLONERS[job["engine"]]()
            make = lambda text, path: multi.speak(text, lang, voice["ref_audio"], voice.get("ref_lang") == lang)
        elif job.get("engine") == "vox":
            vox = Vox()
            make = lambda text, path: vox.speak(text, voice["ref_audio"])
        else:
            qwen = Qwen(voice["kind"])
            opts = ({"voice": voice["speaker"], "instruct": voice.get("style")} if voice["kind"] == "preset"
                    else {"ref_audio": voice["ref_audio"], "ref_text": voice["ref_text"]})
            make = lambda text, path: qwen.speak(text, job["language"], **opts)
        try:
            whisper = Whisper()
        except Exception as e:
            emit("log", text=f"Whisper недоступний ({e}). Час слів буде приблизним.")

    def record(i, text, take):
        best, path = None, out / f"raw{i:03}.wav"
        for attempt in range(MAX_TRIES if whisper and voice["kind"] != "say" else 1):
            audio = make(said.get(text, text), path)
            write_wav(path, audio)
            duration = len(audio) / RATE
            words, score = align(text, whisper.words(path, lang) if whisper else [], duration)
            if best is None or score > best[0]:
                best = (score, audio, words, duration)
            if not whisper or score >= GOOD_MATCH:
                break
            emit("log", text=f"Речення {i + 1} «{text[:60]}»: голос збігся з текстом на {score:.0%}, пробую ще раз.")
        score, audio, words, duration = best
        path.unlink(missing_ok=True)
        if whisper and score < GOOD_MATCH:
            emit("log", text=f"⚠️ Речення {i + 1} «{text[:60]}»: прослухайте, голос може відрізнятися від тексту ({score:.0%}).")
        part = take.with_suffix(".part")
        write_wav(part, audio)
        part.replace(take)
        take.with_suffix(".json").write_text(json.dumps({"words": words, "duration": duration, "score": round(score, 2) if whisper else None}, ensure_ascii=False), encoding="utf-8")

    result = []
    for i, text in enumerate(sentences):
        emit("progress", done=i, total=len(sentences))
        take, path = takes / (take_key(said.get(text, text), voice, lang) + ".wav"), out / f"s{i:03}.wav"
        note = take.with_suffix(".json")
        if job.get("fresh") or not (take.exists() and note.exists()):
            if make is None:
                load()
            note.unlink(missing_ok=True)
            record(i, text, take)
        for f in (take, note):
            os.utime(f)
        info = json.loads(note.read_text(encoding="utf-8"))
        write_wav(path, read_wav(take)[0])  # давні записи мають іншу частоту
        shape(path, job.get("speed", 1), job.get("pitch", 1), job.get("ffmpeg"))
        duration = len(read_wav(path)[0]) / RATE
        k = duration / info["duration"] if info["duration"] else 1  # слова зсуваються разом зі швидкістю
        result.append({"text": text, "file": path.name, "duration": round(duration, 3), "score": info["score"],
                       "words": [{**w, "s": round(w["s"] * k, 3), "e": round(w["e"] * k, 3)} for w in info["words"]]})
    emit("result", sentences=result)


def job_samples(job):
    """Короткі проби кількох голосів; модель завантажується один раз на кожен вид голосу."""
    todo = sorted(job["voices"], key=lambda v: (v["kind"], v.get("engine", "")))
    model = kind = None

    def use(name, make):
        nonlocal model, kind
        if kind != name:
            model = None  # спершу звільнити пам'ять попередньої моделі
            model, kind = make(), name
        return model

    def keep(audio, out):
        part = Path(out).with_suffix(".part.wav")
        write_wav(part, louder(audio))  # та сама гучність, що й у відео
        part.replace(out)
    new = [v for v in todo if v["kind"] == "cast" and not Path(v["ref_audio"]).exists()]
    total, done = len(todo) + len(new), 0
    for v in new:  # образ персонажа створюється раз, далі він говорить тим самим голосом
        emit("progress", done=done, total=total)
        keep(use("design", lambda: Qwen("design")).speak(v["ref_text"], v["ref_language"], instruct=v["design"]), v["ref_audio"])
        done += 1
    for v in todo:
        emit("progress", done=done, total=total)
        done += 1
        if v["kind"] == "say":
            audio = say(job["sample"], v["speaker"], Path(v["out"]).with_suffix(".part.wav"))
        elif (v.get("engine") or job.get("engine")) in CLONERS:
            name = v.get("engine") or job["engine"]
            audio = use(name, CLONERS[name]).speak(job["sample"], job["lang"], v["ref_audio"], v.get("ref_lang") == job["lang"])
        elif v.get("engine") == "vox":
            audio = use("vox", Vox).speak(job["sample"], v["ref_audio"])
        elif v["kind"] == "cast":
            audio = read_wav(v["ref_audio"])[0]
        else:
            audio = use(v["kind"], lambda: Qwen(v["kind"])).speak(job["sample"], job["language"], **({"voice": v["speaker"], "instruct": v.get("style")} if v["kind"] == "preset" else {"ref_audio": v["ref_audio"], "ref_text": v["ref_text"]}))
        keep(audio, v["out"])
    emit("result", done=len(todo))


def job_compare(job):
    """Той самий уривок різними моделями, речення за реченням, як у відео. Помилка однієї моделі не зупиняє решту."""
    done, total = 0, len(job["voices"]) * len(job["sentences"])
    for v in job["voices"]:
        out = Path(v["out"])
        try:
            if v["engine"] == "vox":
                model = Vox()
                make = lambda text: model.speak(text, v["ref_audio"])
            elif v["engine"] in CLONERS:
                model = CLONERS[v["engine"]]()
                make = lambda text: model.speak(text, job["lang"], v["ref_audio"], v.get("ref_lang") == job["lang"])
            else:
                model = Qwen(v["kind"])
                kw = {"voice": v["speaker"], "instruct": v.get("style")} if v["kind"] == "preset" else {"ref_audio": v["ref_audio"], "ref_text": v["ref_text"]}
                make = lambda text: model.speak(text, job["language"], **kw)
            chunks, took = [], 0
            for s in job["sentences"]:
                emit("progress", done=done, total=total)
                t = time.time()
                chunks += [louder(make(s)), np.zeros(int(.24 * RATE), np.float32)]
                took += time.time() - t
                done += 1
            audio = np.concatenate(chunks)
            part = out.with_suffix(".part.wav")
            write_wav(part, audio)
            out.with_suffix(".json").write_text(json.dumps({"took": round(took, 1), "length": round(len(audio) / RATE, 1)}), encoding="utf-8")
            part.replace(out)
        except ModuleNotFoundError:
            raise
        except Exception as e:
            emit("log", text=f"⚠️ {v['name']}: не вдалося озвучити ({str(e)[:200] or type(e).__name__}).")
        model = make = None  # звільнити пам'ять до наступної моделі
        gc.collect()
    emit("result", done=done)


def job_design(job):
    audio = Qwen("design").speak(job["sample"], job["language"], instruct=job["description"])
    write_wav(job["out"], audio)
    emit("result", duration=len(audio) / RATE)


def job_transcribe(job):
    emit("result", text=Whisper().text(job["audio"], job["lang"]))


if __name__ == "__main__":
    task = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    try:
        {"speak": job_speak, "samples": job_samples, "compare": job_compare, "design": job_design, "transcribe": job_transcribe}[task["mode"]](task)
    except ModuleNotFoundError as e:
        emit("error", text=f"Не встановлено {e.name}. Запустіть програму через «Запустити.command» на Mac із чипом Apple.")
        sys.exit(1)
    except Exception as e:
        emit("error", text=str(e) or type(e).__name__)
        sys.exit(1)
