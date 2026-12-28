"""The order in which one device sees its videos: what it likes comes first, without hiding the rest.

The device itself sends what it watched and liked (a cookie that app.js writes). Nothing of that is stored here.
This only sorts videos that the device may see. What parents recommend is something else: see Store.recommend."""
import re
import time

SIGNALS = re.compile(r"([\w-]{11})([lsdwo])", re.ASCII)
MOST = 60
WORTH = {"l": 3, "s": 2, "d": 2, "w": 1, "o": -0.5}  # liked, saved, seen to the end, seen in part, soon left
SEEN = {"l": 1, "s": 0, "d": 1.5, "w": 0.7, "o": 0.2}  # steps back, so that something new comes up; still there further down
SUBSCRIBED = 3
FRESH_DAYS = 14
VARIETY = 0.25  # each further video of a channel steps back a little, so that no channel fills the page


def signals(cookie):
    """[(video, letter)], the newest first; watched Shorts come at the end."""
    return [(m[1], m[2]) for part in cookie.split(".")[:MOST] if (m := SIGNALS.fullmatch(part))]


def ranked(library, found, subscribed, now=None):
    """The same videos in another order. Without any signal the order stays as it is."""
    if not library or not (found or subscribed):
        return library
    now = now or time.time()
    channels, categories = dict.fromkeys(subscribed, SUBSCRIBED), {}
    for n, (vid, letter) in enumerate(found):
        v = library.get(vid)
        # Shorts repeat by themselves, so watching one says little; liking it does
        if v and not (v.short and letter not in "ls"):
            worth = WORTH[letter] * 0.97 ** n
            channels[v.source or v.channel] = channels.get(v.source or v.channel, 0) + worth
            categories[v.category] = categories.get(v.category, 0) + worth
    channels, categories = ({k: liking(x) for k, x in d.items() if k} for d in (channels, categories))
    seen = dict(reversed(found))

    def score(v):
        fresh = 0.5 ** (max(0, now - v.published) / 86400 / FRESH_DAYS) if v.published else 0.2  # 0: the date is not known yet
        return channels.get(v.source or v.channel, 0) + 0.5 * categories.get(v.category, 0) + 0.6 * fresh - SEEN.get(seen.get(v.id), 0)

    scores, turns = {i: score(v) for i, v in library.items()}, {}
    for i in sorted(scores, key=scores.get, reverse=True):
        kind = (library[i].source, library[i].short)
        turns[kind] = turns.get(kind, -1) + 1
        scores[i] -= VARIETY * turns[kind]
    return {i: library[i] for i in sorted(library, key=scores.get, reverse=True)}


def liking(x):
    """Grows quickly at first and never passes 1, so that one long day with a channel does not decide everything."""
    return x / (x + 3) if x > 0 else max(x, -3) / 6
