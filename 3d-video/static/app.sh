#!/bin/bash
# Створює або оновлює «Розріз.app» для теки, у якій лежить програма. Запускати з цієї теки.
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
