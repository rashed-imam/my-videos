"""Background service: reads allowed channels, adds new videos and looks up missing titles, dates and lengths."""
import logging
import time

from . import youtube
from .db import Store, next_cleanup, next_seq

log = logging.getLogger("crawler")
CHECK_EVERY = 3600
RECENT = 50  # how many of the newest entries a routine check looks at
MAX_WAIT = 6 * 3600
PAUSE = 10  # seconds between two channels, also when a parent adds a long list
DETAILS_EVERY = 20  # seconds between single lookups; faster ones make YouTube block this address


def check_channel(store, channel, list_tab=youtube.list_tab):
    """Read one channel and store what is new. Returns how many videos were added."""
    url, limit = channel["url"], channel["max_items"]
    found, name, error = [], channel["name"], ""
    for tab in ("videos", "shorts"):
        try:
            entries = list_tab(url, tab, min(limit or RECENT, RECENT) if channel["complete"] else limit)
            if channel["complete"] and len(entries) >= RECENT and not _any_known(store, entries):
                entries = list_tab(url, tab, limit)  # away for long: read everything again
        except youtube.YouTubeError as e:
            error = str(e)
            continue
        for e in entries:
            name = e.get("playlist_channel") or e.get("playlist_uploader") or name
            if youtube.watchable(e):
                found.append((e["id"], e.get("title") or "", tab == "shorts", int(e.get("duration") or 0), int(e.get("timestamp") or 0)))
    if not found and not error and not channel["complete"]:
        error = "No videos found. Check that the channel link is right."

    now = int(time.time())
    with store.write() as db:
        row = db.execute("SELECT * FROM channels WHERE url = ?", (url,)).fetchone()
        if not row:
            return 0  # removed by a parent while we were reading
        review = db.execute("SELECT value FROM settings WHERE key = 'review_new'").fetchone()
        state = "pending" if channel["complete"] and review and review[0] == "true" else "ok"
        seq, before = next_seq(db), db.total_changes
        # Oldest first, so the newest video gets the highest number
        db.executemany("""INSERT OR IGNORE INTO videos (id, title, short, duration, published, channel, source, state, seq)
                          VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                       [(*v, name, url, state, seq + n) for n, v in enumerate(reversed(found))])
        added = db.total_changes - before
        # Videos stored before version 2.1 have no date yet
        db.executemany("UPDATE videos SET published = ? WHERE id = ? AND published = 0", [(v[4], v[0]) for v in found if v[4]])
        failures = row["failures"] + 1 if error else 0
        wait = min(300 * 2 ** (failures - 1), MAX_WAIT) if error else CHECK_EVERY
        db.execute("UPDATE channels SET name = ?, error = ?, failures = ?, next_check = ?, complete = ? WHERE url = ?",
                   (name, error, failures, now + wait,
                    # A limit changed meanwhile asks for another full read
                    int(row["max_items"] == limit and (channel["complete"] or not error)), url))
    log.info("%s: %d new%s", name or url, added, f" ({error})" if error else "")
    return added


def _any_known(store, entries):
    ids = [e["id"] for e in entries if e.get("id")][:RECENT]
    with store.read() as db:
        marks = ",".join("?" * len(ids))
        return db.execute(f"SELECT 1 FROM videos WHERE id IN ({marks}) LIMIT 1", ids).fetchone() is not None


def fill_titles(store, video_info=youtube.video_info):
    """Look up videos a parent added by link alone."""
    now = int(time.time())
    with store.read() as db:
        waiting = [r["id"] for r in db.execute(
            "SELECT id FROM videos WHERE title = '' AND state = 'ok' AND problem = 0 AND next_info <= ? LIMIT 20", (now,))]
    for vid in waiting:
        try:
            title, channel = video_info(vid)
        except youtube.YouTubeError as e:
            log.warning("%s: %s", vid, e)
            store.report_problem(vid, 150)
        except OSError as e:
            log.warning("%s: will retry (%s)", vid, e)
            with store.write() as db:
                db.execute("UPDATE videos SET next_info = ? WHERE id = ?", (now + 300, vid))
        else:
            with store.write() as db:
                db.execute("UPDATE videos SET title = ?, channel = ? WHERE id = ?", (title, channel, vid))


def fill_details(store, details=youtube.details):
    """Look up the date and length of one video that lacks them, recommended ones first."""
    now = int(time.time())
    with store.read() as db:
        row = db.execute("""SELECT id FROM videos WHERE state = 'ok' AND problem = 0 AND (published = 0 OR duration = 0)
                            AND next_details <= ? ORDER BY recommended DESC, seq DESC LIMIT 1""", (now,)).fetchone()
    if not row:
        return False
    length = published = 0
    try:
        length, published = details(row["id"])
    except youtube.YouTubeError as e:  # says nothing about whether children can play it, so it stays visible
        log.warning("%s: no date or length yet (%s)", row["id"], e)
    with store.write() as db:  # YouTube sometimes leaves the date out: ask again tomorrow
        db.execute("""UPDATE videos SET duration = CASE duration WHEN 0 THEN ? ELSE duration END,
                      published = CASE published WHEN 0 THEN ? ELSE published END, next_details = ? WHERE id = ?""",
                   (length, published, now + 86400, row["id"]))
    return True


def clean_when_due(store):
    due = next_cleanup(store.settings())
    if due is not None and due <= time.time():
        log.info("Clean-up: %d videos removed", store.clean_up())


def run():
    store, backed_up, looked_up = Store(), 0.0, 0.0
    log.info("Crawler started")
    while True:
        try:
            store.path.with_name("crawler.alive").touch()
            fill_titles(store)
            clean_when_due(store)
            with store.read() as db:
                due = db.execute("SELECT * FROM channels WHERE next_check <= ? ORDER BY next_check LIMIT 1",
                                 (int(time.time()),)).fetchone()
            if due:
                check_channel(store, due)
                time.sleep(PAUSE)
                continue
            if time.time() - looked_up > DETAILS_EVERY:
                fill_details(store)
                looked_up = time.time()
            if time.time() - backed_up > 86400:
                store.backup()
                backed_up = time.time()
        except Exception:  # keep serving; the next round tries again
            log.exception("Unexpected problem")
            time.sleep(30)
        time.sleep(3)
