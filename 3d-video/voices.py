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


LIVE = Path(__file__).resolve().parent / "live"  # зразки голосів, з яких дозволено робити синтез (CC0)
SPEAKERS = {"de": ("thorsten", "Торстен", "живий німецький диктор"), "en": ("joe", "Джо", "живий американець, низький голос"),
            "es": ("dave", "Давід", "живий іспанець, вимова Іспанії"), "sv": ("svensk", "Свен", "шведський голос із Національної бібліотеки Швеції")}
MODELS_LIVE = [("vox", "VoxCPM2", "найновіша модель"), ("parambe", "Parambe", "модель, навчена саме на шведській"), ("chatterbox", "Chatterbox", "інша модель"), ("qwen", "Qwen", "модель, що й у персонажів")]
PASSAGE = {"de": "Samstag, der sechsundzwanzigste Dezember. Nach dem Ende der Waffenruhe wurde Kyjiw in der Nacht erneut angegriffen. Nach Angaben des Rettungsdienstes wurden dreizehn Menschen verletzt. "
                 "Moskau erklärt, man habe ein Heizkraftwerk getroffen. Unabhängig bestätigt ist das nicht.",
           "en": "The ship was only eight months old when the crew heard a sound like a cannon shot. Within minutes a crack had run across the deck and down both sides. Nobody had touched it, and the water was calm. So what breaks a steel hull in two?",
           "es": "El barco tenía solo ocho meses cuando la tripulación oyó un ruido como un cañonazo. En pocos minutos, una grieta cruzó la cubierta y bajó por los dos costados. Nadie lo había tocado y el agua estaba en calma. ¿Qué puede partir en dos un casco de acero?",
           "sv": "Fartyget var bara åtta månader gammalt när besättningen hörde en smäll som från en kanon. På några minuter löpte en spricka över däcket och ner längs båda sidorna. Ingen hade rört det, och vattnet var lugnt. Vad kan bryta ett skrov av stål mitt itu?"}  # той самий уривок різними голосами
# Перші три для кожної країни. Універсальні голоси Qwen записані носіями англійської й китайської.
BEST = {"de": ["live:de:vox", "cast:de:narrator", "cast:de:secret"], "en": ["live:en:vox", "cast:en:narrator", "preset:Ryan"],
        "es": ["live:es:vox", "cast:es:narrator", "cast:es:host"], "sv": ["live:sv:parambe", "live:sv:vox", "cast:sv:narrator"]}
ENGLISH = ("Ryan", "Aiden")


def best(lang):
    return BEST.get(lang) or [f"cast:{lang}:narrator", f"cast:{lang}:host"]


def native(v, lang):
    """Чи це рідна мова голосу. Решта говорить нею з чужою інтонацією."""
    return lang == "en" and v["speaker"] in ENGLISH if v["kind"] == "preset" else v.get("lang", lang) == lang


def live():
    """Один диктор на країну, той самий зразок для кожної моделі."""
    out = []
    for lang, (stem, name, about) in SPEAKERS.items():
        ref, text = LIVE / f"{stem}.wav", LIVE / f"{stem}.txt"
        if ref.exists() and text.exists():
            said = text.read_text(encoding="utf-8").strip()
            out += [{"id": f"live:{lang}:{key}", "name": f"{name} · {model}", "about": f"{about}, {what}", "kind": "live", "lang": lang, "engine": key, "ref_audio": str(ref), "ref_text": said, "ref_lang": lang}
                    for key, model, what in MODELS_LIVE if (key != "qwen" or ENGINES.get(lang, "qwen") == "qwen") and (key != "parambe" or lang == "sv")]
    return out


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
