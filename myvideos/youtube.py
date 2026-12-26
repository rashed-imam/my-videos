"""Everything that depends on how YouTube works: links, video details and channel lists."""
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
FIELDS = "%(.{id,title,duration,live_status,availability,timestamp,playlist_channel,playlist_uploader})j"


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
    """Entries of a channel's "videos" or "shorts" tab, newest first. Shorts come without date and length."""
    options = ["--playlist-end", str(limit)] if limit else []
    try:
        return _yt_dlp("--flat-playlist", "--extractor-args", "youtubetab:approximate_date", "--print", FIELDS, *options,
                       "--", quote(f"{channel}/{tab}", safe=":/@"), timeout=1800)
    except YouTubeError as e:
        if "does not have a" in str(e):
            return []  # for example, a channel without Shorts
        raise


def details(vid):
    """(length in seconds, time it was published) of one video; 0 for what YouTube does not say."""
    found = _yt_dlp("--skip-download", "--no-playlist", "--print", "%(.{duration,timestamp})j", "--", vid, timeout=120)
    entry = found[0] if found else {}
    return int(entry.get("duration") or 0), int(entry.get("timestamp") or 0)


def watchable(entry):
    """Leave out streams that have not finished and videos for paying members."""
    return (VIDEO_ID.fullmatch(entry.get("id") or "") is not None
            and entry.get("live_status") not in ("is_upcoming", "is_live", "post_live")
            and entry.get("availability") not in ("private", "premium_only", "subscriber_only", "needs_auth"))
