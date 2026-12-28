# My Videos

A private video page for children that plays **only what their parents allow**. No comments, and no suggestions from YouTube: just the videos and channels you picked, on your own computer or server.

- **Children** get a simple page or Android app with Home, Shorts, search and "Up next", all from your list.
- **Parents** get a password-protected page for choosing channels, setting time limits and seeing what is going on.
- **Runs anywhere:** a spare Ubuntu or Debian computer at home, or a small server. One command installs it.

![System overview: devices talk to the web page, which shares one database with the channel crawler and the optional network filter](docs/architecture.svg)

## What it does

| | |
|---|---|
| **Choose** | Find channels by name, paste links, or load a list from a text file, CSV or GitHub. Sort them into categories. |
| **Subscribe** | Children subscribe to the channels they like best, among those you allow, and find their newest videos in one place. |
| **Suggest** | Each device sees first what its child likes, always from your list. |
| **Limit** | Minutes a day for each device, video hours, a pause button, extra time. |
| **Per device** | Own channels, Shorts on or off, own blocked words, daily limit, hours and pause for each phone or tablet. |
| **Remind** | Messages before time runs out, also in your own recorded voice. |
| **Grow** | Small tasks for faith, kindness, patience, talking, helping and learning. Children do them, you confirm, and their garden grows. |
| **Guide** | Recommend videos with a note, block words in titles, approve new videos first. |
| **Tidy** | Remove videos after a number of views or when they get old, on a schedule. |
| **Block** | Optional, at home only: a network filter that blocks YouTube outside this page. |

## Install

You need Ubuntu 22.04+ or Debian 12+ with `sudo`, and Python 3.10+ (both systems have it).

```bash
git clone https://github.com/rashed-imam/my-videos.git
cd my-videos
sudo ./install.sh            # at home: video page and channel crawler
sudo ./install.sh --online   # on a server on the internet: with HTTPS and a family code
sudo ./install.sh --filter   # at home: also block YouTube on the network
```

Or from this folder on your own computer, for any server you can reach with SSH:

```bash
./send-to-server.sh user@server --online
```

It prints the addresses, the family code and, if it made one, the parent password. Running it again updates the program and keeps your data.
`--data FOLDER` before the option brings a `myvideos.db` and its `clips/` along, if the server has no data yet.

- **Children:** `http://COMPUTER-IP:8000`. For the Android app, open `http://COMPUTER-IP:8000/MyVideos.apk` on the phone.
- **Parents:** `http://COMPUTER-IP:8000/parent`

At home, reserve a fixed IP address for this computer in your router.

## Choose channels

On the parent page, open **Channels**. Type a channel's name and press **Find**, or paste its link. Press **Look** before you add a channel: anyone can use any name on YouTube.
Tick several channels to move them to a category or remove them together.

### Add many at once

Press **Add a list**. Choose a `.txt` or `.csv` file, or load a public file from GitHub. The list appears in the box first; nothing is added until you press **Add**.

    https://www.youtube.com/@one
    @two, Cartoons
    @three, Science, 50

After the link you can give a category and how many of the newest videos to take. With column names in the first line (`url`, `category`, `limit`) the order does not matter,
and `subscriptions.csv` from Google Takeout works as it is. Loading a changed list again adds only what is new.

## Recommend videos

On the parent page, open **Videos** and press **Recommend**, or tick the box when adding a link. The video goes to the top of Home, Shorts and Up next,
and a message slides in on every open page or app within about 20 seconds. **Recommended** lists them, so you can stop recommending. Nothing appears while the app is closed.

## Subscriptions

Under **Subscriptions** a child sees every channel this device may show and subscribes to favourites. Their newest videos are then on one page, the newest first.
**Subscribe** is also under each video and Short, and a tap on the channel's name opens the channel with all of its videos.
Channels show their logo, and videos how often they were watched on YouTube. Views of a channel's newest videos are read every hour, older ones once a month; for Shorts they fill in one by one, which can take some hours after a long list was added.
Subscriptions belong to a device and never add a channel: only you do that. A new family code starts with none outside your home.

## What a child sees first

**Recommended for you** on Home, the Shorts and **Up next** put forward what this child likes. They learn from what was watched to the end, watched again, liked, saved or soon left, and from subscriptions.
What a video is about comes from the words of its title and the start of its description, not only in English: who liked a video on the moon sees more on the moon, also from other channels.
Descriptions are read one by one, every 20 seconds: 3,000 videos take about 17 hours, once. Children never see them.

- **It says why.** Under some videos stands the reason: "Because you liked ...", "New from a channel you follow", "Popular on ...".
- **Not for me** under a video sends it and others like it to the back. **Continue watching** holds what was watched in part.
- **Only your list.** It changes the order and never adds a video. What you recommend yourself still stands on top, under **From your parents**.
- **Always a mix.** Other channels keep their turn, new videos go up, and what was already seen, or shown several times and not opened, steps back.
- **Shorts** do not count for being watched, because they repeat by themselves. Only a like does, so watching many does not bring more of the same.
- **The right moment.** What the child is watching just now counts more, and so does what it liked at this time of day on other days (known from the third day on).
- **It fits the time left.** With a daily limit or video hours, videos that are too long to finish today go to the end, on Home and in Up next.
- **Not made to keep children watching.** Nothing is chosen because it makes them stay longer.
- **Private.** The device itself picks the newest 60 signs of this, with the time of each, and sends them along when it opens a page. My Videos sorts with them and stores nothing.

Turn it off under **Settings > Order of videos**: channels then simply take turns, the newest videos first.

## Search

Search works as on YouTube, but only in your list; nothing is asked of YouTube.

- **Suggestions while typing** come from the titles and channels this device may see. Before that, its own last searches show; × removes one.
- **Typing mistakes** are forgiven: "pengiun" shows results for "penguins".
- **Results** show the channel of that name first, then videos and Shorts, by best match, newest or most viewed.
- **Nothing found?** One tap asks a parent to add it.

The last searches stay on the device. My Videos does not store what was searched.

## Tasks that help children grow

On the parent page, open **Tasks**. Tick some of the 24 ideas or write your own, for every device or one. Children find them under **Tasks** in the app.

- **How it is measured:** the child taps **I did it**, tells you in a few words how it went, or runs a timer that the server checks. Every task then waits for you on the **Dashboard**.
- **You answer** with **Well done** and your own words, or **Not yet** and what is missing. The child sees it within about 20 seconds, on any page.
- **Reward:** each confirmed task is a star, and stars grow a garden with one bed for each skill. Tasks can also earn extra minutes, which children start themselves. They never run past the end of video hours; what does not fit is kept for later.
- **Worship and kindness** come without minutes in the ideas: in a [2016 study](https://www.eva.mpg.de/documents/Wiley-Blackwell/Ulber_Extrinsic_ChildDev_2016_2327864.pdf), prizes made young children share less, and praise did not.

The timer cannot see what the child does meanwhile, and "I did it" is a matter of trust: talk about it together. Stars belong to a device, so a new family code starts new gardens outside your home.

## The dashboard

The parent page opens on the **Dashboard**. It shows whether videos are open, the minutes watched today and this week, who is watching now, and what waits for your answer.
From there you pause everything, give extra time, answer wishes and finished tasks, send a message to every screen, and add a link. The number beside **Dashboard** is what waits for you, on every parent page.
On a computer the menu stands at the side; on a phone it is a row at the top that you can slide.

## Time and reminders

- **Time:** a daily limit for each device, video hours, and reminders at 5 minutes left, 1 minute left and after every X minutes. Add a recording of yourself to any of them.
- **Try a video message:** under **Time > Reminders** press **Try the sample video**, then **Show it now**. It appears on every open screen within 20 seconds, also in the middle of a video.
- **Paper coupons** (at the end of **Tasks**): a code for a task and its minutes, which works once.
- **Videos > Blocked words:** hides channel videos by words in the title.
- **Report:** minutes a day. It remembers which videos were watched only if you turn that on, for 30 days.

The page enforces the daily limit, not the network filter. At home a device is known by its network address, so reserve addresses in the router.
Recordings are in `/var/lib/myvideos/clips` and are not part of the daily database copy.

## Different rules for each device

On the parent page, open **Devices** and press **Change** next to a phone or tablet. For each one you choose:

- **Channels:** all of them, or only the ones you tick.
- **Shorts:** on or off. Off removes the Shorts tab, and Shorts from Home and the search. Useful for anyone who gets stuck in them, of any age.
- **Time:** a daily limit and video hours of its own, a pause for this device only, and extra minutes for this device only.
- **Words:** titles that are never shown there, on top of the blocked words for every device.

What you leave at **Same as every device** follows the **Time** page. **New devices** holds the rules for every device you have not set up:
pause them there, and a device shows nothing until you have looked at it. A new family code makes every device outside your home a new one, so set them up again after that.
These rules are for this page and its app. The YouTube, Facebook, Instagram and TikTok apps have their own short videos: remove or block those on the phone itself, with Family Link, Screen Time or Digital Wellbeing.

## Remove watched and old videos

On the parent page, open **Videos > Clean-up**. Choose after how many full views a video is removed, how old channel videos may get, and whether to clean up every day, week or month.
**See what it removes** lists the videos before you save. Recommended videos stay. Removed videos are hidden, not erased, so their channel does not add them again: find them under **Videos > Removed**.
Views are counted for all devices together, only while this is on, and without remembering who watched.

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
Type the code in yourself: someone who knows it can enter it again to be a new device. Strict rules for **Devices > New devices** take away the reason to.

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

## Good to know

- **Not a YouTube product.** This project has no connection with YouTube or Google. Videos play in YouTube's own embedded player; nothing is downloaded. Channel lists are read with
  [yt-dlp](https://github.com/yt-dlp/yt-dlp), which YouTube's terms may not allow and which YouTube can block, most often on servers in data centres. Videos already in the list keep playing then. Decide for yourself whether that is acceptable to you.
- **No tool replaces a parent.** You choose channels, and a channel can publish something you would not. Use blocked words or **Ask me before showing new videos**, and look in now and then.
- **Privacy:** everything stays in one SQLite file on your computer. The page counts minutes; it remembers which videos were watched only if you turn the report on. YouTube still sees the videos that a device plays.
- **Limits a child could get around:** someone who knows the family code can enter it again and count as a new device. Keep the code to yourself, and give new devices strict rules.

## What comes next

Audio stories, a story maker, Islamic Shorts and more: see the [roadmap](ROADMAP.md).

## How it works

[docs/how-it-works.md](docs/how-it-works.md) has the walkthrough, the parts and their files.

## Development

The web page and the tests need only Python's standard library.

```bash
MYVIDEOS_DATA=./data python3 -m myvideos set-password
MYVIDEOS_DATA=./data python3 -m myvideos web        # http://localhost:8000
MYVIDEOS_DATA=./data python3 -m myvideos crawler    # in a second terminal; needs yt-dlp
python3 -m unittest discover tests
```

To build the Android app, see `android/build.sh`. It makes a signing key the first time: keep that file safe and out of git, because updates of the app need the same key.

Changes go through a branch and a pull request: see [CONTRIBUTING.md](CONTRIBUTING.md).

Found a security problem? Please do not open a public issue; use **Security > Report a vulnerability** on GitHub.

## Licence

[MIT](LICENSE)
