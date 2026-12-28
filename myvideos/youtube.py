"""Everything that depends on how YouTube works: links, lists of links, video details and channel lists."""
import csv
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlsplit

VIDEO_ID = re.compile(r"[\w-]{11}", re.ASCII)
HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "www.youtube-nocookie.com"}
FIELDS = "%(.{id,title,duration,view_count,live_status,availability,timestamp,playlist_channel,playlist_uploader})j"
LOGO = re.compile(r"https://yt3\.(?:googleusercontent|ggpht)\.com/[\w/-]+", re.ASCII)
LINKS = re.compile(r"\S*(?:https?:|www\.|#|@)\S*")


class YouTubeError(Exception):
    """A problem worth showing to the parent."""


@dataclass(frozen=True)
class Link:
    kind: str  # "video" or "channel"
    value: str  # video id or channel address
    short: bool = False


def parse_link(text):
    """Understand any YouTube link, @handle or bare video id; None if it is something else."""
    text = text.strip()
    if text.startswith("@"):
        text = "youtube.com/" + text
    if VIDEO_ID.fullmatch(text):
        return Link("video", text)
    try:
        url = urlsplit(text if "://" in text else "https://" + text)
        host = (url.hostname or "").lower()
    except ValueError:
        return None
    parts = [p for p in unquote(url.path).split("/") if p]
    if host == "youtu.be" and parts:
        return _video(parts[0])
    if host not in HOSTS or not parts:
        return None
    if parts[0] == "watch":
        return _video(parse_qs(url.query).get("v", [""])[0])
    if parts[0] in ("shorts", "embed", "live", "v") and len(parts) > 1:
        return _video(parts[1], parts[0] == "shorts")
    if parts[0].startswith("@") and len(parts[0]) > 1:
        return Link("channel", "https://www.youtube.com/" + parts[0].lower())  # handles ignore case
    if parts[0] in ("channel", "c", "user") and len(parts) > 1:
        return Link("channel", f"https://www.youtube.com/{parts[0]}/{parts[1]}")
    return None


def _video(vid, short=False):
    return Link("video", vid, short) if VIDEO_ID.fullmatch(vid) else None


LINK_COLUMNS = ("url", "link", "channel url", "channel link", "video url", "channel", "video")
LIMIT_COLUMNS = ("limit", "max", "max_items", "videos")
MAX_LIST = 100_000  # bytes


def read_list(text):
    """([(link, category, limit)], lines that are no YouTube link). One entry a line: a link, and if wanted a category and a limit.

    The parts stand between commas, semicolons, tabs or |. A first line with column names may put them in any order,
    as in the list of subscriptions that Google Takeout gives. Category is "" and limit None where the line does not say."""
    found, wrong, columns, mark = [], [], None, None
    lines = [x for x in text.lstrip("\ufeff").splitlines() if x.strip() and not x.lstrip().startswith("#")]
    for n, line in enumerate(lines):
        between = mark or next((c for c in line if c in ",;|\t"), ",")
        cells = [c.strip() for c in next(csv.reader([line], delimiter=between, skipinitialspace=True), [])]
        names = [c.lower() for c in cells]
        if n == 0 and (at := next((names.index(c) for c in LINK_COLUMNS if c in names), None)) is not None:
            columns = (at, names.index("category") if "category" in names else None, next((names.index(c) for c in LIMIT_COLUMNS if c in names), None))
            mark = between
            continue
        if columns:
            at, *others = columns
        else:  # a plain word of 11 letters looks like a video id, so real links go first
            at = next((i for i, c in enumerate(cells) if (c.startswith("@") or "youtu" in c.lower()) and parse_link(c)), 0)
            others = (1, 2) if at == 0 else (None, None)
        link, category, limit = (cells[i] if i is not None and i < len(cells) else "" for i in (at, *others))
        if link := parse_link(link):
            found.append((link, " ".join(category.split())[:40], int(limit) if limit.isascii() and limit.isdigit() and len(limit) < 9 else None))
        else:
            wrong.append(line.strip()[:60])
    return found, wrong


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_):
        return None  # an answer may not send this computer to another address


def github_address(link):
    """Where GitHub keeps the text of a file or gist; None for any other site."""
    try:
        url = urlsplit(link.strip() if "://" in link else "https://" + link.strip())
        parts = [quote(unquote(p), safe="") for p in url.path.split("/") if p]
    except ValueError:
        return None
    query = f"?{quote(url.query, safe='=&%')}" if url.query else ""
    if url.netloc in ("github.com", "www.github.com") and len(parts) > 4 and parts[2] in ("blob", "raw"):
        return "https://raw.githubusercontent.com/" + "/".join(parts[:2] + parts[3:])
    if url.netloc == "gist.github.com" and len(parts) > 1:
        return "https://gist.githubusercontent.com/" + "/".join([*parts[:2], "raw"])
    if url.netloc in ("raw.githubusercontent.com", "gist.githubusercontent.com") and len(parts) > 2:
        return f"https://{url.netloc}/" + "/".join(parts) + query
    return None


def read_github(link):
    """The text of a file on GitHub. Raises YouTubeError with words for the parent."""
    address = github_address(link)
    if not address:
        raise YouTubeError("That is not a link to a file on GitHub. Open the file there and copy its address.")
    try:
        with urllib.request.build_opener(_NoRedirect).open(address, timeout=15) as reply:
            data = reply.read(MAX_LIST + 1)
    except urllib.error.HTTPError as e:
        raise YouTubeError("GitHub has no such file, or it is private." if e.code == 404 else f"GitHub refused (error {e.code}).") from e
    except OSError as e:
        raise YouTubeError("GitHub did not answer. Try again later.") from e
    if len(data) > MAX_LIST:
        raise YouTubeError("That file is too large. Split it into files below 100 KB.")
    return data.decode("utf-8-sig", "replace")


def video_info(vid):
    """(title, channel). Raises YouTubeError if it cannot be played, OSError to try again later."""
    link = quote(f"https://www.youtube.com/watch?v={vid}", safe="")
    try:
        with urllib.request.urlopen(f"https://www.youtube.com/oembed?format=json&url={link}", timeout=15) as reply:
            data = json.load(reply)
        return data["title"], data["author_name"]
    except urllib.error.HTTPError as e:
        if e.code in (400, 401, 403, 404):
            raise YouTubeError("Private, removed or not allowed outside YouTube") from e
        raise
    except (ValueError, KeyError) as e:
        raise OSError(f"Unexpected answer from YouTube: {e}") from e


def _yt_dlp(*options, timeout):
    """Run yt-dlp and return the lines it printed."""
    beside_python = Path(sys.executable).with_name("yt-dlp")
    tool = str(beside_python) if beside_python.exists() else shutil.which("yt-dlp")
    if not tool:
        raise YouTubeError("yt-dlp is not installed")
    try:
        result = subprocess.run([tool, "--ignore-config", "--no-warnings", "--socket-timeout", "30", *options],
                                capture_output=True, text=True, timeout=timeout,
                                env={**os.environ, "PYTHONIOENCODING": "utf-8"}, encoding="utf-8")
    except subprocess.TimeoutExpired as e:
        raise YouTubeError("YouTube took too long to answer") from e
    if result.returncode:
        reason = (result.stderr.strip().splitlines() or ["Unknown error"])[-1]
        raise YouTubeError(reason.removeprefix("ERROR: ")[:300])
    return [json.loads(line) for line in result.stdout.splitlines() if line.startswith("{")]


def list_tab(channel, tab, limit=0):
    """Entries of a channel's "videos" or "shorts" tab, newest first. Shorts come without date, length and views."""
    options = ["--playlist-end", str(limit)] if limit else []
    try:
        found = _yt_dlp("--flat-playlist", "--extractor-args", "youtubetab:approximate_date", "--print", FIELDS,
                        "--print", "playlist:%(.{thumbnails})j", *options,
                        "--", quote(f"{channel}/{tab}", safe=":/@"), timeout=1800)
        logo = next((t["url"] for e in found for t in e.get("thumbnails") or () if t.get("id") == "avatar_uncropped" and LOGO.match(t.get("url") or "")), "")
        return [{**e, "logo": logo} for e in found if e.get("id")]
    except YouTubeError as e:
        if "does not have a" in str(e):
            return []  # for example, a channel without Shorts
        raise


def read_logo(address):
    """(type, picture) in a small size. Raises OSError when there is none."""
    with urllib.request.build_opener(_NoRedirect).open(LOGO.match(address)[0] + "=s176-c-k-c0x00ffffff-no-rj", timeout=15) as reply:
        kind, data = reply.headers.get_content_type(), reply.read(MAX_LIST + 1)
    if kind not in ("image/jpeg", "image/png", "image/webp") or len(data) > MAX_LIST:
        raise OSError(f"Not a small picture: {kind}")
    return kind, data


def find_channels(words):
    """Up to 8 channels that YouTube finds for these words: {"name", "url", "handle", "followers", "about"}."""
    found = _yt_dlp("--flat-playlist", "--playlist-end", "8", "--print", "%(.{title,url,uploader_id,channel_follower_count,description})j", "--",
                    f"https://www.youtube.com/results?search_query={quote(words, safe='')}&sp=EgIQAg%3D%3D", timeout=40)  # sp: channels only
    result = []
    for e in found:
        # The @name is the address parents paste, so a channel is not added twice under two addresses
        link = parse_link(e.get("uploader_id") or "") or parse_link(e.get("url") or "")
        if link and link.kind == "channel":
            result.append({"name": (e.get("title") or link.value).strip(), "url": link.value, "handle": e.get("uploader_id") or "",
                           "followers": int(e.get("channel_follower_count") or 0), "about": " ".join((e.get("description") or "").split())[:140]})
    return result


def details(vid):
    """(length in seconds, time it was published, views, how its description starts) of one video; 0 or "" for what YouTube does not say."""
    found = _yt_dlp("--skip-download", "--no-playlist", "--print", "%(.{duration,timestamp,view_count,description})j", "--", vid, timeout=120)
    entry = found[0] if found else {}
    return int(entry.get("duration") or 0), int(entry.get("timestamp") or 0), int(entry.get("view_count") or 0), about(entry.get("description") or "")


def about(description):
    """Its first words, without links, names and hashtags: for comparing videos only, never shown."""
    return " ".join(LINKS.sub(" ", description[:3000]).split())[:300]


def watchable(entry):
    """Leave out streams that have not finished and videos for paying members."""
    return (VIDEO_ID.fullmatch(entry.get("id") or "") is not None
            and entry.get("live_status") not in ("is_upcoming", "is_live", "post_live")
            and entry.get("availability") not in ("private", "premium_only", "subscriber_only", "needs_auth"))
