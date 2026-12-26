#!/bin/bash
# Installs or updates My Videos on Ubuntu or Debian.
#   sudo ./install.sh              video page and channel crawler
#   sudo ./install.sh --online [NAME]  on a server on the internet: HTTPS and a family code
#   sudo ./install.sh --filter     also the network filter that blocks YouTube
#   sudo ./install.sh --no-filter  turn the network filter off again
#   sudo ./install.sh --uninstall  remove the program (your data stays in /var/lib/myvideos)
set -euo pipefail
trap 'echo "Stopped at line $LINENO of install.sh. It is safe to run it again." >&2' ERR
cd "$(dirname "$(readlink -f "$0")")"
APP=/opt/myvideos DATA=/var/lib/myvideos UNITS=/etc/systemd/system
ONLINE=$UNITS/myvideos-web.service.d/online.conf CADDY=/etc/caddy/myvideos.caddy
say() { printf '\n\033[1m%s\033[0m\n' "$*"; }
die() { printf '\n%s\n' "$*" >&2; exit 1; }
allow_port() { if command -v ufw >/dev/null && ufw status | grep -q '^Status: active'; then ufw allow from "$1" to any port "$2" proto tcp >/dev/null; fi; }

[ "$(id -u)" = 0 ] || die "Run it with sudo: sudo ./install.sh"
[ -d /run/systemd/system ] || die "This needs a Linux system with systemd, such as Ubuntu or Debian."

MODE=${1:-}
case $MODE in
    ''|--online|--filter|--no-filter) ;;
    --uninstall)
        systemctl disable --now myvideos-firewall myvideos-filter myvideos-crawler myvideos-web myvideos-update.timer 2>/dev/null || true
        rm -f "$UNITS"/myvideos-*.service "$UNITS"/myvideos-*.timer /usr/local/bin/myvideos "$ONLINE"
        if [ -f "$CADDY" ]; then
            rm -f "$CADDY"; sed -i '\#^import /etc/caddy/myvideos.caddy$#d' /etc/caddy/Caddyfile
            systemctl reload caddy 2>/dev/null || true
        fi
        systemctl daemon-reload
        rm -rf "$APP"
        die "Removed. If devices or your router use this computer as gateway, change that back now. Your data is still in $DATA."
        ;;
    *) sed -n '2,7p' "$0"; exit 1 ;;
esac

say "Installing system packages"
apt-get update -qq
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq python3-venv nftables iptables iproute2 curl >/dev/null

public_ip() { python3 -c 'import ipaddress, sys; sys.exit(not ipaddress.ip_address(sys.argv[1]).is_global)' "$1" 2>/dev/null; }
IP=$(ip -4 route get 1.1.1.1 2>/dev/null | sed -n 's/.* src \([0-9.]*\).*/\1/p') || true
NAME=${2:-} PROXY=caddy
[ ! -f "$ONLINE" ] || [ -n "$NAME" ] || NAME=$(sed -n 's/^# name: //p' "$ONLINE")
if [ -z "$MODE" ] && { [ -f "$ONLINE" ] || public_ip "$IP"; }; then MODE=--online; fi  # never plain HTTP on the internet
if [ "$MODE" = --online ]; then
    [ -n "$NAME" ] || { public_ip "$IP" || IP=$(curl -4fsS --max-time 10 https://api.ipify.org) || die "Give the server's name: sudo ./install.sh --online videos.example.com"
                        NAME=${IP//./-}.sslip.io; }  # a free name that leads to this address
    [[ $NAME =~ ^[A-Za-z0-9.-]+$ ]] || die "Not a server name: $NAME"
    if ! systemctl is-active --quiet caddy && ss -Hltn '( sport = :80 or sport = :443 )' | grep -q .; then
        PROXY=other  # leave that web server alone; it has to pass the name on
    fi
fi

if ! systemctl is-active --quiet myvideos-web && ss -Hltn 'sport = :8000' | grep -q .; then
    die "Port 8000 is in use, probably by the first version. Stop it with Ctrl+C in its terminal, then run this again."
fi

if [ "$MODE" = --online ] && [ $PROXY = caddy ] && ! command -v caddy >/dev/null; then
    if ! apt-get install -y -qq caddy >/dev/null 2>&1; then  # not in Ubuntu 22.04: use Caddy's own packages
        apt-get install -y -qq gnupg debian-keyring debian-archive-keyring apt-transport-https >/dev/null
        curl -1fsSL https://dl.cloudsmith.io/public/caddy/stable/gpg.key | gpg --dearmor --yes -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
        curl -1fsSL https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt > /etc/apt/sources.list.d/caddy-stable.list
        chmod o+r /usr/share/keyrings/caddy-stable-archive-keyring.gpg /etc/apt/sources.list.d/caddy-stable.list
        apt-get update -qq && apt-get install -y -qq caddy >/dev/null
    fi
    : > /etc/caddy/Caddyfile  # only the sample page of a Caddy that was not here before
fi
python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))' || die "Python 3.10 or newer is needed (Ubuntu 22.04 or newer)."

say "Installing My Videos"
id myvideos >/dev/null 2>&1 || useradd --system --home-dir "$DATA" --shell /usr/sbin/nologin myvideos
install -d -o myvideos -g myvideos -m 700 "$DATA"
install -d "$APP"
rm -rf "$APP/myvideos" "$APP/deploy"
cp -r myvideos deploy "$APP/"
install -D -m 644 android/MyVideos.apk "$APP/android/MyVideos.apk"
chown -R root:root "$APP" && chmod -R u=rwX,go=rX "$APP" && chmod 755 "$APP/deploy/firewall.sh"
[ -x "$APP/venv/bin/python" ] && "$APP/venv/bin/python" -c '' 2>/dev/null || python3 -m venv --clear "$APP/venv"
"$APP/venv/bin/pip" install --quiet --disable-pip-version-check --upgrade yt-dlp
if [ "$MODE" = --filter ] || systemctl is-enabled --quiet myvideos-filter 2>/dev/null; then
    "$APP/venv/bin/pip" install --quiet --disable-pip-version-check 'mitmproxy>=10,<13'
fi

cat > /usr/local/bin/myvideos <<'RUN'
#!/bin/bash
# myvideos set-password | family-code [new] | import FOLDER | logs | status
[ "$(id -u)" = 0 ] || exec sudo "$0" "$@"
case ${1:-} in
    logs) exec journalctl -u 'myvideos-*' -n 100 -f ;;
    status) exec systemctl --no-pager --lines=0 status 'myvideos-*' ;;
esac
cd /opt/myvideos && exec runuser -u myvideos -- env MYVIDEOS_DATA=/var/lib/myvideos PYTHONDONTWRITEBYTECODE=1 venv/bin/python -m myvideos "$@"
RUN
chmod 755 /usr/local/bin/myvideos

if [ ! -e "$DATA/myvideos.db" ] && [ -f restore/myvideos.db ]; then
    say "Bringing in your videos and settings"
    install -o myvideos -g myvideos -m 600 restore/myvideos.db "$DATA/myvideos.db"
    if [ -d restore/clips ]; then cp -r restore/clips "$DATA/" && chown -R myvideos:myvideos "$DATA/clips"; fi
elif [ ! -e "$DATA/myvideos.db" ]; then
    # Bring in the lists from version 1. The service user cannot read home folders, so copy them first.
    OLD=$(mktemp -d); chmod 755 "$OLD"
    for f in videos.txt channels.txt crawler_state.json; do [ ! -f "$f" ] || install -m 644 "$f" "$OLD/$f"; done
    myvideos import "$OLD"
    rm -rf "$OLD"
fi
if ! myvideos has-password; then
    if [ -t 0 ]; then
        say "Choose a password for the parent page"
        until myvideos set-password; do :; done
    else
        PASSWORD=$(python3 -c 'import secrets; print(secrets.token_urlsafe(9))')
        myvideos set-password <<< "$PASSWORD"
    fi
fi

say "Starting"
cp deploy/*.service deploy/*.timer "$UNITS/"
if [ "$MODE" = --online ]; then
    mkdir -p "$(dirname "$ONLINE")"
    printf '# name: %s\n[Service]\nEnvironment=MYVIDEOS_ONLINE=1\n' "$NAME" > "$ONLINE"
fi
if [ "$MODE" = --online ] && [ $PROXY = caddy ]; then
    printf '%s {\n\tencode gzip\n\treverse_proxy 127.0.0.1:8000\n}\n' "$NAME" > "$CADDY"
    grep -qx "import $CADDY" /etc/caddy/Caddyfile || printf '\nimport %s\n' "$CADDY" >> /etc/caddy/Caddyfile
    if command -v ufw >/dev/null && ufw status | grep -q '^Status: active'; then ufw allow 80,443/tcp >/dev/null; fi
    systemctl enable --quiet caddy
    systemctl reload-or-restart caddy || die "The HTTPS server did not start. See: journalctl -u caddy -n 30"
fi
systemctl daemon-reload
systemctl enable --quiet myvideos-web myvideos-crawler myvideos-update.timer
systemctl restart myvideos-web myvideos-crawler myvideos-update.timer
[ "$MODE" = --online ] || for net in 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16; do allow_port $net 8000; done
case $MODE in
    --filter)
        systemctl enable --quiet myvideos-filter myvideos-firewall
        systemctl restart myvideos-filter myvideos-firewall
        for net in 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16; do allow_port $net 8081; done ;;
    --no-filter) systemctl disable --quiet --now myvideos-firewall myvideos-filter ;;
    *) if systemctl is-enabled --quiet myvideos-filter 2>/dev/null; then systemctl restart myvideos-filter myvideos-firewall; fi ;;
esac

for _ in $(seq 20); do curl -fs --noproxy '*' -o /dev/null http://localhost:8000/health && break; sleep 1; done
curl -fs --noproxy '*' -o /dev/null http://localhost:8000/health || die "The page did not start. See what happened with: myvideos logs"
if [ "$MODE" = --online ]; then
    URL=https://$NAME
fi
if [ "$MODE" = --online ] && [ $PROXY = other ]; then
    say "This server already has a web server"
    echo "Let it serve $URL and pass it on to http://127.0.0.1:8000 with Host, X-Forwarded-For and X-Forwarded-Proto."
elif [ "$MODE" = --online ]; then
    say "Getting the HTTPS certificate"
    for _ in $(seq 30); do curl -fs --max-time 5 -o /dev/null "$URL/health" && break; sleep 2; done
    curl -fs --max-time 5 -o /dev/null "$URL/health" || printf '\n%s\n' "$URL does not answer yet. Open ports 80 and 443 in your provider's firewall, check that the name leads to this server, then see: journalctl -u caddy -n 30"
else
    URL=http://${IP:-this-computer}:8000
fi
say "Ready"
echo "Children:     $URL   (also the address for the My Videos app)"
echo "Parents:      $URL/parent"
[ -z "${PASSWORD:-}" ] || echo "Password:     $PASSWORD   (change it under Settings)"
echo "Family code:  $(myvideos family-code)   (each device outside your home network enters it once)"
echo "Android app:  $URL/MyVideos.apk"
if systemctl is-active --quiet myvideos-filter; then
    echo "Filter:       on, for devices that use ${IP:-this computer} as their gateway"
elif [ "$MODE" != --online ]; then
    echo "Filter:       off. Turn it on with: sudo ./install.sh --filter"
fi
