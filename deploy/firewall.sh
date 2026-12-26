#!/bin/bash
# Sends web traffic of devices that use this computer as their gateway through the filter.
# Usage: firewall.sh up|down
set -euo pipefail
FILTER_PORT=8081

down() {
    nft delete table ip myvideos 2>/dev/null || true
    for way in "-i $1 -o $1" "-i $1" "-o $1"; do  # the last two are from before version 2.3.1
        while iptables -D FORWARD $way -m comment --comment myvideos -j ACCEPT 2>/dev/null; do :; done
    done
}

LAN=${MYVIDEOS_INTERFACE:-$(ip -4 route show default | awk '{for (i = 1; i < NF; i++) if ($i == "dev") {print $(i + 1); exit}}')}
[ -n "$LAN" ] || { echo "No network connection yet"; exit 1; }
down "$LAN"
[ "${1:-}" = up ] || exit 0

sysctl -qw net.ipv4.ip_forward=1 net.ipv4.conf.all.send_redirects=0 "net.ipv4.conf.${LAN//.//}.send_redirects=0"
nft -f - <<RULES
table ip myvideos {
    set home {
        type ipv4_addr; flags interval
        elements = { 0.0.0.0/8, 10.0.0.0/8, 100.64.0.0/10, 127.0.0.0/8, 169.254.0.0/16, 172.16.0.0/12, 192.168.0.0/16, 224.0.0.0/3 }
    }
    chain prerouting {
        type nat hook prerouting priority dstnat;
        iifname "$LAN" ip saddr @home ip daddr != @home tcp dport 443 redirect to :$FILTER_PORT
    }
    chain forward {
        type filter hook forward priority filter;
        # QUIC would go around the filter; refusing it makes apps use normal HTTPS at once
        iifname "$LAN" udp dport 443 reject
    }
    chain postrouting {
        type nat hook postrouting priority srcnat;
        oifname "$LAN" ip saddr @home ip daddr != @home masquerade
    }
}
RULES
# Docker and ufw drop forwarded traffic unless told otherwise. Devices and the router are on the same network, so nothing else is let through
iptables -I FORWARD -i "$LAN" -o "$LAN" -m comment --comment myvideos -j ACCEPT
echo "Filtering devices that use this computer as gateway ($LAN)"
