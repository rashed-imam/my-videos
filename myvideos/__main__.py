"""Command line: python -m myvideos web | crawler | set-password | family-code [new] | import FOLDER"""
import getpass
import json
import logging
import sys
from pathlib import Path

from .db import Store, next_seq
from .youtube import parse_link


def set_password():
    if sys.stdin.isatty():
        password = getpass.getpass("New parent password (6 or more characters): ")
        if password != getpass.getpass("Type it again: "):
            sys.exit("The passwords are different.")
    else:
        password = sys.stdin.readline().rstrip("\n")
    if len(password) < 6:
        sys.exit("Use 6 or more characters.")
    Store().set_password(password)
    print("Password saved.")


def import_files(folder):
    """Bring in videos.txt, channels.txt and crawler_state.json from version 1."""
    store, folder = Store(), Path(folder)
    videos, channels = [], {}

    def rows(name):
        path = folder / name
        for line in path.read_text(encoding="utf-8").splitlines() if path.exists() else []:
            if line.strip() and not line.lstrip().startswith("#"):
                parts = [x.strip() for x in line.split("|")] + [""] * 3
                if link := parse_link(parts[0]):
                    yield link, parts

    for link, (_, category, limit, *_) in rows("channels.txt"):
        if link.kind == "channel":
            channels[link.value] = (category, int(limit) if limit.isdigit() else 0)
    for link, (_, title, category, channel, *_) in rows("videos.txt"):
        if link.kind == "video" and not channel:  # the crawler finds the others again
            videos.append((link.value, title, category, link.short))
    state = folder / "crawler_state.json"
    listed = {link.value for link, _ in rows("videos.txt")}
    hidden = {}
    if state.exists():
        for url, data in json.loads(state.read_text(encoding="utf-8")).items():
            link = parse_link(url)
            if link and link.value in channels:
                hidden.update({i: link.value for i in data["ids"] if i not in listed})
    with store.write() as db:
        for url, (category, limit) in channels.items():
            db.execute("INSERT OR IGNORE INTO channels (url, category, max_items) VALUES (?, ?, ?)", (url, category, limit))
        seq = next_seq(db)
        for n, (vid, title, category, short) in enumerate(reversed(videos)):
            db.execute("INSERT OR IGNORE INTO videos (id, title, category, short, seq) VALUES (?, ?, ?, ?, ?)",
                       (vid, title, category, short, seq + n))
        for vid, url in hidden.items():  # lines the parent deleted stay deleted
            db.execute("INSERT OR IGNORE INTO videos (id, title, source, state, seq) VALUES (?, 'Removed video', ?, 'hidden', 0)", (vid, url))
    print(f"Imported {len(videos)} videos and {len(channels)} channels.")


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    match sys.argv[1:]:
        case ["web"]:
            from .web import run
            run()
        case ["crawler"]:
            from .crawler import run
            run()
        case ["set-password"]:
            set_password()
        case ["has-password"]:
            sys.exit(0 if Store().settings()["password"] else 1)
        case ["family-code", *new]:
            store = Store()
            print(store.new_family_code() if new or not store.settings()["device_secret"] else store.settings()["family_code"])
        case ["import", folder]:
            import_files(folder)
        case _:
            sys.exit(__doc__)


if __name__ == "__main__":
    main()
