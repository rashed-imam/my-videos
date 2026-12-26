# My Videos

A YouTube-style video page and Android app for children. They see only the videos and channels their parents allow, and the network filter can block the real YouTube and most Facebook videos.

## Install (Ubuntu 22.04+ or Debian 12+)

On the computer itself:

    sudo ./install.sh            # at home: video page and channel crawler
    sudo ./install.sh --online   # on a server on the internet: with HTTPS and a family code
    sudo ./install.sh --filter   # at home: also block YouTube on the network

Or from this folder on your own computer, for any server you can reach with SSH:

    ./send-to-server.sh user@server --online

It prints the addresses, the family code and, if it made one, the parent password.
`--data FOLDER` before the option brings a `myvideos.db` and its `clips/` along, if the server has no data yet.


If `videos.txt`, `channels.txt` and `crawler_state.json` from version 1 are in this folder, the first install imports them.
Running it again updates the program and keeps your data. In your router, reserve a fixed IP address for this computer.

- Children: `http://COMPUTER-IP:8000`, or open `http://COMPUTER-IP:8000/MyVideos.apk` on the phone to get the app, and enter the IP address in it.
- Parents: `http://COMPUTER-IP:8000/parent`

## Recommend videos

On the parent page, open **Videos** and press **Recommend**, or tick the box when adding a link. The video goes to the top of Home, Shorts and Up next,
and a message slides in on every open page or app within about 20 seconds. **Recommended** lists them, so you can stop recommending. Nothing appears while the app is closed.

## Time, reminders and rewards

- **Time:** a daily limit for each device, video hours, and reminders at 5 minutes left, 1 minute left and after every X minutes. Add a recording of yourself to any of them.
- **Rewards:** write a task and its minutes to get a coupon code, which works once. Children type it under **You**, or tap **I did it** and you approve it on **Home**.
- **Home:** pause, give extra time, send a message to every screen, and answer what children ask for.
- **Videos > Blocked words:** hides channel videos by words in the title.
- **Report:** minutes a day. It remembers which videos were watched only if you turn that on, for 30 days.

The page enforces the daily limit, not the network filter. At home a device is known by its network address, so reserve addresses in the router.
Recordings are in `/var/lib/myvideos/clips` and are not part of the daily database copy.

## Change the address in the Android app

Open **You > App settings**, or hold a finger on the app's icon and choose **App settings**. It asks for the password you chose when setting up the app (the PIN, in older versions).

## Turn on blocking

The filter affects only devices that use this computer as their **gateway**.

- **One phone (try this first):** Wi-Fi > your network > IP settings > Static. Gateway = this computer's IP. Use the router's IP as DNS.
- **Every device:** in the router's DHCP settings, set the default gateway to this computer's IP. The computer must then stay on.

Turn off IPv6 in the router, because it would go around the filter. A child can undo a setting on their own phone, and mobile data
and VPNs avoid any home filter, so also block the YouTube app with Family Link or Screen Time.

## On a remote server

`--online` puts an HTTPS server (Caddy) in front and closes port 8000 to the internet. Every phone enters the **family code** once;
after that it is known as its own device, with its own daily limit. A new code under **Settings** signs all of them out.
Type the code in yourself: a child who knows it can enter it again to be a new device, with a new daily limit.

- Open ports 80 and 443 in the provider's firewall. Nothing else, apart from SSH, needs to be open.
- With your own name: `--online videos.example.com`, after pointing the name at the server. Without one, you get a free `sslip.io` name made from the server's address.
- If another web server already uses port 80 or 443, it is left alone. Let it pass a name on to `127.0.0.1:8000` over HTTPS, with `Host`, `X-Forwarded-For` and `X-Forwarded-Proto`.
- `--filter` only works on a computer at home, because it must be the gateway of the home network.
- Video hours follow the server's clock: `sudo timedatectl set-timezone Asia/Dhaka`, for example.
- YouTube often refuses data centre addresses. Check with `myvideos logs` that channels are read there.

## Commands

    myvideos status          # are the services running?
    myvideos logs            # what is happening?
    myvideos set-password    # forgotten parent password
    myvideos family-code     # show the code; add `new` to change it
    sudo ./install.sh --no-filter
    sudo ./install.sh --uninstall

If devices lose the internet, set their gateway (or the router's DHCP) back to the router. That always restores normal access.

## How it is built

| Part | Service | File |
|---|---|---|
| Children's and parent pages | `myvideos-web` | `web.py`, `pages.py`, `static/` |
| Reads allowed channels every hour | `myvideos-crawler` | `crawler.py`, `youtube.py` |
| Blocks YouTube and Facebook video | `myvideos-filter`, `myvideos-firewall` | `addon.py`, `rules.py`, `deploy/firewall.sh` |
| Weekly yt-dlp update | `myvideos-update.timer` | |

They share one database, `/var/lib/myvideos/myvideos.db`, with a daily copy beside it. Tests: `python3 -m unittest discover tests`.
The Android app is built with `android/build.sh`, which needs the Android SDK (platform 34) and a JDK. Keep `android/signing.jks` private and safe: app updates need it.
