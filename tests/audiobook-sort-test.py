# tests/audiobook-sort-test.py: the audiobooks sorted by title or by author.
# The books are made in here: short silent MP3 files with real tags, in a
# scratch folder. It needs Python with mutagen, as the program itself does:
#
#     python3 tests/audiobook-sort-test.py
#
# With "window" after it, it also uses the Audiobooks page of the window.
# That needs GTK, a display nobody uses (Xvfb) and a D-Bus session of its
# own, never the person's.

import atexit
import importlib.machinery
import importlib.util
import json
import os
import shutil
import struct
import sys
import tempfile
import time
import types
import wave

import mutagen
import mutagen.asf
import mutagen.id3

top = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
scratch = tempfile.mkdtemp(prefix="audiobook-sort-test-")
atexit.register(shutil.rmtree, scratch, ignore_errors=True)
os.environ["HOME"] = scratch
os.environ["XDG_CONFIG_HOME"] = os.path.join(scratch, "config")
os.environ["XDG_CACHE_HOME"] = os.path.join(scratch, "cache")
bin_dir = os.path.join(scratch, "bin")
os.makedirs(bin_dir)
for name in ("mpv", "spd-say"):
    path = os.path.join(bin_dir, name)
    with open(path, "w") as f:
        f.write("#!/bin/sh\n")
    os.chmod(path, 0o755)
os.environ["PATH"] = bin_dir + ":" + os.environ["PATH"]

loader = importlib.machinery.SourceFileLoader("media_center", os.path.join(top, "sona-media-center"))
spec = importlib.util.spec_from_loader("media_center", loader)
mc = importlib.util.module_from_spec(spec)
loader.exec_module(mc)

failed = []


def check(what, ok, more=""):
    print(("ok    " if ok else "FAIL  ") + what + (f": {more}" if more != "" and not ok else ""), flush=True)
    if not ok:
        failed.append(what)


# ----- books to sort -----

SILENCE = (b"\xff\xfb\x90\x00" + bytes(413)) * 80      # about two seconds of MP3


def part(path, old_tag=b"", **tags):
    """One sound file of a book, with these tags."""
    path = os.path.join(mc.AUDIOBOOK_DIR, path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(SILENCE + old_tag)
    if tags:
        f = mutagen.File(path, easy=True)
        f.add_tags()
        f.update(tags)
        f.save()


part("Dune/01.mp3", artist="Frank Herbert")
part("Dune/02.mp3", artist="Frank Herbert")
part("Discworld 10 Moving Pictures.mp3", artist="Terry Pratchett")
part("Discworld 2 The Light Fantastic.mp3", artist="Terry Pratchett")
part("Good Omens.mp3", artist="Terry Pratchett & Neil Gaiman")
part("The Left Hand of Darkness/01.mp3", artist="Someone Reading", albumartist="Ursula K. Le Guin")
part("War with the Newts/01.mp3", artist="Karel \u010capek")
# As in LibriVox's older books: no tag but the old kind, behind the sound.
part("Emma/01.mp3", b"TAG" + b"Chapter 1".ljust(30, b"\0") + b"Jane Austen".ljust(30, b"\0") + bytes(65))
# As in LibriVox's collections: each story by someone else.
for n, who in enumerate(("Ambrose Bierce", "Edgar Allan Poe", "M. R. James"), 1):
    part(f"Ghost Stories/{n}.mp3", artist=who)
# No tags at all: a file on its own, and one in a folder. And a CD that was
# copied without its names.
part("A Diary.mp3")
part("Notes/01.mp3")
part("Unnamed CD/01.mp3", artist="Unknown Artist")

BY_TITLE = ["A Diary", "Discworld 2 The Light Fantastic", "Discworld 10 Moving Pictures", "Dune", "Emma",
            "Ghost Stories", "Good Omens", "Notes", "The Left Hand of Darkness", "Unnamed CD",
            "War with the Newts"]
BY_AUTHOR = ["Emma", "War with the Newts", "Dune", "The Left Hand of Darkness",
             "Discworld 2 The Light Fantastic", "Discworld 10 Moving Pictures", "Good Omens",
             "Ghost Stories", "A Diary", "Notes", "Unnamed CD"]


def titles(books):
    return [b["title"] for b in books]


# ----- who a book is by -----

books = mc.list_audiobooks()
by = {b["title"]: b["author"] for b in books}
check("the author is the artist a book's files name", by["Dune"] == "Frank Herbert", by["Dune"])
check("the album artist goes before the artist, who may be the reader",
      by["The Left Hand of Darkness"] == "Ursula K. Le Guin", by)
check("the old kind of tag, behind the sound, counts too", by["Emma"] == "Jane Austen", by["Emma"])
check("a collection is by various authors", by["Ghost Stories"] == "various authors", by["Ghost Stories"])
check("a book without tags has no author, and no folder's name for one",
      by["A Diary"] == by["Notes"] == "", (by["A Diary"], by["Notes"]))
check("nor has one by an unknown artist", by["Unnamed CD"] == "", by["Unnamed CD"])
part("Letters/01.mp3", artist="Jane Austen", albumartist="Various Artists")
part("Letters/02.mp3", artist="Jane Austen", albumartist="Unknown Artist")
part("Tales/01.mp3", artist="Edgar Allan Poe", albumartist="Various Artists")
part("Tales/02.mp3", artist="M. R. James", albumartist="Various Artists")
part("Nameless/01.mp3", albumartist="Various Artists")
for again in ("", " that an earlier version kept"):
    by = {b["title"]: b["author"] for b in mc.list_audiobooks()}
    check(f"an album artist who is nobody doesn't hide the author{again}",
          (by["Letters"], by["Tales"], by["Nameless"]) == ("Jane Austen", "various authors", "Various Artists"),
          (by["Letters"], by["Tales"], by["Nameless"]))
    with open(mc.LIBRARY_CACHE) as f:
        kept = json.load(f)
    for _when, info in kept.values():
        info.pop("author", None)
    with open(mc.LIBRARY_CACHE, "w") as f:
        json.dump(kept, f)
for gone in ("Letters", "Tales", "Nameless"):
    shutil.rmtree(os.path.join(mc.AUDIOBOOK_DIR, gone))
part("Dune/00 Introduction.mp3", artist="Some Publisher")
by = {b["title"]: b["author"] for b in mc.list_audiobooks()}
check("one file that says something else changes nothing", by["Dune"] == "Frank Herbert", by["Dune"])
os.remove(os.path.join(mc.AUDIOBOOK_DIR, "Dune/00 Introduction.mp3"))
wma, real = mutagen.asf.ASFTags(), mutagen.File
wma["Author"] = "Agatha Christie"
mutagen.File = lambda *a, **k: types.SimpleNamespace(tags=wma, info=None)
tags = mc.read_tags(os.path.join(mc.AUDIOBOOK_DIR, "Emma/01.wma"))
check("a WMA file's own name for the author is known", tags["author"] == "Agatha Christie", tags)
mutagen.File = real
for kind in ("wav", "aiff"):
    path = os.path.join(scratch, f"sound.{kind}")
    if kind == "wav":
        with wave.open(path, "wb") as f:
            f.setparams((1, 2, 8000, 0, "NONE", None))
            f.writeframes(bytes(1600))
    else:
        inside = (b"AIFFCOMM" + struct.pack(">IhIhHQ", 18, 1, 800, 16, 0x400B, 0xFA << 56)
                  + b"SSND" + struct.pack(">III", 1608, 0, 0) + bytes(1600))
        with open(path, "wb") as f:
            f.write(b"FORM" + struct.pack(">I", len(inside)) + inside)
    f = mutagen.File(path)
    f.add_tags()
    f.tags.add(mutagen.id3.TPE1(encoding=3, text="Jane Austen"))
    f.save()
    check(f"the author in {kind.upper()} files is known too", mc.read_tags(path)["author"] == "Jane Austen",
          mc.read_tags(path))
for names, author in ((["Frank Herbert", "Herbert, Frank"], "Frank Herbert"),
                      (["FRANK HERBERT", "Frank Herbert", "Frank Herbert", "Frank Herbert (read by Scott Brick)"],
                       "Frank Herbert"),
                      (["Ambrose Bierce", "Edgar Allan Poe"], "various authors"),
                      (["[unknown]", "<unknown>", "Unknown Artist", "Author unknown", "-", "?", ""], ""),
                      (["Unknown", "Jane Austen"], "Jane Austen"),
                      (["Homer (translator unknown)"], "Homer (translator unknown)")):
    check(f"files that say {', '.join(names)}: {author or 'nobody'}", mc.book_author(names) == author,
          mc.book_author(names))

# ----- the order -----

books = mc.list_audiobooks()
check("by title is the order there always was", titles(mc.sort_audiobooks(books, "title")) == BY_TITLE,
      titles(books))
check("and that of someone who never chose, or chose what only a later version has",
      titles(mc.sort_audiobooks(books, None)) == titles(mc.sort_audiobooks(books, "length")) == BY_TITLE)
got = titles(mc.sort_audiobooks(books, "author"))
check("by author: by last name, one author's books by title, the unknown last", got == BY_AUTHOR, got)
SHELF = ["Douglas Adams", "Austen, Jane", "Karel \u010capek", "Arthur Conan Doyle", "Daphne du Maurier",
         "Brian Herbert, Kevin J. Anderson", "Frank Herbert", "Martin Luther King Jr.", "KING, STEPHEN",
         "Bessel van der Kolk, M.D.", "John le Carr\u00e9", "Le Guin, Ursula K.", "Homer Simpson and Bart Zimmer",
         "Edward St. Aubyn", "J. R. R. Tolkien", "Various Artists", "various authors", "Kurt Vonnegut, Jr."]
got = sorted(reversed(SHELF), key=mc.last_name_first)
check("names are filed as in a library", got == SHELF, got)
for ways in (("Frank Herbert", "Herbert, Frank", "FRANK HERBERT"),
             ("Gabriel Garc\u00eda M\u00e1rquez", "Garc\u00eda M\u00e1rquez, Gabriel", "Garcia Marquez, Gabriel"),
             ("J. R. R. Tolkien", "J.R.R. Tolkien", "Tolkien, J.R.R.", "Tolkien, J. R. R."),
             ("Ursula K. Le Guin", "Ursula K Le Guin", "Le Guin, Ursula K."),
             ("Martin Luther King Jr.", "Martin Luther King, Jr.", "King, Martin Luther, Jr.",
              "King, Jr., Martin Luther"),
             ("Daphne du Maurier", "du Maurier, Daphne"),
             ("Oliver Sacks", "Oliver Sacks, Ph. D.", "Sacks, Oliver, M.D."),
             ("Jane Austen", "Austen, Jane, 1775-1817", "Jane Austen, LibriVox"),
             ("Stephen King", "Stephen King, Will Patton", "Stephen King, J. K. Rowling",
              "King, Stephen, Patton, Will", "Stephen King 1947 (read by Will Patton)")):
    check(f"{ways[0]} is at one place, whichever way the files say it",
          len({str(mc.last_name_first(way)) for way in ways}) == 1, [mc.last_name_first(way) for way in ways])
for said, name in (("Arthur Conan Doyle (1859-1930)", "Arthur Conan Doyle"),
                   ("Robert Louis Stevenson (1850-1", "Robert Louis Stevenson"),   # old tags hold 30 letters
                   ("Arthur Conan Doyle 1859-1930", "Arthur Conan Doyle"),
                   ("Herbert, Frank [Unabridged]", "Frank Herbert"),
                   ("James Patterson with Maxine Paetro", "James Patterson"),
                   ("Terry Pratchett (read by Stephen Briggs)", "Terry Pratchett"),
                   ("Terry Pratchett Narrated by Stephen Briggs", "Terry Pratchett"),
                   ("Terry Pratchett - Discworld 10", "Terry Pratchett"),
                   ("Discworld 10 - Terry Pratchett", "Terry Pratchett"),
                   ("Stephen King - Will Patton", "Stephen King"),
                   ("Jane Austen 1775 - LibriVox", "Jane Austen"),
                   ("1984 - George Orwell", "George Orwell"),
                   ("2001 A Space Odyssey - Arthur C. Clarke", "Arthur C. Clarke"),
                   ("LibriVox - Jane Austen", "Jane Austen"),
                   ("Oliver Sacks Ph. D.", "Oliver Sacks"),
                   ("Stephen King (Author), Will Patton (Narrator)", "Stephen King"),
                   ("Read by Stephen Fry", "Stephen Fry"),
                   # Two with one last name, and a title before it: LibriVox has many of both.
                   ("Jacob & Wilhelm Grimm", "Jacob Grimm"),
                   ("Stan and Jan Berenstain, read by Ann Smith", "Stan Berenstain"),
                   ("Karl Marx and Friedrich Engels", "Karl Marx"),
                   ("Penn & Teller", "Penn"),
                   ("Alfred, Lord Tennyson", "Alfred Lord Tennyson"),
                   ("George Gordon, Lord Byron", "George Gordon Lord Byron"),
                   ("Byron, Lord George Gordon", "Lord George Gordon Byron"),
                   ("Byron, Lord", "Lord Byron")):
    check(f"{said!r} is filed under {name}", mc.last_name_first(said) == mc.last_name_first(name)
          and mc.last_name_first(said)[0] == mc.natural(name.split()[-1]), mc.last_name_first(said))
check("a name in brackets is one all the same", mc.last_name_first("(Jane Austen)") == mc.last_name_first("Jane Austen"),
      mc.last_name_first("(Jane Austen)"))
for odd in ("", " ", ",", "&", "Jr.", "Plato", "12", "()", "(1)", "[", " - ", "with", "and and",
            "\u6751\u4e0a\u6625\u6a39"):
    mc.last_name_first(odd)      # nothing a file may say stops the list

# ----- what an earlier version kept of the files -----

part("Jules Verne/Around the Moon/01.mp3", artist="Jules Verne")      # by Author, then Book
part("Box Set/CD 1/01.mp3")                                          # Book, then CD: no tags
mc.list_audiobooks()
with open(mc.LIBRARY_CACHE) as f:
    kept = json.load(f)
for _when, info in kept.values():
    info.pop("author", None)
with open(mc.LIBRARY_CACHE, "w") as f:
    json.dump(kept, f)
read, real = [], mc.read_tags
mc.read_tags = lambda p: (read.append(os.path.relpath(p, mc.AUDIOBOOK_DIR)), real(p))[1]
by = {b["title"]: b["author"] for b in mc.list_audiobooks()}
check("books an earlier version looked at have their authors", by["Dune"] == "Frank Herbert"
      and by["Emma"] == "Jane Austen" and by["Ghost Stories"] == "various authors", by)
check("a folder's name it kept is not taken for an author", by["Notes"] == by["A Diary"] == by["Box Set"] == "", by)
check("but the same name in the file is", by["Jules Verne"] == "Jules Verne", by["Jules Verne"])
check("only files that may have no name of their own are read again", sorted(read) == [
    "A Diary.mp3", "Box Set/CD 1/01.mp3", "Jules Verne/Around the Moon/01.mp3", "Notes/01.mp3"], sorted(read))
read.clear()
mc.list_audiobooks()
check("and that only once", read == [], read)
mc.read_tags = real
for gone in ("Jules Verne", "Box Set"):
    shutil.rmtree(os.path.join(mc.AUDIOBOOK_DIR, gone))


# ----- the window -----

def tools(Gtk):
    def wait(until, seconds=10):
        end = time.time() + seconds
        while not until() and time.time() < end:
            while Gtk.events_pending():
                Gtk.main_iteration()
            time.sleep(0.02)
        return bool(until())

    def pause(seconds):
        """The program goes on by itself for this long."""
        end = time.time() + seconds
        wait(lambda: time.time() >= end, seconds + 1)

    def click(row):
        """One click of the mouse on this line."""
        from gi.repository import Gdk
        place = row.get_allocation()
        for kind in (Gdk.EventType.BUTTON_PRESS, Gdk.EventType.BUTTON_RELEASE):
            event = Gdk.Event.new(kind)
            event.button.window = row.get_parent().get_window()
            event.button.x, event.button.y = place.x + 5, place.y + place.height / 2
            event.button.button, event.button.time = 1, Gtk.get_current_event_time()
            event.set_device(Gdk.Display.get_default().get_default_seat().get_pointer())
            Gtk.main_do_event(event)

    # Tab and Shift+Tab, and what the keyboard came to by them.
    def tab(back=False):
        from gi.repository import Gdk
        shift = Gdk.ModifierType.SHIFT_MASK if back else Gdk.ModifierType(0)
        win.on_window_key(win, types.SimpleNamespace(
            keyval=Gdk.KEY_ISO_Left_Tab if back else Gdk.KEY_Tab, state=shift))

    win = [w for w in Gtk.Window.list_toplevels() if hasattr(w, "ab_list")][-1]
    said = []
    win.say = lambda text, *a, **k: said.append(text)
    lines = lambda: [r.get_accessible().get_name() for r in win.ab_list.get_children()]
    win.chosen = lambda: win.ab_list.get_selected_row().item["book"]["title"]
    names = lambda: [r.item["book"]["title"] for r in win.ab_list.get_children() if getattr(r, "item", None)]
    return wait, pause, win, said, lines, names, click, tab


def saved_order():
    with open(mc.PREFS) as f:
        return json.load(f).get("audiobook_sort")


def look():
    """In place of Gtk.main: the Audiobooks page of the window that was made."""
    from gi.repository import Gtk
    wait, pause, win, said, lines, names, click, tab = tools(Gtk)
    page = win.page_of["audiobooks"]
    sort = page.tab_stops[-1]
    check("the choice is the last stop on the page, and the list still the first",
          isinstance(sort, Gtk.ComboBoxText) and page.tab_stops[0] is win.ab_list, page.tab_stops)
    # A choice made before the books have been looked for must not say
    # that there are none.
    sort.emit("move-active", Gtk.ScrollType.STEP_DOWN)
    pause(1.2)
    check("nothing is said about books before they are looked for", lines() == [], lines())
    sort.emit("move-active", Gtk.ScrollType.STEP_UP)

    win.go_to("audiobooks")
    check("the books are listed by title at first", wait(lambda: names() == BY_TITLE), names())
    before = lines()
    check("and the lines are as they always were", before[3] == "Dune, 2 parts, 4 seconds"
          and not any(" by " in t or "author" in t for t in before), before)

    # Down, Tab, Tab, faster than the list follows the choice. Orca doesn't
    # always say so when the line under the keyboard changes: she had read
    # one book, and Enter would have played another.
    def move(step, count):
        """What the arrow keys, Home and End do in the list."""
        win.ab_list.get_selected_row().grab_focus()
        win.ab_list.emit("move-cursor", step, count)

    came = []
    win.connect("set-focus", lambda w, f: f and came.append(f.get_accessible().get_name()))

    def at_once(change, back, what, order):
        sort.grab_focus()
        sort.emit("move-active", change)
        for _ in range(10):
            if win.ab_list.get_focus_child() is None:
                tab(back)
        key = "Shift+Tab" if back else "Tab"
        check(f"whoever comes into the list with {key} at once finds it sorted, and is read {what}",
              names() == order and came[-1] == what, (names(), came))
        there, row = len(came), win.get_focus()
        pause(1.3)
        check("and nothing changes there later", names() == order and len(came) == there
              and win.get_focus() is row, (names(), came[there:]))

    # The first line is chosen by the list itself. Whoever has not gone on
    # from it comes to the new first line, anybody else to their own book.
    UP, DOWN = Gtk.ScrollType.STEP_UP, Gtk.ScrollType.STEP_DOWN
    LINES, ENDS = Gtk.MovementStep.DISPLAY_LINES, Gtk.MovementStep.BUFFER_ENDS
    at_once(DOWN, False, "Emma, by Jane Austen, 2 seconds", BY_AUTHOR)
    at_once(UP, True, "A Diary, 2 seconds", BY_TITLE)
    played = []
    win.play_queue = lambda items, index=0, start=0: played.append(([i["source"] for i in items], index, start))
    win.ab_list.emit("activate-cursor-row")                  # what the Enter key does
    check("Enter plays the first book", [p[0] for p in played] == [[os.path.join(mc.AUDIOBOOK_DIR, "A Diary.mp3")]],
          played)
    at_once(DOWN, True, "A Diary, author unknown, 2 seconds", BY_AUTHOR)      # you chose it by playing it
    at_once(UP, True, "A Diary, 2 seconds", BY_TITLE)
    move(LINES, 3)
    at_once(DOWN, True, "Dune, by Frank Herbert, 2 parts, 4 seconds", BY_AUTHOR)
    at_once(UP, False, "Dune, 2 parts, 4 seconds", BY_TITLE)
    # Emma is the first of the authors. She was chosen all the same.
    move(LINES, 1)
    at_once(DOWN, False, "Emma, by Jane Austen, 2 seconds", BY_AUTHOR)
    at_once(UP, False, "Emma, 2 seconds", BY_TITLE)
    move(ENDS, -1)
    at_once(DOWN, True, "A Diary, author unknown, 2 seconds", BY_AUTHOR)
    at_once(UP, True, "A Diary, 2 seconds", BY_TITLE)

    sort.grab_focus()
    focus = win.get_focus()
    check("the choice says what it is and what is chosen",
          focus.get_accessible().get_name() == "Sort your books by: Title", focus.get_accessible().get_name())
    win.ab_list.select_row(win.ab_list.get_row_at_index(5))
    sort.emit("move-active", DOWN)       # what the Down key does
    check("choosing Author says so", focus.get_accessible().get_name() == "Sort your books by: Author",
          focus.get_accessible().get_name())
    # Linda takes only the newest few of the changes that come at one time.
    # A list that is filled together with the choice makes her drop the
    # choice, and she says nothing.
    pause(0.7)
    check("the list waits until that has been said", names() == BY_TITLE, names())
    rows = win.ab_list.get_children()
    check("then the books are sorted", wait(lambda: names() == BY_AUTHOR), names())
    # Lines made anew kept Linda silent for seconds in a long list.
    check("in the lines that are there already", win.ab_list.get_children() == rows)
    check("which show what they say", [r.get_child().get_text() for r in rows] == lines(),
          [r.get_child().get_text() for r in rows])
    check("each line says who the book is by", lines()[2] == "Dune, by Frank Herbert, 2 parts, 4 seconds"
          and lines()[7].startswith("Ghost Stories, by various authors, 3 parts"), lines())
    check("or that this isn't known", lines()[-1].startswith("Unnamed CD, author unknown, "), lines()[-1])
    # (Line 5 was chosen before. Play would start another book.)
    check("the book you chose is still the chosen one, on its new line",
          win.chosen() == BY_TITLE[5] == BY_AUTHOR[win.ab_list.get_selected_row().get_index()], win.chosen())
    while Gtk.events_pending():
        Gtk.main_iteration()
    check("the keyboard stays on the choice", win.get_focus() is focus, win.get_focus())
    check("it is remembered", saved_order() == "author", saved_order())

    for change, order, line in ((UP, BY_TITLE, 3), (DOWN, BY_AUTHOR, 0), (UP, BY_TITLE, 0)):
        sort.emit("move-active", change)
        book = names()[line]
        click(win.ab_list.get_row_at_index(line))
        check(f"a book clicked on line {line} before the list is sorted stays the chosen one",
              win.chosen() == book and wait(lambda: names() == order and win.chosen() == book
                                            and win.get_focus() is win.ab_list.get_selected_row()),
              (names(), book, win.chosen()))
    # The list would be sorted between the two clicks.
    played.clear()
    sort.emit("move-active", DOWN)
    pause(0.85)
    for _ in range(2):
        click(win.ab_list.get_row_at_index(3))
        pause(0.2)
    check("a double click plays the book it began on", [os.path.dirname(p[0][0]) for p in played]
          == [os.path.join(mc.AUDIOBOOK_DIR, "Dune")], played)
    check("and then the list is sorted", wait(lambda: names() == BY_AUTHOR) and win.chosen() == "Dune",
          (names(), win.chosen()))
    sort.emit("move-active", UP)
    wait(lambda: names() == BY_TITLE)
    sort.grab_focus()
    for change in (DOWN, UP, DOWN):
        sort.emit("move-active", change)
    filled = []
    show, win.show_books = win.show_books, lambda *a, **k: (filled.append(1), show(*a, **k))
    pause(1.5)
    win.show_books = show
    check("quick changes sort the list once, for the last of them",
          names() == BY_AUTHOR and len(filled) == 1, (names(), len(filled)))

    played.clear()
    win.ab_list.select_row(win.ab_list.get_row_at_index(2))
    win.play_selected()
    check("Enter plays the book of that line", played == [([os.path.join(mc.AUDIOBOOK_DIR, "Dune", n)
          for n in ("01.mp3", "02.mp3")], 0, 0)], played)
    for line in (2, 0):
        played.clear()
        win.ab_list.select_row(win.ab_list.get_row_at_index(line))
        sort.grab_focus()
        for change, order in ((UP, BY_TITLE), (DOWN, BY_AUTHOR), (UP, BY_TITLE), (DOWN, BY_AUTHOR)):
            sort.emit("move-active", change)
            wait(lambda: names() == order)
            page.tab_stops[1].clicked()
        check(f"and Play from where I stopped plays {BY_AUTHOR[line]} in any order",
              [os.path.dirname(p[0][0]) for p in played]
              == [os.path.join(mc.AUDIOBOOK_DIR, BY_AUTHOR[line])] * 4, played)
    keep, win.keep_pref = win.keep_pref, lambda key, value: (win.prefs.update({key: value}), 1 / 0)
    hook, sys.excepthook = sys.excepthook, lambda *a: None
    sort.emit("move-active", UP)
    sys.excepthook = hook
    check("the books are sorted even when the settings can't be saved", wait(lambda: names() == BY_TITLE), names())
    win.keep_pref = keep
    sort.emit("move-active", DOWN)
    wait(lambda: names() == BY_AUTHOR)
    sort.emit("move-active", UP)
    win.refresh_books()
    pause(0.7)
    check("books that are looked for meanwhile wait for the choice to be said, too", names() == BY_AUTHOR, names())
    check("and then come in the new order", wait(lambda: names() == BY_TITLE), names())
    sort.emit("move-active", DOWN)
    wait(lambda: names() == BY_AUTHOR)
    # For whoever sees the screen: more books than fit in the window.
    for n in range(60):
        part(f"Tale {n}.mp3", artist=f"Zoe Z{99 - n}")
    win.refresh_books()
    bar, out_of_sight = win.ab_list.get_adjustment(), []
    wait(lambda: len(names()) == 71 and bar.get_upper() > 2 * bar.get_page_size())
    for line, change in ((70, UP), (0, DOWN), (50, UP), (5, DOWN)):
        before = names()
        win.ab_list.select_row(win.ab_list.get_row_at_index(line))
        sort.emit("move-active", change)
        wait(lambda: names() != before)
        pause(0.2)
        place = win.ab_list.get_selected_row().get_allocation()
        if win.chosen() != before[line] or not (
                bar.get_value() <= place.y <= place.y + place.height <= bar.get_value() + bar.get_page_size()):
            out_of_sight.append((before[line], win.chosen(), place.y, bar.get_value()))
    check("the book you chose is in sight after sorting", len(before) == 71 and out_of_sight == [],
          (len(before), out_of_sight))
    for n in range(60):
        os.remove(os.path.join(mc.AUDIOBOOK_DIR, f"Tale {n}.mp3"))
    win.refresh_books()
    wait(lambda: names() == BY_AUTHOR)
    win.ab_list.select_row(win.ab_list.get_row_at_index(2))
    with open(mc.AUDIOBOOK_STATE, "w") as f:
        json.dump({os.path.join(mc.AUDIOBOOK_DIR, "Dune"): {"file": 1, "pos": 1}}, f)
    part("Persuasion.mp3", artist="Jane Austen")
    win.refresh_books(True)
    check("a new book comes in where it belongs",
          wait(lambda: names() == ["Emma", "Persuasion"] + BY_AUTHOR[1:]), names())
    check("and the books are counted", said[-1:] == ["12 audiobooks."], said)
    check("the one you chose stays chosen, though a new one came before it", win.chosen() == "Dune", win.chosen())
    win.ab_list.select_row(win.ab_list.get_row_at_index(0))
    part("Fables.mp3", artist="Aesop")
    win.refresh_books()
    check("also when it was the first one", wait(lambda: names()[0] == "Fables") and win.chosen() == "Emma",
          (names(), win.chosen()))
    os.remove(os.path.join(mc.AUDIOBOOK_DIR, "Fables.mp3"))
    win.refresh_books()
    wait(lambda: names()[0] == "Emma")
    check("a line still says where you stopped",
          "Dune, by Frank Herbert, 2 parts, 4 seconds, stopped 3 seconds in" in lines(), lines())

    rows, changed = win.ab_list.get_children(), []
    for r in rows:
        r.get_child().connect("notify::label", lambda *a: changed.append(1))
    win.ab_list.select_row(rows[3])
    rows[3].grab_focus()
    win.refresh_books(True)
    said.clear()
    wait(lambda: said)
    pause(0.3)
    check("looking again without anything new leaves the lines alone",
          said == ["12 audiobooks."] and win.ab_list.get_children() == rows and not changed, (said, len(changed)))
    check("and the keyboard on the line where it was", win.get_focus() is rows[3], win.get_focus())
    sort.grab_focus()
    win.ab_list.select_row(rows[1])
    os.remove(os.path.join(mc.AUDIOBOOK_DIR, "Persuasion.mp3"))
    win.refresh_books()
    check("when the book you chose is gone, the next one is chosen, as ever",
          wait(lambda: names() == BY_AUTHOR) and win.chosen() == BY_AUTHOR[1], (names(), win.chosen()))
    os.remove(mc.AUDIOBOOK_STATE)
    win.destroy()


def look_again():
    """The next time the window opens."""
    from gi.repository import Gtk
    wait, pause, win, said, lines, names, click, tab = tools(Gtk)
    sort = win.page_of["audiobooks"].tab_stops[-1]
    # A choice made while the books are looked for, for the first time.
    win.go_to("audiobooks")
    pause(0.3)
    sort.emit("move-active", Gtk.ScrollType.STEP_UP)
    sort.emit("move-active", Gtk.ScrollType.STEP_DOWN)
    sort.grab_focus()
    win.refresh_books()
    wait(lambda: win.books)
    pause(0.1)
    check("books that come right after the choice wait for it", lines() == [], lines())
    tab()
    tab()
    check("but not for the keyboard", names() == BY_AUTHOR and win.get_focus() is win.ab_list.get_selected_row(),
          (names(), win.get_focus()))
    sort.grab_focus()
    check("next time they are still by author", wait(lambda: names() == BY_AUTHOR), names())
    check("and the choice says so", sort.get_active_text() == "Author", sort.get_active_text())
    pause(0.3)                   # (until the lines have their places)
    click(win.ab_list.get_row_at_index(0))
    sort.grab_focus()
    sort.emit("move-active", Gtk.ScrollType.STEP_UP)
    check("Title brings the old order back",
          wait(lambda: names() == BY_TITLE) and "Dune, 2 parts, 4 seconds" in lines(), lines())
    check("a click on the first line chooses that book too", win.chosen() == "Emma", win.chosen())
    check("which is remembered too", saved_order() == "title", saved_order())


if sys.argv[1:] == ["window"]:
    # An error in something GTK calls would only be printed.
    sys.excepthook = lambda kind, e, tb: check("no error in the window", False, f"{kind.__name__}: {e}")
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk
    Gtk.main_quit = lambda: None      # there is no main loop to end
    for Gtk.main in (look, look_again):
        mc.run_gui()

if failed:
    print(f"\n{len(failed)} audiobook check(s) FAILED.")
    sys.exit(1)
print("\nAll the audiobook checks passed.")
