# How My Videos works

![System overview](architecture.svg)

Everything shares one SQLite database, so a parent's change applies everywhere within seconds. The network filter is optional and works only at home; without it, devices play videos straight from YouTube's embedded player.

## Walkthrough: from a parent's channel to a child's screen

![Sequence: a parent adds a channel, the crawler reads it, a child watches, the clean-up hides old videos](walkthrough.svg)

1. **Add.** A parent adds a channel. The web page only saves its address.
2. **Read.** The crawler asks the database which channel is due, reads its list from YouTube and adds what is new. Each channel is read once an hour, with a pause between channels.
3. **Open.** A child opens a video. The page checks the list, the video hours and the daily limit. A video that is not on the list has no page, even with its direct link.
4. **Play.** The device plays the video in YouTube's embedded player and tells the page every 20 seconds that it is still playing.
5. **Count.** The page adds the time to the daily limit. A video that played to the end counts as one view, if the clean-up needs views.
6. **Clean up.** Once a day, week or month the crawler hides videos that were watched often enough or are too old. They stay in the database, because the crawler would otherwise add them again.

## The parts

| Part | Service | File |
|---|---|---|
| Children's and parent pages | `myvideos-web` | `web.py`, `pages.py`, `static/` |
| Reads allowed channels every hour | `myvideos-crawler` | `crawler.py`, `youtube.py` |
| Blocks YouTube and Facebook video | `myvideos-filter`, `myvideos-firewall` | `addon.py`, `rules.py`, `deploy/firewall.sh` |
| Weekly yt-dlp update | `myvideos-update.timer` | |

They share one database, `/var/lib/myvideos/myvideos.db`, with a daily copy beside it. Tests: `python3 -m unittest discover tests`.
The Android app is built with `android/build.sh`, which needs the Android SDK (platform 34) and a JDK. Keep `android/signing.jks` private and safe: app updates need it.

## Choices worth knowing

- **Removed means hidden.** Videos are never deleted while their channel is allowed.
- **The database has a revision number.** Every change raises it, and each process reloads its list of videos only then. Time and views do not raise it.
- **Two ways to know a device:** its network address at home, a signed cookie after the family code elsewhere.
- **One device, one set of rules.** `rules.for_device` puts a device's own time rules over those of the house, and `Store.library_for` gives it its part of the videos. The page and the network filter both use them.
- **Logos come from this server.** The crawler keeps a small copy in the database, so the page needs no other site for them, and a logo that changes gets a new address.
- **Subscriptions only choose among what is allowed.** The page looks each one up in the device's own part of the library, so a channel that a parent takes away is gone there too.
- **Search stays in the list.** `search.py` keeps an index of words for each device's library, so blocked videos are neither found nor suggested. A whole word counts more than its beginning, a title more than a channel, and words at the start of a title more than later ones. Descriptions help out when titles give fewer than ten videos. Only when nothing fits are unknown words replaced by the most similar known one.
- **What a child likes stays on the device.** `app.js` sends the newest signals in a cookie, and `ranking.py` sorts the device's library with them. What counts most is the subject: titles become weighted words (TF-IDF: rare words count more, words that a channel puts in every title do not count), and words that stand only in the start of the description count a third. Then come liking a channel and its category, freshness, and views compared with the channel's other videos. Signals carry the minute they happened: those of the last 90 minutes, or of this time of day on at least three different days, weigh more, the others less, so only the balance shifts. Dislikes hold at every hour. What does not fit into the watching time left goes to the end. Seen videos, those shown several times and not opened, and each further video of one channel step back. The order is kept in memory until Home is opened anew, so that scrolling goes on where it was.
- **Tasks count once a day, a week or ever.** `tasks.period` names the day or week, and the database allows one entry for each task, device and period. Earned minutes stay in that entry until the child uses them.
- **Only parents make the server open other addresses,** and only YouTube and GitHub.

The diagrams were made with [Archify](https://github.com/tt-a1i/archify); their sources are in [diagrams](diagrams).
