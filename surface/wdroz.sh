#!/bin/bash
# Wgrywa Plex TV i wygaszacz na Surface (Fedora, Plasma Bigscreen). Użycie: surface/wdroz.sh użytkownik@adres
# Adres można zapisać w ~/.config/hyzi0-tv/surface, żeby go nie podawać. Na Surface potrzebne: swayidle, mpv.
set -e
cd "$(dirname "$0")/.."
CEL=${1:-$(cat ~/.config/hyzi0-tv/surface 2>/dev/null)}
[ -n "$CEL" ] || { echo "Podaj użytkownik@adres"; exit 1; }
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
mkdir -p "$T/plex-tv" "$T/wygaszacz-tv"
cp -r plex/wspolne/assets/static "$T/plex-tv/static"
cp plex/surface/platforma.js "$T/plex-tv/static/"
cp plex/surface/{server,platforma}.py plex/wspolne/python/rdzen.py "$T/plex-tv/"
cp surface/wygaszacz/* "$T/wygaszacz-tv/"
python3 -c 'import ast,sys; [ast.parse(open(f).read(),f) for f in sys.argv[1:]]' "$T"/plex-tv/*.py "$T/wygaszacz-tv/wygaszacz-tv"
tar -C "$T" -cz . | ssh "$CEL" '
set -e
export XDG_RUNTIME_DIR=/run/user/$(id -u)
K=~/.local/share/plex-tv-backup/$(date +%F_%H%M%S); mkdir -p "$K"
cp -r ~/.local/share/plex-tv/{*.py,static} "$K/" 2>/dev/null || true
N=$(mktemp -d); tar -xz -C "$N"
mkdir -p ~/.local/share/plex-tv/static ~/.local/share/wygaszacz-tv ~/.local/bin ~/.config/systemd/user
cp -r "$N"/plex-tv/. ~/.local/share/plex-tv/
cp "$N"/wygaszacz-tv/wygaszacz.lua ~/.local/share/wygaszacz-tv/
install -m755 "$N"/wygaszacz-tv/wygaszacz-tv ~/.local/bin/
cp "$N"/wygaszacz-tv/*.service ~/.config/systemd/user/
rm -rf "$N"
systemctl --user daemon-reload
systemctl --user restart plex-tv.service
systemctl --user enable -q wygaszacz-czuwa.service
systemctl --user restart wygaszacz-czuwa.service
echo "wgrane, kopia poprzedniej wersji: $K"'
