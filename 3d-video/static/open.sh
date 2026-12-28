#!/bin/bash
# Живе всередині «Розріз.app». Тека програми записана поруч під час запуску «Розріз.command».
DIR="$(cat "$(dirname "$0")/../Resources/home")"
if ! cd "$DIR" 2>/dev/null; then
  osascript -e 'display dialog "Теку програми перенесли або видалили. Відкрийте її й двічі клацніть «Розріз.command»." with title "Розріз" buttons {"OK"}' >/dev/null
  exit 1
fi
if [ ! -x .venv/bin/python ] || ! cmp -s requirements.txt .venv/requirements.installed; then
  exec open "Розріз.command"  # ще не все встановлено: перебіг видно в Терміналі
fi
export SSL_CERT_FILE="${SSL_CERT_FILE:-$(./.venv/bin/python -c 'import certifi; print(certifi.where())')}"
mkdir -p "$HOME/Library/Logs"
exec ./.venv/bin/python app.py > "$HOME/Library/Logs/Rozriz.log" 2>&1
