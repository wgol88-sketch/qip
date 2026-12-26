"""Хуманайзер: ознаки машинного тексту, які можна знайти без ШІ."""
import re
import statistics

# слів за секунду; після кожної озвучки уточнюється за справжнім голосом
PACE = {"en": 2.35, "de": 1.65, "ru": 1.9, "uk": 1.9}


def pace(lang):
    return PACE.get(lang, 2.2)

# Ознаки машинного тексту: (мова, вираз, пояснення)
CLICHES = [
    ("en", r"\b(delve|tapestry|testament to|in today's (?:fast-paced )?world|game.?changer|ever-evolving|unlock the|embark on|"
           r"it'?s worth noting|in conclusion|little did (?:he|she|they) know|buckle up|dive (?:in|into|deep)|realm of|"
           r"crucial role|pivotal|seamless(?:ly)?|the rest is history)\b"),
    ("ru", r"(в современном мире|стоит отметить|важно понимать|играет (?:важную|ключевую) роль|не просто [^.,]{2,40}, а|"
           r"погрузимся|давайте разбер[её]мся|в заключение|является неотъемлемой|настоящий прорыв)"),
    ("uk", r"(у сучасному світі|варто зазначити|важливо розуміти|відіграє (?:важливу|ключову) роль|не просто [^.,]{2,40}, а|"
           r"зануримося|давайте розберемося|на завершення|є невід'ємною|справжній прорив)"),
    ("es", r"(en el mundo actual|cabe destacar|es importante (?:destacar|entender)|juega un papel (?:clave|crucial|fundamental)|"
           r"sumérgete|en conclusión|un antes y un después|no es solo [^.,]{2,40}, (?:es|sino))"),
    ("de", r"(in der heutigen (?:zeit|welt)|es ist wichtig zu|spielt eine (?:wichtige|entscheidende) rolle|tauchen wir ein|"
           r"zusammenfassend|nicht nur [^.,]{2,40}, sondern)"),
    ("fr", r"(dans le monde d'aujourd'hui|il est important de|joue un rôle (?:clé|crucial)|plongeons|en conclusion)"),
    ("it", r"(nel mondo di oggi|è importante (?:notare|capire)|gioca un ruolo (?:chiave|cruciale)|immergiamoci|in conclusione)"),
    ("sv", r"(i dagens (?:värld|samhälle)|det är viktigt att|spelar en (?:viktig|avgörande) roll|låt oss dyka|sammanfattningsvis|inte bara [^.,]{2,40}, utan)"),
    ("pt", r"(no mundo (?:atual|de hoje)|vale (?:a pena )?(?:destacar|ressaltar)|desempenha um papel|mergulhe|em conclusão)"),
]


# крапка після цих слів не закінчує речення: ініціали, скорочення, німецькі порядкові числа («Am 7. Dezember»)
ABBR = re.compile(r"(?:(?<!\w)[^\W\d_]|\b(?:Mr|Mrs|Dr|St|vs|No|Prof|ca|bzw|Nr|Mio|Mrd|Abb|usw|evtl|inkl|max|min|geb|gest))\.$")
ORDINAL = re.compile(r"(?:^|\s)\d{1,2}\.$")
AFTER = re.compile(r"(?:Januar|Jänner|Februar|März|April|Mai|Juni|Juli|August|September|Oktober|November|Dezember|Jahrhundert|Weltkrieg|Jahrestag|Flotte|Division|Stock|Deck)")
BEFORE = re.compile(r"\b(?:[Aa]m|[Vv]om|[Bb]eim|[Zz]um|[Zz]ur|[Ii]m|[Dd]em|[Dd]es)\s\d{1,2}\.$")


def join_abbr(parts):
    """Склеює те, що розрізала крапка всередині речення."""
    out = []
    for p in parts:
        if out and (ABBR.search(out[-1]) or (ORDINAL.search(out[-1]) and (AFTER.match(p) or BEFORE.search(out[-1])))):
            out[-1] += " " + p
        else:
            out.append(p)
    return out


def sentences(text):
    return join_abbr([s for s in re.split(r"(?<=[.!?…])\s+", text.strip()) if re.search(r"\w", s)])


def robotic(text, lang):
    """Список ознак, за якими текст звучить машинно. Порожній список означає, що зауважень немає."""
    issues, low = [], text.lower().replace("’", "'")
    for code, pattern in CLICHES:
        if code == lang:
            for m in dict.fromkeys(x.group(0) for x in re.finditer(pattern, low)):
                issues.append(f"штамп «{m}»")
    lengths = [len(s.split()) for s in sentences(text)]
    if len(lengths) >= 6 and statistics.pstdev(lengths) < 3:
        issues.append("усі речення однакової довжини")
    if lengths and max(lengths) > 26:
        issues.append(f"задовге для вимови речення: {max(lengths)} слів")
    dashes = len(re.findall(r"\s[—–]\s|—", text))
    if dashes > max(2, len(lengths) // 6):
        issues.append(f"забагато тире: {dashes}")
    starts = [" ".join(s.lower().split()[:2]) for s in sentences(text)]
    for s in dict.fromkeys(starts):
        if starts.count(s) >= 3 and len(starts) < 40:
            issues.append(f"{starts.count(s)} речень починаються з «{s}»")
    if re.search(r"[*#_]{1,}|\[[^\]]+\]", text):
        issues.append("розмітка в тексті для озвучки")
    return issues


def numbers(text):
    return {re.sub(r"[.,\s\u00a0](?=\d{3}\b)", "", n) for n in re.findall(r"\d+(?:[.,\s\u00a0]\d{3})*(?:[.,]\d+)?", text)}
