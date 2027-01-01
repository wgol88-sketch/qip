#!/bin/bash
# Після оновлення: чекає, поки стара програма закриється, і відкриває нову. Запускати з теки програми.
# restart.sh <pid старої> <«Розріз.app» або порожньо>. Нова програма під час запуску створює файл .started.
OLD="$1" APP="$2" PAUSE="${RESTART_PAUSE:-1}"
say() { echo "$(date '+%F %T') $*"; }
say "чекаю, поки закриється $OLD"
for _ in $(seq 1 15); do kill -0 "$OLD" 2>/dev/null || break; sleep "$PAUSE"; done
if kill -0 "$OLD" 2>/dev/null; then say "не закрилася сама, зупиняю"; kill -9 "$OLD" 2>/dev/null; fi
sleep "$PAUSE"  # macOS ще мить вважає програму запущеною, і тоді open нічого не робить
rm -f .started
if [ ! -x .venv/bin/python ] || ! cmp -s requirements.txt .venv/requirements.installed; then
  say "нові залежності: відкриваю Термінал"
  open "Розріз.command"
  exit
fi
up() { for _ in $(seq 1 30); do [ -e .started ] && return 0; sleep "$PAUSE"; done; return 1; }
if [ -n "$APP" ]; then
  say "відкриваю $APP"
  if open -n "$APP" && up; then say "відкрилася"; exit; fi
  say "не відкрилася"
fi
say "запускаю напряму"
export SSL_CERT_FILE="${SSL_CERT_FILE:-$(./.venv/bin/python -c 'import certifi; print(certifi.where())')}"
exec ./.venv/bin/python app.py
