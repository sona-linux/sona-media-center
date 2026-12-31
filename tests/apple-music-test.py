# tests/apple-music-test.py: Apple Music in a real Google Chrome, with a
# stand-in for Apple's page and its MusicKit player, so it needs no account
# and no internet:
#
#     python3 tests/apple-music-test.py
#
# It opens a Chrome window and the Media Center's window: it needs a display
# nobody uses (Xvfb), a D-Bus session and folders of its own, no sound card,
# and never the person's.

import atexit
import http.server
import importlib.machinery
import importlib.util
import os
import shutil
import sys
import tempfile
import threading
import time

top = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
scratch = tempfile.mkdtemp(prefix="apple-music-test-")
atexit.register(shutil.rmtree, scratch, ignore_errors=True)
os.environ["HOME"] = scratch
os.environ["XDG_CONFIG_HOME"] = os.path.join(scratch, "config")
os.environ["XDG_CACHE_HOME"] = os.path.join(scratch, "cache")

PAGE = """<!DOCTYPE html><title>Apple Music</title>
<button data-testid="sign-in-button" onclick="player.isAuthorized = true">Sign In</button><script>
const player = {isAuthorized: false, playbackState: 0, currentPlaybackTime: 0,
  currentPlaybackDuration: 0, volume: 1, nowPlayingItemIndex: -1, nowPlayingItem: null,
  queue: {length: 0}, songs: [], autoplayEnabled: true,
  at(i) { this.nowPlayingItemIndex = i; const id = this.songs[i]; this.currentPlaybackTime = 0;
    this.currentPlaybackDuration = 200;
    this.nowPlayingItem = {id, title: 'Song ' + id, artistName: 'Caf\\u00e9', albumName: 'Album'}; },
  async setQueue(q) { if (q.songs.includes('666')) throw new Error('CONTENT_UNAVAILABLE');
    this.songs = q.songs; this.queue = {length: q.songs.length}; this.at(0); },
  async changeToMediaAtIndex(i) { this.at(i); },
  async play() { await new Audio(SOUND).play(); this.playbackState = 2; },
  pause() { this.playbackState = 3; }, async stop() { this.playbackState = 4; },
  async playNext(q) { this.songs.splice(this.nowPlayingItemIndex + 1, 0, ...q.songs);
    this.queue = {length: this.songs.length}; },
  async playLater(q) { this.songs.push(...q.songs); this.queue = {length: this.songs.length}; },
  async skipToNextItem() { this.at(this.nowPlayingItemIndex + 1); },
  async skipToPreviousItem() { this.at(this.nowPlayingItemIndex - 1); },
  async seekToTime(t) { this.currentPlaybackTime = t; },
  async unauthorize() { this.isAuthorized = false; }};
// Real sound, so Chrome's rule against playing without a click counts.
const SOUND = 'data:audio/wav;base64,' + btoa('RIFF' + String.fromCharCode(100, 31, 0, 0)
  + 'WAVEfmt ' + String.fromCharCode(16,0,0,0, 1,0,1,0, 64,31,0,0, 64,31,0,0, 1,0,8,0)
  + 'data' + String.fromCharCode(64, 31, 0, 0) + String.fromCharCode(128).repeat(8000));
setTimeout(() => { window.MusicKit = {getInstance: () => player}; }, 1500);
</script>"""


class Apple(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(PAGE.encode())

    def log_message(self, *a):
        pass


server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Apple)
threading.Thread(target=server.serve_forever, daemon=True).start()
os.environ["SONA_APPLE_WEB_URL"] = f"http://127.0.0.1:{server.server_port}"

bin_dir = os.path.join(scratch, "bin")
os.makedirs(bin_dir)
with open(os.path.join(bin_dir, "spd-say"), "w") as f:
    f.write("#!/bin/sh\n")
os.chmod(os.path.join(bin_dir, "spd-say"), 0o755)
os.environ["PATH"] = bin_dir + ":" + os.environ["PATH"]

loader = importlib.machinery.SourceFileLoader("media_center", os.path.join(top, "sona-media-center"))
spec = importlib.util.spec_from_loader("media_center", loader)
mc = importlib.util.module_from_spec(spec)
loader.exec_module(mc)

failed = []


def check(what, ok, more=""):
    print(("ok    " if ok else "FAIL  ") + what + (f": {more}" if more and not ok else ""), flush=True)
    if not ok:
        failed.append(what)


# An error in something GTK calls would only be printed.
sys.excepthook = lambda kind, e, tb: check("no error in the window", False, f"{kind.__name__}: {e}")
import gi  # noqa: E402
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

events = []


def until(ready, secs=20):
    end = time.monotonic() + secs
    while not ready() and time.monotonic() < end:
        GLib.MainContext.default().iteration(False)
        time.sleep(0.01)
    return bool(ready())


def got(kind, data=...):
    return any(k == kind and data in (..., d) for k, d in events)


def js(expr):
    """Something about the page, asked the way the program asks it."""
    out = []
    lib.jobs.put((f"(() => {{ window.__seen = String({expr}); return 'ok'; }})()", None, False))
    real = lib.run_js

    def spy(e, *a):
        value = real(e, *a)
        if e == mc.APPLE_STATUS_JS:
            out.append(real("window.__seen"))
        return value
    lib.run_js = spy
    until(lambda: out, 5)
    lib.run_js = real
    return out[-1] if out else None


path, os.environ["PATH"] = os.environ["PATH"], bin_dir
try:
    mc.AppleWeb(GLib, lambda *a: None)
    check("without Chrome it does not start", False)
except mc.AppleWebError as e:
    check("without Chrome it says what to install", "Sona Manager" in str(e), str(e))
os.environ["PATH"] = path

lib = mc.AppleWeb(GLib, lambda _lib, kind, data: events.append((kind, data)), mix=0, autoplay=False)
lib.play(["11", "22", "33"], 1)      # asked for before the page is there
check("Apple's page opens, signed out", until(lambda: got("ready", False), 60), events)
check("the song asked for starts, without a click", until(lambda: got("song")), events)
row = dict(events).get("song") or {}
check("its name, singer and place", (row.get("name"), row.get("by"), row.get("index"), row.get("count"))
      == ("Song 22", "Caf\u00e9", 1, 3), row)
until(lambda: lib.seen)
check("Apple's Autoplay goes off", js("player.autoplayEnabled") == "false")
with open(f"/proc/{lib.proc.pid}/cmdline") as f:
    line = f.read()
check("the screen reader can read its window", "--force-renderer-accessibility" in line, line)
check("no port is opened for its remote control", "--remote-debugging-port" not in line, line)
check("its folder is only the person's", os.stat(mc.APPLE_PROFILE).st_mode & 0o777 == 0o700)

lib.pause()
check("pause", js("player.playbackState") == "3")
lib.pause()
check("play again", js("player.playbackState") == "2")
lib.volume(-10)
check("quieter", js("player.volume") == "0.9")
lib.seek(30)
check("forward 30 seconds", js("player.currentPlaybackTime") == "30")
until(lambda: lib.position == 30)
lib.previous_song()
check("previous goes to the start of the song first", js("player.currentPlaybackTime") == "0")
lib.add(["44"], "next")
lib.add(["55"], "later")
check("play next and add to queue", js("player.songs") == "11,22,44,33,55", js("player.songs"))
until(lambda: lib.count == 5)
events.clear()
lib.next_song()
check("next song is told", until(lambda: got("song")) and events[-1][1]["name"] == "Song 44", events)
lib.sign_in()
check("sign in presses Apple's button", until(lambda: got("signed_in", True)), events)
lib.sign_out()
check("sign out", until(lambda: got("signed_in", False)), events)
events.clear()
lib.play(["666"])
check("a song Apple refuses is told", until(lambda: got("failed")) and "CONTENT_UNAVAILABLE" in
      dict(events)["failed"], events)
lib.play(["11", "22"])
until(lambda: lib.seen)
lib.set_mix(6)
js("(player.currentPlaybackTime = 196)")
check("crossfade makes the end quieter", js("player.volume") == "0.45", js("player.volume"))
js("(player.currentPlaybackTime = 199.5)")
check("... and goes on to the next song, as loud as before",
      until(lambda: lib.index == 1) and js("player.volume") == "0.9", (lib.index, js("player.volume")))
js("setTimeout(() => location.reload(), 10)")
lib.play(["77"])
check("the page loading again does not break it", until(lambda: lib.ready and js("!!window.MusicKit") == "true"))
events.clear()
lib.play(["88"])
check("... and songs still play", until(lambda: got("song")), events)
js("(player.playbackState = 10)")
check("the end of the last song is told", until(lambda: got("finished")), events)
js("setTimeout(() => window.close(), 10)")
closed = until(lambda: got("ended"), 5)
if not closed:
    lib.stop(now=True)
check("closing quits Chrome", until(lambda: got("ended")), events)
check("nothing of it is left running", lib.proc.poll() is not None or not os.path.exists(f"/proc/{lib.proc.pid}"))

# The profile, and so the sign in, is kept for the next time.
events.clear()
lib = mc.AppleWeb(GLib, lambda _lib, kind, data: events.append((kind, data)))
check("it opens a second time", until(lambda: got("ready"), 60), events)
lib.quit()
check("and closes when the Media Center does, without a word", until(lambda: got("ended", None)), events)
lib = None


def look():
    win = next(w for w in Gtk.Window.list_toplevels() if hasattr(w, "am_list"))
    said = []
    say = win.say
    win.say = lambda words, *a, **k: (said.append(words), say(words, *a, **k))[1]
    win.apple_sign_in()
    check("window: sign in tells where", "Google Chrome" in said[-1], said)
    check("window: signed in is said", until(lambda: "Signed in to Apple Music. Whole songs play now."
                                             in said, 60), said)
    win.apple_add_songs([{"id": "11", "name": "Song 11", "title": "Song 11", "link": ""}], "Song 11", "next")
    check("window: the song is said", until(lambda: any(w.startswith("Song 11, by Caf") for w in said)), said)
    win.apple_show()
    check("window: the Apple Music window comes forward", said[-1] == "The Apple Music window.", said)
    pid = win.apple.proc.pid
    win.apple.stop(now=True)
    check("window: closed", until(lambda: win.apple is None) and not os.path.exists(f"/proc/{pid}"), said)
    notes = open(os.path.join(top, "sona-media-center")).read()
    check("no Firefox left in the Apple Music page", "Firefox window" not in notes)


Gtk.main = look
mc.run_gui()

if failed:
    print(f"\n{len(failed)} Apple Music check(s) FAILED.")
    sys.exit(1)
print("\nAll the Apple Music checks passed.")
