"""Сценарій за темою: факти з пошуку Google -> чернетка -> хуманайзер -> перевірка фактів."""
import json
import re
import statistics

WORDS_PER_SECOND = 2.35
FORMATS = {
    "story": ("Історія з поворотом", "a true story with a twist: open inside the tense moment, go back to explain, pay the twist off at the very end"),
    "how": ("Як це працює", "explain how something works: open with a paradox, reveal one part at a time as cause and effect, end with where it is still used"),
    "facts": ("Факти", "a chain of surprising facts where each one raises the question answered by the next"),
    "psych": ("Психологія", "one idea about the mind shown through an everyday situation and real research, ending with one thing the viewer can try"),
    "free": ("Вільна форма", "whatever structure serves this topic best"),
}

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
    ("pt", r"(no mundo (?:atual|de hoje)|vale (?:a pena )?(?:destacar|ressaltar)|desempenha um papel|mergulhe|em conclusão)"),
]


def sentences(text):
    return [s for s in re.split(r"(?<=[.!?…])\s+", text.strip()) if re.search(r"\w", s)]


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


class ScriptWriter:
    """ask(parts) -> JSON; search(prompt) -> (текст, [джерела]); stage/log повідомляють про перебіг."""

    def __init__(self, ask, search, stage, log):
        self.ask, self.search, self.stage, self.log = ask, search, stage, log

    def ask_text(self, prompt, field="script"):
        data = self.ask([{"text": prompt}])
        data = data[0] if isinstance(data, list) and data else data
        if not isinstance(data, dict) or not str(data.get(field) or "").strip():
            raise ValueError("Gemini не повернула сценарій. Спробуйте ще раз.")
        return data

    def research(self, topic, notes):
        prompt = f"""Research this topic for a short documentary video: "{topic}".
{f'Author notes: {notes}' if notes else ''}
Search the web. List 10-16 concrete, checkable facts: names, dates, numbers, causes, and one surprising turn if a true one exists.
Prefer museums, archives, universities, official bodies and original documents. Write each fact on its own line.
Where sources disagree or a popular story is a myth, say so. Never fill gaps with guesses."""
        return self.search(prompt)

    def write(self, topic, lang, language, seconds, fmt, notes):
        words = round(seconds * WORDS_PER_SECOND)
        self.stage("Шукаю факти")
        facts, sources = self.research(topic, notes)
        if not sources:
            self.log("⚠️ Пошук не дав джерел. Перевірте факти самі.")

        self.stage("Пишу сюжет і сценарій")
        draft = self.ask_text(f"""Write the narration of a {seconds}-second video in {language}. Topic: "{topic}".
{f'Author notes: {notes}' if notes else ''}
Shape: {FORMATS.get(fmt, FORMATS['free'])[1]}.

Verified facts, the only ones you may state as fact:
{facts}

The first sentence must make a stranger stop scrolling: a concrete situation or contradiction, not a greeting or a promise.
Every sentence gives the viewer something to see. Each part creates a question that the next one answers. The last line lands the payoff.
Length: about {words} words, never above {round(words * 1.1)}. Spoken words only: no headings, stage directions, brackets or markup.

Return JSON: {{"titles": [3 honest, curiosity-driven titles in {language}], "plot": "the storyline in 2-3 sentences, in Ukrainian",
"script": "the narration", "description": "a 2-3 sentence video description in {language}"}}""")
        text = str(draft["script"]).strip()

        self.stage("Хуманайзер: прибираю машинний стиль")
        before = robotic(text, lang)
        for _ in range(2):
            issues = robotic(text, lang)
            found = "\n".join("- " + i for i in issues) or "- none found automatically; judge by ear"
            new = str(self.ask_text(f"""Edit this {language} narration so it sounds like one particular person telling a story aloud, not like generated text.
Problems found:
{found}

Keep every fact, name, number and the order of events. Add no new facts.
Mix short and longer sentences the way speech does. Prefer plain verbs and concrete nouns. Remove filler, slogans,
rhetorical "not X but Y", neat groups of three, and anything a narrator would stumble over. Do not add fake slang or errors.
Length: about {words} words. Spoken words only.

Narration:
{text}

Return JSON: {{"script": "the edited narration"}}""")["script"]).strip()
            extra = numbers(new) - numbers(text) - numbers(facts)
            if extra:
                self.log(f"⚠️ Хуманайзер додав числа, яких не було ({', '.join(sorted(extra))}). Лишаю попередній варіант.")
                break
            if len(robotic(new, lang)) <= len(issues):
                text = new
            if not robotic(text, lang):
                break
        left = robotic(text, lang)
        self.log(f"Хуманайзер: зауважень було {len(before)}, лишилося {len(left)}.")

        self.stage("Перевіряю факти")
        checks = []
        try:
            data = self.ask([{"text": f"""Compare the narration with the research notes. List every checkable claim that the notes do not support or that they contradict.
Ignore opinions and obvious general knowledge. Return a JSON array, empty if everything is supported:
[{{"claim": "exact words from the narration", "problem": "short explanation in Ukrainian"}}]

Research notes:
{facts}

Narration:
{text}"""}])
            checks = [{"claim": str(c.get("claim", "")), "problem": str(c.get("problem", ""))}
                      for c in (data if isinstance(data, list) else []) if isinstance(c, dict)]
        except Exception as e:
            self.log(f"⚠️ Перевірка фактів не вдалася: {e}")
            checks = [{"claim": "", "problem": "Автоматична перевірка фактів не спрацювала. Звірте текст із джерелами."}]
        return {"topic": topic, "lang": lang, "titles": [str(t) for t in draft.get("titles") or []][:3], "plot": str(draft.get("plot") or ""),
                "description": str(draft.get("description") or ""), "script": text, "sources": sources, "facts": facts,
                "style_left": left, "style_before": len(before), "checks": checks,
                "words": len(text.split()), "seconds": round(len(text.split()) / WORDS_PER_SECOND)}
