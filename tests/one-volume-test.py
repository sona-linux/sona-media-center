# tests/one-volume-test.py: one volume for all of Sona Media Center. The real
# window plays a tone with mpv into its own output, on a PipeWire of this
# test's own; what comes out is recorded while the volume keys are used, a
# stand-in for Pandora plays, the sound output is changed, and the own output
# is taken away. It needs bwrap, Xvfb, PipeWire, WirePlumber and pactl. Nothing
# is heard: run it through the lines below, never on the person's desktop.
#
#     python3 tests/one-volume-test.py

import array
import importlib.machinery
import importlib.util
import json
import math
import os
import subprocess
import sys
import time

top = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if "--inside" not in sys.argv:
    sys.exit(subprocess.call([
        "bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", "--tmpfs", "/tmp", "--tmpfs", "/run/user",
        "--ro-bind", top, "/tmp/src", "--unshare-pid", "--unshare-net", "--unshare-ipc", "--die-with-parent",
        "--setenv", "HOME", "/tmp/h", "--setenv", "XDG_RUNTIME_DIR", "/tmp/r", "--setenv", "XDG_CONFIG_HOME", "/tmp/h/c",
        "--setenv", "XDG_CACHE_HOME", "/tmp/h/k", "--setenv", "XDG_STATE_HOME", "/tmp/h/s", "--setenv", "DISPLAY", ":77",
        "--setenv", "NO_AT_BRIDGE", "1", "--unsetenv", "WAYLAND_DISPLAY", "--unsetenv", "PULSE_SERVER",
        "--unsetenv", "PULSE_SINK", "--unsetenv", "DBUS_SESSION_BUS_ADDRESS",
        "dbus-run-session", "--", sys.executable, "/tmp/src/tests/one-volume-test.py", "--inside"]))

assert os.environ["XDG_RUNTIME_DIR"] == "/tmp/r" and not os.path.exists(f"/run/user/{os.getuid()}")
for folder in ("/tmp/r", "/tmp/h", "/tmp/bin", "/tmp/h/c/sona-media-center"):
    os.makedirs(folder, mode=0o700, exist_ok=True)
with open("/tmp/bin/spd-say", "w") as f:
    f.write(f"#!{sys.executable}\n")
os.chmod("/tmp/bin/spd-say", 0o755)
os.environ["PATH"] = "/tmp/bin:" + os.environ["PATH"]
quiet = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "stdin": subprocess.DEVNULL}
for command in (["Xvfb", ":77", "-screen", "0", "1000x800x24", "-nolisten", "tcp"], ["pipewire"],
                ["pipewire-pulse"], ["wireplumber"]):
    subprocess.Popen(command, **quiet)
    time.sleep(0.6)


def pactl(*args):
    return subprocess.run(["pactl", *args], capture_output=True, text=True, timeout=8).stdout


for _ in range(40):
    if pactl("info"):
        break
    time.sleep(0.2)
for name in ("out", "two"):
    pactl("load-module", "module-null-sink", f"sink_name={name}")
pactl("set-default-sink", "out")
with open("/tmp/tone.raw", "wb") as f:
    f.write(array.array("h", (int(12000 * math.sin(i * 0.1)) for i in range(16000 * 120))).tobytes())
with open("/tmp/h/c/sona-media-center/settings.json", "w") as f:
    json.dump({"volume": 50}, f)

loader = importlib.machinery.SourceFileLoader("media_center", "/tmp/src/sona-media-center")
sys.dont_write_bytecode = True
mc = importlib.util.module_from_spec(importlib.util.spec_from_loader("media_center", loader))
loader.exec_module(mc)
import gi  # noqa: E402
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

failed, said = [], []


def check(ok, what, more=""):
    print(("ok    " if ok else "FAIL  ") + what + (f" ({more})" if more != "" else ""), flush=True)
    if not ok:
        failed.append(what)


def run(seconds):
    """The window goes on working meanwhile."""
    loop = GLib.MainLoop()
    GLib.timeout_add(int(seconds * 1000), lambda: loop.quit() and False)
    loop.run()


def loud(sink="out", seconds=0.5):
    rec = subprocess.Popen(["parec", "-d", f"{sink}.monitor", "--latency-msec=30", "--format=s16le", "--rate=16000",
                            "--channels=1"], stdout=subprocess.PIPE)
    run(seconds + 0.5)
    rec.terminate()
    data = rec.stdout.read()
    return max(map(abs, array.array("h", data[:len(data) // 2 * 2])), default=0)


def near(got, want):
    return abs(got - want) <= want * 0.15 + 60


def story():
    win = next(w for w in Gtk.Window.list_toplevels() if hasattr(w, "one_volume"))
    say = win.say
    win.say = lambda text, *a, **k: (said.append(text), say(text, *a, **k))[1]
    run(1.5)
    check(win.one_volume(), "there is one volume")
    win.volume(5)
    check(said[-1] == "Volume 55.", "it can be set when nothing plays", said[-1:])
    win.volume(-5)
    tone = "/tmp/tone.wav"
    import wave
    with wave.open(tone, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(open("/tmp/tone.raw", "rb").read())
    win.start_player(tone, "Tone", {"name": "Tone", "service": "file"})
    run(2.5)
    full = 12000
    got = loud()
    check(near(got, full * 0.5 ** 3), "a file plays at the volume of last time, 50", got)
    for _ in range(10):
        win.volume(5)
    run(0.5)
    got = loud()
    check(said[-1] == "Volume 100." and near(got, full), "turned up to 100, it is at its full loudness", got)
    for _ in range(12):
        win.volume(-5)
    run(0.5)
    got = loud()
    check(near(got, full * 0.4 ** 3), "and down to 40", got)
    check(json.load(open("/tmp/h/c/sona-media-center/settings.json"))["volume"] == 40, "it is kept")
    streams = json.loads(pactl("-f", "json", "list", "sink-inputs"))
    check([i["volume"] for i in streams if i["properties"].get("node.name") != "sona-media-center.playback"
           and any(v["value_percent"] != "100%" for v in i["volume"].values())] == [], "the player itself is at full")

    # Another service at the same volume: Pandora's player, a stand-in that
    # remembers its own old volume, far down.
    os.makedirs("/tmp/h/c/sona-media-center/pianobar", exist_ok=True)
    with open("/tmp/h/c/sona-media-center/pianobar/config", "w") as f:
        f.write("user = a\n")
    with open("/tmp/h/c/sona-media-center/pianobar/state", "w") as f:
        f.write("volume = -27\n")
    with open("/tmp/bin/pianobar", "w") as f:
        f.write("#!/bin/sh\nexec pacat --format=s16le --rate=16000 --channels=1 /tmp/tone.raw\n")
    os.chmod("/tmp/bin/pianobar", 0o755)
    win.stop(quiet=True)
    win.use_output()
    win.pandora = bar = mc.Pianobar(GLib, win.on_pandora, 100, full=True)
    bar.playing = True
    win.player = bar
    win.level_player()
    run(1.5)
    got = loud()
    check(near(got, full * 0.4 ** 3), "Pandora is as loud as everything else", got)
    check(open("/tmp/h/c/sona-media-center/pianobar/state").read() == "volume = 0\n", "its own old volume is gone")
    win.volume(20)
    run(0.5)
    got = loud()
    check(near(got, full * 0.6 ** 3) and said[-1] == "Volume 60.", "and the same keys turn it up", got)
    bar.stop(now=True)
    win.player = win.pandora = None
    run(0.5)

    # Opening Pandora: pianobar goes on with the last station by itself.
    with open("/tmp/bin/pianobar", "w") as f:
        f.write(f"""#!{sys.executable}
import ctypes, os, subprocess, sys
state, out = open("/tmp/h/c/sona-media-center/pianobar/state").read(), os.environ["SONA_MEDIA_EVENTS"]
def tell(kind, **info):
    with open(out, "w") as f:
        f.write(kind + "\\n" + "".join(f"{{k}}={{v}}\\n" for k, v in dict(pRet=1, wRet=0, **info).items())
                + "@@sona-media-center-end@@\\n")
def song(station):
    tell("stationfetchplaylist")
    tell("songstart", artist="Somebody", title="A song", album="", stationName=station, rating=0)
names = ["Jazz", "Blues"]
tell("userlogin")
tell("usergetstations", stationCount=2, station0=names[0], station1=names[1])
asks = "autostart_station" not in state
tone = None
def play():
    global tone
    tone = tone or subprocess.Popen(["pacat", "--format=s16le", "--rate=16000", "--channels=1", "/tmp/tone.raw"],
                                    preexec_fn=lambda: ctypes.CDLL(None).prctl(1, 15))   # ends with this one
if not asks:
    play()
    song("Jazz")
log = open("/tmp/typed", "a", buffering=1)
for line in iter(lambda: sys.stdin.read(1), ""):
    log.write(line)
    if line in "01":
        picked = line
    if line == "s":
        asks = True
    if line == "\\n" and asks:
        asks = False
        play()
        song(names[int(picked)])
""")
    state_file = "/tmp/h/c/sona-media-center/pianobar/state"

    def remember():
        with open(state_file, "w") as f:
            f.write("volume = 0\nautostart_station = 12\n")
    remember()
    said.clear()
    win.pandora_connect()
    run(1.5)
    check(win.player is win.pandora and win.playing and win.playing["name"] == "Jazz"
          and "Going on with Jazz." in said, "opening Pandora: the window knows what plays", said)
    check("Somebody, A song" in win.status.get_text(), "and shows the song", win.status.get_text())
    got = loud()
    check(near(got, full * 0.6 ** 3), "at the one volume", got)
    win.volume(-5)
    win.volume(5)
    win.pandora_play(1)
    run(1)
    check(win.playing["name"] == "Blues" and open("/tmp/typed").read() == "s1\n",
          "another station is really picked", (win.playing, open("/tmp/typed").read()))
    win.stop(quiet=True)
    run(1)

    # Something else plays: Pandora stays quiet until a station is picked.
    remember()
    win.start_player(tone, "Tone", {"name": "Tone", "service": "file"})
    run(1)
    said.clear()
    win.pandora_connect()
    run(1.5)
    check(win.playing["name"] == "Tone" and not win.pandora.playing and "autostart" not in open(state_file).read(),
          "opened while something else plays: it stays quiet", said)
    win.pandora_play(0)
    run(1.5)
    check(win.player is win.pandora and win.playing["name"] == "Jazz", "until a station is picked", said[-2:])
    win.stop(quiet=True)
    run(0.5)

    # The sound output changed while something plays: never at full.
    win.start_player(tone, "Tone", {"name": "Tone", "service": "file"})
    run(2)
    rec = subprocess.Popen(["parec", "-d", "out.monitor", "--latency-msec=30", "--format=s16le", "--rate=16000",
                            "--channels=1"], stdout=subprocess.PIPE)
    run(0.7)
    Dialog = Gtk.Dialog.run
    Gtk.Dialog.run = lambda d: ([b.set_active(True) for b in d.get_content_area().get_children()
                                 if isinstance(b, Gtk.RadioButton) and "two" in b.get_label().lower()],
                                Gtk.ResponseType.OK)[1]
    win.choose_output()
    Gtk.Dialog.run = Dialog
    run(1.5)
    rec.terminate()
    data = rec.stdout.read()
    most = max(map(abs, array.array("h", data[:len(data) // 2 * 2])), default=0)
    check(most < full * 0.6 ** 3 * 1.3, "changing the output: nothing loud on the old one", most)
    got = loud("two")
    check(near(got, full * 0.6 ** 3), "and the same volume on the new one", (got, said[-1:]))

    check("Paused." not in said and win.playing, "it went on playing", said[-3:])

    # Its own output is gone: each player has its volume again, soon.
    win.one_stream.proc.kill()
    run(2)
    got = max(loud("out"), loud("two"))
    check(not win.one_volume() and got < full * 0.6 ** 3 * 1.3, "its own output gone: not at full", got)
    win.volume(5)
    run(0.5)
    check(said[-1] == "Volume 65.", "and the keys still work", said[-1:])
    win.destroy()


def begin():
    try:
        story()
    except Exception:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        failed.append("the test itself")
        Gtk.main_quit()
    return False


GLib.timeout_add(1500, begin)
mc.main([])
print(f"{len(failed)} failed" if failed else "all passed", flush=True)
os._exit(1 if failed else 0)
