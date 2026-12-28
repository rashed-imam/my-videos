"""What one device sees first: videos like those it liked, without hiding the rest.

The device itself sends what it watched and liked (a cookie that app.js writes). Nothing of that is stored here.
This only sorts videos that the device may see. What parents recommend is something else: see Store.recommend."""
import re
import time
from collections import Counter
from math import log, log10, sqrt

SIGNALS = re.compile(r"([\w-]{11})([lsrdwon])", re.ASCII)
MOST = 60
# Liked, saved, seen to the end again and again, seen to the end, seen in part, soon left, "Not for me"
WORTH = {"l": 3, "s": 2, "r": 3, "d": 2, "w": 1, "o": -0.5, "n": -4}
SEEN = {"l": 1, "s": 0, "r": 1, "d": 1.5, "w": 0.7, "o": 0.2, "n": 9}  # steps back, so that something new comes up; still there further down
SUBSCRIBED = 3
FRESH_DAYS = 14
VARIETY = 0.15  # each further video of a channel steps back a little, so that no channel fills the page
SUBJECT, CHANNEL, CATEGORY = 2, 0.6, 0.4
AKIN = 0.5  # what the titles most like a liked one are about counts too: moon, then Artemis, then astronaut
LONE = 0.3  # one word in common may be chance: a lunar delivery and a pizza delivery
SHOWN, SHOWN_MOST = 0.1, 0.8  # shown on Home before and not opened: others get a turn

WORD = re.compile(r"[\w\u0300-\u036f\u0600-\u06ff\u0900-\u0dff]+")  # Bengali vowel signs are no letters to \w
COMMON = set("""the and for with you your how what why are from this that full episode video videos official new part
who when where which can could does did not are was our out all about more most into let get its his her they them one two vs feat hour min minute compilation
kid child children fact learn fun best""".split())
_kept = []  # the last libraries and their words: a library is a new object whenever something in it changes


def signals(cookie):
    """[(video, letter)], the newest first; watched Shorts come at the end."""
    return [(m[1], m[2]) for part in cookie.split(".")[:MOST] if (m := SIGNALS.fullmatch(part))]


def words(text):
    found = (w.rstrip("s") if w.isascii() and len(w) > 3 else w for w in WORD.findall(text.lower()) if w not in COMMON)
    return {w for w in found if len(w) > 2 and w not in COMMON and not w.isdigit()}


def topics(library):
    """{video: {word: weight}}: what each title is about. Rare words count more; those that a channel puts in every title do not count."""
    for known, found in _kept:
        if known is library:
            return found
    titles = {i: words(v.title) - words(v.channel) for i, v in library.items()}
    everywhere, sizes, inside = Counter(), Counter(), Counter()
    for i, v in library.items():
        everywhere.update(titles[i])
        sizes[v.source] += 1
        inside.update((v.source, w) for w in titles[i])
    found = {}
    for i, v in library.items():
        own = {w: log(len(library) / everywhere[w]) * (1 - inside[v.source, w] / sizes[v.source] if v.source and sizes[v.source] > 5 else 1)
               for w in titles[i] if everywhere[w] > 1}
        size = sqrt(sum(x * x for x in own.values()))
        found[i] = {w: x / size for w, x in own.items()} if size else {}
    _kept.insert(0, (library, found))
    del _kept[4:]
    return found


def ranked(library, found, subscribed, shown=None, now=None):
    """(the same videos in another order, {video: why it is there}). Without any signal the order stays as it is."""
    if not library or not (found or subscribed):
        return library, {}
    now, shown, about = now or time.time(), shown or {}, topics(library)
    holders = {}  # {word: videos with it}
    for i, own in about.items():
        for w in own:
            holders.setdefault(w, []).append(i)
    channels, categories, alike = dict.fromkeys(subscribed, SUBSCRIBED), {}, {}
    for n, (vid, letter) in enumerate(found):
        v = library.get(vid)
        # Shorts repeat by themselves, so watching one says little; liking it does
        if v and not (v.short and letter not in "lsn"):
            worth = WORTH[letter] * 0.97 ** n
            channels[v.source or v.channel] = channels.get(v.source or v.channel, 0) + worth
            categories[v.category] = categories.get(v.category, 0) + worth
            for w, x in _with_akin(vid, about, holders).items():
                alike.setdefault(w, []).append((vid, worth * x))
    channels, categories = ({k: liking(x) for k, x in d.items() if k} for d in (channels, categories))
    seen, follows, usual = dict(reversed(found)), set(subscribed), _usual_views(library)
    letters = dict(found)
    scores, reasons = {}, {}
    for i, v in library.items():
        near, shared = {}, 0
        for w, x in about[i].items():
            shared += w in alike
            for vid, worth in alike.get(w, ()):
                if vid != i:
                    near[vid] = near.get(vid, 0) + worth * x
        total = sum(near.values()) * (LONE if shared == 1 else 1)
        topic = total / (total + 1) if total > 0 else max(total, -1) / 2
        channel, category = channels.get(v.source or v.channel, 0), CATEGORY * categories.get(v.category, 0)
        age = max(0, now - v.published) / 86400 if v.published else None  # 0: the date is not known yet
        fresh = 0.5 ** (age / FRESH_DAYS) if age is not None else 0.33
        mean, spread = usual.get((v.source, v.short), (0, 0))
        hit = max(-1, min(2, (log10(v.views) - mean) / spread)) / 2 if v.views and spread else 0  # among the channel's own videos
        scores[i] = SUBJECT * topic + CHANNEL * channel + category + 0.6 * fresh + 0.25 * hit - SEEN.get(seen.get(i), 0) - min(SHOWN_MOST, SHOWN * shown.get(i, 0))
        if i in seen:
            continue
        best = max(near, key=near.get, default=None)
        why = [(topic if shared > 1 else 0, best and f"Because you {'liked' if letters[best] in 'ls' else 'watched'} \u201c{_short(library[best].title)}\u201d"),
               (0.9 if v.source in follows and age is not None and age < 7 else 0, "New from a channel you follow"),
               (channel, f"More from {v.channel}"), (category, f"More {v.category}"), (0.3 * hit, f"Popular on {v.channel}")]
        strongest = max(why, key=lambda x: x[0])
        if strongest[0] >= 0.25:
            reasons[i] = strongest[1]
    order = _mixed(library, scores)
    times, few = Counter(), {}
    for i in order:  # the same words under every video would say nothing
        if i in reasons and times[reasons[i]] < 2:
            times[reasons[i]] += 1
            few[i] = reasons[i]
    return {i: library[i] for i in order}, few


def _with_akin(vid, about, holders):
    """The words of a video, and with less weight those of the five titles most like it."""
    near = Counter()
    for w, x in about[vid].items():
        for i in holders[w]:
            near[i] += x * about[i][w]
    del near[vid]
    found = Counter(about[vid])
    for i, alike in near.most_common(5):
        for w, x in about[i].items():
            found[w] += AKIN * alike * x
    return found


def related(video, library, about):
    """What comes up next: videos on the same subject, then those this device likes. `library` is in its order already."""
    own, scores = about.get(video.id, {}), {}
    for place, (i, v) in enumerate(library.items()):
        if i != video.id and not v.short:
            scores[i] = (1.2 * sum(x * own[w] for w, x in about.get(i, {}).items() if w in own) + 0.4 * (v.source == video.source != "")
                         + 0.35 * (v.category == video.category) + 0.6 / (1 + place / 30))
    return sorted((library[i] for i in _mixed(library, scores)), key=lambda v: -v.recommended)


def _mixed(library, scores):
    turns = Counter()
    for i in sorted(scores, key=scores.get, reverse=True):
        kind = (library[i].source, library[i].short)
        scores[i] -= VARIETY * turns[kind]
        turns[kind] += 1
    return sorted(scores, key=scores.get, reverse=True)


def _usual_views(library):
    """{(channel, short): (mean, spread)} of the views, as powers of ten."""
    kinds = {}
    for v in library.values():
        if v.views:
            kinds.setdefault((v.source, v.short), []).append(log10(v.views))
    found = {}
    for kind, all_views in kinds.items():
        mean = sum(all_views) / len(all_views)
        found[kind] = (mean, sqrt(sum((x - mean) ** 2 for x in all_views) / len(all_views)))
    return found


def _short(title):
    return title if len(title) <= 40 else title[:38].rsplit(" ", 1)[0].rstrip(" |-,:") + "\u2026"


def liking(x):
    """Grows quickly at first and never passes 1, so that one long day with a channel does not decide everything."""
    return x / (x + 3) if x > 0 else max(x, -6) / 6
