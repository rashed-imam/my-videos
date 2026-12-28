"""Run with: python3 -m unittest discover tests"""
import contextlib
import http.client
import socket
from concurrent.futures import ThreadPoolExecutor
import json
import sqlite3
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta
from dataclasses import replace
from pathlib import Path
from unittest import mock
from urllib.parse import quote, urlencode

from myvideos import crawler, pages, ranking, rules, search, tasks, web, youtube
from myvideos.__main__ import import_files
from myvideos.db import DEFAULTS, Store, Video, next_cleanup

A, B, C = "aqz-KE-bpKQ", "jNQXAC9IVRw", "bbbbbbbbbbb"
CHANNEL = "https://www.youtube.com/@one"


def entry(vid, **more):
    return {"id": vid, "title": f"T {vid}", "duration": 65, "playlist_channel": "One", **more}


PARENT_PAGES = ("/parent", "/parent/add", "/parent/channels", "/parent/devices", "/parent/device?of=new", "/parent/videos", "/parent/videos?show=blocked", "/parent/videos?show=picked",
                "/parent/time", "/parent/rewards", "/parent/tasks", "/parent/report", "/parent/words", "/parent/cleanup", "/parent/settings")


class Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.store = Store(self.folder / "data" / "myvideos.db")

    def channel(self, url=CHANNEL):
        with self.store.read() as db:
            return db.execute("SELECT * FROM channels WHERE url = ?", (url,)).fetchone()


class LinkTest(unittest.TestCase):
    def test_links(self):
        video = lambda i, short=False: youtube.Link("video", i, short)
        channel = lambda path: youtube.Link("channel", "https://www.youtube.com/" + path)
        for text, expected in {
            f"https://www.youtube.com/watch?v={A}&t=5": video(A), f"youtu.be/{A}?si=x": video(A), A: video(A),
            f"https://m.youtube.com/watch?app=x&v={A}": video(A), f"https://youtube.com/shorts/{A}?feature=share": video(A, True),
            f"https://www.youtube.com/live/{A}": video(A), "@SomeOne": channel("@someone"),
            "https://www.youtube.com/@SomeOne/videos": channel("@someone"), "youtube.com/channel/UCabc": channel("channel/UCabc"),
            "https://www.youtube.com/@%E0%A6%95": channel("@\u0995"), "https://evil.com/watch?v=" + A: None, "": None, "hello there": None,
            "https://www.youtube.com/": None, "https://www.youtube.com/watch?v=short": None, "https://www.youtube.com/playlist?list=PL1": None,
            "http://[bad": None, "https://youtube.com.evil.com/watch?v=" + A: None,
        }.items():
            self.assertEqual(youtube.parse_link(text), expected, text)


    def test_lists(self):
        def read(text):
            found, wrong = youtube.read_list(text)
            return [(x.value.removeprefix("https://www.youtube.com/"), category, limit) for x, category, limit in found], wrong
        self.assertEqual(read("\ufeff# mine\r\n@one\r\n\r\n@Two, Cartoons\n@three | Science  fun | 50\n@four;;7\nnonsense\n" + A),
                         ([("@one", "", None), ("@two", "Cartoons", None), ("@three", "Science fun", 50), ("@four", "", 7), (A, "", None)], ["nonsense"]))
        self.assertEqual(read('Category,Limit,URL\n"Maths, easy",x,@one\nScience,20,youtube.com/@two\nshort'),
                         ([("@one", "Maths, easy", None), ("@two", "Science", 20)], ["short"]))
        # Google Takeout, with English names and in another language; the title has 11 letters, like a video id
        for names in ("Channel Id,Channel Url,Channel Title\n", ""):
            self.assertEqual(read(names + "UCabc,http://www.youtube.com/channel/UCabc,Programming"), ([("channel/UCabc", "", None)], []))
        self.assertEqual(read(""), ([], []))
        self.assertEqual(read('@one,"open quote')[0], [("@one", "open quote", None)])

    def test_github_addresses(self):
        raw = "https://raw.githubusercontent.com/me/lists/"
        for link, expected in {
            "https://github.com/me/lists/blob/main/a/my list.csv": raw + "main/a/my%20list.csv", "github.com/me/lists/raw/main/x.txt?raw=1": raw + "main/x.txt",
            raw + "main/x.txt?token=AB1": raw + "main/x.txt?token=AB1", "https://gist.github.com/me/123abc": "https://gist.githubusercontent.com/me/123abc/raw",
            "https://github.com/me/lists": None, "http://127.0.0.1/me/lists/blob/main/x": None, "https://github.com.evil.com/me/lists/blob/main/x": None,
            "https://github.com@evil.com/me/lists/blob/main/x": None, "https://raw.githubusercontent.com:81/a/b/c": None, "file:///etc/passwd": None, "http://[bad": None,
        }.items():
            self.assertEqual(youtube.github_address(link), expected, link)


class RulesTest(unittest.TestCase):
    def allowed(self, url, body="", client="192.168.0.9", now=None, **settings):
        host, _, rest = url.partition("/")
        return rules.may_request(host, "/" + rest, lambda: body, {**DEFAULTS, **settings}, client, {A}, now)

    def test_requests(self):
        y = "www.youtube.com/"
        for url in (f"{y}watch?v={A}", f"{y}embed/{A}?x=1", f"youtu.be/{A}?si=x", f"{y}s/player/x.js", "example.com/", "scontent.xx.fbcdn.net/a.jpg"):
            self.assertTrue(self.allowed(url), url)
        for url in (y, f"{y}watch?v={B}", f"{y}watch?v={A}&v={B}", f"{y}watch", f"{y}shorts/{B}", f"youtu.be/{B}", f"{y}results?search_query=x",
                    f"YOUTUBE.com./watch?v={B}", "video.xx.fbcdn.net/a", "video-sin6-1.xx.fbcdn.net/a", "video.fdac1-1.fna.fbcdn.net/a"):
            self.assertFalse(self.allowed(url), url)
            self.assertTrue(self.allowed(url, parent_ips=["192.168.0.9"]), url)

    def test_player_calls(self):
        url = "youtubei.googleapis.com/youtubei/v1/player"
        self.assertTrue(self.allowed(url, json.dumps({"videoId": A})))
        for body in (json.dumps({"videoId": B}), "\x0a\x00", "[]", "", json.dumps({"videoId": [A]})):
            self.assertFalse(self.allowed(url, body), body)

    def test_connections(self):
        def passes(host, **settings):
            return rules.passes_untouched(host, {**DEFAULTS, **settings}, "::ffff:10.0.0.2")
        for host in ("www.youtube-nocookie.com", "r1.googlevideo.com", "example.com", None, "notyoutube.com", "www.facebook.com"):
            self.assertTrue(passes(host), host)
        for host in ("www.youtube.com", "WWW.YouTube.com.", "youtubei.googleapis.com", "youtu.be", "video.xx.fbcdn.net", "www.youtubekids.com"):
            self.assertFalse(passes(host), host)
            self.assertTrue(passes(host, parent_ips=["10.0.0.2"]), host)
        self.assertFalse(passes("www.youtube-nocookie.com", strict=True))
        self.assertFalse(passes("r1.googlevideo.com", paused=True))
        self.assertTrue(passes("example.com", paused=True))

    def test_hours(self):
        def is_open(hours, time):
            return rules.is_open({**DEFAULTS, "hours": hours}, datetime(2026, 1, 1, *time))
        self.assertTrue(is_open(["16:00", "19:00"], (16, 0)))
        self.assertFalse(is_open(["16:00", "19:00"], (19, 0)))
        self.assertTrue(is_open(["20:00", "01:30"], (1, 29)))
        self.assertFalse(is_open(["20:00", "01:30"], (12, 0)))
        self.assertTrue(is_open(None, (3, 0)))


class CrawlerTest(Base):
    def crawl(self, videos=(), shorts=(), url=CHANNEL):
        self.calls = []

        def list_tab(_, tab, limit=0):
            self.calls.append((tab, limit))
            result = videos if tab == "videos" else shorts
            if isinstance(result, Exception):
                raise result
            return result
        return crawler.check_channel(self.store, self.channel(url), list_tab)

    def test_life_of_a_channel(self):
        self.store.save_channel(CHANNEL, "Fun")
        self.assertEqual(self.crawl([entry(B), entry(A), entry(C, live_status="is_upcoming")], [entry("sssssssssss")]), 3)
        self.assertEqual(self.calls, [("videos", 0), ("shorts", 0)])
        library = self.store.library()
        self.assertEqual([v.id for v in library.values() if not v.short], [B, A])  # newest first
        self.assertEqual((library[A].category, library[A].channel, library[A].duration), ("Fun", "One", 65))
        # A finished stream appears on top; a removed video stays away
        self.store.set_state([A], "hidden")
        self.assertEqual(self.crawl([entry(C), entry(B), entry(A)]), 1)
        self.assertEqual(self.calls[0], ("videos", crawler.RECENT))
        self.assertEqual([v.id for v in self.store.library().values() if not v.short], [C, B])
        # Changing the category changes every video; a parent's own video outlives the channel
        self.store.save_channel(CHANNEL, "New")
        self.assertEqual(self.store.library()[B].category, "New")
        self.store.add_video(B)
        self.store.remove_channels([CHANNEL])
        self.assertEqual(list(self.store.library()), [B])

    def test_views_and_logo(self):
        self.store.save_channel(CHANNEL)
        address, pictures, reads = "https://yt3.googleusercontent.com/one", [], []

        def tab(_, name, limit=0):
            reads.append((name, limit))
            return [entry(A, view_count=1200, logo=address), entry(B, logo=address)] if name == "videos" else []

        def logo(url):
            pictures.append(url)
            if "broken" in url:
                raise OSError("404")
            return "image/png", b"picture of " + url.encode()

        crawl = lambda: crawler.check_channel(self.store, self.channel(), tab, logo)
        crawl(), crawl()
        library = self.store.library()
        self.assertEqual((library[A].views, library[B].views, pictures), (1200, 0, [address]))
        first = library[A].logo
        self.assertEqual(self.store.logo(first)["picture"], b"picture of " + address.encode())
        self.assertIn(("videos", crawler.RECENT), reads)  # only the first read looks at everything
        address = "https://yt3.googleusercontent.com/broken"
        with self.assertLogs("crawler"):
            crawl()
        self.assertEqual(self.store.library()[A].logo, first)
        address = "https://yt3.googleusercontent.com/two"
        crawl()
        self.assertIsNone(self.store.logo(first))
        self.assertIsNotNone(self.store.logo(self.store.library()[A].logo))
        # A month later all views are read once more, although the channel is complete
        with self.store.write() as db:
            db.execute("UPDATE channels SET counted = counted - ?", (crawler.COUNT_EVERY + 1,))
        reads.clear()
        crawl()
        self.assertEqual(reads, [("videos", 0), ("shorts", crawler.RECENT)])
        self.store.remove_channels([CHANNEL])
        with self.store.read() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM logos").fetchone()[0], 0)

    def test_channel_list(self):
        about = {"thumbnails": [{"id": "0", "url": "x"}, {"id": "avatar_uncropped", "url": "https://yt3.googleusercontent.com/aB-_1/x=s0"}]}
        with mock.patch("myvideos.youtube._yt_dlp", return_value=[entry(A), about]):
            self.assertEqual([(e["id"], e["logo"]) for e in youtube.list_tab(CHANNEL, "videos")], [(A, "https://yt3.googleusercontent.com/aB-_1/x=s0")])
        about["thumbnails"][1]["url"] = "http://192.168.0.1/admin"  # this computer opens only YouTube's pictures
        with mock.patch("myvideos.youtube._yt_dlp", return_value=[entry(A), about]):
            self.assertEqual(youtube.list_tab(CHANNEL, "videos")[0]["logo"], "")
        self.assertEqual([pages.short_number(n) for n in (0, 999, 1000, 1290, 221000, 1999999, 23726088, 2100000000)],
                         ["0", "999", "1K", "1.2K", "221K", "1.9M", "23M", "2.1B"])

    def test_channel_search(self):
        answer = [{"title": "One ", "url": "https://www.youtube.com/channel/UCone", "uploader_id": "@One", "channel_follower_count": 5, "description": "a\nb"},
                  {"title": "Old", "url": "https://www.youtube.com/channel/UCold"}, {"title": "A video", "url": f"https://www.youtube.com/watch?v={A}"}]
        with mock.patch("myvideos.youtube._yt_dlp", return_value=answer) as run:
            found = youtube.find_channels("a & b")
        self.assertIn("search_query=a%20%26%20b&", run.call_args.args[-1])
        self.assertEqual([(c["name"], c["url"], c["followers"], c["about"]) for c in found],
                         [("One", CHANNEL, 5, "a b"), ("Old", "https://www.youtube.com/channel/UCold", 0, "")])

    def test_review(self):
        self.store.save_channel(CHANNEL)
        self.store.save_settings(review_new=True)
        self.crawl([entry(A)])
        self.crawl([entry(B), entry(A)])
        self.assertEqual(list(self.store.library()), [A])
        self.store.set_state([B], "ok")
        self.assertEqual(list(self.store.library()), [B, A])

    def test_failures(self):
        self.store.save_channel(CHANNEL)
        self.crawl(youtube.YouTubeError("offline"), [entry(A)])
        row = self.channel()
        self.assertEqual((row["failures"], row["complete"], row["error"]), (1, 0, "offline"))
        self.assertIn(A, self.store.library())  # what could be read is kept
        self.crawl([entry(B)], [])
        self.assertEqual((self.channel()["failures"], self.channel()["complete"], self.channel()["error"]), (0, 1, ""))
        self.store.save_channel("https://www.youtube.com/@typo")
        self.crawl(url="https://www.youtube.com/@typo")
        self.assertIn("No videos found", self.channel("https://www.youtube.com/@typo")["error"])

    def test_long_absence_reads_everything(self):
        self.store.save_channel(CHANNEL)
        self.crawl([entry(A)])
        self.crawl([entry(f"{n:011d}") for n in range(crawler.RECENT)])
        self.assertIn(("videos", 0), self.calls)

    def test_removed_while_reading(self):
        self.store.save_channel(CHANNEL)

        def list_tab(*_):
            self.store.remove_channels([CHANNEL])
            return [entry(A)]
        self.assertEqual(crawler.check_channel(self.store, self.channel(), list_tab), 0)
        self.assertEqual(self.store.library(), {})

    def test_titles(self):
        for vid in (A, B, C):
            self.store.add_video(vid)

        def info(vid):
            if vid == B:
                raise youtube.YouTubeError("private")
            if vid == C:
                raise OSError("offline")
            return "Title", "Channel"
        with self.assertLogs("crawler"):
            crawler.fill_titles(self.store, info)
        self.assertEqual({i: v.title for i, v in self.store.library().items()}, {A: "Title", C: "Video"})

    def test_channels_take_turns(self):
        for n in (1, 2):
            url = f"https://www.youtube.com/@c{n}"
            self.store.save_channel(url)
            self.crawl([entry(f"{n}{m}aaaaaaaaa") for m in (2, 1)], url=url)
        self.assertEqual([i[:2] for i in self.store.library()], ["22", "12", "21", "11"])


class RankingTest(unittest.TestCase):
    NOW = 1_800_000_000

    def library(self):
        """Four channels with ten videos and ten Shorts each, in the order in which the page shows them without signals."""
        found = {}
        for short in (False, True):
            for n in range(10):
                for c in "abcd":
                    vid = f"{c}{n}{'short' if short else 'video':>9}".replace(" ", "_")
                    found[vid] = Video(vid, vid, "Science" if c in "ab" else "Art", c.upper(), short, 60, self.NOW - n * 86400, source=c)
        return found

    def first(self, sent="", subscribed=(), short=False, count=8):
        order, _ = ranking.ranked(self.library(), ranking.signals(sent), subscribed, now=self.NOW)
        self.assertEqual(set(order), set(self.library()))  # it sorts, it never adds or hides
        return [v.id for v in order.values() if v.short == short][:count]

    def test_order(self):
        everything = list(self.library())
        self.assertEqual(list(ranking.ranked(self.library(), [], [])[0]), everything)
        self.assertEqual(ranking.signals("x.<script>.____________l.a0____videoz."), [])
        self.assertEqual(ranking.signals("a0____videol"), [("a0____video", "l")])
        c = [vid for vid in self.first("c5____videol.c4____videod")]
        self.assertEqual(c[0][0], "c")
        self.assertGreater(sum(v[0] == "c" for v in c), 2)  # more of it, but not only that
        self.assertGreater(len({v[0] for v in c}), 2)
        self.assertEqual(self.first(subscribed=["d"])[0][0], "d")
        self.assertNotIn("c0____video", self.first("c0____videod"))  # seen: something new comes first
        self.assertNotEqual(self.first("c0____videol")[0], "c0____video")  # also when it was liked
        # The other channel of the same category comes before the rest
        places = self.first("a9____videol", count=40)
        self.assertLess(places.index("b0____video"), places.index("c0____video"))
        self.assertEqual(self.first("a9____videoo")[0][0] == "a", False)  # soon left: rather something else
        # Shorts repeat by themselves, so watching them does not call for more of the same
        self.assertEqual(self.first("c9____shortw.c8____shortd"), everything[:8])
        self.assertEqual(self.first("c9____shortl", short=True)[0][0], "c")

    def test_subjects(self):
        titles = ["Why do cats purr", "Big cats of Africa", "Trains and tunnels", "Fast trains", "\u09ac\u09bf\u09a1\u09bc\u09be\u09b2 \u099b\u09be\u09a8\u09be", "\u09ac\u09bf\u09a1\u09bc\u09be\u09b2 \u0998\u09c1\u09ae\u09be\u09af\u09bc",
                  "Drawing a house", "Drawing a boat", "Baking bread", "Counting to ten", "Red fire engines", "Fire engines at work"]
        library = {f"{n:011}": Video(f"{n:011}", title, "", f"Channel{n}", False, 60, self.NOW - 90 * 86400, source=str(n)) for n, title in enumerate(titles)}
        first = lambda sent, **more: ranking.ranked(library, ranking.signals(sent), [], now=self.NOW, **more)
        order, why = first("00000000000l")
        self.assertEqual(next(iter(order)), "00000000001")  # another channel, the same subject
        self.assertEqual(why, {})  # one word in common may be chance: enough to move up, not to claim a reason
        order, why = first("00000000010l")
        self.assertEqual((next(iter(order)), why), ("00000000011", {"00000000011": "Because you liked \u201cRed fire engines\u201d"}))
        library["00000000011"] = replace(library["00000000011"], title="Engines at work", about="Fire and rescue")
        library = dict(library)
        order, why = first("00000000010l")
        self.assertEqual((next(iter(order)), why), ("00000000011", {}))  # a word of the description moves it up, but is no reason either
        self.assertEqual(next(iter(first("00000000004d")[0])), "00000000005")  # in Bengali too
        self.assertEqual(ranking.words("\u09ac\u09bf\u09a1\u09bc\u09be\u09b2 The CATS 2024"), {"\u09ac\u09bf\u09a1\u09bc\u09be\u09b2", "cat"})
        self.assertEqual(ranking.words("What does this one do for kids"), set())
        self.assertEqual(list(first("00000000002n")[0])[-2:], ["00000000003", "00000000002"])  # "Not for me", and what is like it
        # Shown again and again without being opened: the next one gets its turn
        self.assertEqual(next(iter(first("00000000000l.00000000002w", shown={"00000000001": 8})[0])), "00000000003")
        up_next = ranking.related(library["00000000006"], library, ranking.topics(library))
        self.assertEqual(up_next[0].id, "00000000007")
        self.assertEqual(len(up_next), 11)

    def test_time(self):
        """What was liked at this hour or a moment ago counts more, and what no longer fits into the time left goes to the end."""
        titles = ["Lullaby moon song", "Moon song lullaby two", "Fast race cars", "Race cars fast two"]
        library = {f"{n:011}": Video(f"{n:011}", title, "", f"Channel{n}", False, 600 * (n + 1), self.NOW - 90 * 86400, source=str(n)) for n, title in enumerate(titles)}
        minute = lambda ago: "".join("0123456789abcdefghijklmnopqrstuvwxyz"[(self.NOW - ago) // 60 // 36 ** n % 36] for n in (4, 3, 2, 1, 0))
        def order(*sent, **more):
            cookie = ".".join(f"{n:011}{letter}{minute(ago)}" for n, letter, ago in sent)
            found, why = ranking.ranked(library, ranking.signals(cookie), [], now=self.NOW, when=ranking.times(cookie), **more)
            return [int(i) for i in found if i not in cookie], why
        hours = lambda n: n * 3600
        self.assertEqual(ranking.times(f"a0____videol{minute(600)}.b0____videow.c0____videol!!!!!"), {"a0____video": (self.NOW - 600) // 60 * 60})
        self.assertEqual(ranking.signals(f"a0____videol{minute(600)}"), [("a0____video", "l")])
        # The same likes: at this time of day the one comes first, twelve hours later the other
        for shift, first in ((0, 1), (12, 3)):
            found, why = order((0, "l", hours(48 + shift)), (2, "l", hours(60 - shift)), (9, "w", hours(100)), (8, "w", hours(130)))
            self.assertEqual(found[0], first)
            self.assertEqual(why[f"{first:011}"], "Like what you watch at this time of day")
        self.assertEqual(order((0, "l", hours(30)), (2, "l", 600))[0][0], 3)  # busy with cars now
        self.assertEqual(order((0, "l", hours(30)), (2, "l", -hours(9)))[0][0], 1)  # a wrong clock changes nothing
        self.assertEqual(order((2, "l", hours(30)), left=1300)[0], [0, 1, 3])  # cars are liked, but the other one takes 40 minutes
        self.assertEqual(order(left=1300), ([0, 1, 2, 3], {}))
        self.assertEqual([int(v.id) for v in ranking.related(library["00000000002"], library, ranking.topics(library), left=1300)][-1], 3)

    def test_speed(self):
        library = {f"{n:011}": Video(f"{n:011}", "T", f"{n % 9}", "C", False, 60, self.NOW - n * 600, source=str(n % 80)) for n in range(20000)}
        start = time.perf_counter()
        ranking.ranked(library, [(f"{n:011}", "d") for n in range(60)], ["3"], now=self.NOW)
        self.assertLess(time.perf_counter() - start, 5)  # normally 0.3 s; a busy computer needs more


class SearchTest(unittest.TestCase):
    NOW = 1_790_000_000

    def library(self, *titles, **more):
        return {f"{n:011}": Video(f"{n:011}", title, "Fun", "Happy Kids", False, 60, self.NOW - n * 86400, source="c", **more) for n, title in enumerate(titles)}

    def found(self, library, text, *more):
        hits, instead = search.find(library, text, *more, now=self.NOW)
        return [int(v.id) for v in hits], instead

    def test_find(self):
        library = self.library("Vacation at the sea", "Cats and dogs", "Cat naps", "Catching fish", "10 facts on owls", "Zebra", "\u09ac\u09bf\u09a1\u09bc\u09be\u09b2\u09c7\u09b0 \u0997\u09b2\u09cd\u09aa", "Elmo\u2019s song", "Go up", "Count to 100")
        self.assertEqual(self.found(library, "cat"), ([2, 1, 3, 0], ""))  # the word, its plural, its beginning, inside a word
        self.assertEqual(self.found(library, "DOGS cats!")[0], [1])
        for text, one in (("zebra", 5), ("elmos song", 7), ("elmo's", 7), ("up", 8), ("how to go", 8), ("\u09ac\u09bf\u09a1\u09bc\u09be\u09b2", 6)):
            self.assertEqual(self.found(library, text), ([one], ""), text)
        self.assertEqual(self.found(library, "10")[0], [4, 9])
        self.assertEqual(self.found(library, "zebar"), ([5], "zebra"))  # a typing mistake
        self.assertEqual(self.found(library, "xylophone"), ([], ""))
        self.assertEqual(self.found(library, "?!"), ([], ""))
        self.assertEqual(len(self.found(library, "happy")[0]), 10)  # the channel's name
        self.assertEqual(self.found(library, "cat", "new")[0], [0, 1, 2, 3])

    def test_suggest(self):
        library = self.library("Moon base | Part 1", "Moon base: the story", "Moon and stars", "How to draw a funny moose", "Moonlight")
        self.assertEqual(search.suggest(library, "moon")[:2], ["moon", "moon base"])
        self.assertNotIn("moon and", search.suggest(library, "Moon "))
        self.assertEqual(search.suggest(library, "how to d"), ["how to draw a funny moose"])
        self.assertEqual(search.suggest(library, "hap"), ["happy kids"])
        self.assertIn("moon base", search.suggest(library, "moon ba"))
        self.assertEqual([search.suggest(library, x) for x in ("", "!", "qqqqqq")], [[], [], []])

    def test_speed(self):
        library = self.library(*(f"Word{n % 5000} number{n} moon part{n % 700}" for n in range(20000)))
        search.find(library, "moon")
        start = time.perf_counter()
        search.find(library, "moon"), search.find(library, "wrod77 moon"), search.suggest(library, "mo")
        self.assertLess(time.perf_counter() - start, 8)  # normally 0.4 s


class CleanUpTest(Base):
    """Channel videos A (old) and B (new), and C added by a parent."""
    crawl = CrawlerTest.crawl

    def setUp(self):
        super().setUp()
        self.now = int(time.time())
        self.store.save_channel(CHANNEL)
        self.again()
        self.store.add_video(C, title="Mine")
        with self.store.write() as db:
            db.execute("UPDATE videos SET published = ? WHERE id = ?", (self.now - 900 * 86400, C))

    def again(self):
        with self.store.write() as db:
            db.execute("UPDATE channels SET next_check = 0")
        return self.crawl([entry(B, timestamp=self.now - 86400), entry(A, timestamp=self.now - 400 * 86400)])

    def plan(self, views=0, days=0, every=1):
        self.store.save_cleanup({"views": views, "days": days, "every": every})

    def test_off(self):
        self.assertEqual(self.store.clean_up(), 0)
        self.assertIsNone(next_cleanup(self.store.settings()))

    def test_views(self):
        self.plan(views=2)
        revision = self.store.revision()
        for vid in (A, A, B, C, C):
            self.store.add_view(vid)
        self.assertEqual(self.store.revision(), revision)
        self.store.recommend([C])
        self.assertEqual([r["id"] for r in self.store.leaving({"views": 2, "days": 0})], [A])
        self.assertEqual(self.store.clean_up(), 1)
        self.assertEqual(set(self.store.library()), {B, C})
        self.assertEqual(self.again(), 0)  # the channel does not bring it back
        self.assertNotIn(A, self.store.library())
        self.store.set_state([A], "ok")
        self.assertEqual(self.store.clean_up(), 0)  # allowed again: counts from zero
        self.assertIn(A, self.store.library())
        self.store.add_view(B)
        self.plan(days=30)  # no longer counting views, so the counts go
        self.plan(views=2)
        self.assertEqual(self.store.leaving({"views": 1, "days": 0}), [])

    def test_age(self):
        self.plan(days=365)
        self.assertEqual(self.store.clean_up(), 1)
        self.assertEqual(set(self.store.library()), {B, C})  # a parent's own choice stays
        self.store.set_state([A], "ok")
        self.assertEqual(self.store.clean_up(), 0)

    def test_schedule(self):
        self.plan(days=365, every=7)
        crawler.clean_when_due(self.store)
        self.assertIn(A, self.store.library())  # a week from now, so there is time to change it
        self.plan(days=365, every=1)
        with mock.patch("myvideos.db.time.time", lambda: self.now + 86500.0):  # the same clock for both files
            crawler.clean_when_due(self.store)
            self.assertNotIn(A, self.store.library())
            cleaned = self.store.settings()["cleaned"]
            self.assertEqual(cleaned["count"], 1)
            crawler.clean_when_due(self.store)
            self.assertEqual(self.store.settings()["cleaned"], cleaned)  # not again until tomorrow

    def test_title_checks_are_reused(self):
        self.store.save_settings(blocked_words=["zebra"])
        self.store.library()
        with mock.patch("myvideos.rules.blocked_word", wraps=rules.blocked_word) as check:
            self.store.save_settings(paused=False)
            self.store.library()
            check.assert_not_called()
            with self.store.write() as db:
                db.execute("UPDATE videos SET title = 'Zebra' WHERE id = ?", (A,))
            self.assertEqual(self.store.blocked(), {A: "zebra"})
            self.assertEqual(check.call_count, 1)
            self.store.save_settings(blocked_words=["other"])
            self.assertEqual(self.store.blocked(), {})


class DetailsTest(Base):
    def test_dates(self):
        self.store.save_channel(CHANNEL)
        crawler.check_channel(self.store, self.channel(), lambda _, tab, limit=0: [entry(A)] if tab == "videos" else [])
        # The date arrives later and is then kept; the video does not count as new
        for stamp in (1000, 2000):
            added = crawler.check_channel(self.store, self.channel(), lambda _, tab, limit=0: [entry(A, timestamp=stamp)] if tab == "videos" else [])
            self.assertEqual(added, 0)
        self.assertEqual(self.store.library()[A].published, 1000)

    def test_lookup(self):
        self.store.add_video(A, short=True)
        self.store.add_video(B, recommend=True)
        asked = []

        def details(vid):
            asked.append(vid)
            if vid == B:
                raise youtube.YouTubeError("Sign in to confirm")
            return 24, 1000, 1234567, "All on owls"
        with self.assertLogs("crawler"):
            self.assertEqual([crawler.fill_details(self.store, details) for _ in range(3)], [None, True, False])
        library = self.store.library()
        self.assertEqual(asked, [B, A])  # recommended first, and a failure is not repeated at once
        self.assertIn(B, library)  # a failed lookup never hides a video
        self.assertEqual((library[A].duration, library[A].published, library[A].views, library[A].about), (24, 1000, 1234567, "All on owls"))

    def test_only_the_description_is_missing(self):  # as for every video after the update to 2.10
        self.store.add_video(A)
        full = lambda vid: (24, 1000, 5, "Owls")
        crawler.fill_details(self.store, full)
        with self.store.read() as db:
            db.execute("UPDATE videos SET about = NULL, next_details = 0")
        before = self.store.revision()
        self.assertEqual([crawler.fill_details(self.store, full) for _ in range(2)], [True, False])
        self.assertEqual(self.store.revision(), before)  # thousands of them must not reload the list each time
        with self.store.read() as db:
            self.assertEqual(db.execute("SELECT about FROM videos").fetchone()[0], "Owls")

    def test_about(self):
        self.assertEqual(youtube.about("Meet the owls!\n\nMore: https://t.co/x #owls @zoo  www.zoo.com by night"), "Meet the owls! More: by night")
        plain, told = (Video(A, "Night flight", "", "Zoo", False, 60, about=x) for x in ("", "How owls hunt mice"))
        self.assertEqual(search.find({A: plain}, "owls")[0], [])
        self.assertEqual(search.find({A: told}, "owls hunt")[0], [told])  # by its description
        self.assertEqual(search.suggest({A: told}, "ow"), [])  # which children never see
        self.assertNotIn("owls", pages.card(told))

    def test_ago(self):
        with mock.patch("myvideos.pages.time.time", return_value=100 * 86400):
            for passed, text in {5: "Just now", 60: "1 minute ago", 7200: "2 hours ago", 86400: "1 day ago", 15 * 86400: "2 weeks ago"}.items():
                self.assertEqual(pages.ago(100 * 86400 - passed), text)
        self.assertEqual(pages.ago(0), "")

    def test_database_from_2_0(self):
        path = self.folder / "old.db"
        with contextlib.closing(sqlite3.connect(path)) as db:
            db.executescript(f"""CREATE TABLE videos (id TEXT PRIMARY KEY, title TEXT NOT NULL DEFAULT '', category TEXT NOT NULL DEFAULT '',
                channel TEXT NOT NULL DEFAULT '', source TEXT NOT NULL DEFAULT '', short INTEGER NOT NULL DEFAULT 0, duration INTEGER NOT NULL DEFAULT 0,
                state TEXT NOT NULL DEFAULT 'ok', problem INTEGER NOT NULL DEFAULT 0, seq INTEGER NOT NULL, next_info INTEGER NOT NULL DEFAULT 0);
                INSERT INTO videos (id, title, seq) VALUES ('{A}', 'Old', 1);""")
            db.execute("ALTER TABLE videos ADD COLUMN published INTEGER NOT NULL DEFAULT 0")  # halfway to 2.1
        for _ in range(2):
            video = Store(path).library()[A]
        self.assertEqual((video.title, video.published, video.note), ("Old", 0, ""))


class ImportTest(Base):
    def test_version_1_files(self):
        (self.folder / "videos.txt").write_text(f"# note\nhttps://youtu.be/{A} | Mine | Music\nhttps://www.youtube.com/shorts/{B}\n"
                                                f"https://youtu.be/{C} | From crawler | Fun | One\n", encoding="utf-8")
        (self.folder / "channels.txt").write_text("https://www.youtube.com/@One | Fun | 200\nnonsense\n", encoding="utf-8")
        (self.folder / "crawler_state.json").write_text(json.dumps({"https://www.youtube.com/@One": {"ids": [C, "ddddddddddd"], "limit": 200}}))
        with mock.patch("myvideos.__main__.Store", return_value=self.store), mock.patch("builtins.print"):
            import_files(self.folder)
        library = self.store.library()
        self.assertEqual((library[A].title, library[B].short, C in library), ("Mine", True, False))
        self.assertEqual(self.channel()["max_items"], 200)
        with self.store.read() as db:
            self.assertEqual(db.execute("SELECT state FROM videos WHERE id = 'ddddddddddd'").fetchone()[0], "hidden")


class WebTest(Base):
    def setUp(self):
        super().setUp()
        self.store.add_video(A, title="<b>Bunny</b>", category='Car"toons')
        self.store.add_video(B, short=True, title="Zoo")
        self.store.set_password("secret1")
        self.server = web.make_server(self.store, 0, "127.0.0.1")
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.cookie = ""

    def ask(self, method, path, form=None, **headers):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
        self.addCleanup(connection.close)
        body = urlencode(form, doseq=True) if form is not None else None
        connection.request(method, path, body, {"Cookie": self.cookie, **{k.replace("_", "-"): v for k, v in headers.items()}})
        reply = connection.getresponse()
        reply.text = reply.read().decode()
        return reply

    def sign_in(self):
        reply = self.ask("POST", "/parent/login", {"password": "secret1"})
        self.assertEqual(reply.status, 303)
        self.cookie = reply.headers["Set-Cookie"].split(";")[0]

    def test_children_pages(self):
        home = self.ask("GET", "/")
        self.assertIn("&lt;b&gt;Bunny", home.text)
        self.assertNotIn("<b>Bunny", home.text)
        self.assertIn(f"/embed/{A}?", self.ask("GET", f"/watch/{A}").text)
        self.assertIn('class="stage"', self.ask("GET", f"/watch/{B}").text)
        for path in (f"/watch/{C}", "/watch/../x", "/nothing", "/static/../db.py", "/parent/nothing"):
            self.assertIn(self.ask("GET", path).status, (200, 404), path)
            self.assertNotIn("iframe", self.ask("GET", path).text)
        self.assertEqual(self.ask("GET", "/cards?q=bunny").text.count("<a "), 1)
        self.assertEqual(self.ask("GET", "/cards?q=nothing").text, "")
        self.assertEqual(self.ask("GET", "/cards?from=-1&c=%00").status, 200)
        self.assertEqual(self.ask("GET", f"/cards?ids={A},{C},x").text.count("<a "), 1)
        self.assertEqual(self.ask("GET", "/", Host="a b<").status, 400)
        page = self.ask("GET", "/results?q=buny").text
        self.assertIn(A, page)
        self.assertIn("Showing results for <b>bunny</b>", page)
        page = self.ask("GET", "/results?q=%3Cb%3Exyz&sort=%22").text
        self.assertIn("No videos found for <b>&lt;b&gt;xyz</b>", page)
        self.assertNotIn("<b>xyz", page)
        self.assertEqual(self.ask("GET", "/results?q=+").headers["Location"], "/")
        self.assertEqual(self.ask("GET", "/?q=a%26b").headers["Location"], "/results?q=a%26b")
        self.assertIn("bunny", json.loads(self.ask("GET", "/suggest?q=bun").text))
        self.assertEqual(self.ask("HEAD", "/").text, "")

    def test_video_time(self):
        self.store.save_settings(paused=True)
        for path in ("/", f"/watch/{A}", "/you"):
            self.assertIn("Video time is over", self.ask("GET", path).text)
        self.assertEqual(json.loads(self.ask("GET", "/status").text), {"open": False})
        self.store.save_settings(parent_ips=["127.0.0.1"])
        self.assertIn("iframe", self.ask("GET", f"/watch/{A}").text)

    def test_problem_report(self):
        self.ask("POST", "/report", {"id": A, "code": 153})  # could be our own page's fault: keep the video
        self.assertIn(A, self.store.library())
        with self.assertLogs("web"):
            self.ask("POST", "/report", {"id": A, "code": 150})
        self.assertNotIn(A, self.store.library())

    def test_parent_needs_password(self):
        for path in (*PARENT_PAGES, "/parent/pulse"):
            self.assertIn('name="password"', self.ask("GET", path).text)
        self.ask("POST", "/parent/pause", {"paused": 1})
        self.assertFalse(self.store.settings()["paused"])
        self.cookie = "parent=9999999999." + "0" * 64
        self.assertIn('name="password"', self.ask("GET", "/parent").text)
        for _ in range(5):
            self.assertEqual(self.ask("POST", "/parent/login", {"password": "guess"}).status, 403)
        self.assertEqual(self.ask("POST", "/parent/login", {"password": "secret1"}).status, 429)

    def test_parent_actions(self):
        self.sign_in()
        self.assertEqual(self.ask("POST", "/parent/pause", {"paused": 1}, Origin="http://evil.com").status, 403)
        self.assertFalse(self.store.settings()["paused"])
        reply = self.ask("POST", "/parent/add", {"links": f"https://youtu.be/{C}\n@One\nhttps://x.com", "category": "Fun", "max_items": 50})
        self.assertIn("1+video+and+1+channel", reply.headers["Location"])
        self.assertIn("bad=", reply.headers["Location"])
        self.assertIn(C, self.store.library())
        self.assertEqual(self.channel()["max_items"], 50)
        self.ask("POST", "/parent/videos", {"id": [A, C], "do": "hide", "show": "ok"})
        self.assertEqual(list(self.store.library()), [B])
        self.assertIn("Bunny", self.ask("GET", "/parent/videos?show=hidden&q=BUNNY").text)
        self.ask("POST", "/parent/channel", {"url": CHANNEL, "do": "remove"})
        self.assertIsNone(self.channel())
        good = {"limit": "on", "start": "16:00", "end": "19:30", "daily_limit": 60}
        for wrong in ({"end": "25:00"}, {"end": "16:00"}):
            self.assertIn("bad=", self.ask("POST", "/parent/time", {**good, **wrong}).headers["Location"])
        self.assertIn("bad=", self.ask("POST", "/parent/settings", {"parent_ips": "abc"}).headers["Location"])
        self.ask("POST", "/parent/time", good)
        self.ask("POST", "/parent/words", {"words": "bad", "do": "save"})
        self.ask("POST", "/parent/settings", {"parent_ips": "192.168.0.5\n"})  # leaves the other forms' settings alone
        self.assertEqual((self.store.settings()["daily_limit"], self.store.settings()["blocked_words"]), (60, ["bad"]))
        settings = self.store.settings()
        self.assertEqual((settings["hours"], settings["parent_ips"]), (["16:00", "19:30"], ["192.168.0.5"]))
        for path in PARENT_PAGES:
            self.assertEqual(self.ask("GET", path).status, 200)
        self.ask("POST", "/parent/password", {"old": "secret1", "new": "secret2"})
        self.assertIn('name="password"', self.ask("GET", "/parent").text)  # signed out everywhere

    def test_add_a_list(self):
        self.sign_in()
        self.store.save_channel(CHANNEL, "Mine", 50)
        self.store.set_state([A], "hidden")
        reply = self.ask("POST", "/parent/add", {"links": f"@one\n@two, Fun, 20\n@two\n@three\n{A}", "category": "Other", "max_items": 200})
        self.assertIn("Added+2+channels", reply.headers["Location"])
        self.assertIn("3+were+already+there", reply.headers["Location"])
        saved = [(c["category"], c["max_items"]) for c in map(self.channel, (CHANNEL, "https://www.youtube.com/@two", "https://www.youtube.com/@three"))]
        self.assertEqual(saved, [("Mine", 50), ("Fun", 20), ("Other", 200)])
        self.assertNotIn(A, self.store.library())
        self.ask("POST", "/parent/add", {"links": "@one", "category": "New", "max_items": 0})  # alone, it changes the channel
        self.assertEqual((self.channel()["category"], self.channel()["max_items"]), ("New", 0))

    def test_channel_page(self):
        self.sign_in()
        two, three = "https://www.youtube.com/@two", "https://www.youtube.com/@three"
        found = [{"name": "<i>Two", "url": two, "handle": "@Two", "followers": 1200, "about": "Fun"}]
        with mock.patch("myvideos.web.find_channels", return_value=found) as search:
            page = self.ask("POST", "/parent/channel", {"do": "find", "find": "Programming"}).text  # 11 letters, but no video id
            search.assert_called_once_with("Programming")
            self.assertIn("&lt;i&gt;Two", page)
            self.assertIn("1,200 subscribers", page)
            for link in ("@one", "youtube.com/@three"):
                self.assertIn("/parent/channels?done=Added", self.ask("POST", "/parent/channel", {"do": "find", "find": link}).headers["Location"])
            self.ask("POST", "/parent/add", {"from": "channels", "links": two, "category": "", "max_items": 200})
            self.assertIn("Added</b>", self.ask("POST", "/parent/channel", {"do": "find", "find": "two"}).text)
            search.side_effect = youtube.YouTubeError("blocked")
            self.assertIn("bad=", self.ask("POST", "/parent/channel", {"do": "find", "find": "two"}).headers["Location"])
        with self.store.write() as db:
            db.execute("UPDATE channels SET next_check = 5")
        self.ask("POST", "/parent/channel", {"url": [CHANNEL, two], "do": "move", "to": "Fun"})
        self.ask("POST", "/parent/channel", {"one": three, "do": "save", "category": "New", "max_items": 0})
        self.assertEqual([(c["category"], c["max_items"], c["next_check"]) for c in map(self.channel, (CHANNEL, two, three))],
                         [("Fun", 0, 5), ("Fun", 200, 5), ("New", 0, 5)])  # YouTube is not asked again
        self.ask("POST", "/parent/channel", {"one": two, "do": "again"})
        self.assertEqual((self.channel(two)["category"], self.channel(two)["next_check"]), ("Fun", 0))
        self.ask("POST", "/parent/channel", {"one": three, "do": "save", "category": "New", "max_items": 50})
        self.assertEqual((self.channel(three)["max_items"], self.channel(three)["next_check"]), (50, 0))
        self.assertIn("bad=", self.ask("POST", "/parent/channel", {"do": "remove", "url": "https://nothing"}).headers["Location"])
        self.ask("POST", "/parent/channel", {"url": [CHANNEL, two], "do": "remove"})
        self.assertEqual([c for c in map(self.channel, (CHANNEL, two, three)) if c], [self.channel(three)])
        self.assertIn("Fun" if self.channel(two) else "New", self.ask("GET", "/parent/channels").text)

    def test_github_list(self):
        github = {"github": "https://github.com/me/lists/blob/main/x.csv"}
        with mock.patch("myvideos.web.read_github", return_value="@five, </textarea><b>") as read:
            self.ask("POST", "/parent/add", github)
            read.assert_not_called()  # parents only
            self.sign_in()
            page = self.ask("POST", "/parent/add", github).text
        self.assertIn("1 link found", page)
        self.assertIn("@five, &lt;/textarea&gt;&lt;b&gt;", page)
        self.assertIsNone(self.channel("https://www.youtube.com/@five"))
        self.assertIn("not a link to a file on GitHub", self.ask("POST", "/parent/add", {"github": "http://127.0.0.1:8000/a/b/blob/c"}).text)

    def test_recommend(self):
        self.store.add_video(C, short=True, title="Second")
        self.assertEqual(json.loads(self.ask("GET", "/status").text), {"open": True, "picks": [], "say": []})
        self.ask("POST", "/parent/videos", {"pick": A})  # not signed in
        self.assertFalse(self.store.library()[A].recommended)
        self.sign_in()
        reply = self.ask("POST", "/parent/videos", {"id": [C], "do": "pick", "show": "ok", "q": "sec", "page": 2})
        self.assertIn("q=sec&page=2", reply.headers["Location"])
        self.ask("POST", "/parent/videos", {"pick": A, "show": "ok"})
        self.assertEqual({p["id"] for p in json.loads(self.ask("GET", "/status").text)["picks"]}, {A, C})
        self.assertEqual(set(self.store.library()), {A, B, C})  # recommending never removes anything
        self.assertIn("From your parents", self.ask("GET", "/").text)
        self.store.recommend([A, B], False)
        self.store.recommend([B])
        self.assertEqual(next(iter(pages.shorts(self.store.library()))).short, True)
        self.assertIn("Zoo", self.ask("GET", "/parent/videos?show=picked").text)
        self.ask("POST", "/parent/videos", {"unpick": B, "show": "picked"})
        self.assertFalse(self.store.library()[B].recommended)
        self.ask("POST", "/parent/videos", {"id": [B], "do": "nonsense"})
        self.assertIn(B, self.store.library())
        self.ask("POST", "/parent/add", {"links": "jjjjjjjjjjj", "recommend": "on"})
        self.assertTrue(self.store.library()["jjjjjjjjjjj"].recommended)

    def test_behind_https(self):
        page = self.ask("GET", f"/watch/{A}", X_Forwarded_Proto="https", Host="videos.example.com").text
        self.assertIn("origin=https%3A%2F%2Fvideos.example.com", page)
        reply = self.ask("POST", "/parent/login", {"password": "secret1"}, X_Forwarded_Proto="https")
        self.assertIn("Secure", reply.headers["Set-Cookie"])
        self.store.save_settings(paused=True, parent_ips=["10.9.9.9"])
        self.assertTrue(json.loads(self.ask("GET", "/status", X_Forwarded_For="1.1.1.1, 10.9.9.9").text)["open"])
        self.assertFalse(json.loads(self.ask("GET", "/status", X_Forwarded_For="10.9.9.9, 10.1.1.1").text)["open"])
        with mock.patch("myvideos.web.LOCAL", ()):  # as if the request came from another computer
            self.assertFalse(json.loads(self.ask("GET", "/status", X_Forwarded_For="10.9.9.9").text)["open"])

    def test_daily_limit(self):
        self.store.save_settings(daily_limit=1)
        clock = [1000.0]
        with mock.patch("myvideos.web.time.monotonic", lambda: clock[0]):
            revision = self.store.revision()
            for passed in (0, 20, 0, 0, 3000, 20):  # duplicates and a long pause add nothing
                clock[0] += passed
                self.ask("POST", "/watched", {"id": A, "seconds": 9999})
            self.assertEqual(self.store.used_today("127.0.0.1"), 40)
            self.assertEqual(self.store.revision(), revision)
            self.assertEqual(json.loads(self.ask("GET", "/status").text)["left"], 20)
            clock[0] += 20
            self.ask("POST", "/watched", {"id": A})
            self.ask("POST", "/watched", {"id": "unknown"})
            page = self.ask("GET", f"/watch/{A}")
            self.assertEqual(page.status, 200)
            self.assertIn("You have watched your 1 min", page.text)
            self.assertEqual(self.ask("GET", "/cards").text, "")
            self.assertEqual(self.ask("GET", "/suggest?q=bun").text, "[]")
            # The child asks, the parent gives time, and it does not use up the limit
            self.ask("POST", "/ask", {"text": "More time, please"})
            self.sign_in()
            self.assertIn("Give 15 min", self.ask("GET", "/parent").text)
            self.ask("POST", "/parent/bonus", {"minutes": 15, "request": self.store.requests()[0]["id"]})
            self.assertEqual(self.store.requests(), [])
            self.assertIn("iframe", self.ask("GET", f"/watch/{A}").text)
            clock[0] += 20
            self.ask("POST", "/watched", {"id": A})
            self.assertEqual(self.store.used_today("127.0.0.1"), 60)
        self.ask("POST", "/parent/pause", {"paused": 1})
        self.assertFalse(rules.is_open(self.store.settings()))  # a pause ends extra time
        with self.store.read() as db:
            self.assertEqual([r["video"] for r in db.execute("SELECT DISTINCT video FROM watched")], [""])  # the report is off

    def test_cleanup(self):
        self.ask("POST", "/watched", {"id": A, "done": 1})  # off: nothing is counted
        self.assertEqual(self.ask("POST", "/parent/cleanup", {"do": "save", "views": 2}).headers["Location"], "/parent")  # not signed in
        self.assertEqual(self.store.settings()["cleanup"]["views"], 0)
        self.sign_in()
        self.ask("POST", "/parent/cleanup", {"do": "save", "views": 2, "days": 365, "every": 7})
        self.assertEqual(self.store.settings()["cleanup"], {"views": 2, "days": 365, "every": 7})
        self.ask("POST", "/watched", {"id": A, "done": 1})
        self.assertIn("Watched 1\u00d7", self.ask("GET", "/parent/videos").text)
        self.assertIn("would remove 0 videos", self.ask("POST", "/parent/cleanup", {"do": "try", "views": 2}).text)
        page = self.ask("POST", "/parent/cleanup", {"do": "try", "views": 1}).text
        self.assertIn("would remove 1 video now", page)
        self.assertIn("&lt;b&gt;Bunny", page)
        self.assertEqual(self.store.settings()["cleanup"]["views"], 2)  # trying saves nothing
        self.ask("POST", "/watched", {"id": A, "done": 1})
        self.assertIn("1+video+removed", self.ask("POST", "/parent/cleanup", {"do": "now"}).headers["Location"])
        self.assertEqual(self.ask("GET", f"/watch/{A}").status, 404)
        self.assertIn("removed 1.", self.ask("GET", "/parent/cleanup").text)
        with mock.patch("myvideos.web.time.monotonic", lambda clock=[1000.0]: clock.__setitem__(0, clock[0] + 20) or clock[0]):
            for _ in range(2):  # still open on a device: the daily limit goes on counting
                self.ask("POST", "/watched", {"id": A})
        self.assertGreater(self.store.used_today("127.0.0.1"), 0)

    def test_report(self):
        self.sign_in()
        self.ask("POST", "/parent/report", {"on": 1})
        self.store.add_time("127.0.0.1", A, 300)
        self.store.add_time("127.0.0.1", B, 60)
        self.ask("POST", "/parent/device", {"device": "127.0.0.1", "name": "<i>Tablet"})
        self.assertEqual(self.store.settings()["device_lists"], {})  # a name alone changes nothing else
        page = self.ask("GET", "/parent/report").text
        self.assertIn("&lt;b&gt;Bunny", page)
        self.assertIn("&lt;i&gt;Tablet", page)
        self.assertNotIn(" style=", page)  # the security policy would ignore it
        self.ask("POST", "/parent/report", {"on": 0})
        self.assertNotIn("Bunny", self.ask("GET", "/parent/report").text)
        self.assertEqual(self.store.used_today("127.0.0.1"), 360)  # the limit still knows

    def test_dashboard(self):
        self.store.add_time("10.0.0.9", "", 1500)
        self.store.add_time("10.0.0.8", "", 300)
        self.store.save_settings(device_names={"10.0.0.9": "<i>Tablet"})
        self.store.ask("10.0.0.9", "Dinosaurs")
        self.sign_in()
        page = self.ask("GET", "/parent").text
        for text in ("30 min</b>", "&lt;i&gt;Tablet, 10.0.0.8", 'class="tile call" href="#asked"', 'id="asked"', 'class="bars"', "/parent/device?of=10.0.0.9"):
            self.assertIn(text, page)
        self.assertNotIn("Favourite channels", page)  # only with the watch report
        self.assertNotIn(" style=", page)
        self.store.save_settings(report=True)
        self.store.add_time("10.0.0.9", A, 60)
        self.assertIn("Favourite channels", self.ask("GET", "/parent").text)
        self.store.close_request(self.store.requests()[0]["id"])
        self.assertIn("All answered", self.ask("GET", "/parent").text)

    def test_blocked_words(self):
        self.store.save_channel(CHANNEL)
        titles = {C: "\u09b6\u09bf\u0995\u09cd\u09b7\u09be\u09b0\u09cd\u09a5\u09c0\u0995\u09c7 \u09a7/\u09b0\u09cd\u09b7/\u09a3", "ddddddddddd": "\u09a7\u09be\u09b0\u09a3 \u0995\u09b0\u09be", "eeeeeeeeeee": "Good skills"}
        with self.assertLogs("crawler", "INFO"):
            crawler.check_channel(self.store, self.channel(), lambda _, tab, limit=0: [entry(i, title=t) for i, t in titles.items()] if tab == "videos" else [])
        self.sign_in()
        words = "\u09a7\u09b0\u09cd\u09b7\u09a3\nkill\nBunny"
        hints = lambda: json.loads(self.ask("GET", "/suggest?q=" + quote("\u09b6\u09bf\u0995")).text)
        self.assertTrue(hints())
        self.assertIn("would block 1 videos", self.ask("POST", "/parent/words", {"words": words, "do": "try"}).text)
        self.assertIn(C, self.store.library())
        self.ask("POST", "/parent/words", {"words": words, "do": "save"})
        self.assertEqual(set(self.store.library()), {A, B, "ddddddddddd", "eeeeeeeeeee"})  # the parent's own Bunny stays
        self.assertEqual(hints(), [])  # what is blocked is neither suggested nor found
        self.assertNotIn(C, self.ask("GET", "/results?q=" + quote("\u09b6\u09bf\u0995")).text)
        self.assertNotIn("iframe", self.ask("GET", f"/watch/{C}").text)
        self.assertIn(C, self.ask("GET", "/parent/videos?show=blocked").text)
        self.assertNotIn(C, self.ask("GET", "/parent/videos").text)
        self.ask("POST", "/parent/videos", {"id": C, "do": "clear", "show": "blocked"})
        self.assertIn(C, self.store.library())

    def test_lists_for_devices(self):
        two, D = "https://www.youtube.com/@two", "ddddddddddd"
        with self.store.write() as db:
            for n, (vid, url, short) in enumerate(((C, CHANNEL, 0), (D, two, 0), ("eeeeeeeeeee", CHANNEL, 1))):
                db.execute("INSERT OR IGNORE INTO channels (url, name) VALUES (?, ?)", (url, url[-3:]))
                db.execute("INSERT INTO videos (id, title, source, short, seq) VALUES (?, ?, ?, ?, ?)", (vid, vid, url, short, 50 + n))
        self.store.recommend([D])
        me = "127.0.0.1"
        sees = lambda: {v for v in (A, B, C, D, "eeeeeeeeeee") if self.ask("GET", f"/watch/{v}").status == 200}
        self.assertEqual(len(sees()), 5)
        self.ask("GET", "/")
        self.assertEqual(self.ask("POST", "/parent/device", {"device": me, "which": "some"}).headers["Location"], "/parent")  # parents only
        self.sign_in()
        self.assertIn(me, self.ask("GET", "/parent/devices").text)  # there before it has watched anything
        self.ask("POST", "/parent/device", {"device": me, "name": "Grandpa", "which": "some", "channel": [CHANNEL, "https://nothing"]})
        self.assertEqual(self.store.settings()["device_lists"], {me: {"channels": [CHANNEL], "singles": False, "shorts": False, "paused": False, "words": []}})
        self.assertEqual(sees(), {C})
        for path in ("/", "/cards", f"/cards?ids={A},{B},{C},{D}", "/cards?short=1", "/status", "/you", "/shorts", "/subscriptions", "/channel?u=" + CHANNEL, "/results?q=c", "/cards?q=d", "/suggest?q=d", "/suggest?q=e"):
            page = self.ask("GET", path).text
            for hidden in (A, B, D, "eeeeeeeeeee", ">Shorts</a>"):
                self.assertNotIn(hidden, page, path)
        self.store.save_settings(paused=True)
        self.assertNotIn(">Shorts</a>", self.ask("GET", "/").text)
        self.store.save_settings(paused=False)
        # New devices have their own setting; this one keeps its list until it is forgotten
        self.ask("POST", "/parent/device", {"device": "new", "which": "some", "channel": two, "singles": "on", "shorts": "on"})
        self.assertEqual(sees(), {C})
        self.assertEqual(set(self.store.library_for("10.0.0.9")), {A, B, D})
        self.assertIn("1 channel, no Shorts", self.ask("GET", "/parent/devices").text)
        self.ask("POST", "/parent/device", {"device": me, "do": "forget"})
        self.assertEqual(sees(), {A, B, D})
        self.ask("POST", "/parent/device", {"device": me, "which": "all", "shorts": "on"})
        self.assertEqual(len(sees()), 5)
        self.assertIn("bad=", self.ask("POST", "/parent/device", {"device": "10.1.1.1", "which": "all"}).headers["Location"])
        self.store.save_settings(parent_ips=[me], device_lists={"new": {"channels": [], "singles": False, "shorts": False}})
        self.assertEqual(len(sees()), 5)  # a parent's own device sees everything
        self.assertEqual(self.store.view("::ffff:10.0.0.9"), {})

    def test_subscriptions(self):
        two = "https://www.youtube.com/@two"
        rows = [(f"video{n:06}", "One", CHANNEL, 0, n) for n in range(pages.PAGE_SIZE + 1)] + [("ddddddddddd", "<i>Two", two, 0, 90), ("eeeeeeeeeee", "<i>Two", two, 1, 91)]
        with self.store.write() as db:
            db.executemany("INSERT INTO channels (url) VALUES (?)", [(CHANNEL,), (two,)])
            db.executemany("INSERT INTO videos (id, title, channel, source, short, seq, published) VALUES (?1, ?1, ?2, ?3, ?4, ?5, ?5)", rows)
        me, page = "127.0.0.1", lambda path="/subscriptions": self.ask("GET", path).text
        self.assertNotIn("data-id", page())  # every channel is offered, none is chosen yet
        self.assertEqual(page().count("class=\"subscribe\""), 2)
        self.assertIn("&lt;i&gt;Two", page())
        revision = self.store.revision()
        self.assertEqual(self.ask("POST", "/subscribe", {"channel": two, "on": 1}).status, 200)
        self.assertEqual(self.store.revision(), revision)  # nobody has to load the library again
        self.assertIn("ddddddddddd", page())
        self.assertIn("eeeeeeeeeee", page())
        self.assertNotIn("video000001", page())
        for vid in ("ddddddddddd", "eeeeeeeeeee"):
            self.assertIn('aria-pressed="true">Subscribed', page(f"/watch/{vid}"))
        self.assertIn('aria-pressed="false">Subscribe<', page("/watch/video000001"))
        self.assertIn('aria-pressed="false" hidden', page(f"/watch/{A}"))  # added by a parent: it has no channel here
        self.ask("POST", "/subscribe", {"channel": CHANNEL, "on": 1})
        self.assertLess(page().index("ddddddddddd"), page().index("video000040"))  # by date
        # A channel's page shows all of its videos, in parts
        first = page(f"/channel?u={CHANNEL}")
        self.assertIn("video000040", first)
        self.assertNotIn("video000000", first)
        self.assertIn("from=40", first)
        self.assertIn("video000000", page(f"/channel?u={CHANNEL}&from=40"))
        # What a device may not see is not there, whatever it asked for before
        self.store.save_settings(device_lists={me: {"channels": [CHANNEL], "singles": True, "shorts": False}})
        self.assertNotIn("Two", page())
        self.assertEqual(self.ask("GET", f"/channel?u={two}").status, 404)
        self.assertEqual(self.ask("POST", "/subscribe", {"channel": two, "on": 1}).status, 404)
        self.assertEqual(self.ask("POST", "/subscribe", {"channel": "https://evil.com", "on": 1}).status, 404)
        self.ask("POST", "/subscribe", {"channel": CHANNEL, "on": 0})
        self.assertEqual(self.store.subscriptions(me), [two])
        self.store.remove_channels([two])
        self.assertEqual(self.store.subscriptions(me), [])

    def test_logos(self):
        self.store.save_channel(CHANNEL)
        crawler.check_channel(self.store, self.channel(), lambda _, tab, limit=0: [entry(C, view_count=1, logo="https://yt3.ggpht.com/x")] if tab == "videos" else [],
                              lambda url: ("image/png", b"PNG"))
        name = self.store.library()[C].logo
        for path in ("/", f"/watch/{C}", "/subscriptions", f"/channel?u={CHANNEL}"):
            self.assertIn(f'src="/logo/{name}"', self.ask("GET", path).text, path)
        self.assertIn("1 view<", self.ask("GET", "/").text)
        reply = self.ask("GET", f"/logo/{name}")
        self.assertEqual((reply.text, reply.headers["Content-Type"]), ("PNG", "image/png"))
        self.assertEqual(self.ask("GET", "/logo/../x").status, 404)
        self.assertNotEqual(self.ask("GET", f"/parent/logo/{name}").text, "PNG")
        self.sign_in()
        self.assertEqual(self.ask("GET", f"/parent/logo/{name}").text, "PNG")
        self.assertIn(f"/parent/logo/{name}", self.ask("GET", "/parent/channels").text)

    def test_order_for_devices(self):
        two = "https://www.youtube.com/@two"
        with self.store.write() as db:
            db.executemany("INSERT INTO channels (url) VALUES (?)", [(CHANNEL,), (two,)])
            db.executemany("INSERT INTO videos (id, title, channel, source, seq) VALUES (?1, ?1, ?2, ?3, ?4)",
                           [(f"{name}{n:08}", name, url, 100 + n) for n in range(60) for name, url in (("one", CHANNEL), ("two", two))])
        ids = lambda path, cookie="": [part[:11] for part in self.ask("GET", path, Cookie=cookie).text.split('data-id="')[1:]]
        plain, liked = ids("/"), "taste=two00000003l.two00000004d"
        self.assertEqual(ids("/", "taste=%00;"), plain)
        self.assertIn("this page learns", self.ask("GET", "/").text)
        page = self.ask("GET", "/", Cookie=liked).text
        self.assertNotIn("this page learns", page)
        self.assertIn('class="why"', page)
        mine = ids("/", liked)
        self.assertGreater(sum(i[:3] == "two" for i in mine[:10]), sum(i[:3] == "two" for i in plain[:10]))
        # Scrolling goes on in the same order, whatever was watched or opened meanwhile
        self.ask("GET", "/subscriptions", Cookie="taste=one00000003l")
        rest = [i for start in (40, 80, 120) for i in ids(f"/cards?from={start}", "taste=one00000003l")]
        full = [i for i in mine if i != B]
        self.assertEqual(len(full + rest), len(set(full + rest)))
        self.assertEqual(set(full + rest), set(self.store.library()) - {B})
        # Only what the device may see, also when it was removed in between
        self.store.set_state([rest[0]], "hidden")
        self.assertNotIn(rest[0], ids("/cards?from=40", liked))
        self.store.save_settings(device_lists={"127.0.0.1": {"channels": [CHANNEL], "singles": False, "shorts": False}})
        self.assertEqual({i[:3] for i in ids("/", liked)}, {"one"})
        with self.store.read() as db:  # what it likes is not kept
            self.assertNotIn("two00000003", " ".join(str(tuple(r)) for table in ("watched", "subs", "settings") for r in db.execute(f"SELECT * FROM {table}")))
        self.store.save_settings(ranking=False, device_lists={})
        self.assertEqual(ids("/", liked), ids("/"))
        self.assertNotIn("Recommended for you", self.ask("GET", "/", Cookie=liked).text)

    def test_rules_for_devices(self):
        me, other = "127.0.0.1", "10.0.0.9"
        self.ask("GET", "/")
        self.store.save_settings(daily_limit=30)
        self.sign_in()
        save = lambda **f: self.ask("POST", "/parent/device", {"device": me, "which": "all", "shorts": "on", **f}).headers["Location"]
        state = lambda: json.loads(self.ask("GET", "/status").text)
        now = datetime.now()
        soon, later = ((now + timedelta(hours=n)).strftime("%H:%M") for n in (2, 3))

        save()  # nothing chosen: as in the house
        self.assertEqual(state()["left"], 1800)
        save(daily_limit="0")
        self.assertNotIn("left", state())
        save(daily_limit="60")
        self.assertEqual(state()["left"], 3600)
        self.assertIn("1 h a day", self.ask("GET", "/parent/devices").text)

        save(paused="on")
        self.assertFalse(state()["open"])
        self.assertIn("paused", self.ask("GET", "/").text)
        self.ask("POST", "/parent/bonus", {"minutes": 15})  # for all: a device you paused stays paused
        self.assertFalse(state()["open"])
        self.assertTrue(rules.is_open(self.store.settings(), client=other))
        self.ask("POST", "/parent/bonus", {"minutes": 0})

        self.assertIn("bad=", save(hours="own", start=soon, end=soon))
        save(hours="own", start=soon, end=later)
        self.assertFalse(state()["open"])
        settings = self.store.settings()
        self.assertFalse(rules.passes_untouched("r1.googlevideo.com", settings, "::ffff:" + me))  # the network filter agrees
        self.assertTrue(rules.passes_untouched("r1.googlevideo.com", settings, other))
        self.ask("POST", "/parent/bonus", {"device": me, "minutes": 15})  # for this device only
        self.assertTrue(state()["open"])
        self.assertEqual(list(self.store.settings()["device_bonus"]), [me])
        self.assertIn("Extra time", self.ask("GET", f"/parent/device?of={me}").text)
        self.ask("POST", "/parent/bonus", {"device": me, "minutes": 0})
        self.assertFalse(state()["open"])
        self.store.save_settings(hours=[soon, later])
        save(hours="always")
        self.assertTrue(state()["open"])
        self.assertFalse(rules.is_open(self.store.settings(), client=other))

        self.store.save_settings(hours=None)
        title = self.store.library()[A].title
        save(words=title)
        self.assertEqual(self.ask("GET", f"/watch/{A}").status, 404)
        self.assertIn(A, self.store.library_for(other))
        page = self.ask("GET", f"/parent/device?of={me}").text
        self.assertIn(pages.h(title), page)

    def test_requests_and_messages(self):
        for n in range(7):
            self.ask("POST", "/ask", {"text": f"<b>wish{n}"})
        self.assertEqual(len(self.store.requests()), 5)
        self.assertEqual(json.loads(self.ask("POST", "/ask", {"text": " "}).text), {"sent": False})
        self.ask("POST", "/parent/message", {"text": "no"})  # not signed in
        self.assertIsNone(self.store.settings()["message"])
        self.sign_in()
        self.assertIn("&lt;b&gt;wish0", self.ask("GET", "/parent").text)
        self.ask("POST", "/parent/message", {"text": "Dinner <time>"})
        self.assertIn("Dinner &lt;time&gt;", self.ask("GET", "/parent").text)
        self.store.save_settings(paused=True)
        self.assertEqual(json.loads(self.ask("GET", "/status").text)["message"]["text"], "Dinner <time>")
        self.store.save_settings(paused=False)
        self.store.recommend([A])
        self.ask("POST", "/parent/note", {"id": A, "note": "<u>Together"})
        self.assertIn("&lt;u&gt;Together", self.ask("GET", "/").text)

    def left(self):
        return json.loads(self.ask("GET", "/status").text).get("left")

    def test_coupons(self):
        self.store.save_settings(daily_limit=30)
        self.store.add_time("127.0.0.1", "", 1800)
        self.assertIn("watched your 30 min", self.ask("GET", "/").text)
        self.sign_in()
        self.ask("POST", "/parent/coupon", {"task": "Read <10> pages", "minutes": 15})
        code = self.store.coupons()[0]["code"]
        closed = self.ask("GET", "/").text
        self.assertIn("Read &lt;10&gt; pages", closed)
        self.assertNotIn(code, closed)
        self.store.save_settings(paused=True)
        self.assertIn("error", self.ask("POST", "/redeem", {"code": code}).text)
        self.store.save_settings(paused=False)
        self.assertEqual(json.loads(self.ask("POST", "/redeem", {"code": f" {code[:3].lower()} {code[3:]}"}).text), {"minutes": 15})
        self.assertIn("error", self.ask("POST", "/redeem", {"code": code}).text)  # works once
        self.assertAlmostEqual(self.left(), 900, delta=3)
        settings = self.store.settings()
        self.assertFalse(rules.is_open({**settings, "hours": ["03:00", "03:01"]}, client="10.0.0.9", now=datetime(2026, 1, 1)))
        self.assertTrue(rules.is_open({**settings, "hours": ["03:00", "03:01"]}, client="::ffff:127.0.0.1", now=datetime(2026, 1, 1)))
        # "I did it" and the parent's approval add to what is left
        self.ask("POST", "/parent/coupon", {"task": "Tidy", "minutes": 5})
        self.ask("POST", "/ask", {"task": self.store.coupons()[0]["at"]})
        request = self.store.requests()[0]
        self.assertEqual(request["text"], "I did it: Tidy")
        self.assertIn("Approve", self.ask("GET", "/parent").text)
        self.ask("POST", "/parent/coupon", {"approve": request["coupon"], "device": request["device"]})
        self.assertAlmostEqual(self.left(), 1200, delta=3)
        self.assertEqual((self.store.requests(), len(self.store.coupons(used=True))), ([], 2))
        for _ in range(5):
            self.ask("POST", "/redeem", {"code": "WRONG1"})
        self.assertIn("Too many", self.ask("POST", "/redeem", {"code": "WRONG1"}).text)

    def test_tasks(self):
        me = "127.0.0.1"
        self.ask("GET", "/")
        self.assertIn("No tasks yet", self.ask("GET", "/tasks").text)
        self.assertEqual(self.ask("POST", "/parent/tasks", {"ideas": 1, "idea": 0}).headers["Location"], "/parent")  # parents only
        self.assertEqual(self.store.tasks(), [])
        self.sign_in()
        add = lambda **f: self.ask("POST", "/parent/tasks", {"title": "Be <kind>", "skill": "kindness", "how": "tick", "repeat": "daily", "minutes": 0, **f}).headers["Location"]
        do = lambda n, what="send", **f: self.ask("POST", "/task", {"id": n, "do": what, **f}).headers["Location"]
        judge = lambda good, **f: self.ask("POST", "/parent/tasks", {"judge": self.store.sent_tasks()[0]["id"], "good": good, **f})
        for wrong in ({"skill": "x"}, {"how": "x"}, {"repeat": "x"}, {"title": " "}, {"device": "10.9.9.9"}):
            self.assertIn("bad=", add(**wrong))
        add(minutes=15)
        add(title="Tell", how="tell", repeat="weekly")
        add(title="Quran", how="timer", amount=10, skill="faith")
        self.store.seen("10.0.0.9")
        add(title="For another", device="10.0.0.9")
        page = self.ask("GET", "/tasks").text
        self.assertIn("Be &lt;kind&gt;", page)
        self.assertNotIn("For another", page)
        self.assertEqual(do(4), "/tasks?say=early")

        # Measured: words for one, a timer that the server checks for another
        self.assertEqual(do(2, answer=" "), "/tasks?say=early")
        self.assertEqual(do(2, answer="I shared <my> car"), "/tasks")
        self.assertEqual(do(3), "/tasks?say=early")
        do(3, "start")
        self.assertEqual(do(3), "/tasks?say=early")
        with self.store.read() as db:
            db.execute("UPDATE done SET at = at - 590 WHERE task = 3")
        do(3, "start")  # does not start again
        self.assertEqual(do(3), "/tasks?say=early")
        with self.store.read() as db:
            db.execute("UPDATE done SET at = at - 10 WHERE task = 3")
        self.assertEqual(do(3), "/tasks")
        self.assertIn("I shared &lt;my&gt; car", self.ask("GET", "/parent").text)
        self.assertEqual(len(json.loads(self.ask("GET", "/parent/pulse").text)["requests"]), 2)
        for _ in range(2):
            judge(1)
        self.assertEqual(self.store.stars(), {me: {"kindness": 1, "faith": 1}})

        # Not yet, then again; once a day
        do(1)
        judge(0, note="Under the bed too")
        status = json.loads(self.ask("GET", "/status").text)["praise"]
        self.assertEqual((status["good"], status["note"], status["minutes"]), (False, "Under the bed too", 0))
        self.assertEqual(do(1), "/tasks")
        number = self.store.sent_tasks()[0]["id"]
        judge(1, note="MashaAllah!")
        self.assertIn("bad=", self.ask("POST", "/parent/tasks", {"judge": number, "good": 1}).headers["Location"])
        self.assertEqual(do(1), "/tasks?say=early")
        with self.store.read() as db:
            db.execute("UPDATE done SET period = '2026-01-01' WHERE task = 1")
        self.assertIn("I did it", self.ask("GET", "/tasks").text)  # a new day

        # Earned minutes wait until the child wants them, and only once
        self.assertEqual(self.store.earned(me), 15)
        self.assertEqual(do(0, "use"), "/tasks?say=free")
        self.store.save_settings(daily_limit=30)
        self.store.add_time(me, "", 1800)
        self.assertIn("/tasks", self.ask("GET", "/").text)
        self.assertIn("You earned 15 minutes", self.ask("GET", "/tasks").text)
        for setting, says in (({"paused": True}, "paused"), ({"hours": [(datetime.now() + timedelta(hours=n)).strftime("%H:%M") for n in (2, 3)]}, "hours")):
            self.store.save_settings(**setting)
            self.assertEqual(do(0, "use"), f"/tasks?say={says}")
            self.store.save_settings(paused=False, hours=None)
        self.assertEqual(do(0, "use"), "/")
        self.assertAlmostEqual(self.left(), 900, delta=3)
        self.assertEqual(do(0, "use"), "/tasks")
        self.assertAlmostEqual(self.left(), 900, delta=3)

        self.ask("POST", "/parent/tasks", {"remove": 2})  # its star stays
        self.assertEqual(self.store.stars()[me]["kindness"], 2)
        self.ask("POST", "/parent/tasks", {"ideas": 1, "idea": [0, 5, 999]})
        self.ask("POST", "/parent/tasks", {"ideas": 1, "idea": [0]})
        self.assertEqual(len(self.store.tasks()), 5)
        self.assertEqual([tasks.period(r, datetime(2027, 1, 1).date()) for r in ("daily", "weekly", "once")], ["2027-01-01", "2026-W53", ""])
        self.assertEqual([tasks.plant(n) for n in (0, 1, 2, 3, 15)], [tasks.PLANTS[n][1] for n in (4, 3, 3, 2, 0)])
        for idea in tasks.IDEAS:
            self.assertTrue(idea[1] in tasks.SKILLS and idea[2] in tasks.HOW and idea[5] in tasks.REPEAT and (idea[2] == "timer") == (idea[3] > 0), idea)

    def test_earned_minutes_stop_at_closing_time(self):
        me, now = "127.0.0.1", int(time.time())
        def earn(*minutes):
            with self.store.write() as db:
                db.execute("DELETE FROM done")
                db.execute("DELETE FROM settings WHERE key = 'device_bonus'")
                db.executemany("INSERT INTO done (task, device, period, state, at, minutes) VALUES (?, ?, '', 'done', 0, ?)", [(n, me, m) for n, m in enumerate(minutes)])
        ends = lambda: self.store.settings()["device_bonus"].get(me, 0)
        earn(15, 60)
        self.assertEqual(self.store.use_earned(me, now + 20 * 60 + 30), 20)
        self.assertLessEqual(ends(), now + 20 * 60 + 30)
        self.assertEqual(self.store.earned(me), 55)
        self.assertEqual(self.store.use_earned(me, now + 20 * 60 + 30), 0)  # pressing again does not go past it
        self.assertEqual((self.store.earned(me), self.store.use_earned(me)), (55, 55))
        # The same through the page, with a closing time that may lie past midnight
        earn(120)
        opens, closes = datetime.now() - timedelta(hours=1), datetime.now() + timedelta(minutes=10)
        self.store.save_settings(hours=[opens.strftime("%H:%M"), closes.strftime("%H:%M")], daily_limit=30)
        self.assertEqual(self.ask("POST", "/task", {"do": "use"}).headers["Location"], "/")
        self.assertLessEqual(ends(), closes.timestamp())
        self.assertGreaterEqual(self.store.earned(me), 110)
        self.assertEqual(self.ask("POST", "/task", {"do": "use"}).headers["Location"], "/tasks?say=hours")

    def test_sample_video(self):
        self.sign_in()
        self.ask("POST", "/parent/reminders", {"sample": "break"})
        self.ask("POST", "/parent/reminders", {"now": "break"})
        message = json.loads(self.ask("GET", "/status").text)["message"]
        self.assertTrue(message["video"])
        self.assertTrue(message["text"])
        self.assertTrue(message["clip"].startswith("/clip/break?v="))
        self.assertEqual((self.folder / "data" / "clips" / "break").read_bytes(), web.SAMPLE.read_bytes())

    def test_reminders(self):
        def said():
            return [r["key"].split()[0] for r in json.loads(self.ask("GET", "/status").text)["say"]]
        self.sign_in()
        self.store.save_settings(daily_limit=60)
        for used, expected in ((3000, []), (320, ["five"]), (240, ["five", "one"])):
            self.store.add_time("127.0.0.1", "", used)
            self.assertEqual(said(), expected)
        self.ask("POST", "/parent/reminders", {"five": "", "one": "Last <minute>", "break": "Stretch!", "break_every": 25})
        self.assertEqual(said(), ["break", "one"])
        self.assertIn("Last &lt;minute&gt;", self.ask("GET", "/parent/time").text)
        self.store.save_settings(bonus_until=9999999999)
        self.assertEqual(said(), ["break"])

    def test_clip(self):
        def send(kind, body=b"0123456789", name="one", cookie=None):
            connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
            self.addCleanup(connection.close)
            connection.request("POST", f"/parent/clip?for={name}", body, {"Content-Type": kind, "Cookie": self.cookie if cookie is None else cookie})
            return connection.getresponse().status
        self.sign_in()
        self.assertEqual([send("text/html"), send("audio/mp4", name="../x"), send("audio/mp4", cookie=""), send("audio/mp4", b"")], [400, 400, 403, 413])
        self.assertEqual(self.ask("GET", "/clip/one").status, 404)
        self.assertEqual(send("video/mp4;codecs=x"), 200)
        reply = self.ask("GET", "/clip/one", Range="bytes=2-4")
        self.assertEqual((reply.status, reply.text, reply.headers["Content-Range"], reply.headers["Content-Type"]), (206, "234", "bytes 2-4/10", "video/mp4"))
        self.assertEqual(self.ask("GET", "/clip/one", Range="bytes=50-").status, 416)
        self.assertEqual(self.ask("GET", "/clip/../myvideos.db").status, 404)
        self.ask("POST", "/parent/reminders", {"drop": "one"})
        self.assertEqual(self.ask("GET", "/clip/one").status, 404)

    def test_family_code(self):
        code = self.store.settings()["family_code"]
        outside = {"X_Forwarded_For": "8.8.8.8", "X_Forwarded_Proto": "https"}
        self.assertIn("Family code", self.ask("GET", "/", **outside).text)
        for path in ("/", f"/watch/{A}", "/cards", "/status", "/you", "/shorts", "/clip/one", "/certificate"):
            page = self.ask("GET", path, **outside).text
            self.assertNotIn("Bunny", page, path)
            self.assertNotIn(A, page, path)
        self.assertEqual(self.ask("GET", "/health", **outside).text, '{"ok": true}')
        for path in ("/watched", "/report", "/ask", "/redeem"):
            self.assertEqual(self.ask("POST", path, {"id": A, "code": 150, "text": "x"}, **outside).status, 403)
        self.assertIn(A, self.store.library())
        self.assertEqual(self.ask("POST", "/enter", {"code": "WRONG"}, **outside).status, 403)
        names = set()
        for _ in range(2):  # two devices of one home are told apart
            reply = self.ask("POST", "/enter", {"code": f"{code[:4].lower()} {code[4:]}"}, **outside)
            self.assertIn("Secure", reply.headers["Set-Cookie"])
            self.cookie = reply.headers["Set-Cookie"].split(";")[0]
            self.assertIn("Bunny", self.ask("GET", "/", **outside).text)
            self.ask("POST", "/ask", {"text": f"wish {len(names)}"}, **outside)
            names = {r["device"] for r in self.store.requests()}
        self.assertEqual(len(names), 2)
        self.cookie = self.cookie[:-1] + ("0" if self.cookie[-1] != "0" else "1")
        self.assertNotIn("Bunny", self.ask("GET", "/", **outside).text)
        with mock.patch("myvideos.web.ONLINE", True):  # on a server no address is trusted
            self.cookie = ""
            self.assertNotIn("Bunny", self.ask("GET", "/").text)
        for _ in range(5):
            self.ask("POST", "/enter", {"code": "WRONG"}, **outside)
        self.assertEqual(self.ask("POST", "/enter", {"code": code}, **outside).status, 429)

    def test_recordings_need_the_code(self):
        self.store.path.with_name("clips").mkdir(exist_ok=True)
        (self.store.path.with_name("clips") / "one").write_bytes(b"voice of a parent")
        self.store.save_settings(clips={"one": {"id": 1, "type": "audio/mpeg"}})
        outside = {"X_Forwarded_For": "8.8.8.8"}
        self.assertIn("voice", self.ask("GET", "/clip/one").text)
        for path in ("/clip/one", "/parent/clip/one", "/certificate", "/something-new"):
            self.assertNotIn("voice", self.ask("GET", path, **outside).text, path)
        self.sign_in()
        self.assertIn("voice", self.ask("GET", "/parent/clip/one", **outside).text)

    def test_unread_body_is_not_the_next_request(self):
        inner = b"GET /health HTTP/1.1\r\nHost: x\r\n\r\n"
        for head in (b"GET / HTTP/1.1\r\nHost: x\r\nContent-Length: %d", b"HEAD / HTTP/1.1\r\nHost: x\r\nContent-Length: %d", b"POST /ask HTTP/1.1\r\nHost: x/y\r\nContent-Length: %d",
                     b"POST /ask HTTP/1.1\r\nHost: x\r\nContent-Length: 0\r\nContent-Length: %d", b"POST /ask HTTP/1.1\r\nHost: x\r\nTransfer-Encoding: chunked\r\nContent-Length: %d"):
            with socket.create_connection(("127.0.0.1", self.server.server_port), timeout=5) as s:
                s.sendall(head % len(inner) + b"\r\n\r\n" + inner)
                reply = b""
                try:
                    while part := s.recv(65536):
                        reply += part
                except ConnectionResetError:
                    pass
            self.assertEqual(reply.count(b"HTTP/1.1 "), 1, head)
            self.assertIn(b" 400 ", reply.split(b"\r\n")[0], head)

    def test_many_guesses_at_once(self):
        with ThreadPoolExecutor(20) as pool:
            replies = list(pool.map(lambda n: self.ask("POST", "/parent/login", {"password": f"wrong{n}"}).status, range(20)))
        self.assertEqual((replies.count(403), replies.count(429)), (5, 15))

    def test_home_addresses(self):
        for address, home in {"192.168.0.5": True, "10.1.1.1": True, "127.0.0.1": True, "100.100.1.1": True, "fd00::1": True, "8.8.8.8": False, "2001:4860::1": False, "x": False}.items():
            self.assertEqual(web.at_home(address), home, address)

    def test_large_body(self):
        self.assertEqual(self.ask("POST", "/parent/login", {"password": "x" * 300_000}).status, 413)


if __name__ == "__main__":
    unittest.main()
