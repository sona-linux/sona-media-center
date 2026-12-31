# tests/youtube-channels-test.py: the YouTube channels a person subscribes to.
# YouTube's feeds come from a small server in here, and yt-dlp is a stand-in,
# so nothing goes to the internet and no browser's sign in is read:
#
#     python3 tests/youtube-channels-test.py
#
# With "window" after it, it also uses the YouTube page of the window. That
# needs GTK, a display nobody uses (Xvfb) and a D-Bus session of its own,
# never the person's.

import atexit
import http.server
import importlib.machinery
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import urllib.parse
import zipfile

top = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
scratch = tempfile.mkdtemp(prefix="yt-channels-test-")
atexit.register(shutil.rmtree, scratch, ignore_errors=True)
os.environ["HOME"] = scratch
os.environ["XDG_CONFIG_HOME"] = os.path.join(scratch, "config")
os.environ["XDG_CACHE_HOME"] = os.path.join(scratch, "cache")

NEWS, SONGS, GONE, MORE = ("UC" + c * 22 for c in "abcd")
now = time.time()


def feed(name, *videos):
    entries = "".join(
        f"<entry><title>{t}</title><link rel='alternate' href='https://www.youtube.com/{where}{v}'/>"
        f"<published>{time.strftime('%Y-%m-%dT%H:%M:%S+00:00', time.gmtime(when))}</published></entry>"
        for t, where, v, when in videos)
    return f"<?xml version='1.0'?><feed xmlns='http://www.w3.org/2005/Atom'><title>{name}</title>{entries}</feed>"


FEEDS = {NEWS: feed("The News", ("Old story", "watch?v=", "n" * 11, now - 40 * 86400),
                    ("A short", "shorts/", "s" * 11, now + 50), ("Big &amp; new", "watch?v=", "m" * 11, now + 60)),
         SONGS: feed("Songs", ("A song", "watch?v=", "o" * 11, now - 86400))}
asked = []


class Feeds(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        channel = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)["channel_id"][0]
        asked.append(channel)
        # The first answer for one of them fails, as YouTube's do now and then.
        good = channel in FEEDS and not (channel == SONGS and asked.count(SONGS) == 1)
        self.send_response(200 if good else 404)
        self.end_headers()
        if good:
            self.wfile.write(FEEDS[channel].encode())

    def log_message(self, *a):
        pass


server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Feeds)
threading.Thread(target=server.serve_forever, daemon=True).start()
os.environ["SONA_YOUTUBE_FEEDS"] = f"http://127.0.0.1:{server.server_port}/feed"

bin_dir = os.path.join(scratch, "bin")
os.makedirs(bin_dir)
ran, answer = os.path.join(scratch, "ran"), os.path.join(scratch, "answer")
for name in ("yt-dlp", "mpv", "spd-say"):
    path = os.path.join(bin_dir, name)
    with open(path, "w") as f:
        f.write(f'#!/bin/sh\necho "{name} $*" >> "{ran}"\n' + (
            f'if [ -f "{answer}" ]; then cat "{answer}"; else '
            'echo "ERROR: [youtube:tab] channels: Failed to resolve url (does the playlist exist?)" '
            '>&2; exit 1; fi\n' if name == "yt-dlp" else ""))
    os.chmod(path, 0o755)
os.environ["PATH"] = bin_dir + ":" + os.environ["PATH"]


def yt_dlp_says(data):
    with open(answer, "w") as f:
        json.dump(data, f)


loader = importlib.machinery.SourceFileLoader("media_center", os.path.join(top, "sona-media-center"))
spec = importlib.util.spec_from_loader("media_center", loader)
mc = importlib.util.module_from_spec(spec)
loader.exec_module(mc)

failed = []


def check(what, ok, more=""):
    print(("ok    " if ok else "FAIL  ") + what + (f": {more}" if more and not ok else ""))
    if not ok:
        failed.append(what)


# Subscribing, and what is new.
check("channels are added once", len(mc.yt_add([(SONGS, "Songs"), (NEWS, "The News"), (NEWS, "The News")])) == 2
      and mc.yt_add([(NEWS, "The News")]) == [])
check("a channel that doesn't answer is told, the others are read",
      [c["id"] for c in mc.yt_check(mc.yt_load()["channels"] + [{"id": GONE, "title": "Gone"}])] == [GONE])
check("a feed that fails once is asked again", asked.count(SONGS) == 2, asked)
rows = mc.yt_new_rows()
check("the newest come first, without Shorts", [r["name"] for r in rows] == ["Big & new", "A song", "Old story"], rows)
check("a row says the channel and the day", rows[1]["about"] == "Songs, yesterday", rows[1])
about = {r["name"]: r["about"] for r in mc.yt_channel_rows()}
check("channels say how many are new", about == {"Songs": "nothing new", "The News": "1 new video"}, about)
mc.yt_watched(rows[0]["url"])
check("a video that was played is no longer new", mc.yt_channel_rows()[1]["about"] == "nothing new"
      and mc.yt_new_rows()[0]["about"].endswith(", watched"), mc.yt_new_rows()[0])
before = len(asked)
mc.yt_check(mc.yt_load()["channels"])
check("a channel is not asked again at once", len(asked) == before)

# From files.
table = f"Kanal-ID,Kanal-URL,Kanaltitel\n{NEWS},http://www.youtube.com/channel/{NEWS},\"News, the\"\n" \
        f"{MORE},http://www.youtube.com/channel/{MORE},Mäusic\n\n"
plain = os.path.join(scratch, "subscriptions.csv")
with open(plain, "w", encoding="utf-8") as f:
    f.write("\ufeff" + table)
wanted = [(NEWS, "News, the"), (MORE, "Mäusic")]
check("Takeout's table is read, in any language", mc.yt_from_file(plain) == wanted, mc.yt_from_file(plain))
packed = os.path.join(scratch, "takeout.zip")
with zipfile.ZipFile(packed, "w") as z:
    z.writestr("Takeout/YouTube/subscriptions/subscriptions.csv", table)
    z.writestr("Takeout/YouTube/comments/comments.csv", f"Comment ID,Channel ID\nx,{GONE}\n")
check("and the whole zip, only the subscriptions of it", mc.yt_from_file(packed) == wanted, mc.yt_from_file(packed))
opml = os.path.join(scratch, "list.opml")
with open(opml, "w") as f:
    f.write(f'<opml><body><outline text="The News" xmlUrl="https://www.youtube.com/feeds/videos.xml?channel_id={NEWS}"/>'
            '<outline text="Pod" xmlUrl="https://example.com/feed"/></body></opml>')
check("and OPML from another program", mc.yt_from_file(opml) == [(NEWS, "The News")], mc.yt_from_file(opml))

# From a browser: yt-dlp does it.
try:
    mc.yt_from_browser("firefox")
    check("without a sign in, that is said", False)
except RuntimeError as e:
    check("without a sign in, that is said", "Firefox isn't signed in to YouTube" in str(e), e)
yt_dlp_says({"entries": [{"channel_id": MORE, "channel": "More  things", "title": "More things"}, None, {"title": "x"}]})
check("the channels of the account are read", mc.yt_from_browser("brave") == [(MORE, "More things")])
with open(ran) as f:
    last = f.read().splitlines()[-1]
check("once, with that browser's sign in, and nothing is written",
      "--cookies-from-browser brave" in last and "--cookies " not in last, last)


def look():
    """In place of Gtk.main: the YouTube page of the window that was made."""
    from gi.repository import Gdk, Gtk

    def wait(until, seconds=15):
        end = time.time() + seconds
        while not until() and time.time() < end:
            while Gtk.events_pending():
                Gtk.main_iteration()
            time.sleep(0.02)
        return until()

    win = next(w for w in Gtk.Window.list_toplevels() if hasattr(w, "yt_list"))
    said = []
    win.say = lambda text, *a, **k: said.append(text)
    lines = lambda: [r.get_accessible().get_name() for r in win.yt_list.get_children()]
    heard = lambda words: wait(lambda: any(words in t for t in said))
    labels = {}

    def walk(w):
        if isinstance(w, Gtk.Button) and w.get_label():
            labels[w.get_label()] = w
        if isinstance(w, Gtk.Container):
            w.forall(walk)
    walk(win.page_of["youtube"])
    os.remove(mc.YT_CHANNELS)
    labels["New videos"].clicked()
    check("without channels it says what to do", heard("You don't subscribe to any channel here yet"), said)

    # Find a video, subscribe to its channel.
    yt_dlp_says({"title": "x", "entries": [
        {"_type": "url", "ie_key": "Youtube", "title": "Found", "url": "https://www.youtube.com/watch?v=" + "f" * 11,
         "channel": "The News", "channel_id": NEWS}]})
    win.yt_find.set_text("news")
    win.youtube_search()
    check("a search finds a video", heard("1 found."), said)
    labels["Subscribe to the channel"].clicked()
    check("its channel is subscribed to", heard("Subscribed to The News."), said)
    labels["Subscribe to the channel"].clicked()
    check("only once", heard("You already subscribe to The News."), said)

    # Bring in others from a file.
    mc.yt_feed_cache.clear()
    win.youtube_bring_in([(NEWS, "The News"), (SONGS, "Songs"), (GONE, "Gone")])
    check("bringing in says how many", "2 channels brought in, and 1 you already had" in said[-1], said[-1])
    labels["New videos"].clicked()
    check("New videos says how many, and what failed", heard("New videos: 3. Gone couldn't be checked."), said)
    check("each line says title, channel and day", lines()[1] == "A song, Songs, yesterday", lines())
    labels["My channels"].clicked()
    check("My channels says how many", heard("My channels: 3."), said)
    check("each with what is new", lines() == ["Gone", "Songs, nothing new", "The News, 1 new video"], lines())

    # Open one, and come back.
    yt_dlp_says({"title": "Songs - Videos", "channel": "Songs", "channel_id": SONGS, "entries": [
        {"_type": "url", "ie_key": "Youtube", "title": "An older song", "url": "https://www.youtube.com/watch?v=" + "p" * 11}]})
    win.yt_list.select_row(win.yt_list.get_row_at_index(1))
    win.youtube_enter()
    check("Enter opens a channel", heard("Songs: 1 video."), said)
    check("a video in it knows its channel", win.youtube_channel_here() == (SONGS, "Songs"), win.youtube_channel_here())
    win.youtube_back()
    check("Backspace comes back", len(lines()) == 3, lines())

    # Delete unsubscribes, and only in this list.
    win.yt_list.select_row(win.yt_list.get_row_at_index(0))
    key = Gdk.EventKey()
    key.keyval = Gdk.KEY_Delete
    check("Delete unsubscribes", win.on_youtube_key(win.yt_list, key) and "Unsubscribed from Gone." in said[-1], said[-1])
    check("and the line is gone", lines() == ["Songs, nothing new", "The News, 1 new video"], lines())
    check("from the file too", GONE not in open(mc.YT_CHANNELS).read())

    # Playing marks it as watched.
    labels["New videos"].clicked()
    check("the list comes again", wait(lambda: lines()[:1] and lines()[0].startswith("Big & new")), lines())
    win.start_player = lambda source, title, playing, **k: setattr(win, "playing", playing)
    win.stop = lambda **k: None
    win.youtube_enter()
    check("Enter plays, and the next follow", win.queue[0]["title"] == "Big & new" and len(win.queue) == 3)
    check("what was played counts as watched", mc.yt_load()["watched"] == ["m" * 11], mc.yt_load()["watched"])


if sys.argv[1:] == ["window"]:
    # An error in something GTK calls would only be printed.
    sys.excepthook = lambda kind, e, tb: check("no error in the window", False, f"{kind.__name__}: {e}")
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk
    Gtk.main = look
    mc.run_gui()

if failed:
    print(f"\n{len(failed)} YouTube channel check(s) FAILED.")
    sys.exit(1)
print("\nAll the YouTube channel checks passed.")
