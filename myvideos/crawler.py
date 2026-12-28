"""Background service: reads allowed channels, adds new videos and looks up missing titles, dates and lengths."""
import hashlib
import logging
import time

from . import youtube
from .db import Store, next_cleanup, next_seq

log = logging.getLogger("crawler")
CHECK_EVERY = 3600
COUNT_EVERY = 30 * 86400  # how often the views of a whole channel are read again
RECENT = 50  # how many of the newest entries a routine check looks at
MAX_WAIT = 6 * 3600
PAUSE = 10  # seconds between two channels, also when a parent adds a long list
DETAILS_EVERY = 20  # seconds between single lookups; faster ones make YouTube block this address


def check_channel(store, channel, list_tab=youtube.list_tab, read_logo=youtube.read_logo):
    """Read one channel and store what is new. Returns how many videos were added."""
    url, limit = channel["url"], channel["max_items"]
    found, name, error, logo = [], channel["name"], "", ""
    count_all = channel["counted"] < time.time() - COUNT_EVERY
    for tab in ("videos", "shorts"):
        try:
            some = channel["complete"] and not (count_all and tab == "videos")  # the list of Shorts has no views
            entries = list_tab(url, tab, min(limit or RECENT, RECENT) if some else limit)
            if some and len(entries) >= RECENT and not _any_known(store, entries):
                entries = list_tab(url, tab, limit)  # away for long: read everything again
        except youtube.YouTubeError as e:
            error = str(e)
            continue
        for e in entries:
            name = e.get("playlist_channel") or e.get("playlist_uploader") or name
            logo = e.get("logo") or logo
            if youtube.watchable(e):
                found.append((e["id"], e.get("title") or "", tab == "shorts", int(e.get("duration") or 0), int(e.get("timestamp") or 0), int(e.get("view_count") or 0)))
    if not found and not error and not channel["complete"]:
        error = "No videos found. Check that the channel link is right."

    picture = None
    logo_name = hashlib.sha256(logo.encode()).hexdigest()[:16] if logo else channel["logo"]
    if logo_name != channel["logo"]:
        try:
            picture = read_logo(logo)
        except OSError as e:  # the first letter of the name stands in for it
            log.warning("%s: no logo (%s)", name or url, e)

    now = int(time.time())
    with store.write() as db:
        row = db.execute("SELECT * FROM channels WHERE url = ?", (url,)).fetchone()
        if not row:
            return 0  # removed by a parent while we were reading
        review = db.execute("SELECT value FROM settings WHERE key = 'review_new'").fetchone()
        state = "pending" if channel["complete"] and review and review[0] == "true" else "ok"
        seq, before = next_seq(db), db.total_changes
        # Oldest first, so the newest video gets the highest number
        db.executemany("""INSERT OR IGNORE INTO videos (id, title, short, duration, published, youtube_views, channel, source, state, seq)
                          VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                       [(*v, name, url, state, seq + n) for n, v in enumerate(reversed(found))])
        added = db.total_changes - before
        # Videos stored before version 2.1 have no date yet
        db.executemany("UPDATE videos SET published = ? WHERE id = ? AND published = 0", [(v[4], v[0]) for v in found if v[4]])
        db.executemany("UPDATE videos SET youtube_views = ? WHERE id = ?", [(v[5], v[0]) for v in found if v[5]])
        if picture:
            db.execute("INSERT OR REPLACE INTO logos VALUES (?, ?, ?)", (logo_name, *picture))
            db.execute("UPDATE channels SET logo = ? WHERE url = ?", (logo_name, url))
            db.execute("DELETE FROM logos WHERE name NOT IN (SELECT logo FROM channels)")
        if count_all and not error:
            db.execute("UPDATE channels SET counted = ? WHERE url = ?", (now, url))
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
    """Look up the date, length, views and description of one video that lacks them: recommended ones first, those that only lack a description last.

    None: YouTube refused."""
    now = int(time.time())
    with store.read() as db:
        row = db.execute("""SELECT id, published = 0 OR duration = 0 OR youtube_views = 0 AS missing FROM videos WHERE state = 'ok' AND problem = 0 AND (published = 0 OR duration = 0 OR youtube_views = 0 OR about IS NULL)
                            AND next_details <= ? ORDER BY recommended DESC, (published = 0 OR duration = 0) DESC, youtube_views = 0 DESC, seq DESC LIMIT 1""", (now,)).fetchone()
    if not row:
        return False
    length, published, views, about, refused = 0, 0, 0, None, False
    try:
        length, published, views, about = details(row["id"])
    except youtube.YouTubeError as e:  # says nothing about whether children can play it, so it stays visible
        log.warning("%s: no date or length yet (%s)", row["id"], e)
        refused = True
    # A description alone can wait until the list is loaded anew for another reason. YouTube sometimes leaves the date out: ask again tomorrow
    with store.write() if row["missing"] else store.read() as db:
        db.execute("""UPDATE videos SET duration = CASE duration WHEN 0 THEN ? ELSE duration END,
                      published = CASE published WHEN 0 THEN ? ELSE published END,
                      youtube_views = MAX(youtube_views, ?), about = COALESCE(?, about), next_details = ? WHERE id = ?""",
                   (length, published, views, about, now + 86400, row["id"]))
    return None if refused else True


def clean_when_due(store):
    due = next_cleanup(store.settings())
    if due is not None and due <= time.time():
        log.info("Clean-up: %d videos removed", store.clean_up())


def run():
    store, backed_up, next_lookup, refused = Store(), 0.0, 0.0, 0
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
            if time.time() > next_lookup:
                refused = refused + 1 if fill_details(store) is None else 0
                # Several in a row: YouTube has had enough of this server, and the channels need it more
                next_lookup = time.time() + (3600 if refused >= 3 else DETAILS_EVERY)
            if time.time() - backed_up > 86400:
                store.backup()
                backed_up = time.time()
        except Exception:  # keep serving; the next round tries again
            log.exception("Unexpected problem")
            time.sleep(30)
        time.sleep(3)
