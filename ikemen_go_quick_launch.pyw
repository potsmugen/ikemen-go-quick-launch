"""Ikemen GO Quick Launch: starts quick versus matches and sets command line flags."""

import json
import locale
import os
import platform
import queue
import random
import re
import shlex
import subprocess
import sys
import threading
import tkinter as tk
import traceback
import zipfile
from tkinter import filedialog, font, messagebox, ttk

# The release workflow replaces this with the build date
VERSION = "dev"

# An exe made with PyInstaller runs the script from a temporary folder, so use the folder of the exe itself
APP_FILE = os.path.abspath(sys.executable if getattr(sys, "frozen", False) else __file__)
APP_FOLDER = os.path.dirname(APP_FILE)
SETTINGS_FILE = os.path.join(APP_FOLDER, "ikemen_go_quick_launch.json")

DEFAULT_CONFIG = "save/config.ini"
DEFAULT_MOTIF = "data/ikemen1/system.def"

# Position in this list is the number the engine uses for the mode
TEAM_MODES = ["Single", "Simul", "Turns", "Tag"]

# Not an engine mode, the launcher replaces it with a real one before starting the game
RANDOM_MODE = "Random"

# The engine allows 4 characters per side in Simul and Tag
# Turns has no limit in the engine, but the launcher uses the same one for every mode
MAX_TEAM = 4

AI_LEVELS = ["Human"] + [str(i) for i in range(1, 9)]
DEFAULT_AI = "5"

# Roster lines that aren't characters
NOT_CHARS = {"", "randomselect", "skipslot", "dummyslot"}

# Stands for a random character or stage, with the same name as in select.def
# Quick versus doesn't accept it, so the launcher replaces it before starting the game
RANDOM = "randomselect"

# Settings of each character: key, title, flag suffix, column width, tooltip
CHAR_FIELDS = [
    ("ai", "AI", "ai", 7, "Human, or a CPU level from 1 to 8. Some team modes share it between teammates"),
    ("input", "Input", "input", 5, "Player number whose controls are used, empty for the side's own. Some team modes share them"),
    ("color", "Color", "color", 5, "Palette number, empty for the first free one"),
    ("life", "Life", "life", 5, "Starting life, empty for the character's own"),
    ("life_max", "Max life", "lifeMax", 6, "Maximum life, empty for the character's own"),
    ("power", "Power", "power", 5, "Starting power, empty for the normal amount"),
    ("dizzy", "Dizzy", "dizzyPoints", 5, "Starting dizzy points, empty for the normal amount"),
    ("guard", "Guard", "guardPoints", 5, "Starting guard points, empty for the normal amount"),
]

NETPLAY_MODES = ["Off", "Host", "Join"]
LOCAL_IP = "127.0.0.1"

# Options are (flag, title, tooltip), split into the ones with a number and the ones without a value
# The first ones only work in a quick versus match
VERSUS_NUMBERS = [
    ("-time", "Time", "Round time, or -1 for no limit"),
    ("-rounds", "Rounds", "Rounds needed to win, except against a Turns team"),
]
VERSUS_SWITCHES = [
    ("-loadmotif", "Load full motif", "Load the whole motif and roster before the match, which also enables the pause menu"),
]

# These work in any mode, grouped by theme
# Each group has a title and its rows, and each row has options with a number and options without a value
FLAG_GROUPS = [
    ("Gameplay", [
        ([("-ailevel", "Difficulty", "Difficulty setting from 1 to 8. The AI of Quick VS characters is set in their own rows")], []),
        ([("-speed", "Speed", "Game speed from -9 to 9, where 0 is normal")], []),
        ([], [("-maxpowermode", "Max power", "Power bars refill on their own")]),
        ([], [("-togglelifebars", "Hide lifebars", "Hide the life and power bars")]),
    ]),
    ("Video", [
        ([("-width", "Width", "Game width in pixels"), ("-height", "Height", "Game height in pixels")], []),
        ([("-framerate", "Frame rate", "Frames per second")], []),
        ([], [("-windowed", "Windowed", "Start in a window, even if the config uses fullscreen")]),
    ]),
    ("Sound", [
        ([("-setvolume", "Volume", "Master volume from 0 to 100")], []),
        ([], [("-nosound", "No sound", "Turn off all sound, including music")]),
        ([], [("-nomusic", "No music", "Turn off music only")]),
    ]),
    ("Netplay ports", [
        ([("-tcpport", "TCP", "Port used to connect, empty for the one in the config")], []),
        ([("-udpport", "UDP", "Port used by rollback, empty for the one in the config. Two games on the same PC need different ones")], []),
    ]),
    ("Input", [
        ([], [("-nojoy", "No joysticks", "Ignore joysticks and gamepads")]),
    ]),
    ("Debug", [
        ([], [("-debug", "Debug display", "Start with the debug information showing")]),
        ([], [("-debugdump", "Debug dump", "Let an external Lua script output debug data")]),
        ([], [("-speedtest", "Speed test", "Run the game at the SpeedTest speed of the config, normally 100 times faster")]),
    ]),
]
FLAG_ROWS = [row for _, rows in FLAG_GROUPS for row in rows]
NUMBER_FLAGS = VERSUS_NUMBERS + [option for numbers, _ in FLAG_ROWS for option in numbers]
SWITCH_FLAGS = VERSUS_SWITCHES + [option for _, switches in FLAG_ROWS for option in switches]

# Flags with a file: flag, title, starting folder, file type, tooltip
LOG_FLAG = ("-log", "Match log", "save", "*.txt", "Write the match data to this file")
FILE_FLAGS = [
    ("-fight", "Fight screen", "data", "*.def", "Lifebar def file, empty for the motif's own"),
    ("-stats", "Stats", "save", "*.json", "Stats file, empty for save/stats.json"),
    ("-storyboard", "Storyboard", "data", "*.def", "Play this storyboard and quit. Only works when starting in the main menu"),
]

# Lowest and highest value of each number, None for no limit
LIMITS = {
    "ai": (0, 8), "input": (1, 12), "color": (1, None), "life": (0, None), "life_max": (1, None),
    "power": (0, None), "dizzy": (0, None), "guard": (0, None),
    "-time": (-1, None), "-rounds": (1, None), "-ailevel": (1, 8), "-speed": (-9, 9),
    "-width": (1, None), "-height": (1, None), "-framerate": (1, None), "-setvolume": (0, 100),
    "-tcpport": (1, 65535), "-udpport": (1, 65535),
}

VERSUS_FLAGS = {flag for flag, _, _ in VERSUS_NUMBERS + VERSUS_SWITCHES} | {"-log"}
MENU_FLAGS = {"-storyboard"}


# ---------------------------------------------------------------------------
# Reading game files
# ---------------------------------------------------------------------------

def fallback_encodings():
    """Encodings to try for old files that aren't UTF-8, the system's own first."""
    return [locale.getpreferredencoding(False), "shift_jis", "cp1252", "gbk", "big5", "euc_kr"]


def decode_options(text):
    """Every way to read a text whose unknown bytes were kept by decode_file."""
    raw = text.encode("utf-8", "surrogateescape")
    options = []
    for enc in ["utf-8"] + fallback_encodings():
        try:
            option = raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
        if option not in options:
            options.append(option)
    return options or [raw.decode("latin-1")]


def decode_file(data):
    # Bytes that aren't UTF-8 are kept, so each line can be decoded on its own later
    return data.decode("utf-8-sig", "surrogateescape")


def read_text(path):
    with open(path, "rb") as f:
        return decode_file(f.read())


def strip_comment(line):
    return line.split(";", 1)[0].strip()


def ini_value(text, section, key):
    """First value of a key in a section, or None."""
    current = ""
    for line in text.splitlines():
        line = strip_comment(line)
        if line.startswith("["):
            current = line.strip("[] \t").lower()
        elif current == section and "=" in line:
            name, value = line.split("=", 1)
            if name.strip().lower() == key:
                return value.strip().strip('"').strip()
    return None


def system_language():
    if sys.platform == "win32":
        import ctypes
        # Same setting the engine uses, which is the Windows region format and not the display language
        buffer = ctypes.create_unicode_buffer(85)
        ctypes.windll.kernel32.GetUserDefaultLocaleName(buffer, 85)
        name = buffer.value
    else:
        name = locale.getlocale()[0]
    return name[:2].lower() if name else "en"


def relative_path(path, folder):
    """Path relative to a folder when it's inside it, otherwise the same path."""
    try:
        relative = os.path.relpath(path, folder)
    except ValueError:  # Another drive
        return path
    return path if relative.startswith("..") else relative


def find_game_exe():
    """Ikemen GO executable in the launcher's own folder, or an empty text."""
    names = sorted(n for n in os.listdir(APP_FOLDER) if re.fullmatch(r"ikemen[ _-]?go.*\.exe", n, re.IGNORECASE))
    # The launcher's own exe has a similar name
    names = [n for n in names if "quick_launch" not in n.lower()]
    # The plain name goes first when there are several builds
    names.sort(key=lambda n: n.lower() != "ikemen_go.exe")
    return os.path.join(APP_FOLDER, names[0]) if names else ""


class Game:
    """Finds files the same way the engine does, starting at the game folder."""

    def __init__(self, folder, config="", motif="", select=""):
        self.folder = folder
        text = ""
        config_path = self.path(config or DEFAULT_CONFIG)
        if os.path.isfile(config_path):
            text = read_text(config_path)
        elif config:
            raise FileNotFoundError(f"Config not found: {config}")
        self.language = (ini_value(text, "config", "language") or "en").lower()
        if self.language == "system":
            self.language = system_language()
        self.language = self.language[:2]
        self.default_char = ini_value(text, "config", "trainingchar") or ""
        self.default_stage = ini_value(text, "debug", "startstage") or ""
        if select:
            self.select = self.find(select, ["", "data"])
            if not self.select:
                raise FileNotFoundError(f"Select file not found: {select}")
        else:
            motif_path = self.find_motif(motif or ini_value(text, "config", "motif") or DEFAULT_MOTIF)
            self.select = self.find_select(motif_path)

    def path(self, name):
        return os.path.normpath(os.path.join(self.folder, name))

    def find(self, name, folders):
        """First existing file, as a path relative to the game folder."""
        for option in decode_options(name.replace("\\", "/")):
            for folder in folders:
                candidate = os.path.join(folder, option).replace("\\", "/")
                if os.path.isfile(self.path(candidate)):
                    return candidate
        return None

    def find_motif(self, value):
        value = value.replace("\\", "/")
        found = None
        if value.lower().startswith("data/"):
            found = self.find(value, [""])
        if not found and value.lower().endswith(".def"):
            found = self.find(value, ["data", ""])
        if not found:
            found = self.find("system.def", ["data/" + value])
        if not found:
            raise FileNotFoundError(f"Motif not found: {value}. Pick one in the Motif field")
        return found

    def find_select(self, motif_path):
        name = ini_value(read_text(self.path(motif_path)), "files", "select") or "select.def"
        found = self.find(name, [os.path.dirname(motif_path), "", "data"])
        if not found:
            raise FileNotFoundError(f"Select file not found: {name}")
        return found

    @staticmethod
    def motifs(folder):
        data = os.path.join(folder, "data")
        if not os.path.isdir(data):
            return []
        names = sorted(os.listdir(data), key=str.lower)
        found = [f"data/{n}/system.def" for n in names if os.path.isfile(os.path.join(data, n, "system.def"))]
        if os.path.isfile(os.path.join(data, "system.def")):
            found.insert(0, "data/system.def")
        return found

    def find_def(self, name, kind):
        """Finds the def or zip of a character or stage. Kind is "chars" or "stages"."""
        name = name.strip().replace("\\", "/")
        if not name:
            return None
        if name.lower().endswith(".zip"):
            return self.find(name, [kind, "data", ""])
        name = name.rstrip("/")
        options = [name]
        if not name.lower().endswith(".def"):
            in_folder = f"{name}/{name.split('/')[-1]}.def"
            options = [name + ".def", in_folder]
            if kind == "chars" and "/" not in name:
                options.reverse()
        for option in options:
            found = self.find(option, ["", kind, "data", "data/" + kind])
            if found:
                return found
        return None

    def display_name(self, found):
        """Name written in the def file, or an empty text."""
        try:
            if found.lower().endswith(".zip"):
                text = self.read_zipped_def(found)
            else:
                text = read_text(self.path(found))
        except Exception:
            # An unreadable file only loses its name, instead of emptying the whole list
            return ""
        name = ini_value(text, "info", "displayname") or ini_value(text, "info", "name") or ""
        return decode_options(name)[0]

    def read_zipped_def(self, found):
        base = os.path.splitext(os.path.basename(found))[0].lower()
        with zipfile.ZipFile(self.path(found)) as z:
            names = {n.lower(): n for n in z.namelist()}
            for option in (f"{base}.def", f"{base}/{base}.def"):
                if option in names:
                    return decode_file(z.read(names[option]))
        return ""

    def read_roster(self):
        """Characters and stages of select.def as (name, path, in random select, found) lists."""
        entries = {"chars": {}, "stages": {}}
        sections = {
            "characters": "chars",
            f"{self.language}.characters": "chars",
            "extrastages": "stages",
            f"{self.language}.extrastages": "stages",
        }
        kind = None
        in_slot = False
        for line in read_text(self.path(self.select)).splitlines():
            line = strip_comment(line)
            if line.startswith("["):
                kind = sections.get(line.strip("[] \t").lower())
                in_slot = False
                continue
            if kind is None:
                continue
            # Several characters or stages can share one slot, written as "slot { ... }"
            line, opened = re.subn(r"^slot\s*\{", "", line, flags=re.IGNORECASE)
            in_slot = in_slot or bool(opened)
            line = line.rstrip()
            # Outside a slot the brace is part of the name
            if in_slot and line.endswith("}"):
                line = line[:-1].rstrip()
                in_slot = False
            entry = line.split(",", 1)[0].strip().replace("\\", "/")
            if entry.lower() not in NOT_CHARS and entry not in entries[kind]:
                entries[kind][entry] = in_random_select(line, kind)

        roster = {"chars": [], "stages": []}
        for kind, names in entries.items():
            for entry, in_random in names.items():
                found = self.find_def(entry, kind)
                if found is None:
                    name = decode_options(entry)[0]
                    roster[kind].append((name, name, False, False))
                    continue
                # The decoded path is needed when select.def isn't UTF-8
                path = entry if entry.isprintable() else found
                roster[kind].append((self.display_name(found) or path, path, in_random, True))
        return roster


def in_random_select(line, kind):
    """Whether the game's own random select can pick this select.def entry."""
    def param(name):
        match = re.search(rf",\s*{name}\s*=\s*(\d+)", line, re.IGNORECASE)
        return int(match[1]) if match else 0

    if kind == "chars":
        return param("hidden") <= 1 and param("exclude") == 0
    return param("hidden") == 0


# ---------------------------------------------------------------------------
# Building the command line
# ---------------------------------------------------------------------------

def is_random(path):
    return path.strip().lower() == RANDOM


def pick_random(setup, pools):
    """Replaces the random modes and entries of a setup, using characters and stages from the pools."""
    for team in setup["teams"]:
        if team["mode"] == RANDOM_MODE and len(team["chars"]) > 1:
            team["mode"] = random.choice([mode for mode in TEAM_MODES if mode != "Single"])
    chars = [char for team in setup["teams"] for char in team["chars"]]
    slots = [char for char in chars if is_random(char["path"])]
    if slots and pools["chars"]:
        # Avoid repeated characters while there are enough different ones
        taken = {char["path"].strip() for char in chars}
        pool = [path for path in pools["chars"] if path not in taken]
        picks = random.sample(pool, len(slots)) if len(pool) >= len(slots) else random.choices(pools["chars"], k=len(slots))
        for char, path in zip(slots, picks):
            char["path"] = path
    if is_random(setup["stage"]) and pools["stages"]:
        setup["stage"] = random.choice(pools["stages"])


def split_extra(text):
    """Splits free text into arguments, keeping quoted parts and backslashes."""
    return [arg.replace('"', "") for arg in re.findall(r'(?:"[^"]*"|\S)+', text)]


def number_problem(key, text):
    """What's wrong with a number, or an empty text."""
    low, high = LIMITS[key]
    if not re.fullmatch(r"-?\d+", text):
        return "must be a whole number"
    if int(text) < low or (high is not None and int(text) > high):
        return f"must be {low} or more" if high is None else f"must be {low} to {high}"
    return ""


def quote(arg):
    """Quotes an argument for Command Prompt, unless it only has safe characters."""
    return arg if re.fullmatch(r"[\w./\\:-]+", arg) else f'"{arg}"'


def build_args(setup, config="", motif="", default_char=""):
    """Turns a setup into engine arguments. Returns (args, problems)."""
    args = []
    problems = []
    teams = [team["chars"] for team in setup["teams"]]
    # With a single character there's nothing to pick
    modes = ["Single" if team["mode"] == RANDOM_MODE and len(team["chars"]) < 2 else team["mode"] for team in setup["teams"]]
    versus = setup["versus"]
    if versus:
        teams = [chars or [{"path": ""}] for chars in teams]

    if config:
        args += ["-config", config]
    if motif:
        args += ["-r", motif]

    def usable(flag):
        return flag not in (MENU_FLAGS if versus else VERSUS_FLAGS)

    if versus:
        if setup["netplay"] != "Off":
            # Hosting needs an empty value, which only works when another flag comes next
            args.append("-ip")
            if setup["netplay"] == "Join":
                args.append(setup["ip"].strip() or LOCAL_IP)
            if RANDOM_MODE in modes or is_random(setup["stage"]) or any(is_random(char["path"]) for chars in teams for char in chars):
                problems.append("Random can't be used in netplay, since each player would get a different pick")
            for side, chars in enumerate(teams, 1):
                if chars[0].get("ai", "") not in ("Human", "", "0"):
                    problems.append(f"Netplay needs P{side}'s AI set to Human")
        for side, chars in enumerate(teams, 1):
            mode = modes[side - 1]
            limit = 1 if mode == "Single" else MAX_TEAM
            if len(chars) > limit:
                problems.append(f"P{side} side: {mode} allows {limit} at most")
            args += [f"-tmode{side}", "random" if mode == RANDOM_MODE else str(TEAM_MODES.index(mode))]
        for side, chars in enumerate(teams, 1):
            for i, char in enumerate(chars):
                # P1's side uses odd player numbers and P2's side uses even ones
                num = i * 2 + side
                path = char["path"].strip() or default_char
                if not path:
                    problems.append(f"P{num} needs a character (the config has no TrainingChar to use instead)")
                args += [f"-p{num}", path]
                for key, title, suffix, _, _ in CHAR_FIELDS:
                    value = char.get(key, "").strip()
                    if not value or value == "Human":
                        continue
                    if number_problem(key, value):
                        problems.append(f"P{num} {title} {number_problem(key, value)}")
                    args += [f"-p{num}.{suffix}", value]
        if setup["stage"].strip():
            args += ["-s", setup["stage"].strip()]

    for flag, title, _ in NUMBER_FLAGS:
        value = setup["numbers"].get(flag, "").strip()
        if value and usable(flag):
            if number_problem(flag, value):
                problems.append(f"{title} {number_problem(flag, value)}")
            args += [flag, value]
    for flag, path in setup["files"].items():
        if path.strip() and usable(flag):
            args += [flag, path.strip()]
    for flag, _, _ in SWITCH_FLAGS:
        if setup["switches"].get(flag) and usable(flag):
            args.append(flag)
    return args + split_extra(setup["extra"]), problems


# ---------------------------------------------------------------------------
# Window
# ---------------------------------------------------------------------------

class Tooltip:
    """Shows a short explanation when the mouse rests on a widget."""

    def __init__(self, widget, text):
        self.widget = widget
        self.text = text
        self.job = None
        self.popup = None
        # Added to the widget's own events, so none of them are replaced
        widget.bind("<Enter>", self.wait, add="+")
        for event in ("<Leave>", "<ButtonPress>", "<Destroy>"):
            widget.bind(event, self.hide, add="+")

    def wait(self, _):
        self.hide()
        self.job = self.widget.after(500, self.show)

    def message(self):
        # A value that doesn't fit in its field is shown in full
        if isinstance(self.widget, ttk.Entry) and self.widget.xview() != (0.0, 1.0):
            return f"{self.widget.get()}\n{self.text}"
        return self.text

    def show(self):
        self.job = None
        window = self.widget.winfo_toplevel()
        self.popup = tk.Toplevel(self.widget)
        self.popup.withdraw()
        self.popup.overrideredirect(True)
        tk.Label(self.popup, text=self.message(), background="#ffffe0", foreground="black", justify="left",
                 wraplength=window.winfo_width() - 20, relief="solid", borderwidth=1, padx=4, pady=2).pack()
        self.popup.update_idletasks()
        # Keep the tip inside the window, so it doesn't run off the screen
        right = window.winfo_rootx() + window.winfo_width()
        x = max(window.winfo_rootx(), min(self.widget.winfo_rootx(), right - self.popup.winfo_reqwidth()))
        y = self.widget.winfo_rooty() + self.bottom() + 4
        self.popup.geometry(f"+{x}+{y}")
        self.popup.deiconify()

    def bottom(self):
        return self.widget.winfo_height()

    def hide(self, _=None):
        if self.job:
            self.widget.after_cancel(self.job)
            self.job = None
        if self.popup:
            self.popup.destroy()
            self.popup = None


class ListTooltip(Tooltip):
    """Shows the text that doesn't fit in a list row, and why the row is grayed out."""

    def __init__(self, tree, text):
        super().__init__(tree, text)
        self.row = ""
        tree.bind("<Motion>", self.move, add="+")
        tree.bind("<MouseWheel>", self.hide, add="+")

    def move(self, event):
        if self.widget.identify_row(event.y) != self.row:
            self.wait(event)

    def wait(self, event):
        self.hide()
        self.row = self.widget.identify_row(event.y)
        if self.row:
            super().wait(event)

    def message(self):
        list_font = font.Font(font=ttk.Style().lookup("Treeview", "font") or "TkDefaultFont")
        lines = []
        for column in self.widget["columns"]:
            text = str(self.widget.set(self.row, column))
            # Cells have 4 pixels of padding on each side
            if list_font.measure(text) > self.widget.column(column, "width") - 8 and text not in lines:
                lines.append(text)
        if self.widget.tag_has("missing", self.row):
            lines.append(self.text)
        return "\n".join(lines)

    def show(self):
        # The row can be gone or scrolled away by now
        if self.widget.exists(self.row) and self.widget.bbox(self.row) and self.message():
            super().show()

    def bottom(self):
        _, y, _, height = self.widget.bbox(self.row)
        return y + height


def add_title(parent, text, tip, **options):
    """Field title with the same tooltip as its field."""
    label = ttk.Label(parent, text=text, **options)
    Tooltip(label, tip)
    return label


def remove_quotes(root, var):
    """Removes quotes from a path field, since Windows adds them with "Copy as path"."""
    def clean(*_):
        if '"' in var.get():
            # Done a moment later, since a field doesn't notice changes made while it's changing
            root.after_idle(lambda: var.set(var.get().replace('"', "")))

    var.trace_add("write", clean)


class TipButton(ttk.Button):
    """Button with a tooltip."""

    def __init__(self, parent, text, command, tip, **options):
        super().__init__(parent, text=text, command=command, **options)
        self.tooltip = Tooltip(self, tip)


class TeamPanel(ttk.LabelFrame):
    """Characters and team mode of one side."""

    def __init__(self, parent, side, app):
        super().__init__(parent, text=f"P{side} side", padding=6)
        self.app = app
        self.side = side
        self.rows = []
        self.mode = tk.StringVar(value=TEAM_MODES[0])
        self.mode.trace_add("write", app.changed)

        top = ttk.Frame(self)
        top.pack(fill="x")
        mode_tip = (f"How this side's characters fight (-tmode{side}). Random picks Simul, Turns or Tag at each launch, "
                    "or Single with one character")
        add_title(top, "Mode", mode_tip).pack(side="left")
        mode = ttk.Combobox(top, textvariable=self.mode, values=TEAM_MODES + [RANDOM_MODE], state="readonly", width=8)
        mode.pack(side="left", padx=4)
        Tooltip(mode, mode_tip)
        self.add_button = TipButton(top, "Add empty row", self.add,
                                    "Add a row to type a character's name or path, or browse for its file")
        self.add_button.pack(side="left")
        TipButton(top, "Clear", lambda: self.load({"mode": "Single", "chars": []}),
                  "Remove all characters from this side").pack(side="left", padx=4)
        self.note = ttk.Label(top, foreground="gray40")
        self.note.pack(side="left")

        self.grid_frame = ttk.Frame(self)
        self.grid_frame.pack(fill="x", pady=(4, 0))
        self.grid_frame.columnconfigure(0, weight=1)
        self.reserve_rows(MAX_TEAM)
        # A temporary character shows how wide a row is
        self.add()
        self.update_idletasks()
        ttk.Frame(self, width=self.grid_frame.winfo_reqwidth()).pack()
        self.rows.clear()
        self.draw()

    def reserve_rows(self, count):
        """Keeps room for some characters, so the window doesn't move as they're added."""
        samples = [ttk.Button(self), ttk.Entry(self), ttk.Combobox(self)]
        height = max(w.winfo_reqheight() for w in samples) + 2
        for sample in samples:
            sample.destroy()
        for row in range(1, MAX_TEAM + 1):
            self.grid_frame.rowconfigure(row, minsize=height if row <= count else 0)

    def is_full(self):
        return len(self.rows) >= MAX_TEAM

    def has_room(self):
        """Whether a character from the list can go in a new or empty row."""
        return not self.is_full() or any(not row["path"].get().strip() for row in self.rows)

    def add(self, char=None):
        self.add_row(char)
        self.draw()
        self.app.changed()

    def add_row(self, char=None):
        """Adds a character without redrawing."""
        if self.is_full():
            return
        if char is None:
            char = {}
        # The first character of each side is for a player and the others are partners
        defaults = {"path": "", "ai": DEFAULT_AI if self.rows else "Human"}
        row = {}
        for key in ["path"] + [f[0] for f in CHAR_FIELDS]:
            row[key] = tk.StringVar(value=char.get(key, defaults.get(key, "")))
            row[key].trace_add("write", self.app.changed)
        remove_quotes(self.app, row["path"])
        self.rows.append(row)
        # The engine does the same when a Single team has more characters
        if len(self.rows) > 1 and self.mode.get() == "Single":
            self.mode.set("Simul")

    def remove(self, row):
        self.rows.remove(row)
        if len(self.rows) < 2 and self.mode.get() != RANDOM_MODE:
            self.mode.set("Single")
        self.draw()
        self.app.changed()

    def move_up(self, index):
        self.rows.insert(index - 1, self.rows.pop(index))
        self.draw()
        self.app.changed()

    def draw(self):
        for widget in self.grid_frame.winfo_children():
            widget.destroy()
        if not self.rows:
            ttk.Label(self.grid_frame, text="No characters", foreground="gray40").grid(row=0, column=0, sticky="w")
            return
        path_tip = "Character name or def path, empty for TrainingChar in the config"
        add_title(self.grid_frame, "Character or def path", path_tip).grid(row=0, column=0, sticky="w")
        for col, (_, title, _, _, tip) in enumerate(CHAR_FIELDS, 2):
            add_title(self.grid_frame, title, tip).grid(row=0, column=col, sticky="w")
        for i, row in enumerate(self.rows):
            r = i + 1
            path = ttk.Entry(self.grid_frame, textvariable=row["path"], width=24)
            path.grid(row=r, column=0, sticky="ew", pady=1)
            Tooltip(path, f"{path_tip} (-p{i * 2 + self.side})")
            TipButton(self.grid_frame, "...", lambda v=row["path"]: self.app.browse_def(v, "chars"),
                      "Browse for a character's def or zip file", width=3).grid(row=r, column=1, padx=(1, 4))
            for col, (key, _, suffix, width, tip) in enumerate(CHAR_FIELDS, 2):
                if key == "ai":
                    field = ttk.Combobox(self.grid_frame, textvariable=row[key], values=AI_LEVELS, width=width)
                else:
                    field = ttk.Entry(self.grid_frame, textvariable=row[key], width=width)
                field.grid(row=r, column=col, padx=1)
                Tooltip(field, f"{tip} (-p{i * 2 + self.side}.{suffix})")
            TipButton(self.grid_frame, "\u25b2", lambda n=i: self.move_up(n), "Move up in the team order",
                      width=3, state="normal" if i > 0 else "disabled").grid(row=r, column=len(CHAR_FIELDS) + 2, padx=(4, 0))
            TipButton(self.grid_frame, "\u2715", lambda v=row: self.remove(v),
                      "Remove this character", width=3).grid(row=r, column=len(CHAR_FIELDS) + 3)

    def update_full(self):
        self.note.config(text="Team is full" if self.is_full() else "")
        self.add_button.config(state="disabled" if self.is_full() else "normal")

    def save(self):
        return {"mode": self.mode.get(), "chars": [{k: v.get() for k, v in row.items()} for row in self.rows]}

    def load(self, data):
        self.rows = []
        mode = data.get("mode")
        if mode not in TEAM_MODES + [RANDOM_MODE]:
            mode = TEAM_MODES[0]
        # The mode sets how many characters fit, so it goes first
        self.mode.set(mode)
        for char in data.get("chars", []):
            self.add_row(char)
        self.mode.set(mode)
        self.draw()
        self.app.changed()


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        # Hidden until everything is in place, so it doesn't open piece by piece
        self.withdraw()
        self.title("Ikemen GO Quick Launch")
        self.icons = [tk.PhotoImage(data=data) for data in ICONS]
        self.iconphoto(True, *self.icons)
        self.roster = {"chars": [], "stages": []}
        self.presets = {}
        self.default_char = ""
        self.roster_id = 0
        self.results = queue.Queue()
        self.reload_job = None
        self.showing_error = False
        self.teams = []

        self.exe = tk.StringVar()
        self.folder = tk.StringVar()
        self.config_file = tk.StringVar()
        self.motif = tk.StringVar()
        self.select = tk.StringVar()
        self.stage = tk.StringVar()
        self.extra = tk.StringVar()
        self.search = tk.StringVar()
        self.preset = tk.StringVar()
        self.versus = tk.BooleanVar(value=True)
        self.netplay = tk.StringVar(value=NETPLAY_MODES[0])
        self.ip = tk.StringVar()
        self.files = {flag: tk.StringVar() for flag, *_ in [LOG_FLAG] + FILE_FLAGS}
        self.numbers = {flag: tk.StringVar() for flag, _, _ in NUMBER_FLAGS}
        self.switches = {flag: tk.BooleanVar() for flag, _, _ in SWITCH_FLAGS}

        self.build_ui()
        self.fit_screen()
        self.load_settings()
        self.find_game()

        for var in [self.exe, self.versus, self.stage, self.netplay, self.ip, self.extra,
                    *self.files.values(), *self.numbers.values(), *self.switches.values()]:
            var.trace_add("write", self.changed)
        for var in [self.folder, self.config_file, self.motif, self.select]:
            var.trace_add("write", self.source_changed)
        self.preset.trace_add("write", self.preset_changed)
        for var in [self.exe, self.folder, self.config_file, self.motif, self.select, self.stage, *self.files.values()]:
            remove_quotes(self, var)
        self.search.trace_add("write", lambda *_: self.fill_lists())
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.changed()
        self.reload_roster()
        self.after(100, self.check_results)
        self.deiconify()

    # Layout

    def fit_screen(self):
        """Makes the window shorter on small or scaled screens."""
        # Leaves about 100 pixels for the title bar and taskbar
        limit = self.winfo_screenheight() - 100
        self.update_idletasks()
        if self.winfo_reqheight() > limit:
            for team in self.teams:
                team.reserve_rows(1)
            self.update_idletasks()
        if self.winfo_reqheight() > limit:
            self.geometry(f"{self.winfo_reqwidth()}x{limit}")

    def build_ui(self):
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)

        paths = ttk.Frame(self, padding=(8, 8, 8, 4))
        paths.grid(row=0, column=0, sticky="ew")
        paths.columnconfigure(1, weight=1)
        paths.columnconfigure(4, weight=1)
        self.path_field(paths, 0, 0, "Executable", self.exe, self.browse_exe,
                        "Browse for the Ikemen GO executable", "Ikemen GO build to start")
        self.path_field(paths, 0, 3, "Game folder", self.folder, self.browse_folder,
                        "Browse for the folder with chars, data and stages",
                        "Folder the game runs in, with chars, data and stages")
        self.motif_box = self.path_field(paths, 1, 0, "Motif", self.motif, self.browse_motif,
                                         "Browse for a motif's def file",
                                         "Motif to use, empty for the one in the config (-r)", combo=True)
        self.path_field(paths, 1, 3, "Config", self.config_file, self.browse_config,
                        "Browse for a config file", f"Config file, empty for {DEFAULT_CONFIG} (-config)")

        main_tabs = ttk.Notebook(self)
        main_tabs.grid(row=1, column=0, sticky="nsew", padx=8)
        versus = ttk.Frame(main_tabs, padding=6)
        main_tabs.add(versus, text="Quick VS")
        self.build_versus(versus)
        flags = ttk.Frame(main_tabs, padding=6)
        main_tabs.add(flags, text="Flags")
        self.build_flags(flags)

        bottom = ttk.Frame(self, padding=8)
        bottom.grid(row=2, column=0, sticky="ew")
        bottom.columnconfigure(0, weight=1)
        self.preview = tk.Text(bottom, height=4, wrap="word", state="disabled", font="TkFixedFont")
        Tooltip(self.preview, "Command line that Launch will use, after replacing each randomselect and random mode with a random pick")
        self.preview.grid(row=0, column=0, sticky="ew")
        buttons = ttk.Frame(bottom)
        buttons.grid(row=1, column=0, sticky="ew", pady=(6, 0))
        preset_tip = "Pick a preset to load it, or type a name to save a new one"
        add_title(buttons, "Preset", preset_tip).pack(side="left")
        self.preset_box = ttk.Combobox(buttons, textvariable=self.preset, width=30, height=20)
        self.preset_box.pack(side="left", padx=4)
        Tooltip(self.preset_box, preset_tip)
        self.preset_box.bind("<<ComboboxSelected>>", self.load_preset)
        TipButton(buttons, "Save", self.save_preset,
                  "Save the teams, stage and options under the typed name").pack(side="left")
        self.delete_button = TipButton(buttons, "Delete", self.delete_preset, "Delete this preset", state="disabled")
        self.delete_button.pack(side="left", padx=4)
        TipButton(buttons, "Clear fields", self.clear_fields,
                  "Empty the Quick VS and Flags tabs. Presets, select.def and the paths at the top are kept"
                  ).pack(side="left", padx=(24, 0))
        TipButton(buttons, "Copy command", self.copy_command,
                  "Copy the command line, for "
                  + ("Command Prompt or a .bat file" if sys.platform == "win32" else "a terminal or a script")
                  ).pack(side="right")
        for value, label, tip in [
            (False, "Main menu", "Start the game normally, ignoring the Quick VS tab"),
            (True, "Quick VS", "Go straight to the match in the Quick VS tab"),
        ]:
            choice = ttk.Radiobutton(buttons, text=label, variable=self.versus, value=value)
            choice.pack(side="right", padx=4)
            Tooltip(choice, tip)
        add_title(buttons, "Start in", "Where the game goes when it opens").pack(side="right")
        family = font.nametofont("TkDefaultFont").actual("family")
        ttk.Style(self).configure("Launch.TButton", font=(family, 11, "bold"))
        self.launch_button = TipButton(bottom, "Launch", self.launch,
                                       "Start Ikemen GO with this command line", style="Launch.TButton")
        self.launch_button.grid(row=2, column=0, sticky="ew", pady=(6, 0), ipady=1)
        self.problem_label = ttk.Label(bottom, foreground="#b00020")
        self.problem_label.grid(row=3, column=0, sticky="w", pady=(4, 0))

    def build_versus(self, parent):
        """Everything that only a quick versus match uses."""
        parent.columnconfigure(0, weight=1)
        parent.columnconfigure(1, weight=2)
        parent.rowconfigure(0, weight=1)

        left = ttk.Frame(parent, padding=(0, 0, 8, 0))
        left.grid(row=0, column=0, sticky="nsew")
        left.columnconfigure(0, weight=1)
        left.rowconfigure(4, weight=1)
        source = ttk.Frame(left)
        source.grid(row=0, column=0, sticky="ew")
        source.columnconfigure(1, weight=1)
        self.path_field(source, 0, 0, "select.def", self.select,
                        lambda: self.browse_file(self.select, "data", [("Select file", "*.def")]),
                        "Browse for a select.def",
                        "File to read the lists below from, empty for the motif's own. The game doesn't use this setting")
        TipButton(source, "Reload", self.reload_roster, "Read the character and stage lists again",
                  width=7).grid(row=0, column=3, padx=(4, 0))
        bar = ttk.Frame(left)
        bar.grid(row=3, column=0, sticky="ew", pady=4)
        filter_tip = "Show only names or paths with these words"
        add_title(bar, "Filter list", filter_tip).pack(side="left")
        search = ttk.Entry(bar, textvariable=self.search)
        search.pack(side="left", fill="x", expand=True, padx=(4, 0))
        Tooltip(search, filter_tip)
        self.source_label = ttk.Label(left, foreground="gray40", wraplength=330)
        self.source_label.grid(row=1, column=0, sticky="w")
        self.source_tip = Tooltip(self.source_label, "")
        self.roster_label = add_title(left, "", "What was found in select.def. Entries that weren't found are grayed out in the lists",
                                      foreground="gray40", wraplength=330)
        self.roster_label.grid(row=2, column=0, sticky="w")
        tabs = ttk.Notebook(left)
        tabs.grid(row=4, column=0, sticky="nsew")
        self.lists = {}
        self.list_buttons = {}
        self.add_list(tabs, "chars", "Characters",
                      [("Add to P1", lambda: self.add_chars(0), "Add the selected characters to P1's side, or a random one if none are selected. Double click does the same"),
                       ("Add to P2", lambda: self.add_chars(1), "Add the selected characters to P2's side, or a random one if none are selected")])
        self.add_list(tabs, "stages", "Stages",
                      [("Use stage", self.use_stage, "Play on the selected stage, or a random one if none is selected. Double click does the same")])

        right = ttk.Frame(parent)
        right.grid(row=0, column=1, sticky="nsew")
        for side in (1, 2):
            panel = TeamPanel(right, side, self)
            panel.pack(fill="x", pady=(0, 6))
            self.teams.append(panel)

        stage = self.stage_box = ttk.LabelFrame(right, text="Stage", padding=6)
        stage.pack(fill="x", pady=(0, 6))
        stage.columnconfigure(1, weight=1)
        self.path_field(stage, 0, 0, "Stage or def path", self.stage, lambda: self.browse_def(self.stage, "stages"),
                        "Browse for a stage's def or zip file",
                        "Stage name or def path, empty for StartStage in the config (-s)")

        match = ttk.LabelFrame(right, text="Match", padding=6)
        match.pack(fill="x", pady=(0, 6))
        self.number_fields(match, VERSUS_NUMBERS)

        options = ttk.LabelFrame(right, text="Options", padding=6)
        options.pack(fill="x")
        options.columnconfigure(1, weight=1)
        row = ttk.Frame(options)
        row.grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 4))
        self.checkboxes(row, VERSUS_SWITCHES)
        netplay_tip = ("Play this match online. The host plays P1's side and the other player P2's. "
                       "Both need the same characters, stage and options (-ip)")
        add_title(row, "Netplay", netplay_tip).pack(side="left", padx=(24, 2))
        mode = ttk.Combobox(row, textvariable=self.netplay, values=NETPLAY_MODES, state="readonly", width=6)
        mode.pack(side="left")
        Tooltip(mode, netplay_tip)
        ip_tip = "IP address of the host when joining, empty for a game on this PC (-ip)"
        add_title(row, "Address", ip_tip).pack(side="left", padx=(8, 2))
        self.ip_field = ttk.Entry(row, textvariable=self.ip, width=18)
        self.ip_field.pack(side="left")
        Tooltip(self.ip_field, ip_tip)
        self.file_field(options, 1, LOG_FLAG)

    def build_flags(self, parent):
        """Flags that work in any mode."""
        columns = 3
        parent.columnconfigure(tuple(range(columns)), weight=1, uniform="flags")
        for i, (title, rows) in enumerate(FLAG_GROUPS):
            group = ttk.LabelFrame(parent, text=title, padding=6)
            group.grid(row=i // columns, column=i % columns, sticky="nsew",
                       padx=(0, 6 if i % columns < columns - 1 else 0), pady=(0, 6))
            # Same width for the first title of each row, so the fields line up
            title_width = max((len(numbers[0][1]) for numbers, _ in rows if numbers), default=0) + 1
            for numbers, switches in rows:
                row = ttk.Frame(group)
                row.pack(anchor="w", pady=3)
                self.number_fields(row, numbers, title_width)
                self.checkboxes(row, switches)

        files = ttk.LabelFrame(parent, text="Files", padding=6)
        files.grid(row=len(FLAG_GROUPS), column=0, columnspan=columns, sticky="ew", pady=(0, 6))
        files.columnconfigure(1, weight=1)
        for i, option in enumerate(FILE_FLAGS):
            self.file_field(files, i, option)

        extra = ttk.LabelFrame(parent, text="Extra command line flags", padding=6)
        extra.grid(row=len(FLAG_GROUPS) + 1, column=0, columnspan=columns, sticky="ew")
        field = ttk.Entry(extra, textvariable=self.extra)
        field.pack(fill="x")
        Tooltip(field, "Added to the end of the command line, for flags without their own field")

    def number_fields(self, parent, options, title_width=0):
        for i, (flag, label, tip) in enumerate(options):
            add_title(parent, label, f"{tip} ({flag})", width=title_width if i == 0 else 0).pack(side="left", padx=(0, 2))
            field = ttk.Entry(parent, textvariable=self.numbers[flag], width=6)
            field.pack(side="left", padx=(0, 8))
            Tooltip(field, f"{tip} ({flag})")

    def checkboxes(self, parent, options):
        for flag, label, tip in options:
            box = ttk.Checkbutton(parent, text=label, variable=self.switches[flag])
            box.pack(side="left", padx=(0, 10))
            Tooltip(box, f"{tip} ({flag})")

    def file_field(self, parent, row, option):
        flag, title, folder, file_type, tip = option
        self.path_field(parent, row, 0, title, self.files[flag],
                        lambda: self.browse_file(self.files[flag], folder, [(title, file_type)], new=flag == "-log"),
                        f"Browse for the {title.lower()} file", f"{tip} ({flag})")

    def path_field(self, parent, row, col, title, var, browse, browse_tip, tip, combo=False):
        add_title(parent, title, tip).grid(row=row, column=col, sticky="w", padx=(0 if col == 0 else 8, 0))
        field = ttk.Combobox(parent, textvariable=var) if combo else ttk.Entry(parent, textvariable=var)
        field.grid(row=row, column=col + 1, sticky="ew", padx=4, pady=1)
        Tooltip(field, tip)
        TipButton(parent, "...", browse, browse_tip, width=3).grid(row=row, column=col + 2)
        return field

    def add_list(self, tabs, kind, title, actions):
        frame = ttk.Frame(tabs, padding=4)
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(0, weight=1)
        tree = ttk.Treeview(frame, columns=("name", "path"), show="headings", selectmode="extended", height=6)
        tree.heading("name", text="Name")
        tree.heading("path", text="Path")
        tree.column("name", width=150)
        tree.column("path", width=170)
        tree.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(frame, command=tree.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        tree.config(yscrollcommand=scroll.set)
        tree.tag_configure("missing", foreground="gray60")
        ListTooltip(tree, "Not found in the game folder")
        # Double click does the same as the first button
        tree.bind("<Double-1>", lambda e: tree.identify_row(e.y) and buttons[0].invoke())
        tree.bind("<<TreeviewSelect>>", lambda _: self.update_list_buttons(kind))
        bar = ttk.Frame(frame)
        bar.grid(row=1, column=0, columnspan=2, sticky="w", pady=(4, 0))
        buttons = self.list_buttons[kind] = [TipButton(bar, text, command, tip) for text, command, tip in actions]
        for button in buttons:
            button.pack(side="left", padx=(0, 4))
        tabs.add(frame, text=title)
        self.lists[kind] = tree

    # Browsing

    def browse_exe(self):
        path = filedialog.askopenfilename(title="Ikemen GO executable",
                                          filetypes=[("Executables", "*.exe"), ("All files", "*.*")])
        if path:
            old_folder = os.path.dirname(self.exe.get())
            self.exe.set(os.path.normpath(path))
            # Keep a game folder that was picked separately from the executable
            if self.folder.get() in ("", old_folder):
                self.folder.set(os.path.dirname(self.exe.get()))

    def browse_folder(self):
        path = filedialog.askdirectory(title="Folder with chars, data and stages", initialdir=self.folder.get() or None)
        if path:
            self.folder.set(os.path.normpath(path))

    def browse_file(self, var, folder, types, new=False):
        start = os.path.join(self.folder.get(), folder)
        ask = filedialog.asksaveasfilename if new else filedialog.askopenfilename
        path = ask(initialdir=start if os.path.isdir(start) else self.folder.get() or None,
                   filetypes=types + [("All files", "*.*")])
        if path:
            var.set(self.short_path(path))

    def browse_def(self, var, kind):
        self.browse_file(var, kind, [("Def or zip", "*.def *.zip")])

    def browse_motif(self):
        self.browse_file(self.motif, "data", [("Motif", "*.def")])

    def browse_config(self):
        self.browse_file(self.config_file, "save", [("Config", "*.ini")])

    def short_path(self, path):
        """Path relative to the game folder when the file is inside it."""
        return relative_path(path, self.folder.get() or ".").replace("\\", "/")

    # Roster

    def source_changed(self, *_):
        self.changed()
        # Wait until typing stops
        if self.reload_job:
            self.after_cancel(self.reload_job)
        self.reload_job = self.after(500, self.reload_roster)

    def reload_roster(self):
        self.reload_job = None
        self.roster_id += 1
        self.roster = {"chars": [], "stages": []}
        self.fill_lists()
        self.default_char = ""
        self.stage_box.config(text="Stage")
        self.show_source("")
        self.changed()
        folder = self.folder.get().strip()
        if not os.path.isdir(folder):
            self.roster_label.config(text="Pick an executable and a game folder")
            return
        self.roster_label.config(text="Reading select.def...")
        source = (folder, self.config_file.get().strip(), self.motif.get().strip(), self.select.get().strip())
        threading.Thread(target=self.read_roster, args=(self.roster_id, source), daemon=True).start()
        self.motif_box.config(values=[""] + Game.motifs(folder))

    def read_roster(self, roster_id, source):
        # Runs in the background, so it can't touch the window
        default_char = default_stage = source_file = ""
        try:
            game = Game(*source)
            default_char = game.default_char
            default_stage = game.default_stage
            roster = game.read_roster()
            source_file = game.select
            chars, stages = (sum(found for *_, found in roster[kind]) for kind in ("chars", "stages"))
            text = f"Characters: {chars}. Stages: {stages}"
        except Exception as err:
            roster, text = {"chars": [], "stages": []}, f"{err}. Paths can still be typed directly"
        self.results.put((roster_id, roster, default_char, default_stage, source_file, text))

    def check_results(self):
        while not self.results.empty():
            roster_id, roster, default_char, default_stage, source_file, text = self.results.get()
            # Skip results of an older folder or motif
            if roster_id == self.roster_id:
                self.roster = roster
                self.default_char = default_char
                self.show_source(source_file)
                self.stage_box.config(text=f"Stage (default: {default_stage or 'none'})")
                self.roster_label.config(text=text)
                self.fill_lists()
                self.changed()
        self.after(100, self.check_results)

    def show_source(self, path):
        """Shows which select.def the lists come from."""
        self.source_label.config(text=f"From {path}" if path else "No select.def loaded")
        full_path = os.path.normpath(os.path.join(self.folder.get().strip(), path))
        self.source_tip.text = full_path if path else "The lists come from the select.def above, or the active motif's own"

    def fill_lists(self):
        words = self.search.get().lower().split()
        for kind, tree in self.lists.items():
            tree.delete(*tree.get_children())
            tree.insert("", "end", values=("Random", RANDOM))
            for name, path, _, found in self.roster[kind]:
                if all(w in f"{name} {path}".lower() for w in words):
                    tree.insert("", "end", values=(name, path), tags=() if found else ("missing",))
            self.update_list_buttons(kind)

    def update_list_buttons(self, kind):
        # Entries that weren't found can't be used
        usable = bool(self.selected_paths(kind))
        for i, button in enumerate(self.list_buttons[kind]):
            # The character buttons are in the same order as the teams
            room = kind != "chars" or self.teams[i].has_room()
            button.config(state="normal" if usable and room else "disabled")

    def selected_paths(self, kind):
        """Selected list entries that were found, or a random one when nothing is selected."""
        tree = self.lists[kind]
        items = tree.selection()
        if not items:
            return [RANDOM]
        return [str(tree.set(item, "path")) for item in items if not tree.tag_has("missing", item)]

    def add_chars(self, side):
        for path in self.selected_paths("chars"):
            team = self.teams[side]
            empty = next((row for row in team.rows if not row["path"].get().strip()), None)
            if empty:
                empty["path"].set(path)
            else:
                team.add({"path": path})

    def use_stage(self):
        self.stage.set(self.selected_paths("stages")[0])

    # Setup, presets and settings

    def get_setup(self):
        return {
            "versus": self.versus.get(),
            "teams": [team.save() for team in self.teams],
            "stage": self.stage.get(),
            "netplay": self.netplay.get(),
            "ip": self.ip.get(),
            "files": {flag: var.get() for flag, var in self.files.items()},
            "numbers": {flag: var.get() for flag, var in self.numbers.items()},
            "switches": {flag: var.get() for flag, var in self.switches.items()},
            "extra": self.extra.get(),
        }

    def set_setup(self, setup):
        for team, data in zip(self.teams, setup.get("teams", [])):
            team.load(data)
        self.versus.set(setup.get("versus", True))
        self.stage.set(setup.get("stage", ""))
        self.netplay.set(setup.get("netplay", NETPLAY_MODES[0]))
        self.ip.set(setup.get("ip", ""))
        self.extra.set(setup.get("extra", ""))
        for flag, var in self.files.items():
            var.set(setup.get("files", {}).get(flag, ""))
        for flag, var in self.numbers.items():
            var.set(setup.get("numbers", {}).get(flag, ""))
        for flag, var in self.switches.items():
            var.set(setup.get("switches", {}).get(flag, False))

    def clear_fields(self):
        self.preset.set("")
        self.set_setup({"versus": self.versus.get(), "teams": [{}, {}]})

    def load_preset(self, _=None):
        if self.preset.get() in self.presets:
            self.set_setup(self.presets[self.preset.get()])

    def preset_changed(self, *_):
        self.delete_button.config(state="normal" if self.preset.get() in self.presets else "disabled")

    def save_preset(self):
        name = self.preset.get().strip()
        if not name:
            messagebox.showinfo("Preset", "Type a preset name first.")
            return
        if name in self.presets and not messagebox.askyesno("Preset", f"Replace \"{name}\"?"):
            return
        self.presets[name] = self.get_setup()
        self.update_presets()

    def delete_preset(self):
        name = self.preset.get()
        if messagebox.askyesno("Preset", f"Delete \"{name}\"?"):
            del self.presets[name]
            self.preset.set("")
            self.update_presets()

    def update_presets(self):
        self.preset_changed()
        self.preset_box.config(values=sorted(self.presets, key=str.lower))
        self.save_settings()

    def find_game(self):
        """Uses the game in the launcher's folder when there's no working executable yet."""
        if not os.path.isfile(self.exe.get()):
            exe = find_game_exe()
            if exe:
                old_folder = os.path.dirname(self.exe.get())
                self.exe.set(exe)
                # Keep a game folder that was picked separately from the executable
                if self.folder.get() in ("", old_folder) or not os.path.isdir(self.folder.get()):
                    self.folder.set(APP_FOLDER)

    def load_settings(self):
        if not os.path.isfile(SETTINGS_FILE):
            return
        try:
            with open(SETTINGS_FILE, encoding="utf-8") as f:
                data = json.load(f)
            for key, var in (("exe", self.exe), ("folder", self.folder)):
                if data.get(key):
                    var.set(os.path.normpath(os.path.join(APP_FOLDER, data[key])))
            self.config_file.set(data.get("config", ""))
            self.motif.set(data.get("motif", ""))
            self.select.set(data.get("select", ""))
            self.preset_box.config(values=sorted(data.get("presets", {}), key=str.lower))
            self.presets = data.get("presets", {})
            self.set_setup(data.get("last", {}))
        except Exception as err:
            # Keep the broken file, since closing the window writes a new one
            backup = SETTINGS_FILE + ".bak"
            os.replace(SETTINGS_FILE, backup)
            messagebox.showwarning("Settings", f"Could not read the settings, so they were moved to {os.path.basename(backup)}.\n\n{err}")

    def save_settings(self):
        # Paths inside the launcher's folder are saved without it, so the whole folder can be moved or copied
        data = {
            "exe": relative_path(self.exe.get(), APP_FOLDER) if self.exe.get() else "",
            "folder": relative_path(self.folder.get(), APP_FOLDER) if self.folder.get() else "",
            "config": self.config_file.get(),
            "motif": self.motif.get(),
            "select": self.select.get(),
            "last": self.get_setup(),
            "presets": self.presets,
        }
        try:
            with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
        except OSError as err:
            messagebox.showerror("Settings", f"Could not save the settings.\n\n{err}")

    # Command line

    def command(self, pick=False):
        """Command to run and its problems. Random entries stay as they are unless pick is set."""
        setup = self.get_setup()
        pools = {kind: [path for _, path, in_random, _ in entries if in_random] for kind, entries in self.roster.items()}
        if pick:
            pick_random(setup, pools)
        args, problems = build_args(setup, self.config_file.get().strip(), self.motif.get().strip(), self.default_char)
        if setup["versus"] and not pools["chars"] and any(is_random(char["path"]) for team in setup["teams"] for char in team["chars"]):
            problems.append("Random needs characters from select.def")
        if setup["versus"] and not pools["stages"] and is_random(setup["stage"]):
            problems.append("Random needs stages from select.def")
        return [self.exe.get().strip()] + args, problems

    def command_text(self, pick=False):
        # The engine looks for its files in the current folder, so the command has to change to it first
        folder = self.folder.get().strip()
        command = self.command(pick)[0]
        if sys.platform != "win32":
            return f"cd {shlex.quote(folder)} && {shlex.join(command)}"
        return f'cd /d "{folder}" && {" ".join(quote(arg) for arg in command)}'

    def changed(self, *_):
        if len(self.teams) < 2:
            return
        for team in self.teams:
            team.update_full()
        self.update_list_buttons("chars")
        self.ip_field.config(state="normal" if self.netplay.get() == "Join" else "disabled")
        problems = self.command()[1]
        self.problem_label.config(text=". ".join(problems))
        self.launch_button.config(text="Launch Quick VS" if self.versus.get() else "Launch main menu",
                                  state="disabled" if problems else "normal")
        self.preview.config(state="normal")
        self.preview.delete("1.0", "end")
        self.preview.insert("1.0", self.command_text())
        self.preview.config(state="disabled")

    def copy_command(self):
        self.clipboard_clear()
        self.clipboard_append(self.command_text(pick=True))

    def launch(self):
        command = self.command(pick=True)[0]
        folder = self.folder.get().strip()
        if not os.path.isfile(command[0]):
            messagebox.showerror("Launch", "Executable not found.")
            return
        if not os.path.isdir(folder):
            messagebox.showerror("Launch", "Game folder not found.")
            return
        self.save_settings()
        env = None
        if getattr(sys, "frozen", False) and sys.platform != "win32":
            # A PyInstaller build changes this for itself, and the game would load the launcher's libraries
            env = dict(os.environ)
            env.pop("LD_LIBRARY_PATH", None)
            if "LD_LIBRARY_PATH_ORIG" in env:
                env["LD_LIBRARY_PATH"] = env.pop("LD_LIBRARY_PATH_ORIG")
        try:
            subprocess.Popen(command, cwd=folder, env=env)
        except OSError as err:
            messagebox.showerror("Launch", str(err))

    def report_callback_exception(self, kind, err, trace):
        """Tkinter calls this for unexpected errors, which would otherwise go unnoticed without a console."""
        # An error that keeps repeating shouldn't pile up messages
        if self.showing_error:
            return
        self.showing_error = True
        # Only lines and functions, because full paths can include the user's name
        steps = "\n".join(f"line {step.lineno}, in {step.name}" for step in traceback.extract_tb(trace))
        try:
            messagebox.showerror("Unexpected error", (
                "Something went wrong. Please report it on the launcher's GitHub page with the text below.\n"
                "On Windows, Ctrl+C copies this message.\n\n"
                f"Version {VERSION}, Python {platform.python_version()}, {platform.platform()}\n"
                f"{kind.__name__}: {err}\n{steps}"))
        finally:
            self.showing_error = False

    def close(self):
        self.save_settings()
        self.destroy()


# Window icon in several sizes, as PNG images
ICONS = [
    """
    iVBORw0KGgoAAAANSUhEUgAAABAAAAAQCAYAAAAf8/9hAAAB9UlEQVR42o2TvW4TQRSFv9ldJ04CiWOlSISEaIACCQnhPzoUJEuIkobOfgCegjKv
    QJMgoEaUUaCIAdnGEg0NqQl2IKFIlmDv3plLYe86TiSLI0135s537txrGCmO46oxpmSMCZgiVRVVbWcymW2AAKDfjzZf7lN7d+iIlanKGHiwYuj3
    o61sdqYehGFYffXd1Z7tGf5XjZ+KE62FYfg6EJHyTteHeGwo5g3Piz6Xz4VpHCr1lgVgp6s8XpFyoKp+FCkajwmeXFHmEEQmC+x2QUcPRZGiqr4n
    Iqg4EAVRjCilnHAyEG69VW68URo9i4jwoaupT8UhIgQigosVHXXv5pKy6AmNA49o4DHrw+3FmIM/hm9HHkmPXazDAs45VDTtQTkniAj38vDlYTRy
    w8dukOIDqCjOuYTApQTF5Rg5Hx741A1Sz5DgTAQd5QJ4upuduPji/gnXlyzNfT/1JAQTBRK8s3O0POu4tjBg73fAr3ByTpICw1+IHcR64dzNDbAi
    XJ3v8/5RjwXGPk0iWGttxtmJfInu5P+m/fh6NEN4OmbMOIu11gbW2tb62jGff8xN8gMbzRwbzdzFWTawvnaMtbZlADqdzma7N19r9S5h3fSd8D2l
    vBpSWj3dKhQK9dTdbDarxpiSc27qOnueJ6rarlQq2wD/AOYhT7BUc4PeAAAAAElFTkSuQmCC
    """,
    """
    iVBORw0KGgoAAAANSUhEUgAAACAAAAAgCAYAAABzenr0AAADwUlEQVR42sWXTWhcVRTHf+e9+YgTnSQzKanadlPpwkgpTj4muhBcBBduC60uRMim
    2LUKgmsVXBR0F5RsVOhGXEjJLkjTScwQUDdK3STVZDoxmiFJ5+ud42KS+UjeezOBlF54DG/evef87//8zz33wBMe0v5iZuJ53jVgRkTGgOQp+SmZ
    2Qow67rudyJixwCYWbJWq90WkekHZVjYhu3a6XhPReG1FJzrAzObj0ajV0Wk1ARgZlKtVu8oMv3ZnzD3APSUqXaAd87B+xfBweZjsdgbImICUKlU
    rpvZN5/cF75ef7wxf/c8fPiCISJvxePxbx2Aer0+s7anzK3R2PpjfObWYG1PqdfrMwCRgxCMLWwJWu++g6gDH4+6vH3BQSR87nv5Oj9uWMd/Cixs
    wfXnbawJQFWT22UBtVCDI33wZcblyqCh6oXOVWDxofqKabtsqGqynQFMwboo7+ZF4XJS0R4U+usO/Fvx/2ba8NnOAKYG4ZtiKt2bc4CfChJoz9TQ
    A0NtADQ0BBf64bl4C8AHq8IPf7VEMDVsfJVtrb9bcAJz2VT9AIQzMJVqLQJYfBjpmD+Vbu3qkQerW2EAfBhQtVANZNMtAH+UhOL+ke8pDz1gcLno
    UA3JKD0KwMwa9AeEwBUYH2o5WCy4HXOHYsalZ7xmeBYLTnhGqZ1MhKNDSr/b7iDaMXcy1dDQoct7BSc0nAEitMCYTaa9jvh/MfHIh9bGb7Es3P8v
    /IQK0YA/bRPpWgeAsHGvEA20E6gBVcU8/xAkIsboYK3n/M91oR/APD8Rmn8IXk7VcUy7ndINw8Dyptu9lpufCD0D77iXu39HeOX7gUBbn07s8urZ
    xs3l9x2Xf/blAMoJGAg7B4zgDUUELqeqzfRc2ox3rSfBGgjJgqDxYrrGU04rPZc3Iz3ZCK4Fnp0IwFi60jRU8YRfipGebByrBXYowBMykBkuNw1F
    BebfLDR0sxHno9xQ6GXB5yRUzOvdeX9UuTRQ8U3Pnzdjobb8qmFppK+W7CnXDsaVdBkJSM+VzVhoLRjpq6GqpcPbMp7nrYyf2SXhaM+Xy8xwpXGT
    OvIU9hzWdyKB6xKOMn5mF8/zVto1MJtw66/fGC3y+eoI1gMRt/KD3MoPnqwNE7gxWiTh1jFjtqMxyefzd0RkOrfRz+xvw2zuR0+1HzibqDHz0hbZ
    Z/cws/lMJtNqTAByuVzScZzbIjJtBuu7MXYq7qk4H4h7nH+6ikijNVPVq9lstuTbnC4tLV0TkRngVJtTYMXMZicnJzua0yc+/geVqahheNKzlwAA
    AABJRU5ErkJggg==
    """,
    """
    iVBORw0KGgoAAAANSUhEUgAAADAAAAAwCAYAAABXAvmHAAAFZUlEQVR42t2aTWxUVRTHf2fefJQOX2VKGVMRNZSGSAZqoWUAY6ILNm7dmBg3uJUF
    C42JG1duutDowkjigiULN2xIlIVIS4u1WAgkFhOqEjrTllq0w8y8ufe4aGfsMF/vTZt29CZvMS937vmfe/7/c85798F/fEijCaqaMMYMOI4TB5wN
    wmWMMTOO44yJyKRvB1TVMcacAc6JSM9m7rCqTgFDjuOcFxHT0AFV7S4UChdFJFm8N5dXpp+AazcGdCgA+7ZAZ1hW4xoJBoNvisiDmg6oarfruteA
    fQCX5+Cr32Dyr83Z/cQ2ePc5ON1ZujUdCoVOrnZCVtMml8tdFZGkq/DBXeFSujWE+kYXfHJQCclyJCKRyCtFOgWKk7LZ7Bkgqaq8fwcupRS0Na5L
    qWVMqgqQXMFaHoFMJvOLiPRcnhXO3paWTJmfHlJO71ZUdaq9vf1AKQK5XC4B9Kgq5+8DtjWv8/dLUehZwUwQwHXdAYD5vHBrUdaUPT466PD28wHf
    /7UKR791WcjXnnNrUZjNKrGwYq0dACaDANbauIgwnVlZqYmxp034ot+hbydY6z/f3l6EhWxj29MZZVdIUdV4KQKAo6rkjUAT+Ps7hM/7A+yOKNqc
    /1xNqyfbeVOikVNywFqLiKCqaBPF6uND0BluHjzA92nrybaqlq7VEfj3pk8Hutpgf1Sxtnn0GQM/zePJ9mrwZREAUOufQidilC0I8EcGXr9SPRl8
    +JLyzgvl98bmwDXekodaLdNYBYX8ivhkZyV1rqVr7+aJmL/5/imk/nrxZMzydNIZTgeqrrOnDV6MVpvveLZbk0Iisrz7PjTQu0PpCJXvqFW4PitV
    10nGbAXdZnNwb9FfwagbAT9Z6HhMKwDd+VNYyNaaX+nAcDqAn7JRV8TWBvCTC4/HTEXRWqaDVqXbYMxWZKuRlD+btrGIvS0UdqCvw1TYvp6uTp/9
    25VdYVs2X+vMb0rE+BBx305LJFCZUb48nq9jvPz3vcdC+on4fcasLWI/ERisQh+/YzgV8l04G6RRPEdgoLNQIUi/Y5n/vgNQT8QW9VDIdoaV3u1m
    Tb1PzsD4XMCTvXIR29oixiOFjsUMqGUN7Q8354Nk3abes6y9En/3IEjywTbPNr9+9W96d5TvzA8PnaZa97qVWK23nsTjNAA6Isr+baYi/4+mHN8C
    Xm7maBSBtQnz6XE05oLass1+lAvw62KAZkLQoJ22Te1KXQc68xXZaizlNPXgVMRYtxLrOjtwrNOtqBejqWDzDqxXHfAy9m41dLUVKlh5IxVq2k7N
    OuC3EjdLH4BvTs+X/T43vIPRVHi9eiFdRwdyDdsN1wo/zwa9263fTq+fiB2BI7Fcw3bj1lyIrCvrU4lVWTcR98byRIO24cbeSIV82SxqYF2eieuN
    l2M58oXGi/04E/Fls2odMMaYQCBA1DGsqcFZNS7c3cqFu1u9wvK8btQxqCrWWrM6AjOqyrPRPGFR8rY1X6+HA8sYVyIwAyuv10VkzFpLSAyn4kst
    +3r9VHyJkJiiZsdKDiQSiUlVnVJV3jrwiIhoy4GPyDK2FQ1MJRKJybIjJmvtkKoS35Ln7OEUgrbKCROCcvZwiviWfJH/Q1UP+cbHx68Wj1dvpNr5
    7GYXC9ngpvK+o63Ae0fSHNuTKR239vf3lw75ytQ6MTHRXSgUronIPoBsQbjy+3bGZqI8XApv6DnxM9E8A/ElXtv7mLagFsFPB4PBk319fQ9qHnRP
    TEx0u657EUi2WBIaCYVCb64GX/dTg9HR0TMicg7o2WTgU6o6NDg46O1Tgwq3R0YSqjrgOE5cVTfkYw8RMcaYGREZSyaTk/yfxz+9B7yPDQBPUgAA
    AABJRU5ErkJggg==
    """,
    """
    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
    """,
]


if __name__ == "__main__":
    if sys.platform == "win32":
        import ctypes
        # Without this the taskbar shows Python's icon
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ikemen_go_quick_launch")
        # Without this the window looks blurry on scaled displays
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass
    App().mainloop()
