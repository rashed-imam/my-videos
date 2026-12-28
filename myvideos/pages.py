"""HTML for the children's page and the parent page. Every value from outside goes through h()."""
import hashlib
import json
import time
from html import escape as h
from pathlib import Path
from urllib.parse import quote, urlencode

from . import search
from .rules import device_rule, for_device
from .tasks import HOW, IDEAS, PRAISE, REPEAT, SKILLS, plant

STATIC = {p.name: p.read_bytes() for p in (Path(__file__).parent / "static").iterdir()}
# Browsers keep these files until their address changes, so the address follows from what is in them
EDITION = hashlib.sha256(b"".join(STATIC[name] for name in sorted(STATIC))).hexdigest()[:10]
NOCOOKIE = "https://www.youtube-nocookie.com"
PAGE_SIZE, UP_NEXT = 40, 20
DOT = " \u00b7 "
ICONS = {
    "logo": '<circle cx="12" cy="12" r="10"/><path fill="#fff" d="m10 7.8 6.600 4.200-6.600 4.200Z"/>',
    "home": '<path d="M12 3 3 10.500V21h6.500v-6h5v6H21V10.500Z"/>',
    "shorts": '<path d="M8 2h8a2 2 0 0 1 2 2v16a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2Zm2.200 6v8l5.300-4Z"/>',
    "subs": '<path d="M4 6h16v2H4Zm3-4h10v2H7Zm-3 8h16a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2Zm6 3v6l5-3Z"/>',
    "no": '<g transform="rotate(180 12 12)"><path d="M2 10h4v11H2Zm6 11V10l5-8c1.700 0 2.500 1.200 2.200 2.700L14.300 9H20c1.300 0 2.200 1.200 1.900 2.400l-2 8A2 2 0 0 1 18 21Z"/></g>',
    "spark": '<path d="M10 3l2 6 6 2-6 2-2 6-2-6-6-2 6-2Zm9 10 .900 2.600 2.600.900-2.600.900L19 20l-.900-2.600-2.600-.900 2.600-.900Z"/>',
    "you": '<path d="M12 3a4.500 4.500 0 1 1 0 9 4.500 4.500 0 0 1 0-9ZM3.500 21c0-4.500 3.800-7 8.500-7s8.500 2.500 8.500 7Z"/>',
    "search": '<path d="M10.500 3a7.500 7.500 0 1 0 4.550 13.460L20 21.400 21.400 20l-4.940-4.950A7.500 7.500 0 0 0 10.500 3Zm0 2a5.500 5.500 0 1 1 0 11 5.500 5.500 0 0 1 0-11Z"/>',
    "like": '<path d="M2 10h4v11H2Zm6 11V10l5-8c1.700 0 2.500 1.200 2.200 2.700L14.300 9H20c1.300 0 2.200 1.200 1.900 2.400l-2 8A2 2 0 0 1 18 21Z"/>',
    "save": '<path d="M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20Zm1 4v5.500l4.500 2.700-1 1.700L11 12.600V6Z"/>',
    "star": '<path d="m12 2 3 6.500 7 .900-5.200 4.900 1.400 7L12 17.800 5.800 21.300l1.400-7L2 9.400l7-.900Z"/>',
    "tasks": '<path d="M5 3h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2Zm5.500 13.500 7.500-7.500-1.500-1.500-6 6-3-3L6 12Z"/>',
    "play": '<path d="M7 4v16l13-8Z"/>',
    "up": '<path d="m12 7-8 8 1.500 1.500L12 10l6.500 6.500L20 15Z"/>',
    "channels": '<path d="M3 5h18v11H3Zm2 2v7h14V7Zm2 11h10v2H7Z"/>',
    "devices": '<path d="M3 4h16v3h-2V6H5v9h6v2H3Zm10 5h8a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1h-8a1 1 0 0 1-1-1V10a1 1 0 0 1 1-1Zm1 2v7h6v-7Z"/>',
    "report": '<path d="M4 11h4v9H4Zm6-7h4v16h-4Zm6 10h4v6h-4Z"/>',
    "settings": '<path fill-rule="evenodd" d="M10 2h4l.6 2.700 1.700 1 2.600-.800 2 3.400-2 1.900v2l2 1.900-2 3.400-2.600-.800-1.700 1L14 22h-4l-.600-2.700-1.700-1-2.600.800-2-3.400 2-1.900v-2l-2-1.900 2-3.400 2.600.800 1.700-1ZM12 8.500a3.500 3.500 0 1 0 0 7 3.500 3.500 0 0 0 0-7Z"/>',
    "down": '<path d="m12 17 8-8-1.500-1.500L12 14 5.500 7.500 4 9Z"/>',
}


def icon(name):
    return f'<svg viewBox="0 0 24 24" aria-hidden="true">{ICONS[name]}</svg>'


FAVICON = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><circle cx="12" cy="12" r="10" fill="#f03"/>'
           '<path fill="#fff" d="m10 7.800 6.600 4.200-6.600 4.200Z"/></svg>')
MANIFEST = json.dumps({
    "name": "My Videos", "short_name": "My Videos", "start_url": "/", "display": "standalone",
    "background_color": "#ffffff", "theme_color": "#ffffff",
    "icons": [{"src": "/favicon.svg", "sizes": "any", "type": "image/svg+xml"}]})


def _document(title, body, page, scripts="app.js"):
    return (
        '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
        # YouTube's player refuses to play when it cannot see which page it is on
        '<meta name="referrer" content="strict-origin-when-cross-origin">'
        '<meta name="mobile-web-app-capable" content="yes"><meta name="apple-mobile-web-app-title" content="My Videos">'
        f'<title>{h(title)}</title><link rel="icon" href="/favicon.svg"><link rel="manifest" href="/manifest.webmanifest">'
        f'<link rel="preconnect" href="https://i.ytimg.com"><link rel="preconnect" href="{NOCOOKIE}">'
        f'<link rel="stylesheet" href="/static/app.css?v={EDITION}"><script src="/static/loading.js?v={EDITION}" defer blocking="render"></script><script src="/static/{scripts}?v={EDITION}" defer blocking="render"></script>'
        f'</head><body class="{page}" data-page="{page}">{body}</body></html>')


def layout(body, page="", library=None, title="My Videos"):
    first_short = next((v.id for v in shorts(library or {})), None)
    links = [("home", "/", "Home"), ("shorts", f"/watch/{first_short}" if first_short else "/shorts", "Shorts"), ("subs", "/subscriptions", "Subscriptions"), ("tasks", "/tasks", "Tasks"), ("you", "/you", "You")]
    if library is not None and not first_short:
        del links[1]  # also for a device whose Shorts are off
    nav = "".join(f'<a href="{url}"{" aria-current=page" if page == name else ""}>{icon(name)}{text}</a>' for name, url, text in links)
    return _document(title, (
        f'<header><a class="logo" href="/" aria-label="My Videos home">{icon("logo")}<b>My Videos</b></a>'
        '<form action="/results" role="search"><input class="search" type="search" name="q" placeholder="Search" aria-label="Search videos" maxlength="100" autocomplete="off" enterkeyhint="search"><ul class="hints" hidden></ul></form>'
        f'<button class="find" aria-label="Search">{icon("search")}</button></header><nav>{nav}</nav><main>{body}</main>'), page)


def message(title, text, link=True):
    return f'<div class="message"><h1>{h(title)}</h1><p>{h(text)}</p>{"<a href=/>Back to My Videos</a>" if link else ""}</div>'


def closed(settings, limit_reached=False, tasks=(), library=None):
    if limit_reached:
        text = f"You have watched your {spoken(settings['daily_limit'] * 60)} for today. See you tomorrow!"
    elif settings["paused"]:
        text = "A parent has paused videos for now."
    else:
        text = f"Videos are open from {clock_time(settings['hours'][0])} to {clock_time(settings['hours'][1])}."
    return layout(message("Video time is over", text, link=False) + '<p class="message go-tasks"><a href="/tasks">See your tasks</a></p>' + earn(tasks) + ask_box("Ask for more time", "More time, please"), "closed", library)


def earn(tasks):
    """What a child can do for extra minutes. Codes are never on this page."""
    if not tasks:
        return ""
    rows = "".join(f'<li><div><b>{h(t["task"])}</b><span class="dim">+{t["minutes"]} min</span></div><button data-task="{t["at"]}">I did it</button></li>' for t in tasks)
    return (f'<section class="earn"><h2>{icon("star")}Earn more time</h2><ul class="list">{rows}</ul>'
            '<form class="redeem"><input name="code" maxlength="12" required placeholder="Coupon code" aria-label="Coupon code" autocomplete="off" autocapitalize="characters"><button>Use code</button></form></section>')


def gate(notice=""):
    problem = f'<p role="alert"><b>{h(notice)}</b></p>' if notice else ""
    return layout(f'<div class="message"><h1>Family code</h1><p>Ask a parent for the code. This device needs it once.</p>{problem}</div>'
                  '<form class="redeem gate" method="post" action="/enter"><input name="code" maxlength="20" required autofocus aria-label="Family code" autocomplete="off" autocapitalize="characters">'
                  '<input name="name" class="name" maxlength="30" placeholder="Whose device? (optional)" aria-label="Whose device is this?" autocomplete="off">'
                  '<button>Open</button></form><p class="message"><a href="/parent">Parent page</a> <a class="app-settings" href="/app-settings" hidden>App settings</a></p>', "gate")


def ask_box(label, text=""):
    """A child's wish for the parents. With a text it is one button, otherwise the child writes."""
    if text:
        return f'<div class="ask"><button data-text="{h(text)}">{label}</button></div>'
    return (f'<form class="ask"><label>{label}<input name="text" maxlength="100" required placeholder="Dinosaur videos" autocomplete="off"></label>'
            '<button>Ask</button></form>')


def spoken(seconds):
    hours, minutes = divmod(round(seconds / 60), 60)
    return " ".join(x for x in (f"{hours} h" if hours else "", f"{minutes} min" if minutes or not hours else "") if x)


def spoken_days(seconds):
    days = round(seconds / 86400)
    return f"{days} days" if days > 1 else "about a day" if seconds > 72000 else spoken(seconds)


def clock_time(value):
    hour, minute = map(int, value.split(":"))
    return f"{hour % 12 or 12}:{minute:02} {'am' if hour < 12 else 'pm'}"


def duration(seconds):
    hours, rest = divmod(int(seconds), 3600)
    return f"{hours}:{rest // 60:02}:{rest % 60:02}" if hours else f"{rest // 60}:{rest % 60:02}"


def ago(then):
    """"3 hours ago", as on YouTube; empty when the date is not known."""
    if not then:
        return ""
    passed = max(0, int(time.time()) - then)
    for size, unit in ((31536000, "year"), (2592000, "month"), (604800, "week"), (86400, "day"), (3600, "hour"), (60, "minute")):
        if count := passed // size:
            return f"{count} {unit}{'s' if count > 1 else ''} ago"
    return "Just now"


# Children's pages -----------------------------------------------------------

def picks(library):
    """What parents recommended, newest recommendation first."""
    return sorted((v for v in library.values() if v.recommended), key=lambda v: -v.recommended)


def shorts(library):
    return sorted((v for v in library.values() if v.short), key=lambda v: -v.recommended)


def byline(v):
    return DOT.join(x for x in (v.channel, v.category) if x) or "My Videos"


def short_number(n):
    """1234567 is "1.2M", as on YouTube."""
    for size, unit in ((10 ** 9, "B"), (10 ** 6, "M"), (1000, "K")):
        if n >= size:
            return f"{n // (size // 10) / 10:g}{unit}" if n < 10 * size else f"{n // size}{unit}"
    return str(n)


def facts(v):
    return DOT.join(x for x in (f"{short_number(v.views)} view{'' if v.views == 1 else 's'}" if v.views else "", ago(v.published)) if x)


def avatar(name, logo="", folder="/logo/"):
    if logo:
        return f'<div class="avatar"><img src="{folder}{logo}" alt="" loading="lazy" decoding="async"></div>'
    return f'<div class="avatar tone{sum(name.encode()) % 6}" aria-hidden="true">{h(name[0].upper())}</div>'


def about(v, title=True):
    line = byline(v)
    source = f' data-channel="{h(v.source)}"' if v.short else ""  # app.js needs it when a Short is swiped in
    return (f'<div class="info"{source}>{avatar(v.channel or line, v.logo)}'
            f'<div>{f"<div class=title>{h(v.title)}</div>" if title else ""}<div class="dim"><span class="who">{h(v.channel or line)}</span>{f"<span>{facts(v)}</span>" if facts(v) else ""}</div></div></div>')


def card(v, compact=False, note=False, why=""):
    why = f'<div class="why">{icon("spark")}<span>{h(why)}</span></div>' if why else ""
    length = f"<time>{duration(v.duration)}</time>" if v.duration else ""
    return (f'<a href="/watch/{v.id}" data-id="{v.id}"><div class="pic"><img class="thumb" src="https://i.ytimg.com/vi/{v.id}/mqdefault.jpg" '
            f'alt="" loading="lazy" decoding="async">{length}</div>{f"<div class=title>{h(v.title)}</div><div class=dim>{facts(v)}</div>" if compact else about(v)}{f"<div class=note>{h(v.note)}</div>" if note and v.note else ""}{why}</a>')


def channels(library):
    """{address: its videos}. Videos that parents added one by one belong to no channel."""
    found = {}
    for v in library.values():
        if v.source:
            found.setdefault(v.source, []).append(v)
    return found


def channel_name(url, videos):
    return next((v.channel for v in videos if v.channel), url.rsplit("/", 1)[-1])


def channel_url(url):
    return h("/channel?" + urlencode({"u": url}))


def subscribe(url, on):
    """app.js sends it; the words follow aria-pressed."""
    return f'<button class="subscribe" data-channel="{h(url)}" aria-pressed="{"true" if on else "false"}"{"" if url else " hidden"}>{"Subscribed" if on else "Subscribe"}</button>'


def number(text, default=0):
    return int(text) if text and text.isascii() and text.isdigit() and len(text) < 9 else default


def cards(library, query, reasons=None, found=None):
    """Plain cards for app.js: the next batch, more of what a search `found`, or chosen ids."""
    if "ids" in query:
        return "".join(card(library[i]) for i in query["ids"].split(",")[:60] if i in library)
    category, short = query.get("c", ""), "short" in query
    start = number(query.get("from"))
    videos = found if found is not None else shorts(library) if short else library.values()
    hits = [v for v in videos if v.short == short and category in ("", v.category)]
    return "".join(card(v, compact=short, why="" if short or found is not None else (reasons or {}).get(v.id, "")) for v in hits[start:start + PAGE_SIZE])


def results(library, query, chosen, found, instead):
    """What a search `found`, as on YouTube: the channel of that name, videos in rows, Shorts between them."""
    words, sort = query["q"].strip(), query.get("sort", "")
    full, short = [v for v in found if not v.short], [v for v in found if v.short]
    chips = "".join(f'<a href="/results?{h(urlencode({"q": words, **({"sort": key} if key else {})}))}"{" aria-current=true" if key == sort else ""}>{name}</a>'
                    for key, name in (("", "Best match"), ("new", "Newest"), ("views", "Most viewed")))
    names, every = search.tokens(instead or words), channels(library)
    named = [url for url, videos in every.items() if all(any(w.startswith(n) for w in search.tokens(channel_name(url, videos))) for n in names)][:3] if names else []
    rows = "".join(channel_row(url, every[url], url in chosen) for url in named)
    shown = list(map(card, full[:PAGE_SIZE]))
    grid = "".join(shown[:3]) + shorts_shelf(short[:PAGE_SIZE]) + "".join(shown[3:])
    return layout(
        (f'<div class="chips">{chips}</div>' if found else "") + (f'<p class="instead">Showing results for <b>{h(instead)}</b></p>' if instead else "")
        + (f'<ul class="list found">{rows}</ul>' if rows else "") + f'<div class="grid results">{grid}</div><div class="more" data-size="{PAGE_SIZE}"{"" if len(full) > PAGE_SIZE else " hidden"}></div>'
        + ("" if found else f'<div class="none"><p class="message">No videos found for <b>{h(words)}</b></p>' + ask_box("Ask a parent to add it", words[:100]) + "</div>"),
        "results", library, f"{words} - My Videos")


def home(library, reasons=None):
    """`reasons`: why some videos are in front; None when the order does not follow the child."""
    if not library:
        return layout(message("No videos yet", "Ask a parent to add some on the parent page.", link=False)
                      + '<p class="message"><a href="/parent">Parent page</a></p>', "home")
    names = sorted({v.category for v in library.values() if v.category}, key=str.lower)
    chips = "".join(f'<button value="{h(c)}" aria-pressed="{"false" if c else "true"}">{h(c or "All")}</button>' for c in ["", *names])
    short_cards = cards(library, {"short": "1"})
    chosen = "".join(card(v, note=True) for v in picks(library)[:UP_NEXT])
    chosen = f'<section class="picks"><h2>{icon("star")}From your parents</h2><div class="shelf">{chosen}</div></section>' if chosen else ""
    for_you = "" if reasons is None else f'<h2>{icon("spark")}Recommended for you</h2>' + ("" if reasons else '<p class="dim learn">Watch, like or subscribe, and this page learns what you enjoy.</p>')
    # Shorts sit after the first row, as on YouTube (the grid fills the row around them)
    first, end, rest = cards(library, {}, reasons).partition("</a>")
    return layout(
        f'<div class="chips">{chips}</div><div class="front">{chosen}<section class="again" hidden><h2>{icon("play")}Continue watching</h2><div class="shelf"></div></section>{for_you}</div><div class="grid">{first}{end}<section class="shorts-shelf"{"" if short_cards else " hidden"}>'
        f'<h2>{icon("shorts")}Shorts</h2><div class="shelf">{short_cards}</div></section>{rest}</div>'
        f'<div class="more" data-size="{PAGE_SIZE}"></div><div class="none" hidden><p class="message">No videos found</p>' + ask_box("Ask a parent to add it") + "</div>", "home", library)


def count(videos):
    full = sum(not v.short for v in videos)
    return DOT.join(f"{n:,} {name}{'' if n == 1 else 's'}" for n, name in ((full, "video"), (len(videos) - full, "Short")) if n)


def shorts_shelf(videos):
    found = "".join(card(v, compact=True) for v in videos if v.short)
    return f'<section><h2>{icon("shorts")}Shorts</h2><div class="shelf">{found}</div></section>' if found else ""


def channel_row(url, videos, subscribed):
    name = channel_name(url, videos)
    return f'<li>{avatar(name, videos[0].logo)}<div><a href="{channel_url(url)}"><b>{h(name)}</b><span class="dim">{count(videos)}</span></a></div>{subscribe(url, subscribed)}</li>'


def subscriptions(library, chosen):
    """`chosen`: addresses, the newest subscription first."""
    every = channels(library)
    mine = [url for url in chosen if url in every]
    names = {url: channel_name(url, videos) for url, videos in every.items()}
    faces_of = {url: avatar(names[url], videos[0].logo) for url, videos in every.items()}
    faces = "".join(f'<a href="{channel_url(url)}">{faces_of[url]}<span>{h(names[url])}</span></a>' for url in mine)
    # The newest first; all of them wait on the channels' own pages
    latest = sorted((v for url in mine for v in every[url] if not v.short), key=lambda v: -v.published)[:PAGE_SIZE]
    new_shorts = [v for v in library.values() if v.short and v.source in mine][:UP_NEXT]
    rows = "".join(channel_row(url, every[url], url in mine) for url in sorted(every, key=lambda url: names[url].lower()))
    top = (f'<div class="faces">{faces}<a href="#all"><div class="avatar more-channels" aria-hidden="true">+</div><span>All channels</span></a></div><div class="grid">{"".join(map(card, latest))}</div>{shorts_shelf(new_shorts)}' if mine else
           message("Your favourite channels", "Subscribe to a channel, and its newest videos wait for you here.", link=False) if every else
           message("No channels yet", "Ask a parent to add some.", link=False))
    return layout(top + (f'<section class="channels" id="all"><h2>All channels</h2><ul class="list">{rows}</ul></section>' if rows else ""), "subs", library, "Subscriptions")


def channel(url, videos, subscribed, start, library):
    name, full = channel_name(url, videos), [v for v in videos if not v.short]
    category = f"{h(videos[0].category)}{DOT}" if videos[0].category else ""
    older = f'<p class="message older"><a href="{channel_url(url)}&amp;from={start + PAGE_SIZE}">Older videos</a></p>' if len(full) > start + PAGE_SIZE else ""
    return layout(
        f'<div class="channel-head">{avatar(name, videos[0].logo)}<div><h1>{h(name)}</h1><p class="dim">{category}{count(videos)}</p>{subscribe(url, subscribed)}</div></div>'
        f'{"" if start else shorts_shelf(videos[:500])}<div class="grid">{"".join(map(card, full[start:start + PAGE_SIZE]))}</div>{older}', "channel", library, name)


def you(library, tasks=()):
    def section(name, title, empty):
        return f'<section class="{name}"><h2>{title}</h2><p class="dim">{empty}</p><div class="shelf"></div></section>'

    return layout(earn(tasks) + section("history", "History", "Videos you watch will show here.")
                  + section("later", "Watch later", "Tap Save under a video to keep it here.")
                  + section("liked", "Liked videos", "Tap Like under a video to keep it here.")
                  + '<p><a class="dim" href="/parent">Parent page</a></p>'
                  + ask_box("Ask a parent for a video")
                  # The Android app catches this address and asks for its password; app.js shows it only there
                  + '<p><a class="dim app-settings" href="/app-settings" hidden>App settings</a></p>', "you", library)


SAY = {"early": "Not yet: finish the task first, then tell us.", "paused": "Videos are paused now. Your minutes are safe for later.",
       "hours": "Video time is over, or almost over. Your minutes are safe for later.", "free": "You can watch without using your minutes now. Keep them for later!"}


def tasks_page(tasks, stars, earned, say, library):
    """The child's own page of tasks, stars and a garden that grows with them."""
    def act(t, do, label, inside=""):
        return f'<form method="post" action="/task"><input type="hidden" name="id" value="{t["id"]}"><input type="hidden" name="do" value="{do}">{inside}<button>{label}</button></form>'

    def card(t):
        state, left = t["state"], (t["at"] or 0) + t["amount"] * 60 - time.time()
        if state == "done":
            below = f'<p class="note">{h(t["note"])}</p>'
        elif state == "sent":
            below = '<p class="dim">Sent. A parent will look at it.</p>'
        elif t["how"] == "tell":
            below = act(t, "send", "Tell", '<textarea name="answer" rows="2" maxlength="300" required aria-label="Your answer" placeholder="Write a few words"></textarea>')
        elif t["how"] == "timer" and state != "started":
            below = act(t, "start", f'Start {t["amount"]} min')
        elif t["how"] == "timer":
            below = f'<p class="timer" data-left="{max(0, int(left) + 1)}" role="timer">{spoken(max(0, left))} left</p>' + act(t, "send", "I did it")
        else:
            below = act(t, "send", "I did it")
        if state == "again":
            below = f'<p class="note">{h(t["note"])}</p>' + below
        picture, name, _, _ = SKILLS[t["skill"]]
        mark = f'<span class="mark" aria-label="Done">{icon("star")}</span>' if state == "done" else ""
        return (f'<li class="{h(t["skill"])}{" finished" if state == "done" else ""}"><span class="picture" aria-hidden="true">{picture}</span><div><b>{h(t["title"])}</b>'
                f'<span class="dim">{name}{DOT}{REPEAT[t["repeat"]]}{DOT}{_worth(t["minutes"])}</span>{below}</div>{mark}</li>')

    ready = sum(t["state"] == "done" for t in tasks)
    top = (f'<p>{ready} of {len(tasks)} done</p><progress max="{len(tasks)}" value="{ready}"></progress>' if tasks else "<p>No tasks yet. Ask a parent for one!</p>")
    use = (f'<form method="post" action="/task" class="use"><input type="hidden" name="do" value="use"><b>You earned {earned} minutes</b><button>Use them now</button></form>' if earned else "")
    note = f'<p class="note" role="status">{SAY[say]}</p>' if say in SAY else ""
    _, _, words, source = list(SKILLS.values())[int(time.time() // 86400) % len(SKILLS)]
    beds = "".join(f'<li><span class="picture" aria-hidden="true">{plant(stars.get(key, 0))}</span><b>{name}</b><span class="dim">{n} star{"" if n == 1 else "s"}</span></li>'
                   for key, (_, name, _, _) in SKILLS.items() for n in [stars.get(key, 0)])
    return layout(f'<div class="task-page"><section class="salam"><h1>Assalamu alaikum!</h1>{top}</section>{note}{use}'
                  f'<ul class="cards">{"".join(map(card, sorted(tasks, key=lambda t: t["state"] == "done")))}</ul>'
                  f'<blockquote><p>{words}</p><cite>{source}</cite></blockquote><h2>My garden</h2><ul class="garden">{beds}</ul></div>', "tasks", library, "Tasks")


def player(v, origin, options=""):
    # The sandbox stops the player from opening youtube.com
    return (f'<iframe title="Video player" data-id="{v.id}" data-src="{NOCOOKIE}/embed/{v.id}?rel=0&amp;playsinline=1&amp;autoplay=1'
            f'&amp;enablejsapi=1&amp;origin={quote(origin, safe="")}{options}" sandbox="allow-scripts allow-same-origin allow-presentation" '
            'allow="autoplay; encrypted-media; fullscreen" referrerpolicy="strict-origin-when-cross-origin" allowfullscreen></iframe>')


def toggle(v, act, label, text=""):
    return f'<button data-act="{act}" data-for="{v.id}" aria-label="{label}" aria-pressed="false">{icon(act)}{text}</button>'


def watch(v, library, origin, subscribed=(), following=None):
    """`following`: what comes up next, or None for the same category first."""
    if v.short:
        return _shorts(v, library, origin, subscribed)
    others = following if following is not None else sorted((x for x in library.values() if x.id != v.id and not x.short), key=lambda x: (-x.recommended, x.category != v.category))
    others = others[:UP_NEXT]
    owner = about(v, title=False)
    if v.source:
        owner = f'<a href="{channel_url(v.source)}">{owner}</a>'
    up_next = f'<section><h2>Up next</h2><div class="grid">{"".join(map(card, others))}</div></section>' if others else ""
    return layout(
        f'<div class="watch"><div class="player"><div class="screen">{player(v, origin)}<img class="poster" src="https://i.ytimg.com/vi/{v.id}/mqdefault.jpg" alt=""><div class="end" hidden>'
        f'{card(others[0], compact=True) if others else ""}<p role="status"></p><button>Watch again</button></div></div>'
        f'<div class="about"><h1>{h(v.title)}</h1><div class="by">{owner}{subscribe(v.source, v.source in subscribed)}</div><div class="actions">{toggle(v, "like", "Like", "Like")}'
        f'{toggle(v, "save", "Save to Watch later", "Save")}'
        f'{toggle(v, "no", "Not for me", "Not for me")}'
        '<button class="auto" role="switch" aria-checked="false">Autoplay<span class="switch"></span></button></div></div></div>'
        f"{up_next}</div>", "watching", library, v.title)


def _shorts(v, library, origin, subscribed):
    ids = [x.id for x in shorts(library)]
    at = ids.index(v.id)
    # ponytail: app.js swipes through these without loading a page; load more on the way if 500 is ever too few
    ids = ids[max(0, at - 50):at + 500]
    link = f' href="{channel_url(v.source)}"' if v.source else ""
    # Around the player: the pictures of the Shorts before and after it, which app.js slides in under the finger
    return layout(
        f'<div class="stage" data-ids="{",".join(ids)}" data-subs="{h(json.dumps(subscribed))}"><div class="track">{player(v, origin, "&amp;controls=0&amp;fs=0")}'
        '<img class="before" alt="" hidden><img class="cover" alt="" hidden><img class="after" alt="" hidden></div>'
        f'<div class="swipe">{icon("play")}</div><div class="bar"><a class="to-channel"{link}>{about(v)}</a>{subscribe(v.source, v.source in subscribed)}{toggle(v, "like", "Like")}</div></div>'
        f'<div class="steps"><button class="prev" aria-label="Previous">{icon("up")}</button>'
        f'<button class="next" aria-label="Next">{icon("down")}</button></div>', "shorts", library, v.title)


# Parent pages ---------------------------------------------------------------

def _parent(body, tab="", notice="", bad=False):
    # Beside the page on a computer, above it on a phone, where the names of the groups are left out
    groups = {"": [("", "Dashboard", "home")], "Watching": [("videos", "Videos", "play"), ("channels", "Channels", "channels")],
              "Family": [("devices", "Devices", "devices"), ("tasks", "Tasks", "tasks"), ("time", "Time", "save")],
              "Overview": [("report", "Report", "report"), ("settings", "Settings", "settings")]}
    nav = "".join((f"<b>{group}</b>" if group else "") + "".join(
        f'<a href="/parent{"/" + t if t else ""}"{" aria-current=page" if t == tab else ""}>{icon(picture)}{name}</a>' for t, name, picture in tabs) for group, tabs in groups.items())
    note = f'<p class="notice{" bad" if bad else ""}" role="status">{h(notice)}</p>' if notice else ""
    return _document("Parent page", (
        f'<header><a class="logo" href="/">{icon("logo")}<b>Parent page</b></a>'
        f'<form method="post" action="/parent/logout"><button class="plain">Sign out</button></form></header>'
        f'<div class="tabs">{nav}</div><main>{note}{body}</main>'), "parent", "parent.js")


def login(notice="", ready=True):
    if not ready:
        body = "<h1>Parent page</h1><p>No password is set yet. On the computer running My Videos, run:</p><pre>sudo myvideos set-password</pre>"
    else:
        problem = f'<p class="notice bad" role="alert">{h(notice)}</p>' if notice else ""
        body = (f"<h1>Parent page</h1>{problem}"
                '<form method="post" action="/parent/login"><label>Password<input type="password" name="password" required autofocus '
                'autocomplete="current-password"></label><button>Sign in</button></form><p><a href="/">Back to My Videos</a></p>')
    return _document("Parent page", f'<main class="login">{body}</main>', "parent", "parent.js")


def _button(action, label, confirm="", style="plain", **fields):
    hidden = "".join(f'<input type="hidden" name="{k}" value="{h(str(v))}">' for k, v in fields.items())
    ask = f' data-confirm="{h(confirm)}"' if confirm else ""
    return f'<form method="post" action="{action}"{ask}>{hidden}<button class="{style}">{label}</button></form>'


def _device_row(d, limit):
    share = f'<progress max="{limit * 60}" value="{min(d["today"], limit * 60)}"></progress>' if limit else ""
    text = f"{spoken(d['today'])} today" + (f" of {spoken(limit * 60)}" if limit else "") + (DOT + "watching now" if d["now"] else "")
    return f'<div><b>{h(d["name"])}</b><span class="dim">{text}</span>{share}</div>'


MESSAGES = ("Dinner time!", "Time to pray", "Homework first", "Come here, please", "Bedtime soon")


def _sent(rows, names, here):
    """Tasks that children say are done, with a parent's answer ready to send."""
    return "".join(
        f'<li><div><b>{SKILLS[r["skill"]][0]} {h(r["title"])}</b><span class="dim">{h(names.get(r["device"]) or r["device"])}{DOT}{ago(r["at"])}{DOT}{_worth(r["worth"])}</span>'
        + (f'<p class="note">{h(r["answer"])}</p>' if r["answer"] else "") + '</div>'
        f'<form method="post" action="/parent/tasks" class="wide judge"><input type="hidden" name="judge" value="{r["id"]}"><input type="hidden" name="from" value="{here}">'
        f'<input name="note" maxlength="150" aria-label="What you say" value="{h(PRAISE[r["skill"]])}"><button name="good" value="1">Well done</button></form>'
        f'<details><summary>Not yet</summary><form method="post" action="/parent/tasks" class="judge"><input type="hidden" name="judge" value="{r["id"]}"><input type="hidden" name="from" value="{here}">'
        '<input name="note" maxlength="150" aria-label="What is still missing" placeholder="What is still missing?"><button>Try again</button></form></details></li>' for r in rows)


def _worth(minutes):
    return "a star" + (f" and {minutes} min" if minutes else "")


def parent_tasks(tasks, sent, stars, week, devices, notice, bad):
    def measured(t):
        return f"timer {t['amount']} min" if t["how"] == "timer" else "in their words" if t["how"] == "tell" else "tap when done"

    names = {d["device"]: d["name"] for d in devices}
    who = '<label>For<select name="device"><option value="">Every device</option>' + "".join(f'<option value="{h(d["device"])}">{h(d["name"])}</option>' for d in devices) + "</select></label>"
    waiting = _sent(sent, names, "tasks")
    grown = "".join(
        f'<li><div><b>{h(names.get(device) or device)}</b><span class="dim">{sum(week.get(device, {}).values())} done in the last 7 days{DOT}{sum(mine.values())} in all</span></div>'
        f'<span class="wide skills">{"".join(f"<span>{SKILLS[skill][0]} {SKILLS[skill][1]} <b>{mine.get(skill, 0)}</b></span>" for skill in SKILLS)}</span></li>' for device, mine in stars.items())
    rows = "".join(
        f'<li><div><b>{SKILLS[t["skill"]][0]} {h(t["title"])}</b><span class="dim">{h(names.get(t["device"], t["device"]) or "Every device")}{DOT}{REPEAT[t["repeat"]]}{DOT}'
        f'{measured(t)}{DOT}{_worth(t["minutes"])}</span></div>'
        f'{_button("/parent/tasks", "Remove", "Remove this task?", remove=t["id"])}</li>' for t in tasks)
    ideas = "".join(
        f'<fieldset><legend>{picture} {name}</legend>' + "".join(
            f'<label class="check"><input type="checkbox" name="idea" value="{n}"><span>{h(i[0])} <span class="dim">{REPEAT[i[5]]}{f", {i[3]} min timer" if i[3] else ""}, {_worth(i[4])}</span></span></label>'
            for n, i in enumerate(IDEAS) if i[1] == skill) + "</fieldset>" for skill, (picture, name, _, _) in SKILLS.items())

    def pick(name, label, options):
        return f'<label>{label}<select name="{name}">' + "".join(f'<option value="{value}">{text}</option>' for value, text in options) + "</select></label>"

    return _parent(
        '<h1>Tasks</h1><p>Small steps towards good character. Children see their tasks in the app, do them, and tell you. You confirm with a few words of your own, and they get a star.</p>'
        + (f'<h2>Waiting for you</h2><ul class="list">{waiting}</ul>' if waiting else "")
        + (f'<h2>How they grow</h2><ul class="list">{grown}</ul>' if grown else "")
        + f'<h2>Tasks now</h2>{f"<ul class=list>{rows}</ul>" if rows else "<p class=dim>None yet. Two or three small ones are a good start.</p>"}'
        f'<h2>Add ideas</h2><form method="post" action="/parent/tasks" class="stack"><input type="hidden" name="ideas" value="1">{ideas}{who}<button>Add the ticked ones</button></form>'
        '<p class="dim">Worship and kindness earn a star and your thanks, not video minutes, so that children do them for their own sake. You can still give minutes in a task of your own.</p>'
        '<h2>Write your own</h2><form method="post" action="/parent/tasks" class="stack"><label>Task<input name="title" maxlength="100" required autocomplete="off" placeholder="Visit grandmother. What did you talk about?"></label>'
        + pick("skill", "It grows", [(key, f"{picture} {name}") for key, (picture, name, _, _) in SKILLS.items()]) + pick("how", "How it is measured", HOW.items())
        + '<label class="timer-only">Minutes on the timer<input type="number" name="amount" min="1" max="120" value="10"></label>'
        + pick("minutes", "Extra video minutes", [(0, "None, a star only"), *((n, f"{n} min") for n in (5, 10, 15, 20, 30, 45, 60))]) + pick("repeat", "How often", REPEAT.items())
        + who + '<button>Add</button></form><p class="dim">Children start their earned minutes themselves, within video hours. Minutes only matter with a daily limit.</p>'
        '<p><a href="/parent/rewards">Paper coupons</a> with a code still work too.</p>', "tasks", notice, bad)


def _favourites(channels):
    most = channels[0]["seconds"] if channels else 0
    return "".join(f'<li><div><b>{h(c["name"])}</b><span class="dim">{spoken(c["seconds"])}</span><progress max="{most or 1}" value="{c["seconds"]}"></progress></div></li>' for c in channels)


def _tile(label, value, detail, url, call=False):
    return f'<a class="tile{" call" if call else ""}" href="{url}"><span>{label}</span><b>{value}</b><span class="dim">{detail}</span></a>'


def _box(title, inside, id=""):
    return f'<section class="box" id="{id}"><h2>{title}</h2>{inside}</section>'.replace(' id=""', "", 1) if inside else ""


def parent_home(data, week, s, devices, requests, sent, notice, bad):
    now = time.time()
    extra = s["bonus_until"] > now
    if s["paused"]:
        state, detail = "Paused", "No child can watch until you open videos again."
    elif extra:
        state, detail = "Extra time", f"Open for {spoken(s['bonus_until'] - now)} more."
    elif data["open"]:
        state, detail = "Open", f"Until {clock_time(s['hours'][1])}." if s["hours"] else "Children can watch now."
    else:
        state, detail = "Closed", f"Opens at {clock_time(s['hours'][0])}."
    if s["daily_limit"]:
        detail += f" {spoken(s['daily_limit'] * 60)} a day for each device."
    controls = (_button("/parent/pause", "Open videos" if s["paused"] else "Pause all", style="", paused=0 if s["paused"] else 1)
                + _button("/parent/bonus", "+15 min", minutes=15) + _button("/parent/bonus", "+30 min", minutes=30)
                + (_button("/parent/bonus", "End extra time", minutes=0) if extra else ""))

    asked = "".join(
        f'<li><div><b>{h(r["text"])}</b><span class="dim">{h(s["device_names"].get(r["device"]) or r["device"])}{DOT}{ago(r["at"])}</span></div>'
        + (_button("/parent/coupon", "Approve", style="", approve=r["coupon"], device=r["device"]) if r["coupon"] else
           _button("/parent/bonus", "Give 15 min", style="", minutes=15, request=r["id"]) if r["text"] == "More time, please" else
           f'<a href="https://www.youtube.com/results?{h(urlencode({"search_query": r["text"]}))}" target="_blank" rel="noopener noreferrer">Find on YouTube</a>')
        + _button("/parent/request", "Done", id=r["id"]) + "</li>" for r in requests)
    asked = _sent(sent, s["device_names"], "home") + asked
    asked = _box("Your children ask", asked and f'<ul class="list">{asked}</ul>', "asked")

    todo = [(data["pending"], "waiting for your approval", "/parent/videos?show=pending"), (data["blocked"], "blocked by a word in the title", "/parent/videos?show=blocked"),
            (data["problem"], "can't play here", "/parent/videos?show=problem")]
    todo = "".join(f'<li><a href="{url}">{n:,} video{"s" if n > 1 else ""} {text}</a></li>' for n, text, url in todo if n)
    if data["failing"]:
        todo += f'<li><a href="/parent/channels">{data["failing"]} channel{"s" if data["failing"] > 1 else ""} could not be read</a></li>'
    if data["channels"] and data["crawler"] != "Working":
        todo += "<li><span>New channel videos are not arriving: the crawler is not running</span></li>"
    todo = _box("Worth a look", todo and f'<ul class="todo">{todo}</ul>')

    shown = s["message"] if s["message"] and s["message"]["until"] > now else None
    ready = "".join(f'<button class="plain" name="text" value="{m}" formnovalidate>{m}</button>' for m in MESSAGES)
    current = f'<div class="inline"><span>On screen: <b>{h(shown["text"])}</b></span>{_button("/parent/message", "Take it down", text="")}</div>' if shown else ""
    watching = "".join(f"""<li>{_device_row(d, for_device(s, d['device'])['daily_limit'])}<a href="/parent/device?{h(urlencode({'of': d['device']}))}">Change</a></li>""" for d in devices if d["today"] or d["now"])
    watching = f'<ul class="list">{watching}</ul>' if watching else '<p class="dim">Nobody has watched today.</p>'
    facts = [("Recommended now", data["picks"]), ("Channel crawler", data["crawler"]), ("Network filter", data["filter"])]
    now_watching, waiting = [h(d["name"]) for d in devices if d["now"]], len(requests) + len(sent)
    tiles = (_tile("Watched today", spoken(sum(d["today"] for d in devices)), f"{spoken(sum(n for _, n in week['days']) / 7)} a day this week", "/parent/report")
             + _tile("Watching now", len(now_watching), ", ".join(now_watching[:2]) + (f" and {len(now_watching) - 2} more" if len(now_watching) > 2 else "") or "Nobody", "/parent/devices")
             + _tile("Waiting for you", waiting, "Wishes and finished tasks" if waiting else "All answered", "#asked" if waiting else "/parent/tasks", call=waiting)
             + _tile("Videos to see", f"{data['shown']:,}", f"from {data['channels']:,} channel{'' if data['channels'] == 1 else 's'}", "/parent/channels"))
    talk = (f'{current}<form method="post" action="/parent/message" class="talk"><div class="inline wrap">{ready}</div></form>'
            '<form method="post" action="/parent/message" class="inline"><input name="text" maxlength="100" required aria-label="Your own message" placeholder="Your own words" autocomplete="off">'
            '<button>Send</button></form><p class="dim">It pauses the video and stays until the child taps OK.</p>')
    add = ('<form method="post" action="/parent/add" class="inline"><input name="links" required aria-label="YouTube link" placeholder="Paste a YouTube link or @channel" autocomplete="off">'
           '<button>Add</button></form><p><a href="/parent/add">More choices</a></p>')
    favourites = _favourites(week["channels"]) if s["report"] else ""
    return _parent(
        f'<div class="dash"><section class="hero"><div><p class="dim">Videos are</p><h1>{state}</h1><p>{detail}</p></div><div class="inline wrap">{controls}</div></section>'
        f'<div class="tiles">{tiles}</div><div class="columns"><div>{asked}{todo}{_box("Today", watching)}{_box("This week", _bars(week["days"]))}</div>'
        f'<div>{_box("Message to every screen", talk)}{_box("Add videos or a channel", add)}'
        + _box("Favourite channels this week", favourites and f'<ul class="list">{favourites}</ul>')
        + _box("Status", f'<dl>{"".join(f"<dt>{a}</dt><dd>{h(str(b))}</dd>" for a, b in facts)}</dl>') + "</div></div></div>", "", notice, bad)


def parent_add(categories, notice, bad, links=""):
    options = "".join(f'<option value="{h(c)}">' for c in categories)
    return _parent(
        '<h1>Add videos, Shorts or channels</h1><form method="post" action="/parent/add" class="stack">'
        f'<label>YouTube links<textarea name="links" rows="{10 if links else 3}" required placeholder="Paste one or more links, one per line">\n{h(links)}</textarea></label>'
        '<label class="file">Or choose a list (.txt or .csv)<input type="file" class="list-file" accept=".txt,.csv,text/plain,text/csv"></label>'
        f'<label>Category (optional)<input name="category" maxlength="40" list="categories" placeholder="Cartoons"></label><datalist id="categories">{options}</datalist>'
        '<label>For channels: how many videos to add<select name="max_items"><option value="0">All of them</option><option value="50">Newest 50</option>'
        '<option value="200">Newest 200</option><option value="1000">Newest 1,000</option></select></label>'
        '<label class="check"><input type="checkbox" name="recommend">Recommend these videos to the children now</label><button>Add</button></form>'
        '<h2>Load a list from GitHub</h2><form method="post" action="/parent/add" class="inline"><input type="url" name="github" required aria-label="Link to a file on GitHub" '
        'placeholder="https://github.com/you/lists/blob/main/channels.csv" autocomplete="off"><button class="plain">Load</button></form>'
        '<p class="dim">The file must be public. You see the list before anything is added.</p>'
        '<h2>What a list looks like</h2><pre>https://www.youtube.com/@one\n@two, Cartoons\n@three, Science, 50</pre>'
        '<p class="dim">One link a line. If you like, add a category and how many of the newest videos to take; otherwise the choices above count. '
        'The subscriptions.csv from Google Takeout works too. Channels you already have stay as they are.</p>', "add", notice, bad)


def _limits(chosen):
    return "".join(f'<option value="{m}"{" selected" if m == chosen else ""}>{spoken(m * 60) if m else "No limit"}</option>'
                   for m in sorted({0, 15, 30, 45, 60, 90, 120, 180, 240, chosen or 0}))


def parent_time(s, notice, bad):
    start, end = s["hours"] or ("16:00", "19:00")
    options = _limits(s["daily_limit"])
    return _parent(
        '<h1>Time</h1><form method="post" action="/parent/time" class="stack"><fieldset><legend>Daily limit</legend>'
        f'<label>Watching time a day, for each device<select name="daily_limit">{options}</select></label>'
        '<p class="dim">Only playing time counts. Extra time you give, or they earn, is not counted.</p></fieldset>'
        f'<fieldset><legend>Video hours</legend><label class="check"><input type="checkbox" name="limit"{" checked" if s["hours"] else ""}>Only allow videos between these times</label>'
        f'<div class="inline"><input type="time" name="start" value="{start}" required aria-label="From"><input type="time" name="end" value="{end}" required aria-label="To"></div>'
        f"</fieldset><button>Save</button></form>{_reminders(s)}", "time", notice, bad)


def _what_it_sees(s, device):
    if device in s["parent_ips"]:
        return "A parent's device: no rules hold for it"
    own, rule = s["device_lists"].get(device), device_rule(s, device)
    if not rule:
        return "Sees everything"
    count = None if rule["channels"] is None else len(rule["channels"])
    text = "All channels" if count is None else f"{count} channel{'' if count == 1 else 's'}" + (" and single videos" if rule["singles"] else "")
    if rule.get("words"):
        text += f", {len(rule['words'])} blocked word{'' if len(rule['words']) == 1 else 's'}"
    if "hours" in rule:
        text += f", {clock_time(rule['hours'][0])} to {clock_time(rule['hours'][1])}" if rule["hours"] else ", at any time"
    if "daily_limit" in rule:
        text += f", {spoken(rule['daily_limit'] * 60)} a day" if rule["daily_limit"] else ", no daily limit"
    return ("Paused. " if rule.get("paused") else "") + text + ("" if rule["shorts"] else ", no Shorts") + ("" if own else " (as new devices)")


def parent_devices(devices, s, viewer, notice, bad):
    def row(d):
        url = "/parent/device?" + h(urlencode({"of": d["device"]}))
        here = '<span class="dim">This is the device you are using now</span>' if d["device"] == viewer else ""
        return f'<li>{_device_row(d, for_device(s, d["device"])["daily_limit"])}<a href="{url}">Change</a><span class="wide">{_what_it_sees(s, d["device"])}{here}</span></li>'

    rows = "".join(map(row, devices))
    return _parent(
        '<h1>Devices</h1><p>Every phone and tablet can have its own rules: channels, Shorts, blocked words, time and hours.</p>'
        + (f'<ul class="list">{rows}</ul>' if rows else '<p class="dim">Devices appear here once they open My Videos.</p>')
        + f'<h2>New devices</h2><ul class="list"><li><div><b>Every device you have not set up</b><span class="dim">{_what_it_sees(s, "new").replace(" (as new devices)", "")}</span></div><a href="/parent/device?of=new">Change</a></li></ul>'
        '<p class="dim">Someone who enters the family code again comes back as a new device. Give new devices strict rules, or pause them until you have set them up, and there is nothing to gain from that.</p>'
        '<p class="dim">At home a device is known by its network address. Reserve fixed addresses in the router, or a device may turn up as a new one.</p>', "devices", notice, bad)


def parent_device(device, known, s, channels, notice, bad):
    rule = device_rule(s, device) or {"channels": None, "singles": True, "shorts": True}
    some = rule["channels"] is not None

    def tick(name, on, text, value="on"):
        return f'<label class="check"><input type="checkbox" name="{name}" value="{h(value)}"{" checked" if on else ""}><span>{text}</span></label>'

    ticks = "".join(tick("channel", some and c["url"] in rule["channels"], h(c["name"] or c["url"].rsplit("/", 1)[-1]) + (f' <span class="dim">{h(c["category"])}</span>' if c["category"] else ""), c["url"])
                    for c in channels)
    name = (f'<label>Name<input name="name" value="{h(s["device_names"].get(device, ""))}" maxlength="30" placeholder="Grandfather\'s phone" autocomplete="off"></label>' if known else "")
    limits = _limits(rule.get("daily_limit"))
    if "daily_limit" not in rule:
        limits = limits.replace(" selected", "")
    house_limit = spoken(s["daily_limit"] * 60) if s["daily_limit"] else "no limit"
    house_hours = f"{clock_time(s['hours'][0])} to {clock_time(s['hours'][1])}" if s["hours"] else "always"
    chosen = "house" if "hours" not in rule else "own" if rule["hours"] else "always"
    hours = "".join(f'<option value="{value}"{" selected" if value == chosen else ""}>{text}</option>'
                    for value, text in (("house", f"Same as every device ({house_hours})"), ("always", "Always"), ("own", "Between these times")))
    start, end = rule.get("hours") or s["hours"] or ("16:00", "19:00")
    extra = ""
    if known:
        left = s["device_bonus"].get(device, 0) - time.time()
        extra = ((f"<p>Extra time: {spoken(left)} left.</p>" if left > 0 else "") + '<div class="inline wrap">'
                 + "".join(_button("/parent/bonus", f"+{n} min", device=device, minutes=n) for n in (15, 30))
                 + (_button("/parent/bonus", "End extra time", device=device, minutes=0) if left > 0 else "") + "</div>")
    forget = _button("/parent/device", "Forget this device", "Remove its name and its own rules?", "plain danger", device=device, do="forget") if known else ""
    return _parent(
        f'<p><a href="/parent/devices">All devices</a></p><h1>{h(known["name"]) if known else "New devices"}</h1><div class="gap">{extra}</div>'
        f'<form method="post" action="/parent/device" class="stack"><input type="hidden" name="device" value="{h(device)}">{name}'
        f'<label>Channels<select name="which"><option value="all"{"" if some else " selected"}>All channels, also those added later</option>'
        f'<option value="some"{" selected" if some else ""}>Only the ones I tick</option></select></label>'
        f'<fieldset class="ticks"><legend>This device sees</legend>{ticks}{tick("singles", rule["singles"], "Videos you added one by one")}</fieldset>'
        f'<fieldset><legend>Shorts</legend>{tick("shorts", rule["shorts"], "Show Shorts on this device")}'
        '<p class="dim">Without them there is no Shorts tab, no Shorts on Home and none in the search.</p></fieldset>'
        f'<fieldset><legend>Time</legend>{tick("paused", rule.get("paused"), "Pause videos here until I untick this")}'
        f'<label>Watching time a day<select name="daily_limit"><option value="">Same as every device ({house_limit})</option>{limits}</select></label>'
        f'<label>Video hours<select name="hours">{hours}</select></label>'
        f'<div class="inline own"><input type="time" name="start" value="{start}" aria-label="From"><input type="time" name="end" value="{end}" aria-label="To"></div></fieldset>'
        f'<label>Never show videos with these words in the title, one per line<textarea name="words" rows="3">{h(chr(10).join(rule.get("words", ())))}</textarea></label>'
        '<p class="dim">These come on top of the blocked words for every device, and also hide videos you added or recommended yourself.</p><button>Save</button></form>'
        + forget, "devices", notice, bad)


def _reminders(s):
    def one(name, title, extra=""):
        clip = s["clips"].get(name)
        kind = "video" if clip and clip["type"].startswith("video/") else "audio"
        player = (f'<{kind} controls preload="metadata" src="/parent/clip/{name}?v={clip["id"]}"></{kind}><button class="plain" name="drop" value="{name}">Remove recording</button>'
                  if clip else "")
        return (f'<fieldset><legend>{title}</legend>{extra}<label>Message (empty = off)<input name="{name}" maxlength="100" value="{h(s["reminders"].get(name, ""))}"></label>'
                f'{player}<div class="inline wrap">'
                + (f'<button class="plain" name="now" value="{name}">Show it now</button>' if clip else f'<button class="plain" name="sample" value="{name}">Try the sample video</button>')
                + f'</div><label class="file">{"Replace the recording" if clip else "Add your own voice or video"}<input type="file" accept="audio/*,video/*" data-for="{name}"></label></fieldset>')

    every = (f'<label>After every ... minutes of watching<input type="number" name="break_every" min="5" max="240" value="{s["break_every"]}" required></label>')
    return ('<h2>Reminders</h2><p>A reminder stops the video and stays until the child taps OK. Record yourself on this phone and choose the file: '
            'your own voice works best. Without a recording, the page reads the message aloud where the device can.</p>'
            f'<form method="post" action="/parent/reminders" class="stack">{one("five", "5 minutes left")}{one("one", "1 minute left")}{one("break", "Take a break", every)}'
            '<button>Save reminders</button></form>')


TASKS = (("Read 10 pages", 15), ("Tidy your room", 15), ("Finish homework", 30), ("Help in the kitchen", 15), ("Play outside for 30 minutes", 30))


def parent_rewards(open_ones, used, names, notice, bad):
    ideas = "".join(f'<button type="button" class="plain idea" data-minutes="{m}">{t}</button>' for t, m in TASKS)
    rows = "".join(f'<li><div><b>{h(c["task"])}</b><span class="dim">+{c["minutes"]} min</span></div><code>{c["code"]}</code>{_button("/parent/coupon", "Remove", remove=c["code"])}</li>' for c in open_ones)
    done = "".join(f'<li><div><b>{h(c["task"])}</b><span class="dim">+{c["minutes"]} min{DOT}{h(names.get(c["device"]) or c["device"])}{DOT}{ago(c["used"])}</span></div></li>' for c in used)
    minutes = "".join(f'<option{" selected" if m == 15 else ""}>{m}</option>' for m in (5, 10, 15, 20, 30, 45, 60))
    return _parent(
        '<h1>Paper coupons</h1><p>Give a task and its minutes. Your children see the task, not the code. Once it is done, tell them the code or write it on paper. '
        'They can also tap <b>I did it</b>, and you approve it on the Dashboard.</p>'
        f'<form method="post" action="/parent/coupon" class="stack"><label>Task<input name="task" maxlength="80" required autocomplete="off"></label><div class="inline wrap">{ideas}</div>'
        f'<label>Extra minutes<select name="minutes">{minutes}</select></label><button>Make a coupon</button></form>'
        f'<h2>Open</h2>{f"<ul class=list>{rows}</ul>" if rows else "<p class=dim>No coupons yet.</p>"}<p class="dim">Each code works once. Its minutes start when it is used, on that device only, even after the daily limit or outside video hours.</p>'
        + (f'<h2>Earned</h2><ul class="list">{done}</ul>' if done else ""), "tasks", notice, bad)


def _bars(days):
    """Minutes a day as an SVG: the security policy allows no inline styles, so sizes are attributes."""
    peak = max(s for _, s in days) / 60
    top = next((n for n in (10, 20, 30, 60, 120, 180, 240, 360, 480, 720) if n >= peak), 1440)
    width, height, left, base = 350, 190, 44, 160
    step, full = (width - left) / len(days), base - 14
    parts = [f'<line x1="{left}" x2="{width}" y1="{base - full * n / top}" y2="{base - full * n / top}"/><text x="{left - 6}" y="{base - full * n / top + 4}" text-anchor="end">{n // 60 if top > 120 else n}{" h" if top > 120 else ""}</text>'
             for n in ((0, top // 2, top) if top <= 120 or top % 120 == 0 else (0, top))]
    for n, (name, seconds) in enumerate(days):
        x, tall = left + step * n + step / 2, full * seconds / 60 / top
        label = "Today" if n == len(days) - 1 else time.strftime("%a", time.strptime(name, "%Y-%m-%d"))
        r = min(4, tall)
        bar = f'<path d="M{x - 12} {base}V{base - tall + r}q0-{r} {r}-{r}h{24 - 2 * r}q{r} 0 {r} {r}V{base}Z"/>' if seconds else ""
        parts.append(f'<g><title>{label}: {spoken(seconds)}</title><rect x="{x - step / 2}" y="0" width="{step}" height="{base}"/>{bar}<text x="{x}" y="{base + 18}" text-anchor="middle">{label}</text></g>')
    table = "".join(f"<tr><th>{name}</th><td>{spoken(seconds)}</td></tr>" for name, seconds in days)
    unit = "Hours" if top > 120 else "Minutes"
    return (f'<figure><figcaption>{unit} watched, last 7 days</figcaption><svg class="bars" viewBox="0 0 {width} {height}" role="img" aria-label="{unit} watched on each of the last 7 days">{"".join(parts)}</svg>'
            f"<details><summary>Show as a table</summary><table>{table}</table></details></figure>")


def parent_report(s, data, devices, notice, bad):
    total = sum(seconds for _, seconds in data["days"])
    names = {d["device"]: d["name"] for d in devices}
    body = f'<h1>Report</h1><p class="big">{spoken(total)}</p><p class="dim">on all devices in the last 7 days{DOT}{spoken(total / 7)} a day</p>{_bars(data["days"])}'
    if not s["report"]:
        return _parent(body + '<h2>Which videos?</h2><p>My Videos counts minutes only. It does not remember what your children watch unless you turn this on. '
                       'You would then see their channels and videos of the last 30 days. Consider telling them.</p>'
                       + _button("/parent/report", "Turn on the watch report", style="", on=1), "report", notice, bad)
    channels = _favourites(data["channels"])
    recent = "".join(f'<li><label><img src="https://i.ytimg.com/vi/{v["id"]}/mqdefault.jpg" alt="" loading="lazy"><span><b>{h(v["title"] or v["id"])}</b>'
                     f'<span class="dim">{h(names.get(v["device"], v["device"]))}{DOT}{spoken(v["seconds"])}{DOT}{ago(v["last"])}</span></span></label></li>' for v in data["recent"])
    empty = '<p class="dim">Nothing yet.</p>'
    return _parent(body + f'<h2>Favourite channels</h2>{f"<ul class=list>{channels}</ul>" if channels else empty}<h2>Watched lately</h2>{f"<ul class=list>{recent}</ul>" if recent else empty}'
                   + _button("/parent/report", "Turn off and delete the history", "Delete the list of watched videos?", "plain danger", on=0), "report", notice, bad)


SUGGESTED_WORDS = ("\u09a7\u09b0\u09cd\u09b7\u09a3", "\u09b9\u09a4\u09cd\u09af\u09be", "\u0996\u09c1\u09a8", "\u09a8\u09bf\u09b9\u09a4", "\u09b2\u09be\u09b6", "\u09ae\u09b0\u09a6\u09c7\u09b9",
                   "\u09b8\u0982\u0998\u09b0\u09cd\u09b7", "\u09ae\u09be\u09b0\u09a7\u09b0", "\u09af\u09cc\u09a8", "\u0986\u09a4\u09cd\u09ae\u09b9\u09a4\u09cd\u09af\u09be",
                   "rape", "murder", "killed", "suicide", "dead body", "porn", "sex", "gore", "18+")


def parent_words(words, blocked, found, notice, bad=False):
    matches = "".join(f'<li><div><b>{h(title)}</b><span class="dim">{h(word)}</span></div></li>' for title, word in list(found.items())[:100])
    matches = f'<h2>These would be blocked</h2><ul class="list">{matches}</ul>' if matches else ""
    return _parent(
        '<h1>Blocked words</h1><p>Channel videos with one of these words in the title are kept away from the children. '
        'Spellings such as <b>mur/der</b> are caught too. Videos you added one by one or recommended are always shown.</p>'
        '<form method="post" action="/parent/words" class="stack"><label>Words, one per line'
        f'<textarea name="words" rows="8" class="words" data-suggested="{h(chr(10).join(SUGGESTED_WORDS))}">{h(chr(10).join(words))}</textarea></label>'
        '<div class="inline wrap"><button name="do" value="save">Save</button><button name="do" value="try" class="plain">See what it blocks</button>'
        '<button type="button" class="plain suggest">Add suggested words</button></div></form>'
        f'<p><a href="/parent/videos?show=blocked">{len(blocked):,} videos are blocked now</a>. A title does not tell everything, so still look through new channels.</p>{matches}', "videos", notice, bad)


def _choice(name, label, chosen, options):
    texts = dict(options)
    texts.setdefault(chosen, str(chosen))
    return f'<label>{label}<select name="{name}">' + "".join(f'<option value="{n}"{" selected" if n == chosen else ""}>{texts[n]}</option>' for n in sorted(texts)) + "</select></label>"


def parent_cleanup(plan, cleaned, due, leaving, notice, bad=False):
    """`leaving`: what these rules would remove, when a parent asked to see it."""
    preview = ""
    if leaving is not None:
        rows = "".join(f'<li><div><b>{h(v["title"] or v["id"])}</b></div></li>' for v in leaving[:100])
        preview = f'<h2>These rules would remove {len(leaving):,} video{"" if len(leaving) == 1 else "s"} now</h2>' + (f'<ul class="list">{rows}</ul>' if rows else "")
    state = "The clean-up is off."
    if due is not None:
        state = f"Next clean-up: {'in ' + spoken_days(due - time.time()) if due > time.time() else 'in a moment'}."
    if cleaned["count"]:
        state += f" The last one was {ago(cleaned['at']).lower()} and removed {cleaned['count']:,}."
    now = _button("/parent/cleanup", "Clean up now", "Remove every video that matches the saved rules?", do="now") if due is not None else ""
    return _parent(
        '<h1>Clean-up</h1><p>Removes videos from the children\'s page by itself. Recommended videos always stay.</p>'
        '<form method="post" action="/parent/cleanup" class="stack">'
        + _choice("views", "Remove a video after it was watched", plan["views"], {0: "Never", 1: "Once", 2: "2 times", 3: "3 times", 4: "4 times", 5: "5 times", 10: "10 times"})
        + '<p class="dim">Counts a video that played to the end, on all devices together. Counting starts when you turn this on, and does not record who watched.</p>'
        + _choice("days", "Remove old channel videos", plan["days"], {0: "Never", 30: "Older than 1 month", 90: "Older than 3 months", 180: "Older than 6 months", 365: "Older than 1 year", 730: "Older than 2 years", 1825: "Older than 5 years"})
        + '<p class="dim">Counted from the day they were published on YouTube. Videos you added one by one are not removed for their age.</p>'
        + _choice("every", "Clean up", plan["every"], {1: "Every day", 7: "Every week", 30: "Every month"})
        + '<div class="inline wrap"><button name="do" value="save">Save</button><button name="do" value="try" class="plain">See what it removes</button></div></form>'
        f'<h2>Schedule</h2><p>{state}</p>{now}'
        f'<p class="dim">Removed videos do not come back with their channel. To bring one back, open <a href="/parent/videos?show=hidden">Removed</a> and allow it again.</p>{preview}', "videos", notice, bad)


LIMITS = {0: "All videos", 50: "Newest 50", 200: "Newest 200", 1000: "Newest 1,000"}


def _channel_row(c):
    name, url = h(c["name"] or c["url"].rsplit("/", 1)[-1]), h(c["url"])
    details = [f"{c['count']:,} video{'' if c['count'] == 1 else 's'}"]
    if c["max_items"]:
        details.append(f"newest {c['max_items']:,} of each kind")
    if not c["complete"] and not c["error"]:
        details.append('<span class="reading">reading now</span>')
    error = (f'<span class="error">{h(c["error"])}</span>{_button("/parent/channel", "Try again", one=c["url"], do="again")}') if c["error"] else ""
    return (f'<li data-name="{h((c["name"] + " " + c["url"] + " " + c["category"]).lower())}"><label><input type="checkbox" name="url" value="{url}" form="chosen">'
            f'{avatar(c["name"] or name, c["logo"], "/parent/logo/")}<span><b>{name}</b><span class="dim">{DOT.join(details)}</span></span></label>{error}'
            f'<details><summary aria-label="Change {name}">Change</summary><form method="post" action="/parent/channel" class="stack"><input type="hidden" name="one" value="{url}">'
            f'<label>Category<input name="category" value="{h(c["category"])}" maxlength="40" list="categories" placeholder="None" autocomplete="off"></label>'
            f'{_choice("max_items", "How many videos", c["max_items"], LIMITS)}<div class="inline wrap"><button name="do" value="save">Save</button>'
            f'<a href="/parent/videos?{h(urlencode({"q": c["name"]}))}">See its videos</a></div></form>'
            f'{_button("/parent/channel", "Remove channel", "Remove this channel and all its videos?", "plain danger", one=c["url"], do="remove")}</details></li>')


def _found_row(c, known):
    facts = DOT.join(x for x in (c["handle"], f"{c['followers']:,} subscribers" if c["followers"] else "") if x)
    add = ('<b class="added">Added</b>' if c["url"] in known else
           f'<form method="post" action="/parent/add"><input type="hidden" name="from" value="channels"><input type="hidden" name="links" value="{h(c["url"])}">'
           f'<input type="hidden" name="category" value=""><input type="hidden" name="max_items" value="200"><button aria-label="Add {h(c["name"])}">Add</button></form>')
    return (f'<li><div><b>{h(c["name"])}</b><span class="dim">{h(facts)}</span><span class="dim">{h(c["about"])}</span></div>'
            f'<a href="{h(c["url"])}" target="_blank" rel="noopener noreferrer">Look</a>{add}</li>')


def parent_channels(channels, words, results, notice, bad):
    """`results`: what YouTube found for `words`, or None when nobody searched."""
    found = ""
    if results is not None:
        known = {c["url"] for c in channels}
        rows = "".join(_found_row(c, known) for c in results)
        found = (f'<h2>Found on YouTube</h2><ul class="list">{rows}</ul><p class="dim">Anyone can use any name on YouTube, so press Look before you add. '
                 'Add takes the newest 200 videos and Shorts; you can change that below.</p>' if rows else "<p>YouTube found no channel with that name.</p>")
    groups = {}
    for c in channels:
        groups.setdefault(c["category"], []).append(c)
    items = "".join(f'<section><h2>{h(category or "No category")} <span class="dim">{len(group)}</span></h2><ul class="list">{"".join(map(_channel_row, group))}</ul></section>'
                    for category, group in groups.items())
    options = "".join(f'<option value="{h(c)}">' for c in groups if c)
    search = '<input type="search" class="filter" placeholder="Find in your channels" aria-label="Find in your channels" autocomplete="off">' if len(channels) > 5 else ""
    bulk = (f'<form method="post" action="/parent/channel" id="chosen" class="bulk" hidden><b class="count" role="status"></b>'
            '<input name="to" maxlength="40" list="categories" placeholder="Category" aria-label="Category for the selected channels" autocomplete="off">'
            '<button name="do" value="move">Move</button><button name="do" value="remove" class="plain danger" data-confirm="Remove the selected channels and all their videos?">Remove</button></form>')
    listing = f'<h2>Your channels</h2>{search}{bulk}<datalist id="categories">{options}</datalist>{items}' if channels else "<p>No channels yet. Search for one above.</p>"
    return _parent(
        '<div class="head"><h1>Channels</h1><a href="/parent/add">Add a list</a></div><form method="post" action="/parent/channel" class="inline">'
        f'<input type="hidden" name="do" value="find"><input name="find" value="{h(words)}" required maxlength="200" aria-label="Channel name or link" placeholder="Channel name, @name or link" autocomplete="off">'
        f'<button>Find</button></form>{found}{listing}<p class="dim">New videos are added every hour.</p>', "channels", notice, bad)


SHOW = {"ok": "Shown", "picked": "Recommended", "blocked": "Blocked", "pending": "Waiting", "problem": "Can't play", "hidden": "Removed"}


def _video_row(v, word=""):
    facts = [v["channel"] or "Added by you", "Short" if v["short"] else "", duration(v["duration"]) if v["duration"] else "", f"{short_number(v['youtube_views'])} views" if v["youtube_views"] else "", ago(v["published"]),
             f"Watched {v['views']}\u00d7" if v["views"] else "", f"Blocked word: {word}" if word else ""]
    details = h(DOT.join(filter(None, facts)))
    pick = ""
    if v["state"] == "ok" and not v["problem"] and not word:
        do, name = ("unpick", "Stop recommending") if v["recommended"] else ("pick", "Recommend")
        pick = f'<button class="plain" name="{do}" value="{v["id"]}">{name}</button>'
    if v["recommended"]:  # its own form stands after the list, because forms cannot be nested
        pick += (f'<span class="inline wide"><input form="note-{v["id"]}" name="note" value="{h(v["note"])}" maxlength="100" aria-label="Note for the children"'
                 f' placeholder="Add a note: Watch this together!"><button form="note-{v["id"]}" class="plain">Save note</button></span>')
    return (f'<li><label><input type="checkbox" name="id" value="{v["id"]}"><img src="https://i.ytimg.com/vi/{v["id"]}/mqdefault.jpg" alt="" loading="lazy">'
            f'<span><b>{h(v["title"] or v["id"])}</b><span class="dim">{details}</span></span></label>'
            f'<a href="https://www.youtube.com/watch?v={v["id"]}" target="_blank" rel="noopener noreferrer">View</a>{pick}</li>')


def parent_videos(videos, show, words, page, more, blocked, notice, bad):
    filters = "".join(f'<a href="/parent/videos?show={k}"{" aria-current=page" if k == show else ""}>{name}</a>' for k, name in SHOW.items())
    actions = {"ok": [("pick", "Recommend"), ("hide", "Remove")], "picked": [("unpick", "Stop recommending"), ("hide", "Remove")], "pending": [("show", "Allow"), ("hide", "Remove")],
               "blocked": [("clear", "Show anyway"), ("hide", "Remove")], "problem": [("show", "Try again"), ("hide", "Remove")], "hidden": [("show", "Allow again")]}[show]
    items = "".join(_video_row(v, blocked.get(v["id"], "")) for v in videos)
    notes = "".join(f'<form method="post" action="/parent/note" id="note-{v["id"]}"><input type="hidden" name="id" value="{v["id"]}"></form>' for v in videos if v["recommended"])
    buttons = "".join(f'<button name="do" value="{do}" class="{"plain" if do == "hide" else ""}">{name} selected</button>' for do, name in actions)
    here = {"show": show, "q": words}
    pager = "".join(f'<a href="/parent/videos?{h(urlencode({**here, "page": n}))}">{name}</a>' for n, name, on in
                    ((page - 1, "Newer", page > 0), (page + 1, "Older", more)) if on)
    listing = (f'<form method="post" action="/parent/videos"><input type="hidden" name="show" value="{show}">'
               f'<input type="hidden" name="q" value="{h(words)}"><input type="hidden" name="page" value="{page}"><div class="bulk">'
               f'<label class="check"><input type="checkbox" class="all">Select all</label>{buttons}</div><ul class="list">{items}</ul></form>{notes}'
               f'<p class="pager">{pager}</p>') if items else (
        "<p>Nothing is recommended yet. Open Videos and press Recommend beside one.</p>" if show == "picked" else "<p>Nothing here.</p>")
    return _parent(f'<div class="head"><h1>Videos</h1><a href="/parent/words">Blocked words</a><a href="/parent/cleanup">Clean-up</a><a href="/parent/add">Add</a></div><div class="tabs small">{filters}</div><form action="/parent/videos" class="inline">'
                   f'<input type="hidden" name="show" value="{show}"><input type="search" name="q" value="{h(words)}" placeholder="Search title or channel" aria-label="Search" maxlength="100">'
                   f"<button class=plain>Search</button></form>{listing}", "videos", notice, bad)


def parent_settings(s, client, certificate, notice, bad):
    def tick(name, on, text):
        return f'<label class="check"><input type="checkbox" name="{name}"{" checked" if on else ""}>{text}</label>'

    download = ' <a href="/certificate">Download the certificate</a>' if certificate else ""
    return _parent(
        '<h1>Settings</h1><form method="post" action="/parent/settings" class="stack"><fieldset><legend>New channel videos</legend>'
        f'{tick("review_new", s["review_new"], "Ask me before showing new videos")}</fieldset><fieldset><legend>Order of videos</legend>'
        f'{tick("ranking", s["ranking"], "Show each child first what they like")}'
        '<p class="dim">From what they watch, like and subscribe to, the time of day and the time left, and only among the videos you allow. The device remembers this, not My Videos. '
        'Off: channels simply take turns, the newest videos first.</p></fieldset>'
        '<fieldset><legend>Devices that are never filtered</legend>'
        f'<label>IP addresses, one per line<textarea name="parent_ips" rows="3">{h(chr(10).join(s["parent_ips"]))}</textarea></label>'
        f'<p class="dim">This device is {h(client)}. Reserve a fixed address for it in your router first.</p></fieldset><fieldset><legend>Strict mode</legend>'
        f'{tick("strict", s["strict"], "Check every video ID in the player on the network")}'
        f'<p class="dim">Every child device needs the certificate, or no videos will play.{download}</p></fieldset><button>Save settings</button></form>'
        f'<h2>Phones and tablets</h2><p>Outside your home network, each device enters this family code once: <code>{h(s["family_code"] or "")}</code></p>'
        '<p>To get the Android app, open this page on the phone and <a href="/MyVideos.apk">download My Videos</a>.</p>'
        + _button("/parent/family-code", "Make a new code", "Every device outside your home must enter the new code. Continue?") +
        '<h2>Clean-up</h2><p><a href="/parent/cleanup">Remove watched or old videos by themselves</a></p>'
        '<h2>Change password</h2><form method="post" action="/parent/password" class="stack"><label>Current password<input type="password" name="old" required autocomplete="current-password"></label>'
        '<label>New password (6 or more characters)<input type="password" name="new" required minlength="6" autocomplete="new-password"></label><button>Change password</button></form>',
        "settings", notice, bad)
