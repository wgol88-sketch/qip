#!/bin/bash
# Подвійний клік у Finder запускає Фото-студію.
cd "$(dirname "$0")"
if ! command -v python3 >/dev/null 2>&1; then
  osascript -e 'display dialog "Потрібен Python 3. Встановіть його з python.org або виконайте: xcode-select --install" buttons {"OK"}'
  exit 1
fi
if [ ! -d .venv ]; then
  echo "Перший запуск: встановлюю залежності…"
  python3 -m venv .venv && ./.venv/bin/pip install -q --upgrade pip && ./.venv/bin/pip install -q -r requirements.txt
fi
exec ./.venv/bin/python app.py
