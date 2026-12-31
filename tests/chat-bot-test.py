# tests/chat-bot-test.py: Sona Chat's music bot with a real Mumble server.
#
#     python3 tests/chat-bot-test.py
#
# It needs mumble-server, ffmpeg and openssl on PATH, SONA_LIBOPUS (the path of
# libopus.so), and a place of its own: it uses port 64999 of this computer.
# yt-dlp is a stand-in, so nothing goes to the internet. The songs are tones: a
# listener in the channel measures which one it hears.

import array
import atexit
import ctypes
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time

top = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(top, "chat-bot"))
import mumble  # noqa: E402

PORT, RATE = 64999, 48000
scratch = tempfile.mkdtemp(prefix="chat-bot-test-")
started, failed = [], []


@atexit.register
def tidy():
    for p in reversed(started):
        if p.poll() is None:
            p.kill()
        p.wait()
    shutil.rmtree(scratch, ignore_errors=True)


def check(what, ok, more=""):
    print(("ok    " if ok else "FAIL  ") + what + (f": {more}" if more != "" and not ok else ""), flush=True)
    if not ok:
        failed.append(what)
    return ok


def wait(until, seconds=10):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if until():
            return True
        time.sleep(0.05)
    return bool(until())


def song(path, tone, seconds):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                    f"aevalsrc=0.3*sin(2*PI*{tone}*t)|0.3*sin(2*PI*{tone * 2}*t):s={RATE}:d={seconds}", path], check=True)
    return path


def server():
    p = subprocess.Popen(["mumble-server", "-fg", "-ini", scratch + "/server.ini"], stdout=subprocess.DEVNULL,
                         stderr=open(scratch + "/server.log", "a"))
    started.append(p)
    time.sleep(1.5)
    return p


subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", "/CN=localhost",
                "-addext", "subjectAltName=DNS:localhost", "-keyout", scratch + "/key.pem", "-out", scratch + "/cert.pem"],
               check=True, capture_output=True)
os.environ["SSL_CERT_FILE"] = scratch + "/cert.pem"
with open(scratch + "/server.ini", "w") as f:
    f.write(f"database={scratch}/server.sqlite\nport={PORT}\nhost=127.0.0.1\nbandwidth=558000\nusers=10\n"
            f"serverpassword=let me in\nsslCert={scratch}/cert.pem\nsslKey={scratch}/key.pem\nbonjour=false\n"
            f"messageburst=5\nmessagelimit=1\nlogfile={scratch}/murmur.log\n")
running = server()

music, private = scratch + "/Music", scratch + "/Private"
one = song(music + "/The Band/Blue River.flac", 400, 4)
two = song(music + "/The Band/Green Hill.mp3", 600, 4)
secret = song(private + "/Secret tape.flac", 900, 3)
os.symlink(secret, music + "/Way out.flac")
video = song(scratch + "/video.webm", 800, 4)
os.mkdir(scratch + "/bin")
ran = scratch + "/ran"
with open(scratch + "/bin/yt-dlp", "w") as f:
    f.write(f"""#!{shutil.which("bash")}
echo "$*" >> {ran}
case "$*" in
  *broken*) echo "ERROR: [youtube] brokenbroke: This video is private" >&2; exit 1;;
  *-J*) echo '{{"entries": [{{"title": "A <b>video</b>", "url": "https://www.youtube.com/watch?v=vvvvvvvvvvv"}}]}}';;
  *) while read -r -N 4096 x; do :; done < /dev/null; exec {shutil.which("cat")} {video};;
esac
""")
os.chmod(scratch + "/bin/yt-dlp", 0o755)


class Ear:
    """A person in the channel: hears the bot, reads it, and writes."""

    def __init__(self, name="Listener"):
        self.lib = ctypes.CDLL(os.environ["SONA_LIBOPUS"])
        self.lib.opus_decoder_create.restype = ctypes.c_void_p
        self.lib.opus_decode.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int32, ctypes.c_void_p,
                                         ctypes.c_int, ctypes.c_int]
        self.state = self.lib.opus_decoder_create(RATE, 2, None)
        self.sound, self.times, self.read = [], [], []
        self.c = mumble.Client("localhost", PORT, name, password="let me in", on_voice=self.voice, on_text=self.text)
        self.c.connect()

    def voice(self, _session, _sequence, frame, _last):
        out = (ctypes.c_short * (5760 * 2))()
        n = self.lib.opus_decode(self.state, frame, len(frame), out, 5760, 0)
        self.sound.append(array.array("h", out[:n * 2]))
        self.times.append(time.monotonic())

    def text(self, _actor, _channels, message):
        self.read.append(message)

    def level(self, tone, seconds=0.5, side=0):
        """How loud a tone is in what comes in the next moment, 0 to 1."""
        at = len(self.sound)
        time.sleep(seconds)
        s = [x for frame in self.sound[at:] for x in frame[side::2]]
        if len(s) < RATE * seconds / 2:
            return 0.0
        a = sum(x * math.cos(2 * math.pi * tone * i / RATE) for i, x in enumerate(s))
        b = sum(x * math.sin(2 * math.pi * tone * i / RATE) for i, x in enumerate(s))
        return math.hypot(a, b) * 2 / len(s) / 32768

    def says(self, words):
        self.read.clear()
        self.c.send_text(words, [0])

    def reads(self, words, seconds=10):
        return check(f"the channel reads: {words}", wait(lambda: any(words in m for m in self.read), seconds), self.read)


class Bot:
    def __init__(self, **settings):
        self.told = []
        env = dict(os.environ, PATH=scratch + "/bin:" + os.environ["PATH"])
        self.p = subprocess.Popen([sys.executable, top + "/chat-bot/sona-chat-bot"], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=open(scratch + "/bot.log", "a"), text=True, env=env)
        started.append(self.p)
        self.ask(**dict({"host": "localhost", "port": PORT, "password": "let me in", "volume": 100}, **settings))
        threading.Thread(target=lambda: [self.told.append(json.loads(x)) for x in self.p.stdout], daemon=True).start()

    def ask(self, **m):
        self.p.stdin.write(json.dumps(m) + "\n")
        self.p.stdin.flush()

    def notes(self, words, seconds=10):
        return check(f"the person hears: {words}", wait(lambda: any(words in m.get("text", "") for m in self.told), seconds),
                     self.told[-5:])

    def state(self):
        return next((m for m in reversed(self.told) if m["event"] == "state"), {})


no = Bot(password="wrong")
no.notes("The server didn't let the bot in")
check("and the bot ends", wait(lambda: no.p.poll() is not None, 5))

bot = Bot(folders=[music], stations=[{"title": "Sona Radio", "source": "http://127.0.0.1:1/none"}])
bot.notes("The bot is in the channel as Sona Music.")
bot.ask(do="play", items=[{"kind": "file", "source": one, "title": "Blue River"},
                          {"kind": "file", "source": two, "title": "Green Hill"}])
check("with nobody there it waits", wait(lambda: bot.state().get("alone") and bot.state().get("playing") == "Blue River"),
      bot.state())
ear = Ear()
check("the first song begins when somebody comes", wait(lambda: len(ear.sound) > 10), bot.state())
left, right = ear.level(400), ear.level(800, side=1)
check("it sounds as loud as it is, left and right apart", abs(left - 0.3) < 0.04 and abs(right - 0.3) < 0.04
      and ear.level(800, 0.3) < 0.01, (left, right))
ear.reads("Playing: Green Hill", 6)
check("the second song follows by itself", wait(lambda: ear.level(600, 0.3) > 0.2, 3))
check("the end is told", wait(lambda: bot.state().get("playing") == "", 8), bot.state())
gaps = [b - a for a, b in zip(ear.times, ear.times[1:])]
print("frames", len(gaps), "longest pause", round(max(gaps), 2), "after frame", gaps.index(max(gaps)),
      "at", round(ear.times[gaps.index(max(gaps))] - ear.times[0], 2))
check("nothing of the two songs is missing", len(ear.times) >= 398, len(ear.times))
check("the sound came evenly, also from one song to the next", max(gaps) < 0.15, sorted(gaps)[-5:])

if "--quick" in sys.argv:
    sys.exit(bool(failed))

# People in the channel.
ear.says("p some words")
ear.reads("Playing: A &lt;b&gt;video&lt;/b&gt;")
check("YouTube is heard", wait(lambda: ear.level(800, 0.3) > 0.2, 5))
ear.says("f river band")
ear.reads("Added: Blue River")
ear.says("q")
ear.reads("1. Blue River")
ear.says("n")
ear.reads("Playing: Blue River")
ear.says("p")
ear.reads("Paused.")
n = len(ear.sound)
time.sleep(0.5)
check("paused is silent", len(ear.sound) <= n + 2, len(ear.sound) - n)
ear.says("!p")
ear.reads("Going on.")
ear.says("v 50")
ear.reads("Volume 50.")
check("half the volume is a quarter of the level", abs(ear.level(400, 0.4) - 0.075) < 0.02)
ear.says("s")
ear.reads("Stopped.")
for words, answer in (("f secret", "There is no file with those words."), ("f way out", "There is no file with those words."),
                      ("p http://192.168.1.1/admin", "I only take links from YouTube."), ("r", "Stations: Sona Radio."),
                      ("p https://youtu.be/brokenbroke", "I found nothing on YouTube for that.")):
    ear.says(words)
    ear.reads(answer)
ear.says("r sona")
ear.reads("I couldn't play Sona Radio.", 30)
ear.says("Good morning, how are you?")
time.sleep(1.5)
check("talk in the channel is no command", not ear.read, ear.read)
ear.c.send_private("h", next(s for s, u in ear.c.users.items() if u["name"] == "Sona Music"))
ear.reads("f and words: plays one of the files here")
with open(ran) as f:
    check("words can't become options of yt-dlp", all(" -- " in line for line in f))

# The server starts anew.
bot.ask(do="volume", to=100)
bot.told.clear()
running.kill()
running.wait()
bot.notes("The bot lost the chat server.", 10)
server()
bot.notes("The bot is back in the channel", 25)
ear = Ear("Listener 2")
bot.ask(do="play", items=[{"kind": "file", "source": two, "title": "Green Hill"}])
check("and plays again", wait(lambda: ear.level(600, 0.3) > 0.2, 5))
bot.p.stdin.close()
check("the bot ends when Sona Media Center is gone", wait(lambda: bot.p.poll() is not None, 5))
with open(scratch + "/bot.log") as f:
    log = f.read()
check("nothing went wrong in it", "Traceback" not in log and "let me in" not in log, log[-1500:])

if failed:
    print(f"\n{len(failed)} chat bot check(s) FAILED.")
    sys.exit(1)
print("\nAll the chat bot checks passed.")
