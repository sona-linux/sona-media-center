#!/usr/bin/env python3
"""tests/stream-volume-test.py: the volume of Pandora is heard at once
(StreamVolume in sona-media-center). A tone is played by a stand-in for
pianobar, on a sound server of this test's own with no real output, and
recorded there. Needs pulseaudio (pactl, pacat, parec); nothing is heard.

    python3 tests/stream-volume-test.py sona-media-center
"""

import array
import math
import os
import re
import subprocess
import sys
import tempfile
import time

code = open(sys.argv[1]).read()
part = re.search(r"^class StreamVolume:.*?(?=^# -{5,} pianobar)", code, re.S | re.M).group()
space = {}
exec("import json, subprocess, threading, time\n" + part, space)

work = tempfile.mkdtemp()
os.environ.update(XDG_RUNTIME_DIR=work, HOME=work, PULSE_SERVER=f"unix:{work}/pa")
for name in ("DISPLAY", "WAYLAND_DISPLAY", "PULSE_SINK", "DBUS_SESSION_BUS_ADDRESS"):
    os.environ.pop(name, None)
server = subprocess.Popen(["pulseaudio", "-n", "--daemonize=no", "--use-pid-file=no", "--exit-idle-time=-1",
                           "-L", "module-null-sink sink_name=n",
                           "-L", f"module-native-protocol-unix socket={work}/pa auth-anonymous=1"],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
running, failures = [server], []


def check(ok, what, detail=""):
    print(("ok   " if ok else "FAIL ") + what + (f" ({detail})" if detail else ""))
    if not ok:
        failures.append(what)


try:
    for _ in range(50):
        if subprocess.run(["pactl", "info"], capture_output=True).returncode == 0:
            break
        time.sleep(0.1)
    tone = os.path.join(work, "tone")
    with open(tone, "wb") as f:
        f.write(array.array("h", (int(12000 * math.sin(i * 0.1)) for i in range(16000 * 20))).tobytes())
    kind = ["--format=s16le", "--rate=16000", "--channels=1"]
    play = subprocess.Popen(["pacat", *kind, "--latency-msec=100", tone])
    other = subprocess.Popen(["pacat", *kind, "--volume=0", "--latency-msec=100", tone])
    running += [play, other]
    time.sleep(1)
    rec = subprocess.Popen(["parec", "-d", "n.monitor", *kind, "--latency-msec=20"], stdout=subprocess.PIPE)
    running.append(rec)
    os.set_blocking(rec.stdout.fileno(), False)
    time.sleep(0.5)
    rec.stdout.read()

    def loudest(seconds):
        time.sleep(seconds)
        data = rec.stdout.read() or b""
        return max(map(abs, array.array("h", data[:len(data) // 2 * 2])), default=0)
    full = 0
    for _ in range(20):             # until the recording has begun
        full = max(full, loudest(0.3))
        if full > 8000:
            break
    check(full > 8000, "the tone is there", full)
    volume = space["StreamVolume"](play.pid)
    for percent in (90, 80, 70, 60, 50):     # held down: the last one counts
        volume.set(percent)
    loudest(0.5)                    # (the change, and what was on its way)
    half = loudest(0.3)
    check(0 < half < full * 0.3, "half a second later it is quieter", f"{full} to {half}")
    others = subprocess.run(["pactl", "list", "sink-inputs"], capture_output=True, text=True).stdout
    check("   0%" in others or " 0%" in others, "another program's volume is left alone")
    volume.set(100)
    loudest(0.5)
    check(loudest(0.3) > full * 0.9, "and up again")
    gone = space["StreamVolume"](999999999)
    thread = gone.set(50)
    thread.join(6)
    check(not thread.is_alive() and not gone.working, "a program without sound: it gives up")
finally:
    for p in reversed(running):
        p.terminate()
        p.wait(5)
print(f"{len(failures)} failed" if failures else "all passed")
sys.exit(1 if failures else 0)
