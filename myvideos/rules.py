"""Decides what the network filter allows. No input or output here, so it is easy to test."""
import functools
import json
import re
import unicodedata
from datetime import datetime
from urllib.parse import parse_qs

YOUTUBE = re.compile(
    r"(^|\.)(youtube\.com|youtu\.be|youtube-nocookie\.com|youtubekids\.com|youtube\.googleapis\.com"
    r"|youtubei\.googleapis\.com|youtubei-att\.googleapis\.com|youtube-ui\.l\.google\.com)$")
EMBED_HOST = re.compile(r"(^|\.)youtube-nocookie\.com$")
STREAM = re.compile(r"(^|\.)googlevideo\.com$")
FB_VIDEO = re.compile(r"^video[^.]*\.(.+\.)?fbcdn\.net$")
# Player files and telemetry that a whitelisted video needs
SUPPORT = re.compile(r"^/(s/|static|yts/|iframe_api|generate_204|favicon|api/stats/|ptracking|youtubei/v1/(next|log_event|att/))")
ID_IN_PATH = re.compile(r"^/(?:embed|shorts|live|v)/([\w-]{11})/?$", re.ASCII)


def clean_host(host):
    return (host or "").lower().rstrip(".")


def device_rule(settings, client):
    """The entry of "device_lists" that holds for a device: its own, else the one for new devices, else None."""
    lists = settings["device_lists"]
    return lists.get(client.removeprefix("::ffff:")) or lists.get("new")


def for_device(settings, client):
    """The settings as they hold for one device: its own time rules come before those of the house."""
    rule = device_rule(settings, client) if client else None
    if not rule:
        return settings
    own = {k: rule[k] for k in ("hours", "daily_limit") if k in rule}
    return {**settings, **own, "paused": settings["paused"] or rule.get("paused", False)}


def is_open(settings, now=None, client=""):
    """Are videos allowed at this moment?"""
    settings = for_device(settings, client)
    if settings["paused"]:
        return False
    now = now or datetime.now()
    if extra_until(settings, client) > now.timestamp():
        return True
    if not settings["hours"]:
        return True
    start, end = settings["hours"]
    time = now.strftime("%H:%M")
    return start <= time < end if start <= end else time >= start or time < end  # may pass midnight


def extra_until(settings, client=""):
    """When extra time ends: given to everyone, or earned by one device."""
    return max(settings["bonus_until"], settings["device_bonus"].get(client.removeprefix("::ffff:"), 0))


@functools.lru_cache(50_000)  # the same titles are checked again for every device with words of its own
def plain(text):
    """Text for comparing words: news channels write a word like murder as mur/der to slip past filters.

    Only punctuation, symbols and invisible characters go; Bengali vowel signs are marks and must stay."""
    text = unicodedata.normalize("NFC", re.sub(r"[|\u2013\u2014]", " ", text)).casefold()
    return " ".join("".join(c for c in text if unicodedata.category(c)[0] not in "PS" and unicodedata.category(c) != "Cf").split())


def blocked_word(title, words):
    """The first blocked word in a title, or None. Latin words match from their start, so "kill" leaves "skills" alone."""
    title = plain(title)
    for word in words:
        if (needle := plain(word)) and re.search((r"\b" if needle[0].isascii() else "") + re.escape(needle), title):
            return word
    return None


def is_parent(settings, address):
    return address.removeprefix("::ffff:") in settings["parent_ips"]


def passes_untouched(host, settings, client, now=None):
    """True: forward the encrypted connection as it is. False: open it, so it can be blocked."""
    host = clean_host(host)
    if is_parent(settings, client):
        return True
    if STREAM.search(host) or (EMBED_HOST.search(host) and not settings["strict"]):
        return is_open(settings, now, client)
    return not (YOUTUBE.search(host) or FB_VIDEO.match(host))


def may_request(host, target, body, settings, client, allowed, now=None):
    """Check one opened request. `target` is the path with its query, `body` returns the text sent."""
    host = clean_host(host)
    if is_parent(settings, client):
        return True
    if FB_VIDEO.match(host):
        return False
    if STREAM.search(host):
        return is_open(settings, now, client)
    if not YOUTUBE.search(host):
        return True
    if not is_open(settings, now, client):
        return False
    path, _, query = target.partition("?")
    if host.endswith("youtu.be"):
        return path.strip("/") in allowed
    if path == "/watch":
        ids = parse_qs(query).get("v", [])
        return bool(ids) and all(i in allowed for i in ids)
    if m := ID_IN_PATH.match(path):
        return m[1] in allowed
    if path == "/youtubei/v1/player":  # clicks inside a page load videos through this
        try:
            return json.loads(body())["videoId"] in allowed
        except Exception:
            return False
    return bool(SUPPORT.match(path))  # everything else on YouTube is blocked
