# tests/chat-bot-window-test.py: the Sona Chat Bot page, with a stand-in for the
# bot (tests/chat-bot-test.py has the real one). It needs GTK, a display nobody
# uses (Xvfb) and a D-Bus session of its own, never the person's.
#
#     python3 tests/chat-bot-window-test.py

import atexit
import importlib.machinery
import importlib.util
import json
import os
import shutil
import stat
import sys
import tempfile
import time

top = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
scratch = tempfile.mkdtemp(prefix="chat-bot-window-")
atexit.register(shutil.rmtree, scratch, ignore_errors=True)
os.environ.update(HOME=scratch, XDG_CONFIG_HOME=scratch + "/config", XDG_CACHE_HOME=scratch + "/cache",
                  SONA_CHAT_BOT=scratch + "/bot")
with open(scratch + "/bot", "w") as f:
    f.write(f"""#!{sys.executable}
import json, sys
log = open({scratch + '/asked'!r}, "a", buffering=1)
def tell(**m): print(json.dumps(m), flush=True)
state = dict(event="state", connected=True, playing="", paused=False, alone=False, volume=60, waiting=[], more=0)
for line in sys.stdin:
    log.write(line)
    m = json.loads(line)
    if "host" in m:
        if m["host"] == "nowhere":
            tell(event="over", text="The chat server couldn't be reached: no")
            break
        tell(event="note", text="The bot is in the channel as Sona Music.")
        tell(**state)
    if m.get("do") == "play":
        names = [i["title"] for i in m["items"]]
        state.update(playing=state["playing"] or names.pop(0))
        state["waiting"] += names
        tell(**state)
    if m.get("do") == "volume":
        state["volume"] = m["to"]
        tell(**state)
""")
os.chmod(scratch + "/bot", 0o755)

loader = importlib.machinery.SourceFileLoader("media_center", os.path.join(top, "sona-media-center"))
spec = importlib.util.spec_from_loader("media_center", loader)
mc = importlib.util.module_from_spec(spec)
loader.exec_module(mc)
failed = []


def check(what, ok, more=""):
    print(("ok    " if ok else "FAIL  ") + what + (f": {more}" if more != "" and not ok else ""), flush=True)
    if not ok:
        failed.append(what)


def look():
    from gi.repository import Gtk

    def wait(until, seconds=10):
        end = time.time() + seconds
        while not until() and time.time() < end:
            while Gtk.events_pending():
                Gtk.main_iteration()
            time.sleep(0.02)
        return bool(until())

    win = next(w for w in Gtk.Window.list_toplevels() if hasattr(w, "cb_list"))
    said, labels = [], {}
    win.say = lambda text, *a, **k: said.append(text)

    def heard(words):
        check(f"says: {words}", wait(lambda: any(words in t for t in said)), said[-4:])
        said.clear()

    def asked():
        with open(scratch + "/asked") as f:
            return [json.loads(x) for x in f]

    def walk(w):
        if isinstance(w, Gtk.Button) and w.get_label():
            labels.setdefault(w.get_label(), w)
        if isinstance(w, Gtk.Container):
            w.forall(walk)
    walk(win.page_of["chatbot"])
    walk(win.page_of["youtube"])
    lines = lambda: [r.get_accessible().get_name() for r in win.cb_list.get_children()]

    labels["Next"].clicked()
    heard("Start the bot first")
    win.cb_entries["password"].set_text("hush")
    win.cb_entries["host"].set_text("chat.example.com:7777")
    labels["Start the bot"].clicked()
    heard("The bot is in the channel as Sona Music.")
    first = asked()[0]
    check("it gets the settings", (first["host"], first["port"], first["password"], first["folders"], first["others"])
          == ("chat.example.com", 7777, "hush", [], True), first)
    check("only the person can read them", stat.S_IMODE(os.stat(mc.CHATBOT_CONFIG).st_mode) == 0o600)
    check("the page says that it is there", wait(lambda: "in the channel. Volume 60" in win.cb_state.get_text()),
          win.cb_state.get_text())

    music = scratch + "/Album"
    os.makedirs(music + "/Two")
    for n in ("b.mp3", "A.flac", "cover.jpg", ".hidden.mp3", "Two/c.ogg"):
        open(f"{music}/{n}", "w").close()
    win.chatbot_choose = lambda title, folder: [music]
    labels["Play a folder..."].clicked()
    check("a folder plays in order, only its music", wait(lambda: lines() == ["Playing: A", "b", "c"]), lines())
    labels["Louder"].clicked()
    heard("Volume 70.")
    check("the volume is kept", mc.chatbot_settings()["volume"] == 70 and mc.chatbot_settings()["password"] == "hush")

    video = "https://www.youtube.com/watch?v=" + "v" * 11
    win.fill(win.yt_list, [{"name": "A video", "url": video}])
    labels["Play in Sona Chat"].clicked()
    check("a video of the YouTube page goes into the channel", wait(lambda: lines()[-1] == "A video")
          and asked()[-1]["items"] == [{"kind": "youtube", "source": video, "title": "A video"}], asked()[-1])
    win.cb_find.set_text("some words")
    win.chatbot_find()
    heard("Looking for some words.")
    check("words are looked for", wait(lambda: asked()[-1] == {"do": "search", "words": "some words"}), asked()[-1])
    labels["Stop the bot"].clicked()
    heard("The bot has left the channel.")
    check("and the list is empty", lines() == [], lines())
    win.cb_entries["host"].set_text("nowhere")
    labels["Start the bot"].clicked()
    heard("The chat server couldn't be reached: no")
    check("it can be started again", win.chatbot is None)


sys.excepthook = lambda kind, e, tb: check("no error in the window", False, f"{kind.__name__}: {e}")
import gi  # noqa: E402
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402
Gtk.main = look
mc.run_gui()
if failed:
    print(f"\n{len(failed)} chat bot page check(s) FAILED.")
    sys.exit(1)
print("\nAll the chat bot page checks passed.")
