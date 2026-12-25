# Пілот: годинниковий замок сейфа

`safe-pilot.mp4` — готовий ролик, `safe-pilot.srt` — субтитри.

## Замінити голос
1. Озвуч кожен рядок із `script.json` окремим файлом (наприклад, в ElevenLabs).
2. Поклади файли сюди: `voice/01.mp3` … `voice/10.mp3`.
3. Запусти `./build.sh`. Сцени самі підлаштуються під довжину голосу.

Потрібні: Node, Playwright із Chromium, Python із numpy та scipy, ffmpeg, `npm install`.
Чорновий голос робить `pico2wave` (пакет `libttspico-utils`).

## Файли
- `script.json` — текст і паузи
- `audio.py` — голос, музика, звуки, таймінг
- `scene.html` — 3D-модель, камера, титри
- `render.cjs` — рендер кадрів; `node render.cjs still 5 20` дає пробні кадри

## Факти та джерела
- Нортфілд, 7 вересня 1876: сейф був відчинений, грабіжники не перевірили — https://www.occ.gov/about/who-we-are/history/1866-1913/1866-1913-attack-on-northfield-national-bank.html
- Перший годинниковий замок Сарджента в банку, 1874 — https://my-time-machines.net/sargent_intro.htm
- Три механізми, спрацьовує перший — https://hackaday.com/2019/05/29/gaze-upon-this-intricate-victorian-era-time-lock

Модель спрощена. Вона показує принцип замка з трьома годинниками, а не замок із Нортфілда.
Музика та звуки синтезовані в `audio.py`.
