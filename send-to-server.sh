#!/bin/bash
# Installs or updates My Videos on a server with one command from this computer:
#   ./send-to-server.sh user@server [--data FOLDER] [--online [NAME] | --filter]
# --data brings the videos and settings of FOLDER along, if the server has none yet. Needs SSH access and sudo there.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
[ $# -gt 0 ] && [[ $1 != -* ]] || { sed -n '2,4p' "$0"; exit 1; }
SERVER=$1 DATA=; shift
if [ "${1:-}" = --data ]; then DATA=${2:?--data needs a folder}; shift 2; [ -f "$DATA/myvideos.db" ] || { echo "No myvideos.db in $DATA" >&2; exit 1; }; fi
for option; do [[ $option =~ ^[A-Za-z0-9.-]+$ ]] || { echo "Not an option: $option" >&2; exit 1; }; done

T=$(mktemp -d); SSH=(ssh -o ControlMaster=auto -o ControlPath="$T/ssh" -o ControlPersist=60)  # asks for the password once
trap '"${SSH[@]}" -O exit "$SERVER" 2>/dev/null || true; rm -rf "$T"' EXIT
mkdir "$T/restore"
if [ -n "$DATA" ]; then
    python3 -c 'import sqlite3, sys; sqlite3.connect(sys.argv[1]).execute("VACUUM INTO ?", (sys.argv[2],))' "$DATA/myvideos.db" "$T/restore/myvideos.db"
    [ ! -d "$DATA/clips" ] || cp -r "$DATA/clips" "$T/restore/"
fi
echo "Sending to $SERVER"
THERE=$(tar cz --exclude=__pycache__ install.sh myvideos deploy android/MyVideos.apk -C "$T" restore | "${SSH[@]}" "$SERVER" 'd=$(mktemp -d) && tar xz -C "$d" && echo "$d"')
"${SSH[@]}" -t "$SERVER" "sudo '$THERE/install.sh' $*; code=\$?; rm -rf '$THERE'; exit \$code"
