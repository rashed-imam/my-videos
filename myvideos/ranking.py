"""What one device sees first: videos like those it liked, without hiding the rest.

The device itself sends what it watched and liked (a cookie that app.js writes). Nothing of that is stored here.
This only sorts videos that the device may see. What parents recommend is something else: see Store.recommend."""
import re
import time
from collections import Counter
from math import exp, log, log10, sqrt

SIGNALS = re.compile(r"([\w-]{11})([lsrdwon])([0-9a-z]{5})?", re.ASCII)  # video, what happened, and the minute it did (older apps leave that out)
MOST = 60
# Liked, saved, seen to the end again and again, seen to the end, seen in part, soon left, "Not for me"
WORTH = {"l": 3, "s": 2, "r": 3, "d": 2, "w": 1, "o": -0.5, "n": -4}
SEEN = {"l": 1, "s": 0, "r": 1, "d": 1.5, "w": 0.7, "o": 0.2, "n": 9}  # steps back, so that something new comes up; still there further down
SUBSCRIBED = 3
FRESH_DAYS = 14
VARIETY = 0.15  # each further video of a channel steps back a little, so that no channel fills the page
SUBJECT, CHANNEL, CATEGORY = 2, 0.6, 0.4
ABOUT = 0.3  # a word that stands only in the description
LONE = 0.3  # one word in common may be chance: a lunar delivery and a pizza delivery
NOW, NOW_MINUTES = 0.5, 90  # what the child is busy with counts more
HABIT, HABIT_MINUTES, HABIT_DAYS = 1, 90, 3  # so does what it liked at this time of day, once that is known from a few days
REASONED = 200  # further down nobody asks why
SOON = 1800  # with less time left than this, the page says that a video still fits
SHOWN, SHOWN_MOST = 0.1, 0.8  # shown on Home before and not opened: others get a turn

WORD = re.compile(r"[\w\u0300-\u036f\u0600-\u06ff\u0900-\u0dff]+")  # Bengali vowel signs are no letters to \w
COMMON = set("""the and for with you your how what why are from this that full episode video videos official new part
who when where which can could does did not are was our out all about more most into let get its his her they them one two vs feat hour min minute compilation
kid child children fact learn fun best""".split())
_kept = []  # the last libraries and their words: a library is a new object whenever something in it changes


def signals(cookie):
    """[(video, letter)], the newest first; watched Shorts come at the end."""
    return [(m[1], m[2]) for part in cookie.split(".")[:MOST] if (m := SIGNALS.fullmatch(part))]


def times(cookie):
    """{video: when it was watched or liked, in seconds}"""
    return {m[1]: int(m[3], 36) * 60 for part in cookie.split(".")[:MOST] if (m := SIGNALS.fullmatch(part)) and m[3]}


def _timely(found, when, now):
    """({video: how much more or less it says at this moment}, those that count for the time of day). On average 1, so only the balance shifts.

    Dislikes are left out: "Not for me" holds at every hour. A difference of times needs no time zone."""
    ago = {i: now - when[i] for i, letter in found if WORTH[letter] > 0 and i in when and when[i] < now + 120}
    known = len({t // 86400 for t in ago.values()}) >= HABIT_DAYS
    boost, habits = {}, set()
    for i, t in ago.items():
        apart = abs((t + 43200) % 86400 - 43200) / 60
        habit = HABIT * exp(-(apart / HABIT_MINUTES) ** 2) if known else 0
        busy = NOW if t < NOW_MINUTES * 60 else 0
        boost[i] = 1 + max(habit, busy)
        if habit > max(busy, HABIT / 2):
            habits.add(i)
    mean = sum(boost.values()) / len(boost) if boost else 1
    return {i: x / mean for i, x in boost.items()}, habits if mean < 1 + HABIT / 2 else set()


def fits(video, left):
    """Can it be watched to the end in the seconds that are left? 0: its length is not known yet."""
    return left is None or video.duration <= left


def words(text):
    found = (w.rstrip("s") if w.isascii() and len(w) > 3 else w for w in WORD.findall(text.lower()) if w not in COMMON)
    return {w for w in found if len(w) > 2 and w not in COMMON and not w.isdigit()}


def topics(library):
    """{video: {word: weight}}: what each video is about, from its title and how its description starts. Rare words count more; those that a channel puts in every title do not count."""
    for known, found in _kept:
        if known is library:
            return found
    titles = {i: words(v.title) - words(v.channel) for i, v in library.items()}
    texts = {i: titles[i] | words(v.about) - words(v.channel) for i, v in library.items()}
    everywhere, sizes, inside = Counter(), Counter(), Counter()
    for i, v in library.items():
        everywhere.update(texts[i])
        sizes[v.source] += 1
        inside.update((v.source, w) for w in texts[i])
    found = {}
    for i, v in library.items():
        own = {w: log(len(library) / everywhere[w]) * (1 - inside[v.source, w] / sizes[v.source] if v.source and sizes[v.source] > 5 else 1) * (1 if w in titles[i] else ABOUT)
               for w in texts[i] if everywhere[w] > 1}
        size = sqrt(sum(x * x for x in own.values()))
        found[i] = {w: x / size for w, x in own.items()} if size else {}
    _kept.insert(0, (library, found))
    del _kept[4:]
    return found


def ranked(library, found, subscribed, shown=None, now=None, when=None, left=None):
    """(the same videos in another order, {video: why it is there}). Without any signal the order stays as it is.

    `when`: see times(). `left`: seconds of watching left today; what does not fit in goes to the end."""
    if not library or not (found or subscribed):
        return {i: library[i] for i in sorted(library, key=lambda i: not fits(library[i], left))}, {}
    now, shown, about = now or time.time(), shown or {}, topics(library)
    boost, habits = _timely(found, when or {}, now)
    channels, categories, alike = dict.fromkeys(subscribed, SUBSCRIBED), {}, {}
    for n, (vid, letter) in enumerate(found):
        v = library.get(vid)
        # Shorts repeat by themselves, so watching one says little; liking it does
        if v and not (v.short and letter not in "lsn"):
            worth = WORTH[letter] * 0.97 ** n * boost.get(vid, 1)
            channels[v.source or v.channel] = channels.get(v.source or v.channel, 0) + worth
            categories[v.category] = categories.get(v.category, 0) + worth
            for w, x in about[vid].items():
                alike.setdefault(w, []).append((vid, worth * x))
    channels, categories = ({k: liking(x) for k, x in d.items() if k} for d in (channels, categories))
    seen, follows, usual = dict(reversed(found)), set(subscribed), _usual_views(library)
    letters = dict(found)
    scores, why = {}, {}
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
        # (how strong it is, how much it moved the video, ...): the reason is what moved it most, if it is strong enough to name
        why[i] = [(topic, SUBJECT, max(near, key=near.get, default=None)), (0.9 if v.source in follows and age is not None and age < 7 else 0, 0.8, "New from a channel you follow"),
                  (channel, CHANNEL, f"More from {v.channel}"), (category, 1, f"More {v.category}"), (0.3 * hit, 0.8, f"Popular on {v.channel}")]
    order = _mixed(library, scores)
    longer = next((n for n, i in enumerate(order) if not fits(library[i], left)), len(order)) if left is not None and left < SOON else len(order)
    overtook = {i for i in order[longer:] if fits(library[i], left)}
    order.sort(key=lambda i: not fits(library[i], left))

    def titled(i):
        return {w for w in words(library[i].title) if w in about[i]}

    def told(i, what):
        if what not in library:
            return what
        if len(titled(i) & titled(what)) < 2:
            return ""  # a chance word, or only the descriptions: enough to move up, not to claim a reason
        return "Like what you watch at this time of day" if what in habits else f"Because you {'liked' if letters[what] in 'ls' else 'watched'} \u201c{_short(library[what].title)}\u201d"

    times, reasons = Counter(), {}
    for i in order[:REASONED]:
        strong = sorted((x for x in why.get(i, ()) if x[0] >= 0.25 and x[2]), key=lambda x: -x[0] * x[1])
        reason = next(filter(None, (told(i, what) for _, _, what in strong)), "Fits the time you have left" if i in overtook else "")
        if reason and times[reason] < 2:  # the same words under every video would say nothing
            times[reason] += 1
            reasons[i] = reason
    return {i: library[i] for i in order}, reasons


def related(video, library, about, left=None):
    """What comes up next: videos on the same subject, then those this device likes. `library` is in its order already."""
    own, scores = about.get(video.id, {}), {}
    for place, (i, v) in enumerate(library.items()):
        if i != video.id and not v.short:
            scores[i] = (1.2 * sum(x * own[w] for w, x in about.get(i, {}).items() if w in own) + 0.4 * (v.source == video.source != "")
                         + 0.35 * (v.category == video.category) + 0.6 / (1 + place / 30))
    return sorted((library[i] for i in _mixed(library, scores)), key=lambda v: (-v.recommended, not fits(v, left)))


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
