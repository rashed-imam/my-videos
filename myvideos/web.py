"""The web server: children's pages, parent pages and a health check."""
import gzip
import hashlib
import hmac
import ipaddress
import json
import logging
import os
import re
import secrets
import threading
import time
from datetime import datetime
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

from . import pages, ranking, rules, search, tasks
from .db import DEFAULTS, Store, day, next_cleanup
from .youtube import VIDEO_ID, YouTubeError, find_channels, read_github, read_list

log = logging.getLogger("web")
PORT = 8000
# On the internet (install.sh --online): every device needs the family code, and only the HTTPS server on this computer may connect
ONLINE = os.environ.get("MYVIDEOS_ONLINE") == "1"
OPEN_TO_ALL = re.compile(r"/static/.*|/favicon\.(svg|ico)|/manifest\.webmanifest|/health|/MyVideos\.apk|/parent(/.*)?")  # the parent page has its own login
APK = Path(__file__).parent.parent / "android" / "MyVideos.apk"
LOCAL = ("127.0.0.1", "::1")
SESSION = 7 * 86400
MAX_BEAT = 30  # app.js sends one every 20 seconds while a video plays
MAX_BODY = 200_000
MAX_CLIP = 40_000_000
CLIP = re.compile(r"(audio|video)/[\w.+-]{1,40}")  # never a type that a browser would run as a page
CANNOT_PLAY = (100, 101, 150)  # player errors: removed, or not allowed outside YouTube
SAMPLE = Path(__file__).with_name("sample.mp4")  # a short video message for trying the reminders
TYPES = {".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8"}
HOST = re.compile(r"[A-Za-z0-9.\-]+(:\d+)?|\[[0-9a-fA-F:]+\](:\d+)?")
HEADERS = {
    "Content-Security-Policy": "default-src 'self'; img-src 'self' https://i.ytimg.com; "
                               f"frame-src {pages.NOCOOKIE}; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "X-Content-Type-Options": "nosniff",
}


class Attempts:
    """Slows down password guessing: 5 tries per device and 50 in all within 5 minutes."""

    def __init__(self):
        self.failed, self.lock = [], threading.Lock()
        self.beats = {}  # device: when it last said that a video is playing

    def start(self, client):
        """False when there were too many. Counts the try before it is checked, so that many at once get no extra ones."""
        with self.lock:
            self.failed = [(t, c) for t, c in self.failed if t > time.monotonic() - 300]
            if len(self.failed) >= 50 or sum(c == client for _, c in self.failed) >= 5:
                return False
            self.failed.append((time.monotonic(), client))
            return True

    def succeeded(self, client):
        with self.lock:
            if mine := next((f for f in reversed(self.failed) if f[1] == client), None):
                self.failed.remove(mine)

    def watched_since(self, client):
        """Seconds since this device's last beat; 0 after a pause. Two open pages on one device do not count double."""
        with self.lock:
            now = time.monotonic()
            passed = now - self.beats.get(client, -1e9)
            self.beats[client] = now
        return round(passed) if passed <= MAX_BEAT else 0


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 30
    server_version, sys_version = "MyVideos", ""
    store: Store
    attempts: Attempts
    guesses: Attempts  # of coupon codes
    orders: dict  # {device: what it saw last: "ids", "reasons", and how often Home "shown" a video}. In memory only

    # Plumbing ---------------------------------------------------------------

    def do_GET(self):
        self.handle_safely(self.get)

    do_HEAD = do_GET

    def do_POST(self):
        self.handle_safely(self.post)

    def handle_safely(self, action):
        self.sent = False
        try:
            self.client, self.scheme = self.client_address[0].removeprefix("::ffff:"), "http"
            if self.client in LOCAL:  # only a web server on this computer may speak for others
                self.client = self.headers.get("X-Forwarded-For", "").split(",")[-1].strip() or self.client
                if self.headers.get("X-Forwarded-Proto") == "https":
                    self.scheme = "https"
            self.host = self.headers.get("Host", "")
            url = urlsplit(self.path if self.path.startswith("/") else "/")
            self.route, self.query = url.path, {k: v[0] for k, v in parse_qs(url.query).items()}
            # A body that nobody reads would be taken for the next request, which may be another person's behind an HTTPS server
            lengths = self.headers.get_all("Content-Length", [])
            if "Transfer-Encoding" in self.headers or len(lengths) > 1 or self.command != "POST" and lengths not in ([], ["0"]) or not HOST.fullmatch(self.host):
                self.close_connection = True
                return self.send("Bad request", 400)
            self.settings = self.store.settings()
            self.known, self.viewer = self.recognise()
            action()
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            self.close_connection = True
        except Exception:
            log.exception("%s %s failed", self.command, self.path)
            self.close_connection = True
            if not self.sent:
                self.send(pages.layout(pages.message("Something went wrong", "Please try again in a moment.")), 500)

    def recognise(self):
        """(may this device see the children's pages, its name). At home the address is enough; elsewhere the family code
        gives each device a signed name of its own, because all devices of a home share one address on the internet."""
        try:
            name, _, signature = SimpleCookie(self.headers.get("Cookie", ""))["family"].value.partition(".")
            if self.settings["device_secret"] and hmac.compare_digest(signature, self.family_signature(name)):
                return True, name
        except (KeyError, CookieError, TypeError):
            pass
        return not ONLINE and at_home(self.client), self.client

    def family_signature(self, name):
        return hmac.new(self.settings["device_secret"].encode(), name.encode(), hashlib.sha256).hexdigest()

    def library(self):
        """What this device may see. Devices of parents see everything."""
        return self.store.library() if rules.is_parent(self.settings, self.viewer) else self.store.library_for(self.viewer)

    def in_order(self, library, left):
        """(the library, why some are in front) as this device likes it. The order holds until Home is opened anew, so that
        scrolling and swiping go on where they were, also after a look at another tab."""
        if not self.settings["ranking"]:
            return library, None
        last = self.orders.get(self.viewer)
        if self.route == "/" or not last:
            try:
                sent = SimpleCookie(self.headers.get("Cookie", ""))["taste"].value
            except (KeyError, CookieError):
                sent = ""
            shown = dict(last["shown"]) if last else {}
            library, reasons = ranking.ranked(library, ranking.signals(sent), self.store.subscriptions(self.viewer), shown, when=ranking.times(sent), left=left)
            if reasons and self.route == "/":
                for vid in [i for i, v in library.items() if not v.short][:8]:
                    shown[vid] = shown.get(vid, 0) + 1
            while len(self.orders) >= 50:  # the memory of a small server
                self.orders.pop(next(iter(self.orders), None), None)
            self.orders[self.viewer] = {"ids": list(library), "reasons": reasons, "shown": shown}
            return library, reasons
        return {**{i: library[i] for i in last["ids"] if i in library}, **library}, last["reasons"]

    def enter(self, code, title=""):
        if not self.attempts.start(self.client):
            return self.send(pages.gate("Too many tries. Wait 5 minutes."), 429)
        if not self.settings["family_code"] or not hmac.compare_digest(code.encode(), self.settings["family_code"].encode()):
            return self.send(pages.gate("That code is not right."), 403)
        self.attempts.succeeded(self.client)
        name = f"device-{secrets.token_hex(3)}"
        self.store.seen(name)
        if title := " ".join(title.split())[:30]:
            self.store.save_settings(device_names=dict([*self.settings["device_names"].items(), (name, title)][-200:]))
        self.redirect("/", [("Set-Cookie", f"family={name}.{self.family_signature(name)}; Max-Age=34560000; Path=/; HttpOnly; SameSite=Lax{self.secure()}")])

    def secure(self):
        return "; Secure" if self.scheme == "https" else ""

    def send(self, body, status=200, kind="text/html; charset=utf-8", headers=(), cache="no-store"):
        data = body.encode() if isinstance(body, str) else body
        self.sent = True
        self.send_response(status)
        if len(data) > 1000 and not kind.startswith(("audio/", "video/")) and "gzip" in self.headers.get("Accept-Encoding", ""):
            data = gzip.compress(data, 5)
            self.send_header("Content-Encoding", "gzip")
        for name, value in [*HEADERS.items(), ("Content-Type", kind), ("Cache-Control", cache), ("Vary", "Accept-Encoding"),
                            ("Content-Length", str(len(data))), *headers]:
            self.send_header(name, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def redirect(self, to, headers=()):
        self.send("", 303, headers=[("Location", to), *headers])

    def back(self, path, notice, bad=False, **query):
        self.redirect(f"{path}?{urlencode({**query, 'bad' if bad else 'done': notice})}")

    def log_message(self, *args):
        pass  # no record of what children watch

    # Children ---------------------------------------------------------------

    def get(self):
        route = self.route
        if not self.known and not OPEN_TO_ALL.fullmatch(route):
            wants_page = "text/html" in self.headers.get("Accept", "text/html")
            return self.send(pages.gate(), 200 if wants_page else 403)
        if route.startswith("/static/"):
            name = route.removeprefix("/static/")
            if name in pages.STATIC:
                return self.send(pages.STATIC[name], kind=TYPES[Path(name).suffix], cache="public, max-age=31536000, immutable")
            return self.not_found()
        if route in ("/favicon.svg", "/favicon.ico"):
            return self.send(pages.FAVICON, kind="image/svg+xml", cache="public, max-age=86400")
        if route == "/MyVideos.apk" and APK.exists():
            return self.send(APK.read_bytes(), kind="application/vnd.android.package-archive", headers=[("Content-Disposition", 'attachment; filename="MyVideos.apk"')])
        if route == "/manifest.webmanifest":
            return self.send(pages.MANIFEST, kind="application/manifest+json", cache="public, max-age=86400")
        if route == "/health" and not self.known:
            return self.send(json.dumps({"ok": True}), kind="application/json")
        if route == "/health":
            return self.send(json.dumps({"ok": True, "videos": len(self.store.library()), "filter": self.alive("filter")}), kind="application/json")
        if route.startswith("/clip/"):
            return self.clip(route.removeprefix("/clip/"))
        if route.startswith("/logo/"):
            return self.logo(route.removeprefix("/logo/"))
        if route == "/certificate":
            return self.certificate()
        if route == "/parent" or route.startswith("/parent/"):
            return self.parent_get()

        if route == "/" and not rules.is_parent(self.settings, self.viewer):
            self.store.seen(self.viewer)
        is_open, left = self.access()
        if route == "/tasks":  # also when video time is over: this is how to earn more
            return self.send(pages.tasks_page(self.store.tasks(self.viewer), self.store.stars().get(self.viewer, {}), self.store.earned(self.viewer),
                                              self.query.get("say", ""), self.library()))
        if route == "/status":
            return self.send(json.dumps(self.status(is_open, left)), kind="application/json")
        if not is_open:
            if route == "/suggest":
                return self.send("[]", kind="application/json")
            return self.send("" if route == "/cards" else pages.closed(rules.for_device(self.settings, self.viewer), limit_reached=rules.is_open(self.settings, client=self.viewer), tasks=self.store.coupons(), library=self.library()))
        library, reasons = self.in_order(self.library(), left)
        words = self.query.get("q", "").strip()[:100]
        if route == "/suggest":
            return self.send(json.dumps(search.suggest(self.library(), words)), kind="application/json")
        if route == "/" and words:  # the address of a search before 2.10
            return self.redirect("/results?" + urlencode({"q": words}))
        found, instead = search.find(self.library(), words, self.query.get("sort", ""), library) if words and route in ("/results", "/cards") else (None, "")
        if route == "/results":
            return self.send(pages.results(library, self.query, self.store.subscriptions(self.viewer), found, instead)) if words else self.redirect("/")
        if route == "/":
            # Going back shows the kept copy at once; app.js then asks whether videos are still open. Other visits fetch it anew
            return self.send(pages.home(library, reasons), cache="private, no-cache")
        if route == "/cards":
            return self.send(pages.cards(library, self.query, reasons, found))
        if route == "/you":
            return self.send(pages.you(library, self.store.coupons()))
        if route == "/shorts":
            if first := next(iter(pages.shorts(library)), None):
                # app.js opens it: the Android app checks each /watch/ address it opens, but does not see redirects
                return self.send(pages.layout(f'<a class="go" href="/watch/{first.id}">Open Shorts</a>', "", library))
            return self.send(pages.layout(pages.message("No Shorts yet", "Ask a parent to add some."), "shorts-empty", library))
        if route == "/subscriptions":
            return self.send(pages.subscriptions(library, self.store.subscriptions(self.viewer)))
        if route == "/channel":
            url = self.query.get("u", "")
            if videos := pages.channels(self.library()).get(url):  # by date, not by taste
                return self.send(pages.channel(url, videos, url in self.store.subscriptions(self.viewer), pages.number(self.query.get("from")), library))
            return self.not_found(library)
        if route.startswith("/watch/"):
            video = library.get(route.removeprefix("/watch/"))
            if video:
                following = None if reasons is None or video.short else ranking.related(video, library, ranking.topics(self.library()), left)
                return self.send(pages.watch(video, library, f"{self.scheme}://{self.host}", self.store.subscriptions(self.viewer), following))
        return self.not_found(library)

    def access(self):
        """(may this device watch now, seconds until that ends or None)"""
        if rules.is_parent(self.settings, self.viewer):
            return True, None
        if not rules.is_open(self.settings, client=self.viewer):
            return False, None
        now, mine = datetime.now(), rules.for_device(self.settings, self.viewer)
        extra = max(0, int(rules.extra_until(self.settings, self.viewer) - now.timestamp()))
        ends = []
        if mine["hours"]:
            ends.append(self.until_closing(mine, now) if self.usual(mine) else 0)
        if mine["daily_limit"]:  # extra time comes on top, because it is not counted
            ends.append(max(0, mine["daily_limit"] * 60 - self.store.used_today(self.viewer)) + extra)
        left = max(min(ends), extra) if ends else None
        return left is None or left > 0, left

    @staticmethod
    def until_closing(mine, now):
        """Seconds until video hours end, also when they pass midnight."""
        hour, minute = map(int, mine["hours"][1].split(":"))
        return (hour * 3600 + minute * 60 - now.hour * 3600 - now.minute * 60 - now.second) % 86400

    @staticmethod
    def usual(mine):
        """Is it within video hours, leaving extra time aside?"""
        return rules.is_open({**mine, "bonus_until": 0, "device_bonus": {}})

    def status(self, is_open, left):
        """Every open page asks for this now and then, so that parents' decisions appear by themselves."""
        reply = {"open": is_open}
        message = self.settings["message"]
        if message and message["until"] > time.time():
            reply["message"] = {"id": message["id"], "text": message["text"], **self.recording(message.get("clip"))}
        if praise := self.store.praise(self.viewer):
            reply["praise"] = {"at": praise["at"], "title": praise["title"], "note": praise["note"], "good": praise["state"] == "done", "minutes": praise["minutes"]}
        if is_open:
            reply["picks"] = [{"id": v.id, "title": v.title, "at": v.recommended, "note": v.note} for v in pages.picks(self.library())[:10]]
            if left is not None:
                reply["left"] = left
            reply["say"] = self.reminders(left)
        return reply

    def reminders(self, left):
        """The reminders that hold now, in order; app.js shows the newest one it has not shown yet."""
        due, texts = [], self.settings["reminders"]
        every = self.settings["break_every"] * 60
        if texts.get("break") and every and not rules.is_parent(self.settings, self.viewer):
            if count := self.store.used_today(self.viewer) // every:
                due.append(("break", f"break {day()} {count}"))
        due += [(name, name) for name, limit in (("five", 300), ("one", 60)) if left is not None and left <= limit]
        return [{"key": key, "text": texts[name], **self.recording(name)} for name, key in due if texts.get(name)]

    def recording(self, name):
        clip = self.settings["clips"].get(name)
        return {"clip": f"/clip/{name}?v={clip['id']}", "video": clip["type"].startswith("video/")} if clip else {"clip": "", "video": False}

    def clip(self, name):
        saved = self.settings["clips"].get(name)
        path = self.store.path.with_name("clips") / name
        if not saved or not path.exists():
            return self.not_found()
        data, headers, status = path.read_bytes(), [("Accept-Ranges", "bytes")], 200
        # Phones ask for a video piece by piece
        if wanted := re.fullmatch(r"bytes=(\d{1,12})-(\d{0,12})", self.headers.get("Range", "")):
            start, end = int(wanted[1]), min(int(wanted[2] or len(data)), len(data) - 1)
            if start > end:
                return self.send("", 416, headers=[("Content-Range", f"bytes */{len(data)}")])
            headers.append(("Content-Range", f"bytes {start}-{end}/{len(data)}"))
            data, status = data[start:end + 1], 206
        self.send(data, status, kind=saved["type"], headers=headers, cache="private, max-age=86400")

    def logo(self, name):
        found = self.store.logo(name)
        if not found:
            return self.send("", 404)
        self.send(found["picture"], kind=found["kind"], cache="private, max-age=31536000, immutable")  # a new logo has a new name

    def not_found(self, library=None):
        self.send(pages.layout(pages.message("This video is not here", "It may have been removed."), "", library), 404)

    def certificate(self):
        path = self.store.path.with_name("mitmproxy") / "mitmproxy-ca-cert.cer"
        if not path.exists():
            return self.not_found()
        self.send(path.read_bytes(), kind="application/x-x509-ca-cert", headers=[("Content-Disposition", 'attachment; filename="my-videos.cer"')])

    def alive(self, service):
        try:
            return time.time() - self.store.path.with_name(f"{service}.alive").stat().st_mtime < 3600
        except OSError:
            return False

    # Parents ----------------------------------------------------------------

    def signed(self, expires):
        return hmac.new(self.settings["secret"].encode(), str(expires).encode(), hashlib.sha256).hexdigest()

    def signed_in(self):
        try:
            expires, _, signature = SimpleCookie(self.headers.get("Cookie", ""))["parent"].value.partition(".")
            return bool(self.settings["secret"]) and int(expires) > time.time() and hmac.compare_digest(signature, self.signed(int(expires)))
        except (KeyError, ValueError, CookieError, TypeError):
            return False

    def parent_get(self):
        if not self.signed_in():
            return self.send(pages.login(ready=bool(self.settings["password"])))
        notice, bad = self.query.get("bad") or self.query.get("done", ""), "bad" in self.query
        if self.route == "/parent":
            return self.send(pages.parent_home(self.overview(), self.report(), self.settings, self.devices(), self.store.requests(), self.store.sent_tasks(), notice, bad))
        if self.route.startswith("/parent/clip/"):  # the same recording for a parent whose device has no family code
            return self.clip(self.route.removeprefix("/parent/clip/"))
        if self.route.startswith("/parent/logo/"):
            return self.logo(self.route.removeprefix("/parent/logo/"))
        if self.route == "/parent/pulse":
            return self.send(json.dumps({"requests": [r["id"] for r in self.store.requests()] + [f"task {d['id']} {d['at']}" for d in self.store.sent_tasks()]}), kind="application/json")
        if self.route == "/parent/add":
            return self.send(pages.parent_add(self.categories(), notice, bad))
        if self.route == "/parent/time":
            return self.send(pages.parent_time(self.settings, notice, bad))
        if self.route == "/parent/tasks":
            return self.send(pages.parent_tasks(self.store.tasks(), self.store.sent_tasks(), self.store.stars(), self.store.stars(int(time.time()) - 7 * 86400), self.devices(), notice, bad))
        if self.route == "/parent/devices":
            return self.send(pages.parent_devices(self.devices(), self.settings, self.viewer, notice, bad))
        if self.route == "/parent/device":
            device = self.query.get("of", "")
            known = next((d for d in self.devices() if d["device"] == device), None)
            if not known and device != "new":
                return self.back("/parent/devices", "That device is not here any more.", bad=True)
            return self.send(pages.parent_device(device, known, self.settings, self.channels(), notice, bad))
        if self.route == "/parent/report":
            return self.send(pages.parent_report(self.settings, self.report(), self.devices(), notice, bad))
        if self.route == "/parent/rewards":
            return self.send(pages.parent_rewards(self.store.coupons(), self.store.coupons(used=True), self.settings["device_names"], notice, bad))
        if self.route == "/parent/words":
            return self.send(pages.parent_words(self.settings["blocked_words"], self.store.blocked(), {}, notice, bad))
        if self.route == "/parent/cleanup":
            return self.send(pages.parent_cleanup(self.settings["cleanup"], self.settings["cleaned"], next_cleanup(self.settings), None, notice, bad))
        if self.route == "/parent/channels":
            return self.send(pages.parent_channels(self.channels(), self.query.get("find", ""), None, notice, bad))
        if self.route == "/parent/videos":
            return self.parent_videos(notice, bad)
        if self.route == "/parent/settings":
            has_certificate = (self.store.path.with_name("mitmproxy") / "mitmproxy-ca-cert.cer").exists()
            return self.send(pages.parent_settings(self.settings, self.viewer, has_certificate, notice, bad))
        self.not_found()

    def overview(self):
        with self.store.read() as db:
            pending = db.execute("SELECT COUNT(*) FROM videos WHERE state = 'pending'").fetchone()[0]
            problem = db.execute("SELECT COUNT(*) FROM videos WHERE state = 'ok' AND problem != 0").fetchone()[0]
            channels, failing = db.execute("SELECT COUNT(*), COALESCE(SUM(error != ''), 0) FROM channels").fetchone()
        library = self.store.library()
        return {"problem": problem, "failing": failing, "blocked": len(self.store.blocked()), "shown": len(library), "picks": len(pages.picks(library)), "pending": pending, "channels": channels,
                "crawler": "Working" if self.alive("crawler") else "Not running",
                "filter": "Working" if self.alive("filter") else "No traffic seen in the last hour",
                "open": rules.is_open(self.settings)}

    def categories(self):
        with self.store.read() as db:
            chosen = {r[0] for r in db.execute("SELECT DISTINCT category FROM channels")}
        return sorted({v.category for v in self.store.library().values()} | chosen - {""} - {None}, key=str.lower)

    def channels(self):
        with self.store.read() as db:
            return db.execute("""SELECT c.*, (SELECT COUNT(*) FROM videos v WHERE v.source = c.url AND v.state = 'ok') AS count
                                 FROM channels c ORDER BY c.category = '', c.category COLLATE NOCASE, c.name COLLATE NOCASE""").fetchall()

    def devices(self):
        """Every device seen in the last weeks: today's seconds, and whether it is watching now."""
        names = self.settings["device_names"]
        with self.store.read() as db:
            rows = db.execute("SELECT device, SUM(CASE day WHEN ? THEN seconds ELSE 0 END) AS today, MAX(last) AS last FROM watched GROUP BY device ORDER BY 2 DESC, 3 DESC",
                              (day(),)).fetchall()
        found = [{"device": r["device"], "name": names.get(r["device"]) or r["device"], "today": r["today"], "now": r["last"] > time.time() - 60} for r in rows]
        # Those with a name or a list of their own stay, also when they were not used for weeks
        quiet = {**names, **self.settings["device_lists"]}.keys() - {r["device"] for r in rows} - {"new"}
        return found + [{"device": d, "name": names.get(d) or d, "today": 0, "now": False} for d in sorted(quiet)]

    def report(self):
        now = time.time()
        days = [day(now - n * 86400) for n in range(6, -1, -1)]
        with self.store.read() as db:
            totals = dict(db.execute("SELECT day, SUM(seconds) FROM watched WHERE day >= ? GROUP BY day", (days[0],)).fetchall())
            channels = db.execute("""SELECT COALESCE(NULLIF(v.channel, ''), 'Other') AS name, SUM(w.seconds) AS seconds FROM watched w JOIN videos v ON v.id = w.video
                                     WHERE w.day >= ? GROUP BY name ORDER BY 2 DESC LIMIT 5""", (days[0],)).fetchall()
            recent = db.execute("""SELECT v.id, v.title, w.device, w.seconds, w.last FROM watched w JOIN videos v ON v.id = w.video
                                   ORDER BY w.last DESC LIMIT 30""").fetchall()
        return {"days": [(d, totals.get(d, 0)) for d in days], "channels": channels, "recent": recent}

    def parent_videos(self, notice, bad):
        show = self.query.get("show", "ok")
        show = show if show in pages.SHOW else "ok"
        words, page, size = self.query.get("q", "")[:100], pages.number(self.query.get("page")), 50
        where = {"ok": "state = 'ok' AND problem = 0 AND id NOT IN (SELECT value FROM json_each(:blocked))",
                 "blocked": "id IN (SELECT value FROM json_each(:blocked))", "problem": "state = 'ok' AND problem != 0",
                 "picked": "state = 'ok' AND problem = 0 AND recommended > 0", "pending": "state = 'pending'", "hidden": "state = 'hidden'"}[show]
        with self.store.read() as db:
            rows = db.execute(f"SELECT * FROM videos WHERE {where} AND (instr(lower(title), lower(:q)) OR instr(lower(channel), lower(:q))) "
                              f"ORDER BY {'recommended DESC,' if show == 'picked' else ''} seq DESC LIMIT :size OFFSET :start",
                              {"blocked": json.dumps(list(self.store.blocked())), "q": words, "size": size + 1, "start": page * size}).fetchall()
        self.send(pages.parent_videos(rows[:size], show, words, page, len(rows) > size, self.store.blocked(), notice, bad))

    def post(self):
        if self.route == "/parent/clip":
            return self.save_clip()
        length = self.headers.get("Content-Length", "")
        if not length.isdigit() or int(length) > MAX_BODY:
            self.close_connection = True
            return self.send("Too large", 413)
        body = self.rfile.read(int(length)).decode("utf-8", "replace")
        if not self.same_site():
            return self.send("Not allowed", 403)
        form = parse_qs(body, keep_blank_values=True)

        def field(name, default=""):
            return form.get(name, [default])[0].strip()

        if self.route == "/enter":
            return self.enter("".join(field("code").upper().split()), field("name"))
        if not self.known and not self.route.startswith("/parent/"):
            return self.send("Enter the family code first.", 403)

        if self.route == "/report":
            vid, code = field("id"), pages.number(field("code"))
            if vid in self.library() and code in CANNOT_PLAY:
                self.store.report_problem(vid, code)
                log.info("Video %s cannot be played here (error %s)", vid, code)
            return self.send("ok", kind="text/plain")
        if self.route == "/watched":
            if rules.is_parent(self.settings, self.viewer):
                pass
            elif field("done"):  # played to the end
                if self.settings["cleanup"]["views"] and field("id") in self.library():
                    self.store.add_view(field("id"))
            elif self.store.has_video(field("id")):
                seconds = self.attempts.watched_since(self.viewer)
                if rules.extra_until(self.settings, self.viewer) < time.time():  # extra time does not use up the daily limit
                    self.store.add_time(self.viewer, field("id") if self.settings["report"] else "", seconds)
            return self.send("ok", kind="text/plain")
        if self.route == "/ask":
            text, coupon = " ".join(field("text").split())[:100], ""
            if field("task"):  # "I did it": the task is named by its time, so the child never sees the code
                row = next((c for c in self.store.coupons() if str(c["at"]) == field("task")), None)
                text, coupon = (f"I did it: {row['task']}", row["code"]) if row else ("", "")
            return self.send(json.dumps({"sent": bool(text) and self.store.ask(self.viewer, text, coupon)}), kind="application/json")
        if self.route == "/subscribe":
            if field("channel") not in pages.channels(self.library()):  # only what this device sees
                return self.send("No such channel", 404)
            self.store.subscribe(self.viewer, field("channel"), field("on") == "1")
            return self.send("ok", kind="text/plain")
        if self.route == "/task":
            return self.task(field)
        if self.route == "/redeem":
            return self.redeem("".join(field("code").upper().split()))
        if self.route == "/parent/login":
            return self.login(form.get("password", [""])[0])
        if not self.signed_in():
            return self.redirect("/parent")
        actions = {"/parent/add": self.add, "/parent/channel": self.channel, "/parent/videos": self.videos, "/parent/pause": self.pause,
                   "/parent/settings": self.save_settings, "/parent/password": self.password, "/parent/logout": self.logout,
                   "/parent/bonus": self.bonus, "/parent/time": self.save_time, "/parent/device": self.device, "/parent/report": self.save_report,
                   "/parent/words": self.words, "/parent/cleanup": self.cleanup, "/parent/message": self.message, "/parent/request": self.request_done, "/parent/note": self.note,
                   "/parent/coupon": self.coupon, "/parent/tasks": self.save_tasks, "/parent/reminders": self.save_reminders, "/parent/family-code": self.family_code}
        if self.route not in actions:
            return self.not_found()
        actions[self.route](form, field)

    def same_site(self):
        """False when another website is trying to use the parent's login."""
        origin = self.headers.get("Origin")
        return not origin or urlsplit(origin).netloc.lower() == self.host.lower()

    def save_clip(self):
        """A parent's recording for a reminder; the file itself is the body."""
        name, kind, length = self.query.get("for", ""), self.headers.get("Content-Type", "").split(";")[0], self.headers.get("Content-Length", "")
        self.close_connection = True  # a refused file is not read
        if not self.signed_in() or not self.same_site():
            return self.send("Sign in again.", 403)
        if name not in DEFAULTS["reminders"] or not CLIP.fullmatch(kind):
            return self.send("Choose a sound or a video.", 400)
        if not length.isdigit() or not 0 < int(length) <= MAX_CLIP:
            return self.send(f"The file is too large. The limit is {MAX_CLIP // 1_000_000} MB.", 413)
        data = self.rfile.read(int(length))
        if len(data) != int(length):
            return
        self.keep_clip(name, data, kind)
        self.send("ok", kind="text/plain")

    def keep_clip(self, name, data, kind):
        folder = self.store.path.with_name("clips")
        folder.mkdir(exist_ok=True)
        (folder / f"{name}.new").write_bytes(data)
        (folder / f"{name}.new").replace(folder / name)
        self.store.save_settings(clips={**self.store.settings()["clips"], name: {"id": int(time.time()), "type": kind}})

    def login(self, password):
        if not self.attempts.start(self.client):
            return self.send(pages.login("Too many tries. Wait 5 minutes."), 429)
        if not self.store.check_password(password):
            return self.send(pages.login("That password is not right."), 403)
        self.attempts.succeeded(self.client)
        expires = int(time.time()) + SESSION
        self.redirect("/parent", [("Set-Cookie", f"parent={expires}.{self.signed(expires)}; Max-Age={SESSION}; Path=/parent; HttpOnly; SameSite=Strict{self.secure()}")])

    def family_code(self, form, field):
        self.store.new_family_code()
        self.back("/parent/settings", "There is a new code. Every device outside your home has to enter it.")

    def redeem(self, code):
        if self.settings["paused"]:
            reply = {"error": "Videos are paused now. Keep your code for later."}
        elif not self.guesses.start(self.client):
            reply = {"error": "Too many tries. Wait 5 minutes."}
        elif minutes := self.store.redeem(code, self.viewer):
            self.guesses.succeeded(self.client)
            reply = {"minutes": minutes}
        else:
            reply = {"error": "That code does not work."}
        self.send(json.dumps(reply), kind="application/json")

    def task(self, field):
        """A child starts a task, says that it is done, or uses the minutes it earned."""
        do, say = field("do"), ""
        if do == "use":
            mine = rules.for_device(self.settings, self.viewer)
            if mine["paused"]:
                say = "paused"
            elif not self.usual(mine):  # earned minutes last longer than the daily limit, but not into the night
                say = "hours"
            elif not (mine["hours"] or mine["daily_limit"]):
                say = "free"
            elif self.store.use_earned(self.viewer, time.time() + self.until_closing(mine, datetime.now()) if mine["hours"] else None):
                return self.redirect("/")
            elif mine["hours"] and self.store.earned(self.viewer):  # nothing fits before closing time
                say = "hours"
        elif not self.store.move_task(pages.number(field("id")), self.viewer, "started" if do == "start" else "sent", " ".join(field("answer").split())[:300]):
            say = "early"
        self.redirect("/tasks" + (f"?say={say}" if say else ""))

    def save_tasks(self, form, field):
        page = "/parent" if field("from") == "home" else "/parent/tasks"
        if field("remove"):
            self.store.remove_task(pages.number(field("remove")))
            return self.back(page, "Removed. Stars already earned stay.")
        if field("judge"):
            good = field("good") == "1"
            note = " ".join(field("note").split())[:150] or ("Well done!" if good else tasks.AGAIN)
            if not self.store.judge_task(pages.number(field("judge")), good, note):
                return self.back(page, "That was already answered.", bad=True)
            return self.back(page, "Your words and the star are on the way." if good else "Your child can try again.")
        device = field("device")
        if device and not any(d["device"] == device for d in self.devices()):
            return self.back(page, "That device is not here any more.", bad=True)
        if field("ideas"):
            chosen = [tasks.IDEAS[n] for n in map(pages.number, form.get("idea", [])) if n < len(tasks.IDEAS)]
        else:
            title = " ".join(field("title").split())[:100]
            valid = title and field("skill") in tasks.SKILLS and field("how") in tasks.HOW and field("repeat") in tasks.REPEAT
            timer = max(1, min(pages.number(field("amount")), 120)) if field("how") == "timer" else 0
            chosen = [(title, field("skill"), field("how"), timer, min(pages.number(field("minutes")), 120), field("repeat"))] if valid else []
        if not chosen:
            return self.back(page, "Choose or write a task first.", bad=True)
        if len(self.store.tasks()) + len(chosen) > 100:
            return self.back(page, "That is more than 100 tasks. Remove some first.", bad=True)
        self.store.add_tasks([(*task, device) for task in chosen])
        self.back(page, f"{len(chosen)} task{'s' if len(chosen) > 1 else ''} added." if len(chosen) > 1 else f"Added: {chosen[0][0]}")

    def coupon(self, form, field):
        if field("remove"):
            self.store.remove_coupon(field("remove"))
            return self.back("/parent/rewards", "Removed.")
        if field("approve"):  # the child tapped "I did it"
            if self.settings["paused"]:
                return self.back("/parent", "Videos are paused. Open them first, or the minutes run out unused.", bad=True)
            minutes = self.store.redeem(field("approve"), field("device"))
            return self.back("/parent", f"{minutes} minutes given." if minutes else "That reward was already used.", bad=not minutes)
        task, minutes = " ".join(field("task").split())[:80], min(pages.number(field("minutes")), 240)
        if not task or not minutes:
            return self.back("/parent/rewards", "Write a task and choose the minutes.", bad=True)
        self.back("/parent/rewards", f"The code for \u201c{task}\u201d is {self.store.add_coupon(task, minutes)}")

    def save_reminders(self, form, field):
        if field("drop") in DEFAULTS["reminders"]:
            self.store.save_settings(clips={k: v for k, v in self.settings["clips"].items() if k != field("drop")})
            (self.store.path.with_name("clips") / field("drop")).unlink(missing_ok=True)
            return self.back("/parent/time", "Recording removed.")
        if field("sample") in DEFAULTS["reminders"]:
            self.keep_clip(field("sample"), SAMPLE.read_bytes(), "video/mp4")
            return self.back("/parent/time", "The sample video is in place. Press Show it now to see it on every open screen.")
        if (name := field("now")) in DEFAULTS["reminders"]:
            now = int(time.time())
            self.store.save_settings(message={"id": now, "text": self.settings["reminders"].get(name) or "A message for you", "clip": name, "until": now + 120})
            return self.back("/parent/time", "It appears on every open screen within 20 seconds, also in the middle of a video.")
        texts = {name: " ".join(field(name).split())[:100] for name in DEFAULTS["reminders"]}
        self.store.save_settings(reminders=texts, break_every=max(5, min(pages.number(field("break_every"), 30), 240)))
        self.back("/parent/time", "Reminders saved.")

    def logout(self, form, field):
        self.redirect("/", [("Set-Cookie", "parent=; Max-Age=0; Path=/parent; HttpOnly; SameSite=Strict")])

    def add(self, form, field):
        here = "/parent/channels" if field("from") == "channels" else "/parent"
        if field("github"):
            try:
                text = read_github(field("github"))
            except YouTubeError as e:
                return self.send(pages.parent_add(self.categories(), str(e), True))
            count = len(read_list(text)[0])
            return self.send(pages.parent_add(self.categories(), f"{count} link{'' if count == 1 else 's'} found. Nothing is added yet: look through the list, then press Add."
                                              if count else "There are no YouTube links in that file.", not count, text if count else ""))
        category, limit = " ".join(field("category").split())[:40], pages.number(field("max_items"))
        videos = channels = same = 0
        found, wrong = read_list(field("links"))
        # One link again changes it; a whole list only adds what is new, so the same file can be loaded again later
        known = self.store.known() if len(found) > 1 else set()
        for link, own_category, own_limit in found:
            if link.value in known:
                same += 1
                continue
            if len(found) > 1:
                known.add(link.value)
            if link.kind == "channel":
                self.store.save_channel(link.value, own_category or category, limit if own_limit is None else own_limit)
                channels += 1
            else:
                self.store.add_video(link.value, link.short, category=own_category or category, recommend="recommend" in form)
                videos += 1
        added = " and ".join(f"{n} {name}{'s' if n > 1 else ''}" for n, name in ((videos, "video"), (channels, "channel")) if n)
        text = f"Added {added}." if added else ""
        if channels:
            text += " Channel videos appear in a minute or two." if channels < 6 else " Channels are read one after another, so this takes a while."
        if same:
            text += f" {same} {'was' if same == 1 else 'were'} already there and stay{'s' if same == 1 else ''} unchanged, also if removed."
        if wrong:
            text += " Not a YouTube video or channel link: " + ", ".join(wrong[:3]) + (f" and {len(wrong) - 3} more" if len(wrong) > 3 else "")
        self.back(here, text.strip() or "Paste a link first.", bad=bool(wrong) or not (added or same))

    def channel(self, form, field):
        do, page = field("do"), "/parent/channels"
        if do == "find":
            return self.find_channel(field("find")[:200])
        channels = {c["url"]: c for c in self.channels()}
        urls = [form["one"][0]] if "one" in form else form.get("url", [])  # "one": the button of a single channel
        urls = [u for u in urls if u in channels]
        if not urls:
            return self.back(page, "Select at least one channel.", bad=True)
        count = f"{len(urls)} channels" if len(urls) > 1 else channels[urls[0]]["name"] or "Channel"
        if do == "remove":
            self.store.remove_channels(urls)
            return self.back(page, f"{count} removed.")
        if do == "move":
            category = " ".join(field("to").split())[:40]
            self.store.set_category(urls, category)
            return self.back(page, f"{count} moved to {category}." if category else f"{count}: category removed.")
        # Saving one channel. Only another limit, or trying again, needs a new look at YouTube
        old, category = channels[urls[0]], " ".join(field("category").split())[:40]
        limit = pages.number(field("max_items"), old["max_items"])
        if limit != old["max_items"] or do == "again":
            self.store.save_channel(urls[0], category if "category" in form else old["category"], limit)
        else:
            self.store.set_category(urls, category)
        self.back(page, f"{count}: {'reading it again now' if do == 'again' else 'saved'}.")

    def find_channel(self, words):
        """One box for everything: links are added, other words are looked up on YouTube."""
        page = "/parent/channels"
        if not words:
            return self.back(page, "Write a name or paste a link.", bad=True)
        found, wrong = read_list(words)
        if found and not wrong and (words.startswith("@") or "youtu" in words.lower()):  # a word of 11 letters could be a video id
            return self.add({"links": [words]}, lambda name, default="": {"links": words, "from": "channels"}.get(name, default))
        try:
            results = find_channels(words)
        except YouTubeError as e:
            log.warning("Channel search: %s", e)
            return self.back(page, "YouTube did not answer the search. Try again later, or paste the channel's link.", bad=True, find=words)
        self.send(pages.parent_channels(self.channels(), words, results, "", False))

    def videos(self, form, field):
        do, ids = field("do"), form.get("id", [])
        for one in ("pick", "unpick"):  # the button beside a single video
            if one in form:
                do, ids = one, form[one]
        ids = [i for i in ids if VIDEO_ID.fullmatch(i)]
        show = field("show") if field("show") in pages.SHOW else "ok"
        here = {"show": show, "q": field("q")[:100], "page": pages.number(field("page"))}
        if not ids:
            return self.back("/parent/videos", "Select at least one video.", bad=True, **here)
        done = {"show": "allowed", "hide": "removed", "pick": "recommended", "unpick": "no longer recommended",
                "clear": "shown again"}.get(do)
        if not done:
            return self.back("/parent/videos", "Choose what to do with the videos.", bad=True, **here)
        if do in ("pick", "unpick"):
            self.store.recommend(ids, do == "pick")
        elif do == "clear":
            self.store.clear_blocked(ids)
        else:
            self.store.set_state(ids, "ok" if do == "show" else "hidden")
        self.back("/parent/videos", f"{len(ids)} video{'s' if len(ids) > 1 else ''} {done}.", **here)

    def pause(self, form, field):
        paused = field("paused") == "1"
        self.store.save_settings(paused=paused, bonus_until=0, device_bonus={})
        self.back("/parent", "Videos are paused on every device." if paused else "Videos are open again.")

    def bonus(self, form, field):
        """Extra time for one device or all, also outside video hours and after the daily limit. 0 ends it."""
        minutes, now, device = min(pages.number(field("minutes")), 120), int(time.time()), field("device")
        if device:
            here = "/parent/device"
            known = next((d for d in self.devices() if d["device"] == device), None)
            if not known:
                return self.back("/parent/devices", "That device is not here any more.", bad=True)
            bonus = {k: v for k, v in self.settings["device_bonus"].items() if v > now and k != device}
            if minutes:
                bonus[device] = max(now, int(rules.extra_until(self.settings, device))) + minutes * 60
            self.store.save_settings(device_bonus=bonus)
            return self.back(here, f"{minutes} more minutes for {known['name']}." if minutes else "Its own extra time has ended.", of=device)
        if not minutes:
            self.store.save_settings(bonus_until=0, device_bonus={})
            return self.back("/parent", "Extra time has ended.")
        self.store.save_settings(paused=False, bonus_until=max(now, self.settings["bonus_until"]) + minutes * 60)
        if field("request"):
            self.store.close_request(pages.number(field("request")))
        self.back("/parent", f"{minutes} more minutes for every device.")

    @staticmethod
    def hours(field):
        """The two times of a form, or None if they make no sense."""
        hours = [field("start"), field("end")]
        return hours if all(re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", t) for t in hours) and hours[0] != hours[1] else None

    def save_time(self, form, field):
        hours = None
        if "limit" in form:
            hours = self.hours(field)
            if not hours:
                return self.back("/parent/time", "Choose two different times.", bad=True)
        self.store.save_settings(hours=hours, daily_limit=min(pages.number(field("daily_limit")), 1440))
        self.back("/parent/time", "Saved.")

    def device(self, form, field):
        device = field("device")
        known = next((d for d in self.devices() if d["device"] == device), None)
        if not known and device != "new":
            return self.back("/parent/devices", "That device is not here any more.", bad=True)
        names, lists = dict(self.settings["device_names"]), dict(self.settings["device_lists"])
        if field("do") == "forget":  # it falls back to what new devices see
            names.pop(device, None), lists.pop(device, None)
            self.store.save_settings(device_names=names, device_lists=lists)
            return self.back("/parent/devices", "Its name and its own rules are gone. It now has the rules for new devices.")
        if known:
            names[device] = " ".join(field("name").split())[:30]
        if field("which") in ("all", "some"):
            urls = {c["url"] for c in self.channels()}
            some = field("which") == "some"
            lists[device] = {"channels": [u for u in form.get("channel", []) if u in urls] if some else None,
                             "singles": not some or "singles" in form, "shorts": "shorts" in form,
                             "paused": "paused" in form, "words": self.word_list(field("words"))}
            if field("daily_limit"):  # empty: as in the house
                lists[device]["daily_limit"] = min(pages.number(field("daily_limit")), 1440)
            if field("hours") in ("always", "own"):
                lists[device]["hours"] = hours = self.hours(field) if field("hours") == "own" else None
                if field("hours") == "own" and not hours:
                    return self.back("/parent/device", "Choose two different times.", bad=True, of=device)
        self.store.save_settings(device_names={k: v for k, v in names.items() if v}, device_lists=lists)
        self.back("/parent/devices", "Saved.")

    def save_report(self, form, field):
        on = field("on") == "1"
        self.store.save_settings(report=on)
        if not on:
            self.store.forget_watched()
        self.back("/parent/report", "The watch report is on." if on else "The watch report is off and its history is deleted.")

    @staticmethod
    def word_list(text):
        return list(dict.fromkeys(w for line in text.replace(",", "\n").splitlines() if len(rules.plain(w := " ".join(line.split())[:40])) > 1))[:200]

    def words(self, form, field):
        words = self.word_list(field("words"))
        if field("do") != "save":
            with self.store.read() as db:
                rows = db.execute("SELECT id, title FROM videos WHERE state = 'ok' AND problem = 0 AND source != '' AND recommended = 0 AND cleared = 0").fetchall()
            found = {r["title"]: word for r in rows if (word := rules.blocked_word(r["title"], words))}
            return self.send(pages.parent_words(words, self.store.blocked(), found, f"These words would block {len(found)} videos. Nothing is saved yet."))
        self.store.save_settings(blocked_words=words)
        self.back("/parent/words", f"Saved. {len(self.store.blocked())} videos are blocked.")

    def cleanup(self, form, field):
        if field("do") == "now":
            count = self.store.clean_up()
            return self.back("/parent/cleanup", f"{count} video{'' if count == 1 else 's'} removed.")
        plan = {"views": min(pages.number(field("views")), 100), "days": min(pages.number(field("days")), 3650), "every": max(1, min(pages.number(field("every"), 1), 365))}
        if field("do") != "save":
            return self.send(pages.parent_cleanup(plan, self.settings["cleaned"], next_cleanup(self.settings), self.store.leaving(plan), "Nothing is saved or removed yet."))
        self.store.save_cleanup(plan)
        self.back("/parent/cleanup", "Saved." if plan["views"] or plan["days"] else "Saved. The clean-up is off.")

    def message(self, form, field):
        text, now = " ".join(field("text").split())[:100], int(time.time())
        self.store.save_settings(message={"id": now, "text": text, "until": now + 1800} if text else None)
        self.back("/parent", "Your message appears on every open page." if text else "The message is gone.")

    def request_done(self, form, field):
        self.store.close_request(pages.number(field("id")))
        self.back("/parent", "Request closed.")

    def note(self, form, field):
        self.store.set_note(field("id"), " ".join(field("note").split())[:100])
        self.back("/parent/videos", "Note saved.", show="picked")

    def save_settings(self, form, field):
        addresses = []
        for text in field("parent_ips").replace(",", " ").split():
            try:
                addresses.append(str(ipaddress.ip_address(text)))
            except ValueError:
                return self.back("/parent/settings", f"Not an IP address: {text[:40]}", bad=True)
        self.store.save_settings(parent_ips=addresses, strict="strict" in form, ranking="ranking" in form, review_new="review_new" in form)
        self.back("/parent/settings", "Settings saved.")

    def password(self, form, field):
        old, new = form.get("old", [""])[0], form.get("new", [""])[0]
        if not self.attempts.start(self.client):
            return self.back("/parent/settings", "Too many tries. Wait 5 minutes.", bad=True)
        if not self.store.check_password(old):
            return self.back("/parent/settings", "The current password is not right.", bad=True)
        self.attempts.succeeded(self.client)
        if len(new) < 6:
            return self.back("/parent/settings", "Use 6 or more characters.", bad=True)
        self.store.set_password(new)
        self.redirect("/parent")  # every device signs in again


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 128

    def handle_error(self, request, client_address):
        log.debug("Connection problem", exc_info=True)


def at_home(address):
    """Home networks and private ones such as Tailscale."""
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    return ip.is_private or ip in ipaddress.ip_network("100.64.0.0/10")


def make_server(store, port=PORT, address=""):
    if not store.settings()["device_secret"]:
        store.new_family_code()
    return Server((address, port), type("BoundHandler", (Handler,), {"store": store, "attempts": Attempts(), "guesses": Attempts(), "orders": {}}))


def run():
    server = make_server(Store(), address="127.0.0.1" if ONLINE else "")
    log.info("My Videos is at port %d", PORT)
    server.serve_forever()
