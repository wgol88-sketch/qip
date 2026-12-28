#!/bin/bash
# Подвійний клік у Finder запускає «Розріз». Після першого запуску програма є і в теці «Програми» вашого користувача.
cd "$(dirname "$0")" || exit 1
fail() { osascript -e "display dialog \"$1\" buttons {\"OK\"}" >/dev/null 2>&1; echo "$1"; exit 1; }
if ! command -v python3 >/dev/null 2>&1 || ! python3 -c 'import venv' >/dev/null 2>&1; then
  fail "Потрібен Python 3. Встановіть його з python.org або виконайте: xcode-select --install"
fi
STAMP=".venv/requirements.installed"
if ! cmp -s requirements.txt "$STAMP"; then
  echo "Перший запуск або оновлення: встановлюю залежності. Це кілька хвилин…"
  # uv сам завантажить Python 3.12, бо голосовим моделям потрібен 3.11+
  [ -x .tools/bin/uv ] || { python3 -m venv .tools && ./.tools/bin/pip install -q --upgrade pip uv; } || fail "Не вдалося встановити uv. Перевірте інтернет."
  if ! ./.venv/bin/python -c 'import sys; sys.exit(sys.version_info < (3, 11))' >/dev/null 2>&1; then
    rm -rf .venv
    ./.tools/bin/uv venv --python 3.12 .venv || fail "Не вдалося встановити Python 3.12. Перевірте інтернет."
  fi
  ./.tools/bin/uv pip install --python .venv/bin/python -r requirements.txt || fail "Не вдалося встановити залежності. Потрібні інтернет і macOS 14 або новіша."
  cp requirements.txt "$STAMP"
fi
# для рендера потрібен браузер: Google Chrome або окремий Chromium
if [ ! -d "/Applications/Google Chrome.app" ] && [ ! -d "$HOME/Applications/Google Chrome.app" ] && [ ! -f .venv/chromium.installed ]; then
  echo "Google Chrome не знайдено, завантажую Chromium для рендера…"
  ./.venv/bin/python -m playwright install chromium && touch .venv/chromium.installed || fail "Не вдалося завантажити браузер. Встановіть Google Chrome."
fi
export SSL_CERT_FILE="${SSL_CERT_FILE:-$(./.venv/bin/python -c 'import certifi; print(certifi.where())')}"
# значок для Dock і Launchpad: маленька програма, яка відкриває цю теку
APP="$HOME/Applications/Розріз.app"
if [ "$(uname)" = Darwin ] && { [ ! -e "$APP" ] || [ -f "$APP/Contents/Resources/home" ]; }; then
  mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources" && {
    cat static/icon.icns > "$APP/Contents/Resources/icon.icns"
    cat static/Info.plist > "$APP/Contents/Info.plist"
    cat static/open.sh > "$APP/Contents/MacOS/open"
    pwd > "$APP/Contents/Resources/home"
    chmod +x "$APP/Contents/MacOS/open"
    touch "$APP"
  }
fi
exec ./.venv/bin/python app.py
