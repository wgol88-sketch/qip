"""Голоси: персонажі за країнами, рушії для мов і фрази для проб."""
from pathlib import Path

# мова озвучки -> рушій; решту мов говорить Qwen3-TTS
ENGINES = {"sv": "chatterbox", "uk": "say"}
COUNTRIES = {"en": "США · English", "de": "Німеччина · Deutsch", "es": "Іспанія · Español", "sv": "Швеція · Svenska", "fr": "Франція · Français",
             "it": "Італія · Italiano", "pt": "Бразилія · Português", "ru": "Російська", "uk": "Україна · Українська"}
NATIVE = {"en": "American, General American accent", "de": "German, clear standard High German pronunciation", "es": "Spaniard from Madrid, Castilian Spanish pronunciation", "sv": "Swede, soft melodic Swedish accent",
          "fr": "French, standard Parisian pronunciation", "it": "Italian, standard Italian pronunciation", "pt": "Brazilian, neutral Brazilian Portuguese pronunciation", "ru": "Russian, neutral standard pronunciation"}
CAST = [
    ("narrator", "Оповідач", "чоловік 45 років, глибокий спокійний голос", "Male documentary narrator, about 45, deep warm resonant voice, calm and confident, unhurried"),
    ("veteran", "Ветеран", "чоловік 70 років, хрипкий, багато бачив", "Elderly man, about 70, low gravelly weathered voice, warm, speaks slowly like someone remembering his own life"),
    ("reporter", "Репортер", "чоловік 35 років, чіткий і енергійний", "Male news reporter, about 35, clear bright baritone, crisp articulation, energetic and engaged"),
    ("secret", "Таємничий", "чоловік 50 років, тихий, з напругою", "Male storyteller, about 50, low hushed intimate voice, quiet tension, as if sharing a secret late at night"),
    ("host", "Оповідачка", "жінка 40 років, теплий довірливий голос", "Female documentary narrator, about 40, warm rich alto voice, calm, trustworthy and thoughtful"),
    ("young", "Молода ведуча", "жінка 27 років, жвава й світла", "Young female presenter, about 27, bright friendly voice, lively natural conversational delivery"),
]


LIVE = Path(__file__).resolve().parent / "live"  # записи справжніх дикторів, які дозволили робити з них синтез (CC0)
LIVE_ENGINES = [("vox", "VoxCPM2", "живий диктор, найновіша модель"), ("chatterbox", "Chatterbox", "той самий диктор, інша модель"), ("qwen", "Qwen", "той самий диктор, модель, що й у персонажів")]
PASSAGE = {"de": "Samstag, der sechsundzwanzigste Dezember. Nach dem Ende der Waffenruhe wurde Kyjiw in der Nacht erneut angegriffen. Nach Angaben des Rettungsdienstes wurden dreizehn Menschen verletzt. "
                 "Moskau erklärt, man habe ein Heizkraftwerk getroffen. Unabhängig bestätigt ist das nicht."}  # уривок новин для порівняння голосів


def live():
    """Справжній німецький диктор, той самий запис для кожної моделі."""
    ref, text = LIVE / "thorsten.wav", LIVE / "thorsten.txt"
    if not (ref.exists() and text.exists()):
        return []
    said = text.read_text(encoding="utf-8").strip()
    return [{"id": f"live:de:{key}", "name": f"Торстен · {name}", "about": about, "kind": "live", "lang": "de", "engine": key, "ref_audio": str(ref), "ref_text": said, "ref_lang": "de"} for key, name, about in LIVE_ENGINES]


def engine(lang, voice=None):
    return (voice or {}).get("engine") or ENGINES.get(lang, "qwen")


def cast():
    return [{"id": f"cast:{lang}:{role}", "name": name, "about": about, "kind": "cast", "lang": lang, "role": role,
             "design": f"{look}. Native {who}. Natural human speech, studio recording, no music."}
            for lang, who in NATIVE.items() for role, name, about, look in CAST]


def speaks(v, lang):
    """Чи може цей голос озвучити цю мову."""
    kind = v["kind"]
    if kind == "say" or lang == "uk":
        return kind == "say" and lang == "uk"
    return v["lang"] == lang if kind in ("cast", "live") else engine(lang) == "qwen" if kind == "preset" else True
