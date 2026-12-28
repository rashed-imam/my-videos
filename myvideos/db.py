"""Storage. One SQLite file shared by the web page, the crawler and the network filter."""
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from . import rules
from .tasks import period

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS channels (
    url TEXT PRIMARY KEY,
    name TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL DEFAULT '',
    max_items INTEGER NOT NULL DEFAULT 0,      -- 0 = every video
    complete INTEGER NOT NULL DEFAULT 0,       -- 1 once the whole channel was read
    next_check INTEGER NOT NULL DEFAULT 0,
    failures INTEGER NOT NULL DEFAULT 0,
    error TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS videos (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL DEFAULT '',
    channel TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT '',           -- channels.url, or '' when a parent added it
    short INTEGER NOT NULL DEFAULT 0,
    duration INTEGER NOT NULL DEFAULT 0,
    state TEXT NOT NULL DEFAULT 'ok' CHECK (state IN ('ok', 'pending', 'hidden')),
    problem INTEGER NOT NULL DEFAULT 0,        -- player error code; such videos are not shown
    seq INTEGER NOT NULL,                      -- higher = newer
    next_info INTEGER NOT NULL DEFAULT 0,      -- when to look up a missing title
    published INTEGER NOT NULL DEFAULT 0,      -- when it appeared on YouTube; 0 = not known yet
    next_details INTEGER NOT NULL DEFAULT 0,   -- when to look up a missing date or length
    recommended INTEGER NOT NULL DEFAULT 0,    -- when a parent recommended it; 0 = not recommended
    note TEXT NOT NULL DEFAULT '',             -- the parent's words beside a recommendation
    cleared INTEGER NOT NULL DEFAULT 0,        -- 1: shown although its title has a blocked word
    views INTEGER NOT NULL DEFAULT 0,          -- times watched to the end, counted only while the clean-up needs it
    kept INTEGER NOT NULL DEFAULT 0            -- 1: a parent brought it back, so its age no longer removes it
);
CREATE TABLE IF NOT EXISTS watched (
    day TEXT NOT NULL,
    device TEXT NOT NULL,                      -- network address
    video TEXT NOT NULL,                       -- '' unless parents turned the watch report on
    seconds INTEGER NOT NULL,
    last INTEGER NOT NULL,
    PRIMARY KEY (day, device, video)
);
CREATE TABLE IF NOT EXISTS requests (id INTEGER PRIMARY KEY, device TEXT NOT NULL, text TEXT NOT NULL, at INTEGER NOT NULL,
    coupon TEXT NOT NULL DEFAULT '');          -- set when a child says that a task is done
CREATE TABLE IF NOT EXISTS coupons (
    code TEXT PRIMARY KEY,
    task TEXT NOT NULL,
    minutes INTEGER NOT NULL,
    at INTEGER NOT NULL,
    used INTEGER NOT NULL DEFAULT 0,           -- when; 0 = still open
    device TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    skill TEXT NOT NULL,                       -- these three: see tasks.py
    how TEXT NOT NULL,
    repeat TEXT NOT NULL,
    amount INTEGER NOT NULL DEFAULT 0,         -- minutes of the timer
    minutes INTEGER NOT NULL DEFAULT 0,        -- extra video minutes it earns, besides a star
    device TEXT NOT NULL DEFAULT '',           -- '' = every device
    gone INTEGER NOT NULL DEFAULT 0            -- 1: removed; its stars stay
);
CREATE TABLE IF NOT EXISTS done (
    id INTEGER PRIMARY KEY,
    task INTEGER NOT NULL,
    device TEXT NOT NULL,
    period TEXT NOT NULL,                      -- the day or week it counts for
    state TEXT NOT NULL CHECK (state IN ('started', 'sent', 'done', 'again')),
    at INTEGER NOT NULL,                       -- when this state began
    answer TEXT NOT NULL DEFAULT '',           -- the child's words
    note TEXT NOT NULL DEFAULT '',             -- the parent's words
    minutes INTEGER NOT NULL DEFAULT 0,        -- earned and not used yet
    UNIQUE (task, device, period)
);
CREATE TABLE IF NOT EXISTS subs (device TEXT NOT NULL, channel TEXT NOT NULL, at INTEGER NOT NULL, PRIMARY KEY (device, channel));
CREATE TABLE IF NOT EXISTS logos (name TEXT PRIMARY KEY, kind TEXT NOT NULL, picture BLOB NOT NULL);  -- channels.logo
CREATE INDEX IF NOT EXISTS videos_source ON videos (source);
CREATE INDEX IF NOT EXISTS videos_seq ON videos (seq);
"""

NUMBER, TEXT = "INTEGER NOT NULL DEFAULT 0", "TEXT NOT NULL DEFAULT ''"
ADDED_LATER = {"videos": {"published": NUMBER, "next_details": NUMBER, "recommended": NUMBER, "note": TEXT, "cleared": NUMBER, "views": NUMBER, "kept": NUMBER,
                          "youtube_views": NUMBER, "about": "TEXT"},  # `about` starts the description, NULL: not asked yet; `views` are those of this family
               "channels": {"logo": TEXT, "counted": NUMBER}}  # the name of its picture, and when the views of all its videos were read
KEEP_DAYS = 30  # of the watch report
# What the clean-up removes. Recommended videos stay; age counts only for channel videos, not for a parent's own choices
LEAVING = """state = 'ok' AND problem = 0 AND recommended = 0 AND (:views > 0 AND views >= :views
             OR :days > 0 AND source != '' AND kept = 0 AND published > 0 AND published < :now - :days * 86400)"""

DEFAULTS = {
    "hours": None,          # ["16:00", "19:00"], or None for always
    "paused": False,        # parent switched videos off for now
    "strict": False,        # check embedded players too (devices need the certificate)
    "parent_ips": [],       # devices that are never filtered
    "ranking": True,        # each device sees what it likes first
    "review_new": False,    # new channel videos wait for approval
    "daily_limit": 0,       # minutes a day for each device; 0 = no limit
    "bonus_until": 0,       # extra time given by a parent
    "device_bonus": {},     # {address: until}, earned with coupons
    "reminders": {"five": "5 minutes left", "one": "1 minute left", "break": ""},  # empty = off
    "break_every": 30,      # minutes watched between two break reminders
    "clips": {},            # {reminder: {"id", "type"}}: a parent's own recording, kept in clips/
    "report": False,        # remember which videos were watched
    "device_names": {},     # {address: name}
    # Rules of one device: {address or "new": {"channels": [url] or None for all, "singles": bool, "shorts": bool,
    # "words": [never shown here], "paused": bool, and "hours" and "daily_limit" only where they differ from the house}}.
    # "new" holds for every device without its own entry
    "device_lists": {},
    "blocked_words": [],    # titles with these are not shown
    "cleanup": {"views": 0, "days": 0, "every": 1},  # remove after so many views or days (0 = off), and days between runs
    "cleaned": {"at": 0, "count": 0},  # the last clean-up
    "message": None,        # {"id", "text", "until"}, shown on every open page
    "family_code": None,    # devices outside the home network type it once
    "device_secret": None,  # signs the names of those devices; a new code replaces it, which signs them out
    "password": None,
    "secret": None,         # signs the parent's login cookie
}


@dataclass(frozen=True)
class Video:
    id: str
    title: str
    category: str
    channel: str
    short: bool
    duration: int
    published: int = 0
    recommended: int = 0
    note: str = ""
    source: str = ""
    views: int = 0  # on YouTube; 0 = not known
    logo: str = ""
    about: str = ""  # how its description starts: only for comparing, children never see it


def sees(rule, video):
    """Does a device with this entry of "device_lists" see the video?"""
    if video.short and not rule["shorts"]:
        return False
    if rule["channels"] is not None and not (video.source in rule["channels"] if video.source else rule["singles"]):
        return False
    return not rules.blocked_word(video.title, rule.get("words", ()))


class Store:
    def __init__(self, path=None):
        self.path = Path(path or Path(os.environ.get("MYVIDEOS_DATA", "data")) / "myvideos.db")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._library = (None, {}, {})
        self._lists, self._views = {}, {}  # device_lists, and the library as each entry leaves it
        self._checked = (None, {})  # blocked words, {title: the word in it}
        with self.read() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(SCHEMA)
            db.execute("INSERT OR IGNORE INTO settings VALUES ('revision', '0')")
            db.execute("BEGIN IMMEDIATE")  # the web page and the crawler may start together
            for table, columns in ADDED_LATER.items():
                existing = {r["name"] for r in db.execute(f"PRAGMA table_info({table})")}
                for column, kind in columns.items():
                    if column not in existing:
                        db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")
            db.execute("COMMIT")

    @contextmanager
    def read(self):
        db = sqlite3.connect(self.path, timeout=15, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA synchronous=NORMAL")
        try:
            yield db
        finally:
            db.close()

    @contextmanager
    def write(self):
        """A transaction. Raises the revision, which tells every process to reload."""
        with self.read() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                yield db
                db.execute("UPDATE settings SET value = value + 1 WHERE key = 'revision'")
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise

    def revision(self):
        with self.read() as db:
            return db.execute("SELECT value FROM settings WHERE key = 'revision'").fetchone()[0]

    # Settings ---------------------------------------------------------------

    def settings(self):
        with self.read() as db:
            saved = {r["key"]: json.loads(r["value"]) for r in db.execute("SELECT * FROM settings")}
        return {**DEFAULTS, **{k: v for k, v in saved.items() if k in DEFAULTS}}

    def save_settings(self, **values):
        unknown = values.keys() - DEFAULTS.keys()
        if unknown:
            raise KeyError(f"Unknown settings: {unknown}")
        with self.write() as db:
            db.executemany("INSERT OR REPLACE INTO settings VALUES (?, ?)",
                           [(k, json.dumps(v)) for k, v in values.items()])

    def set_password(self, password):
        salt = secrets.token_bytes(16)
        # A new secret also signs out every device
        self.save_settings(password=f"{salt.hex()}${_hash(password, salt)}", secret=secrets.token_hex(32))

    def new_family_code(self):
        """Every device outside the home network has to enter the new code."""
        self.save_settings(family_code=new_code(8), device_secret=secrets.token_hex(32))
        return self.settings()["family_code"]

    def check_password(self, password):
        saved = self.settings()["password"]
        if not saved:
            return False
        salt, digest = saved.split("$")
        return hmac.compare_digest(_hash(password, bytes.fromhex(salt)), digest)

    # Videos -----------------------------------------------------------------

    def library(self):
        """{id: Video} of everything children may watch, in the order it is shown.

        Channels take turns, so the newest video of each comes first."""
        with self._lock:
            revision = self.revision()
            if revision != self._library[0]:
                with self.read() as db:
                    rows = db.execute("""
                        SELECT v.id, v.title, COALESCE(c.category, v.category) AS category, v.channel, v.short, v.duration,
                               v.published, v.recommended, v.note, v.cleared, v.source, v.youtube_views, COALESCE(v.about, '') AS about, COALESCE(c.logo, '') AS logo
                        FROM videos v LEFT JOIN channels c ON c.url = v.source
                        WHERE v.state = 'ok' AND v.problem = 0
                        ORDER BY ROW_NUMBER() OVER (PARTITION BY v.source, v.short ORDER BY v.seq DESC), v.seq DESC""").fetchall()
                    # A parent's own choices are always shown: single videos they added, recommended or cleared
                    settings = self.settings()
                    words, self._lists, self._views = settings["blocked_words"], settings["device_lists"], {}
                    # Comparing words is slow and titles rarely change, so only new titles are checked
                    known = self._checked[1] if words == self._checked[0] else {}
                    titles = {r["title"] for r in rows if r["source"]} if words else ()
                    self._checked = (words, {t: known[t] if t in known else rules.blocked_word(t, words) for t in titles})
                    blocked = {r["id"]: word for r in rows if words and r["source"] and not r["recommended"] and not r["cleared"]
                               and (word := self._checked[1][r["title"]])}
                    self._library = (revision, {
                        r["id"]: Video(r["id"], r["title"] or "Video", r["category"], r["channel"], bool(r["short"]), r["duration"],
                                       r["published"], r["recommended"], r["note"], r["source"], r["youtube_views"], r["logo"], r["about"])
                        for r in rows if r["id"] not in blocked}, blocked)
            return self._library[1]

    def library_for(self, device):
        """The part of the library that this device sees."""
        self.library()
        return self.view(device)

    def view(self, device):
        """The same as last loaded, for the network filter, which asks very often."""
        with self._lock:
            everything = self._library[1]
            name = device.removeprefix("::ffff:")
            name = name if name in self._lists else "new"
            if name not in self._lists:
                return everything
            if name not in self._views:
                self._views[name] = {i: v for i, v in everything.items() if sees(self._lists[name], v)}
            return self._views[name]

    def blocked(self):
        """{id: word} of videos kept away because of a word in the title."""
        self.library()
        return self._library[2]

    def add_video(self, vid, short=False, title="", category="", channel="", recommend=False):
        """A parent's own choice: always shown, even if it was hidden before."""
        with self.write() as db:
            db.execute("""
                INSERT INTO videos (id, title, category, channel, short, seq, recommended) VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (id) DO UPDATE SET state = 'ok', source = '', problem = 0, views = 0, category = excluded.category,
                    title = CASE excluded.title WHEN '' THEN title ELSE excluded.title END,
                    recommended = MAX(recommended, excluded.recommended)""",
                       (vid, title, category, channel, short, next_seq(db), int(time.time()) if recommend else 0))

    def known(self):
        """Every channel address and video id, removed videos too."""
        with self.read() as db:
            return {r[0] for r in db.execute("SELECT url FROM channels UNION ALL SELECT id FROM videos")}

    def set_state(self, ids, state):
        """Hidden videos are remembered, so the crawler never adds them again."""
        with self.write() as db:
            # One that is allowed again starts anew, or the next clean-up would remove it at once
            db.executemany("""UPDATE videos SET state = :state, problem = 0, views = CASE :state WHEN 'ok' THEN 0 ELSE views END,
                              kept = CASE WHEN :state = 'ok' AND state = 'hidden' THEN 1 ELSE kept END WHERE id = :id""",
                           [{"state": state, "id": i} for i in ids])

    def recommend(self, ids, on=True):
        with self.write() as db:
            db.executemany("UPDATE videos SET recommended = ?, note = '' WHERE id = ?", [(int(time.time()) if on else 0, i) for i in ids])

    def set_note(self, vid, note):
        with self.write() as db:
            db.execute("UPDATE videos SET note = ? WHERE id = ? AND recommended > 0", (note, vid))

    def clear_blocked(self, ids):
        with self.write() as db:
            db.executemany("UPDATE videos SET cleared = 1 WHERE id = ?", [(i,) for i in ids])

    def report_problem(self, vid, code):
        with self.write() as db:
            db.execute("UPDATE videos SET problem = ? WHERE id = ? AND state = 'ok'", (code, vid))

    # Clean-up: hides videos, because the crawler would add a deleted one again ---

    def leaving(self, plan):
        """Videos that a clean-up with these rules would remove now."""
        with self.read() as db:
            return db.execute(f"SELECT id, title FROM videos WHERE {LEAVING} ORDER BY seq DESC", {**plan, "now": int(time.time())}).fetchall()

    def save_cleanup(self, plan):
        with self.write() as db:
            saved = db.execute("SELECT value FROM settings WHERE key = 'cleanup'").fetchone()
            before = json.loads(saved[0]) if saved else DEFAULTS["cleanup"]
            db.execute("INSERT OR REPLACE INTO settings VALUES ('cleanup', ?)", (json.dumps(plan),))
            if not (before["views"] or before["days"]):  # just turned on: the first run is a full day or week away
                db.execute("INSERT OR REPLACE INTO settings VALUES ('cleaned', ?)", (json.dumps({"at": int(time.time()), "count": 0}),))
            if not plan["views"]:
                db.execute("UPDATE videos SET views = 0 WHERE views > 0")

    def clean_up(self):
        """Returns how many videos were removed."""
        plan, now = self.settings()["cleanup"], int(time.time())
        with self.write() as db:
            count = db.execute(f"UPDATE videos SET state = 'hidden' WHERE {LEAVING}", {**plan, "now": now}).rowcount
            db.execute("INSERT OR REPLACE INTO settings VALUES ('cleaned', ?)", (json.dumps({"at": now, "count": count}),))
        return count

    # Watching and requests: written without raising the revision, as the library stays the same ---

    def add_time(self, device, vid, seconds):
        now = time.time()
        with self.read() as db:
            db.execute("""INSERT INTO watched VALUES (?, ?, ?, ?, ?) ON CONFLICT (day, device, video)
                          DO UPDATE SET seconds = seconds + excluded.seconds, last = excluded.last""", (day(now), device, vid, seconds, int(now)))
            db.execute("DELETE FROM watched WHERE day < ?", (day(now - KEEP_DAYS * 86400),))

    def add_view(self, vid):
        with self.read() as db:
            db.execute("UPDATE videos SET views = views + 1 WHERE id = ?", (vid,))

    def has_video(self, vid):
        """Also true for one that was removed while a child has it open."""
        with self.read() as db:
            return db.execute("SELECT 1 FROM videos WHERE id = ?", (vid,)).fetchone() is not None

    def seen(self, device):
        """Lets parents find a device before it has watched anything."""
        with self.read() as db:
            db.execute("INSERT OR IGNORE INTO watched VALUES (?, ?, '', 0, 0)", (day(), device))

    def used_today(self, device):
        with self.read() as db:
            return db.execute("SELECT COALESCE(SUM(seconds), 0) FROM watched WHERE day = ? AND device = ?", (day(), device)).fetchone()[0]

    def forget_watched(self):
        """Keep only today's total for each device, which the daily limit needs."""
        with self.write() as db:
            totals = db.execute("SELECT day, device, '', SUM(seconds), MAX(last) FROM watched WHERE day = ? GROUP BY device", (day(),)).fetchall()
            db.execute("DELETE FROM watched")
            db.executemany("INSERT INTO watched VALUES (?, ?, ?, ?, ?)", [tuple(r) for r in totals])

    def ask(self, device, text, coupon=""):
        """A child's request. False when too many are waiting."""
        with self.read() as db:
            mine, total, same = db.execute("SELECT COALESCE(SUM(device = ?), 0), COUNT(*), COALESCE(SUM(text = ?), 0) FROM requests", (device, text)).fetchone()
            if not same and mine < 5 and total < 50:
                db.execute("INSERT INTO requests (device, text, at, coupon) VALUES (?, ?, ?, ?)", (device, text, int(time.time()), coupon))
            return bool(same) or (mine < 5 and total < 50)

    def requests(self):
        with self.read() as db:
            return db.execute("SELECT * FROM requests ORDER BY id DESC").fetchall()

    def close_request(self, number):
        with self.read() as db:
            db.execute("DELETE FROM requests WHERE id = ?", (number,))

    def subscriptions(self, device):
        """Channel addresses, the newest subscription first. Some may be gone or not allowed on this device any more."""
        with self.read() as db:
            return [r[0] for r in db.execute("SELECT channel FROM subs WHERE device = ? ORDER BY at DESC, rowid DESC", (device,))]

    def subscribe(self, device, channel, on=True):
        with self.read() as db:
            if on:
                db.execute("INSERT OR IGNORE INTO subs VALUES (?, ?, ?)", (device, channel, int(time.time())))
            else:
                db.execute("DELETE FROM subs WHERE device = ? AND channel = ?", (device, channel))

    # Coupons: a child does a task and earns time on one device ---

    def add_coupon(self, task, minutes):
        code = new_code(6)
        with self.read() as db:
            db.execute("INSERT INTO coupons (code, task, minutes, at) VALUES (?, ?, ?, ?)", (code, task, minutes, int(time.time())))
        return code

    def coupons(self, used=False):
        with self.read() as db:
            return db.execute(f"SELECT * FROM coupons WHERE used {'>' if used else '='} 0 ORDER BY used DESC, at DESC LIMIT 50").fetchall()

    def remove_coupon(self, code):
        with self.read() as db:
            db.execute("DELETE FROM coupons WHERE code = ?", (code,))
            db.execute("DELETE FROM requests WHERE coupon = ?", (code,))

    def redeem(self, code, device):
        """Minutes earned, or 0. A code works once, even when two devices send it together."""
        now = int(time.time())
        with self.write() as db:
            row = db.execute("UPDATE coupons SET used = ?, device = ? WHERE code = ? AND used = 0 RETURNING minutes", (now, device, code)).fetchone()
            if not row:
                return 0
            db.execute("DELETE FROM requests WHERE coupon = ?", (code,))
            self._extra(db, device, row["minutes"])
            return row["minutes"]

    @staticmethod
    def _extra_start(db, device):
        """(when new extra time for a device would begin, the extra time that devices have now)"""
        now = int(time.time())
        saved = db.execute("SELECT value FROM settings WHERE key = 'device_bonus'").fetchone()
        bonus = {k: v for k, v in (json.loads(saved[0]) if saved else {}).items() if v > now}
        everyone = db.execute("SELECT value FROM settings WHERE key = 'bonus_until'").fetchone()
        return max(now, bonus.get(device, 0), json.loads(everyone[0]) if everyone else 0), bonus

    def _extra(self, db, device, minutes):
        """Extra time for one device, after any it still has."""
        start, bonus = self._extra_start(db, device)
        bonus[device] = start + minutes * 60
        db.execute("INSERT OR REPLACE INTO settings VALUES ('device_bonus', ?)", (json.dumps(bonus),))

    # Tasks: a parent sets them, a child does them, a parent confirms ---

    def add_tasks(self, rows):
        """rows: (title, skill, how, amount, minutes, repeat, device). One that is already there is not added twice."""
        with self.read() as db:
            for row in rows:
                if not db.execute("SELECT 1 FROM tasks WHERE gone = 0 AND title = ? AND device = ?", (row[0], row[6])).fetchone():
                    db.execute("INSERT INTO tasks (title, skill, how, amount, minutes, repeat, device) VALUES (?, ?, ?, ?, ?, ?, ?)", row)

    def remove_task(self, number):
        with self.read() as db:
            db.execute("UPDATE tasks SET gone = 1 WHERE id = ?", (number,))
            db.execute("DELETE FROM done WHERE task = ? AND state != 'done'", (number,))

    def tasks(self, device=None):
        """All tasks, or those of one device with how far it is in this day or week."""
        with self.read() as db:
            if device is None:
                return db.execute("SELECT * FROM tasks WHERE gone = 0 ORDER BY device, id").fetchall()
            return db.execute("""SELECT t.*, d.state, d.at, d.answer, d.note FROM tasks t LEFT JOIN done d ON d.task = t.id AND d.device = :device
                                 AND d.period = CASE t.repeat WHEN 'daily' THEN :day WHEN 'weekly' THEN :week ELSE '' END
                                 WHERE t.gone = 0 AND t.device IN ('', :device) ORDER BY t.id""",
                              {"device": device, "day": period("daily"), "week": period("weekly")}).fetchall()

    def move_task(self, number, device, state, answer=""):
        """The child starts the timer or says that it is done. False when that is not possible now."""
        now = int(time.time())
        task = next((t for t in self.tasks(device) if t["id"] == number), None)
        if not task or task["state"] in ("sent", "done"):
            return False
        if state == "sent" and (task["how"] == "tell" and not answer
                                or task["how"] == "timer" and (task["state"] != "started" or now - task["at"] < task["amount"] * 60)):
            return False
        if state == "started" and task["state"] == "started":
            return True  # a second tap does not start the timer again
        with self.read() as db:
            db.execute("""INSERT INTO done (task, device, period, state, at, answer) VALUES (?, ?, ?, ?, ?, ?)
                          ON CONFLICT (task, device, period) DO UPDATE SET state = excluded.state, at = excluded.at, answer = excluded.answer
                          WHERE state IN ('started', 'again')""", (number, device, period(task["repeat"]), state, now, answer))
        return True

    def sent_tasks(self):
        """What waits for a parent."""
        with self.read() as db:
            return db.execute("SELECT d.*, t.title, t.skill, t.minutes AS worth FROM done d JOIN tasks t ON t.id = d.task WHERE d.state = 'sent' ORDER BY d.at DESC").fetchall()

    def judge_task(self, number, good, note):
        with self.read() as db:
            return db.execute("""UPDATE done SET state = ?, at = ?, note = ?, minutes = CASE WHEN ? THEN (SELECT minutes FROM tasks WHERE id = task) ELSE 0 END
                                 WHERE id = ? AND state = 'sent'""", ("done" if good else "again", int(time.time()), note, good, number)).rowcount == 1

    def praise(self, device):
        """The parent's newest answer of the last day, or None."""
        with self.read() as db:
            return db.execute("""SELECT d.*, t.title FROM done d JOIN tasks t ON t.id = d.task WHERE d.device = ? AND d.state IN ('done', 'again') AND d.at > ?
                                 ORDER BY d.at DESC, d.id DESC LIMIT 1""", (device, int(time.time()) - 86400)).fetchone()

    def stars(self, since=0):
        """{device: {skill: tasks done}}"""
        found = {}
        with self.read() as db:
            for r in db.execute("SELECT d.device, t.skill, COUNT(*) AS n FROM done d JOIN tasks t ON t.id = d.task WHERE d.state = 'done' AND d.at >= ? GROUP BY 1, 2", (since,)):
                found.setdefault(r["device"], {})[r["skill"]] = r["n"]
        return found

    def earned(self, device):
        """Minutes that were earned with tasks and not used yet."""
        with self.read() as db:
            return db.execute("SELECT COALESCE(SUM(minutes), 0) FROM done WHERE device = ? AND state = 'done'", (device,)).fetchone()[0]

    def use_earned(self, device, closing=None):
        """Starts the earned minutes that fit before closing time (None = no closing time); the others stay for later."""
        with self.write() as db:
            room = 10 ** 6 if closing is None else max(0, int(closing - self._extra_start(db, device)[0]) // 60)
            used = 0
            for row in db.execute("SELECT id, minutes FROM done WHERE device = ? AND state = 'done' AND minutes > 0 ORDER BY id", (device,)).fetchall():
                part = min(row["minutes"], room - used)
                db.execute("UPDATE done SET minutes = minutes - ? WHERE id = ?", (part, row["id"]))
                used += part
            if used:
                self._extra(db, device, used)
            return used

    # Channels ---------------------------------------------------------------

    def save_channel(self, url, category="", max_items=0):
        with self.write() as db:
            db.execute("""
                INSERT INTO channels (url, category, max_items) VALUES (?, ?, ?)
                ON CONFLICT (url) DO UPDATE SET category = excluded.category, next_check = 0, failures = 0,
                    complete = CASE WHEN max_items = excluded.max_items THEN complete ELSE 0 END,
                    max_items = excluded.max_items""", (url, category, max_items))

    def set_category(self, urls, category):
        with self.write() as db:
            db.executemany("UPDATE channels SET category = ? WHERE url = ?", [(category, url) for url in urls])

    def remove_channels(self, urls):
        with self.write() as db:
            db.executemany("DELETE FROM channels WHERE url = ?", [(url,) for url in urls])
            db.executemany("DELETE FROM videos WHERE source = ?", [(url,) for url in urls])
            db.executemany("DELETE FROM subs WHERE channel = ?", [(url,) for url in urls])
            db.execute("DELETE FROM logos WHERE name NOT IN (SELECT logo FROM channels)")

    def logo(self, name):
        """(type, picture) or None"""
        with self.read() as db:
            return db.execute("SELECT kind, picture FROM logos WHERE name = ?", (name,)).fetchone()

    def backup(self):
        """Keep one safe copy; replaced in a single step."""
        target, temp = self.path.with_suffix(".backup.db"), self.path.with_suffix(".tmp")
        temp.unlink(missing_ok=True)
        with self.read() as db:
            db.execute("VACUUM INTO ?", (str(temp),))
        os.replace(temp, target)


def next_cleanup(settings):
    """When the next clean-up is due, or None when it is off."""
    plan = settings["cleanup"]
    return settings["cleaned"]["at"] + plan["every"] * 86400 if plan["views"] or plan["days"] else None


def day(when=None):
    return time.strftime("%Y-%m-%d", time.localtime(when))


def new_code(length):
    return "".join(secrets.choice("ABCDEFGHJKMNPQRSTUVWXYZ23456789") for _ in range(length))  # nothing that looks alike


def next_seq(db):
    return db.execute("SELECT COALESCE(MAX(seq), 0) + 1 FROM videos").fetchone()[0]


def _hash(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1).hex()
