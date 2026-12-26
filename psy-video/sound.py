"""Власний фон і звуки механізмів, лише numpy: без чужих записів і авторських прав."""
import wave

import numpy as np

SR = 48000


def _t(d):
    return np.arange(int(d * SR)) / SR


def _noise(n, low, high, rng):
    s = np.fft.rfft(rng.normal(size=n))
    f = np.fft.rfftfreq(n, 1 / SR)
    s *= 1 / (1 + (f / high) ** 4) * (1 - 1 / (1 + (f / max(1, low)) ** 4))
    x = np.fft.irfft(s, n)
    return x / max(1e-9, np.abs(x).max())


def effect(kind, rng):
    def click(f, d=.06):
        x = _t(d)
        return (np.sin(2 * np.pi * f * x) + .6 * _noise(len(x), 2500, 12000, rng)) * np.exp(-x * 120)

    def thunk(f, d):
        x = _t(d)
        body = np.sin(2 * np.pi * f * x * np.exp(-x * 1.5)) * np.exp(-x * 9)
        ring = sum(np.sin(2 * np.pi * q * x) * np.exp(-x * (14 + k * 6)) for k, q in enumerate((410, 733, 1190))) / 3
        return body + .5 * ring + .5 * _noise(len(x), 60, 1800, rng) * np.exp(-x * 45)

    def sweep(d, low, high):
        n = int(d * SR)
        return _noise(n, low, high, rng) * np.sin(np.linspace(0, np.pi, n)) ** 2

    if kind == "click":
        return click(1900) * .5
    if kind == "ratchet":
        out = np.zeros(int(.75 * SR))
        for k in range(7):
            c = click(1000 + 45 * k)
            i = int(k * .095 * SR)
            out[i:i + len(c)] += c
        return out * .4
    if kind == "slide":
        return sweep(1.1, 300, 1500) * .3
    if kind == "whoosh":
        return sweep(.8, 150, 2600) * .4
    if kind == "spring":
        x = _t(.9)
        return np.sin(2 * np.pi * (240 * x + 9 * np.sin(2 * np.pi * 17 * x) * np.exp(-x * 5))) * np.exp(-x * 5) * .45 + np.pad(click(700), (0, len(x) - int(.06 * SR))) * .4
    if kind == "hum":
        x = _t(3)
        return sum(np.sin(2 * np.pi * 60 * k * x) / k for k in (1, 2, 3, 5)) * np.sin(np.linspace(0, np.pi, len(x))) * .2
    if kind == "steam":
        return sweep(1.8, 1800, 9000) * .25
    if kind == "splash":
        x = _t(1.1)
        return _noise(len(x), 350, 4500, rng) * np.exp(-x * 4) * np.clip(x * 40, 0, 1) * .4
    if kind == "alarm":
        x = _t(1.2)
        return np.sign(np.sin(2 * np.pi * 660 * x)) * (np.sin(2 * np.pi * 4 * x) > 0) * np.sin(np.linspace(0, np.pi, len(x))) * .1
    if kind == "chime":
        x = _t(1.6)
        return sum(np.sin(2 * np.pi * f * x) * np.exp(-x * (3 + k)) for k, f in enumerate((880, 1318.5, 1760))) * .15
    if kind == "pop":
        x = _t(.32)
        return np.sin(2 * np.pi * (300 * x + 900 * x ** 2)) * np.exp(-x * 26) * .7
    if kind == "heart":
        x = _t(1.1)
        beat = lambda at, g: g * np.sin(2 * np.pi * 58 * np.clip(x - at, 0, 9)) * np.exp(-np.clip(x - at, 0, 9) * 14) * (x > at)
        return (beat(0, 1) + beat(.24, .7)) * 1.1
    if kind == "boom":
        return thunk(46, 1.4) * .9
    return thunk(72, .6) * .8


def melody(out, duration):
    """Легка щипкова мелодія. Кожні 32 такти інші акорди, а раз на вісім тактів музика стихає, щоб не набридала."""
    hz, beat, ready = lambda m: 440 * 2 ** ((m - 69) / 12), 60 / 104, {}

    def pluck(m, d):
        if (m, d) not in ready:
            x, f = _t(d), hz(m)
            ready[m, d] = ((np.sin(2 * np.pi * f * x) + .35 * np.sin(8 * np.pi * f * x) * np.exp(-x * 22) + .15 * np.sin(4 * np.pi * f * x)) * np.exp(-x * 7) * np.minimum(1, x * 400)).astype(np.float32)
        return ready[m, d]

    def put(at, m, d, g):
        i = int(at * SR)
        x = pluck(m, d)[:max(0, len(out) - i)]
        out[i:i + len(x)] += x * g
    turns = [[(45, 60, 64, 69), (41, 60, 65, 69), (48, 60, 64, 67), (43, 59, 62, 67)], [(41, 60, 65, 69), (43, 59, 62, 67), (40, 59, 64, 67), (45, 60, 64, 69)], [(50, 62, 65, 69), (43, 59, 62, 67), (48, 60, 64, 67), (45, 60, 64, 69)]]
    for k in range(int(duration / beat)):
        bar, c = k // 4, turns[k // 128 % 3][k // 4 % 4]
        thin = bar % 8 == 7
        if k % 2 == 0:
            put(k * beat, c[0], .9, .13)
        elif not thin:
            for m in c[1:]:
                put(k * beat, m, .4, .03)
        for h in (0, 1):
            if not thin and (k * 7 + h * 2 + bar) % 5 not in (2, 4 if bar % 16 > 7 else 2):
                put((k + h / 2) * beat, c[1 + (k * (h + 1) + h) % 3] + 12, .5, .038)


def write_bed(path, duration, sounds, music=True):
    """Фон під голос. Пишеться WAV на всю довжину відео."""
    rng = np.random.default_rng(4)
    n = int(duration * SR)
    out = np.zeros(n + 8 * SR, np.float32)
    if music:
        melody(out, duration)
    for s in sounds:
        a = effect(s["kind"], rng).astype(np.float32) * .55
        i = int(max(0, min(float(s["at"]), duration)) * SR)
        a = a[:len(out) - i]
        out[i:i + len(a)] += a
    out = np.tanh(out[:n])
    fade = min(n, SR)
    out[n - fade:] *= np.linspace(1, 0, fade)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((out * 32767).astype(np.int16).tobytes())
