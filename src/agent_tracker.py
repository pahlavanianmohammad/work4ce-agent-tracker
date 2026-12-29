"""
AgentTracker
============
A small Windows desktop companion for people who run several free-tier AI agents.
Free tiers usually pause an agent after a few hours; AgentTracker watches a folder of task
shortcuts, keeps one clock per agent account (5 hours by default, changeable per agent), and
reminds you the moment an agent can be continued.

Task files are named   Task name - Agent (Account)
    e.g.  Update website with the new portfolio - Claude (GenAcademy).url
and can be sorted into one folder per account with the "Organize" button.

The brainchild of Mohammad Pahlavanian  -  @pahlavanianmohammad
Python 3.8+ and the standard library only (tkinter).   Run:  python agent_tracker.py
"""

import base64
import calendar
import json
import math
import os
import re
import shutil
import socket
import struct
import sys
import time
import traceback
import wave
import webbrowser
from datetime import date

import tkinter as tk
import tkinter.font as tkfont
from tkinter import filedialog, messagebox

try:
    import winsound  # Windows only
except ImportError:
    winsound = None

# ---- about this app ---------------------------------------------------------------------------
APP_NAME = "AgentTracker"
APP_PARTS = ("Agent", "Tracker")                  # two-tone wordmark
TAGLINE = "Know the moment your agents are free again"
DESCRIPTION = ("AgentTracker keeps one clock per AI agent account and tells you the moment an "
               "agent can be continued. It watches a folder of task shortcuts on your PC, works "
               "fully offline and never phones home.")
VERSION = "2.0.0"
BIRTH_DATE = date(2026, 11, 7)
CREDIT_LEAD = "The brainchild of "
CREDIT_NAME = "Mohammad Pahlavanian"
CREDIT = CREDIT_LEAD + CREDIT_NAME
HANDLE = "@pahlavanianmohammad"
EMAIL = "pahlavanianmohammad@gmail.com"

# ---- settings -----------------------------------------------------------------------------------
DEFAULT_LIMIT_HOURS = 5        # the default limit window; each agent can have its own
SCAN_MINUTES = 10              # how often the task folder is scanned
TICK_SECONDS = 15              # how often countdowns and reminders are checked
SNOOZE_MINUTES = 15
MAX_IDEAS_SHOWN = 10
WIDGET_MIN_W = 190             # smallest size you can drag the widget to
WIDGET_MIN_H = 70

# Where the program itself lives (the script, or the .exe when packaged)...
SOURCE_DIR = os.path.dirname(sys.executable if getattr(sys, "frozen", False)
                             else os.path.abspath(__file__))
# ...and where it keeps YOUR data: a stable per-user folder that survives updates and moves.
DATA_DIR = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "AgentTracker")
DATA_FILE = os.path.join(DATA_DIR, "tracker_data.json")
PROFILE_FILE = os.path.join(DATA_DIR, "profile.json")      # first_run date, written once
LOG_FILE = os.path.join(DATA_DIR, "new_files.log")
ICON_FILE = os.path.join(DATA_DIR, "agent_tracker.ico")
ERROR_LOG = os.path.join(DATA_DIR, "error.log")
SOUND_FILE = os.path.join(DATA_DIR, "reminder.wav")    # put your own sound here
CHIME_FILE = os.path.join(DATA_DIR, "chime.wav")       # the built-in soft chime, made on first use
REMINDER_LOG = os.path.join(DATA_DIR, "reminders.log")   # when and why each reminder fired
STARTUP_LOG = os.path.join(DATA_DIR, "startup.log")     # when and how the app started
HOLD_DIR = "_removed"          # finished / deleted tasks wait here (inside the task folder)
RETENTION_DAYS = 30            # then the file goes to the Windows Recycle Bin
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
INSTANCE_PORT = 48721          # lets a second launch just open the dashboard of the running copy


def parse_name(filename):
    """'Do X - Claude (GenAcademy).url' -> ('Do X', 'Claude (GenAcademy)')."""
    stem = os.path.splitext(filename)[0].replace(" \u2013 ", " - ")
    if " - " not in stem:
        return None, None
    task, worker = stem.rsplit(" - ", 1)
    task, worker = task.strip(), worker.strip()
    if not task or not worker:
        return None, None
    return task, worker


def fmt(seconds):
    h, m = divmod(max(0, int(seconds)) // 60, 60)
    return "%dh %02dm" % (h, m)


IGNORED_FILES = ("desktop.ini", "thumbs.db")


def is_ignored_file(name):
    return name.startswith((".", "~")) or name.lower() in IGNORED_FILES


def safe_folder_name(name):
    """Account name -> a folder name Windows accepts (only odd characters are changed)."""
    cleaned = "".join("_" if ch in '<>:"/\\|?*' else ch for ch in name)
    return cleaned.strip(" .") or "account"


def write_icon(path):
    """Write the logo as an .ico file next to the script (taskbar, shortcuts)."""
    data = base64.b64decode(LOGO_ICO)
    try:
        with open(path, "rb") as f:
            if f.read() == data:
                return
    except OSError:
        pass
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)


def migrate_old_data():
    """Earlier versions kept their files next to the program: carry them over once."""
    for name in ("tracker_data.json", "new_files.log"):
        old, new = os.path.join(SOURCE_DIR, name), os.path.join(DATA_DIR, name)
        if os.path.exists(old) and not os.path.exists(new):
            try:
                os.makedirs(DATA_DIR, exist_ok=True)
                shutil.copy2(old, new)
            except OSError:
                pass


def log_error(text):
    try:
        os.makedirs(os.path.dirname(ERROR_LOG), exist_ok=True)
        with open(ERROR_LOG, "a", encoding="utf-8") as f:
            f.write("--- %s  v%s ---\n%s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), VERSION, text))
    except OSError:
        pass


def set_app_id():
    """Give this program its own Windows taskbar identity, so it is not grouped with
    (or shown with the icon of) other Python apps. Must run before the window exists."""
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("AgentTracker.Dashboard.1")
    except Exception:
        pass


# ===================================================================================
#  Theme: the design tokens of the app family (light / dark, one accent)
# ===================================================================================
PALETTES = {
    "light": dict(BG="#ffffff", BG_SOFT="#f6f8fa", BG_HOVER="#eef1f5",
                  FG="#1f2328", FG_MUTED="#59636e", FG_FAINT="#818b98",
                  BORDER="#d8dee4", BORDER_SOFT="#e8ecf0",
                  C_OK="#1a7f37", C_WARN="#9a6700", C_DANGER="#cf222e",
                  ACCENT="#bf5b1f", NAVY="#14213d"),
    "dark": dict(BG="#0d1117", BG_SOFT="#151b23", BG_HOVER="#1c232d",
                 FG="#e6edf3", FG_MUTED="#9198a1", FG_FAINT="#6e7681",
                 BORDER="#30363d", BORDER_SOFT="#232a33",
                 C_OK="#3fb950", C_WARN="#d29922", C_DANGER="#f85149",
                 ACCENT="#d9692b", NAVY="#f2f5fa"),
}
ACCENT_FG = "#ffffff"            # text on the accent colour

SCALE = 1.0                      # screen scaling: 1.0 = 100%, 1.5 = 150% ...


def P(n):
    """A size in pixels, scaled to the screen so the layout looks the same at 100%, 150%..."""
    return int(round(n * SCALE))


def enable_dpi_awareness():
    """Ask Windows NOT to stretch our window as a bitmap: that is what makes text look blurry."""
    try:
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


def set_scale(root):
    global SCALE
    try:
        SCALE = max(1.0, min(3.0, round(float(root.winfo_fpixels("1i")) / 96.0 * 4) / 4))
    except Exception:
        SCALE = 1.0


def hex_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def mix(c1, c2, a):
    """Colour c1 at opacity a over colour c2: what CSS rgba() would look like."""
    r1, g1, b1 = hex_rgb(c1)
    r2, g2, b2 = hex_rgb(c2)
    return "#%02x%02x%02x" % (round(r1 * a + r2 * (1 - a)), round(g1 * a + g2 * (1 - a)),
                              round(b1 * a + b2 * (1 - a)))


def apply_theme(name):
    """Set the colour constants for 'light' or 'dark' (the UI is rebuilt afterwards)."""
    palette = PALETTES[name]
    g = globals()
    g.update(palette)
    g["THEME"] = name
    g["ACCENT_SOFT"] = mix(palette["ACCENT"], palette["BG"], 0.10 if name == "light" else 0.14)
    g["ACCENT_HOVER"] = mix("#ffffff", palette["ACCENT"], 0.10)
    g["DANGER_SOFT"] = mix(palette["C_DANGER"], palette["BG"], 0.10)


apply_theme("light")


def system_theme():
    """'dark' or 'light' as set in Windows (Settings > Personalization > Colors)."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
            return "light" if winreg.QueryValueEx(key, "AppsUseLightTheme")[0] else "dark"
    except Exception:
        return "light"


def init_fonts(root):
    """System UI fonts only (no web fonts): the first one of each stack that exists."""
    global F_SANS, F_MONO, F_ROUND, FONT, FONT_B, FONT_S, FONT_SB, FONT_T, FONT_H
    global FONT_MONO, FONT_WORD, FONT_WORD_L, FONT_BIG
    try:
        have = {f.lower(): f for f in tkfont.families(root)}
    except Exception:
        have = {}

    def pick(candidates, default):
        for name in candidates:
            if name.lower() in have:
                return have[name.lower()]
        return default

    F_SANS = pick(["Segoe UI Variable Text", "Segoe UI", "Inter", "Roboto", "Helvetica Neue",
                   "Noto Sans", "Tahoma", "Arial"], "TkDefaultFont")
    F_MONO = pick(["Cascadia Code", "JetBrains Mono", "Consolas", "Menlo", "Courier New"],
                  "TkFixedFont")
    F_ROUND = pick(["SF Pro Rounded", "Nunito", "Varela Round"], F_SANS)
    FONT = (F_SANS, 10)
    FONT_B = (F_SANS, 10, "bold")
    FONT_S = (F_SANS, 9)
    FONT_SB = (F_SANS, 9, "bold")
    FONT_T = (F_SANS, 11, "bold")
    FONT_H = (F_SANS, 12, "bold")
    FONT_BIG = (F_SANS, 26, "bold")
    FONT_MONO = (F_MONO, 9)
    FONT_WORD = (F_ROUND, 17, "bold")
    FONT_WORD_L = (F_ROUND, 26, "bold")


F_SANS, F_MONO, F_ROUND = "Segoe UI", "Consolas", "Segoe UI"
FONT, FONT_B, FONT_S, FONT_SB = ("Segoe UI", 10), ("Segoe UI", 10, "bold"), ("Segoe UI", 9), ("Segoe UI", 9, "bold")
FONT_T, FONT_H, FONT_BIG = ("Segoe UI", 11, "bold"), ("Segoe UI", 12, "bold"), ("Segoe UI", 26, "bold")
FONT_MONO, FONT_WORD, FONT_WORD_L = ("Consolas", 9), ("Segoe UI", 17, "bold"), ("Segoe UI", 26, "bold")


# ===================================================================================
#  Small widget kit: rounded cards, buttons, pills, switches, entries, scrolling
#  (tkinter has no rounded corners, so the shapes are drawn on canvases)
# ===================================================================================
def surface_of(widget):
    try:
        return widget.cget("bg")
    except Exception:
        return BG


def rr_points(x1, y1, x2, y2, r):
    """Outline of a rounded rectangle, for create_polygon(..., smooth=True)."""
    return [x1 + r, y1, x1 + r, y1, x2 - r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y1 + r,
            x2, y2 - r, x2, y2 - r, x2, y2, x2 - r, y2, x2 - r, y2, x1 + r, y2, x1 + r, y2,
            x1, y2, x1, y2 - r, x1, y2 - r, x1, y1 + r, x1, y1 + r, x1, y1]


class Round(tk.Frame):
    """A frame with rounded corners and a 1px border. Put your widgets into .inner"""

    def __init__(self, parent, fill=None, border=None, radius=13, surface=None):
        self.surface = surface or surface_of(parent)
        super().__init__(parent, bg=self.surface)
        self.fill, self.border, self.radius = fill or BG, border or BORDER, P(radius)
        self.canvas = tk.Canvas(self, bg=self.surface, highlightthickness=0, bd=0, height=6)
        self.canvas.pack(fill="both", expand=True)
        self.inner = tk.Frame(self.canvas, bg=self.fill)
        self._win = self.canvas.create_window(1, 1, window=self.inner, anchor="nw")
        self.canvas.bind("<Configure>", self._on_canvas)
        self.inner.bind("<Configure>", self._on_inner)

    def _on_canvas(self, event):
        self.canvas.itemconfigure(self._win, width=max(event.width - 2, 1))
        self._draw(event.width, event.height)

    def _on_inner(self, event):
        height = self.inner.winfo_reqheight() + 2
        if int(float(self.canvas.cget("height"))) != height:
            self.canvas.configure(height=height)

    def _draw(self, width=None, height=None):
        width = width or self.canvas.winfo_width()
        height = height or self.canvas.winfo_height()
        self.canvas.delete("bg")
        self.canvas.create_polygon(rr_points(0.5, 0.5, width - 1.5, height - 1.5, self.radius),
                                   smooth=True, fill=self.fill, outline=self.border, width=1,
                                   tags="bg")
        self.canvas.tag_lower("bg")

    def recolor(self, fill=None, border=None):
        self.fill, self.border = fill or self.fill, border or self.border
        self.inner.configure(bg=self.fill)
        self._draw()


def short_time(seconds):
    """3 h 12 min -> '3h12', 45 min -> '45m' (small enough to sit inside a ring)."""
    minutes = max(0, int(seconds)) // 60
    hours, mins = divmod(minutes, 60)
    return "%dh%02d" % (hours, mins) if hours else "%dm" % mins


class Card(Round):
    """A Round with a soft shadow: two faint, slightly lower copies drawn underneath."""
    SHADOW = 3

    def _on_inner(self, event):
        height = self.inner.winfo_reqheight() + 2 + P(self.SHADOW)
        if int(float(self.canvas.cget("height"))) != height:
            self.canvas.configure(height=height)

    def _draw(self, width=None, height=None):
        width = width or self.canvas.winfo_width()
        height = height or self.canvas.winfo_height()
        drop = P(self.SHADOW)
        self.canvas.delete("bg")
        for lift, strength in ((drop, 0.05), (drop // 2, 0.07)):
            self.canvas.create_polygon(
                rr_points(1.5, 0.5 + lift, width - 2.5, height - 1.5 - drop + lift, self.radius),
                smooth=True, fill=mix("#000000", self.surface, strength), outline="", tags="bg")
        self.canvas.create_polygon(
            rr_points(0.5, 0.5, width - 1.5, height - 1.5 - drop, self.radius), smooth=True,
            fill=self.fill, outline=self.border, width=1, tags="bg")
        self.canvas.tag_lower("bg")


class Btn(tk.Canvas):
    """Rounded button. kind: normal | primary | ghost | selected"""

    def __init__(self, parent, text, command=None, kind="normal", font=None, padx=None,
                 pady=None, radius=None, fg=None, surface=None):
        self._font = tkfont.Font(root=parent, font=font or FONT_SB)
        padx = P(12) if padx is None else padx
        pady = P(6) if pady is None else pady
        radius = P(9) if radius is None else radius
        self._text, self._padx, self._pady = text, padx, pady
        w, h = self._size()
        super().__init__(parent, width=w, height=h, bg=surface or surface_of(parent),
                         highlightthickness=0, bd=0, cursor="hand2", takefocus=1)
        self._surface = surface or surface_of(parent)
        self._command, self._kind, self._radius, self._fg = command, kind, radius, fg
        self._hover = self._focus = self._disabled = False
        self.bind("<Enter>", lambda e: self._set("_hover", True))
        self.bind("<Leave>", lambda e: self._set("_hover", False))
        self.bind("<FocusIn>", lambda e: self._set("_focus", True))
        self.bind("<FocusOut>", lambda e: self._set("_focus", False))
        self.bind("<ButtonRelease-1>", self._release)
        self.bind("<Key-space>", lambda e: self.invoke())
        self.bind("<Return>", lambda e: self.invoke())
        self.bind("<Configure>", lambda e: self._draw())
        self._draw()

    def _size(self):
        return (self._font.measure(self._text) + 2 * self._padx + 2,
                self._font.metrics("linespace") + 2 * self._pady + 2)

    def _set(self, name, value):
        setattr(self, name, value)
        self._draw()

    def _release(self, event):
        if 0 <= event.x <= self.winfo_width() and 0 <= event.y <= self.winfo_height():
            self.invoke()

    def invoke(self):
        if not self._disabled and self._command:
            self._command()

    def configure(self, cnf=None, **kw):
        if "text" in kw:
            self._text = kw.pop("text")
            w, h = self._size()
            tk.Canvas.configure(self, width=w, height=h)
        if "state" in kw:
            self._disabled = kw.pop("state") == "disabled"
            tk.Canvas.configure(self, cursor="arrow" if self._disabled else "hand2")
        if cnf or kw:
            tk.Canvas.configure(self, cnf, **kw)
        self._draw()

    config = configure

    def _colors(self):
        kind = self._kind
        if kind == "primary":
            fill, border, fg, hover = ACCENT, ACCENT, ACCENT_FG, ACCENT_HOVER
        elif kind == "ghost":
            fill, border, fg, hover = self._surface, self._surface, FG_MUTED, BG_HOVER
        elif kind == "selected":
            fill, border, fg, hover = ACCENT_SOFT, ACCENT, ACCENT, ACCENT_SOFT
        else:
            fill, border, fg, hover = BG, BORDER, FG, BG_HOVER
        if self._fg:
            fg = self._fg
        if self._hover and not self._disabled:
            fill = hover
            if kind == "ghost" and not self._fg:
                fg = FG
        if self._disabled:
            fill, border, fg = (mix(c, self._surface, 0.45) for c in (fill, border, fg))
        return fill, border, fg

    def _draw(self):
        self.delete("all")
        w, h = max(self.winfo_width(), 4), max(self.winfo_height(), 4)
        fill, border, fg = self._colors()
        self.create_polygon(rr_points(1, 1, w - 2, h - 2, self._radius), smooth=True,
                            fill=fill, outline=border, width=1)
        if self._focus and not self._disabled:
            self.create_polygon(rr_points(2, 2, w - 3, h - 3, self._radius), smooth=True,
                                fill="", outline=ACCENT, width=2)
        self.create_text(w / 2, h / 2, text=self._text, font=self._font, fill=fg)


class Pill(tk.Canvas):
    """The small fully-round status chip with a coloured dot."""

    def __init__(self, parent, text="", dot=None, fill=None, surface=None):
        self._font = tkfont.Font(root=parent, font=FONT_SB)
        self._fill = fill or BG_SOFT
        super().__init__(parent, bg=surface or surface_of(parent), highlightthickness=0, bd=0)
        self.set(text, dot)

    def set(self, text, dot=None):
        self._text, self._dot = text, dot or FG_FAINT
        w = self._font.measure(text) + P(38)
        h = self._font.metrics("linespace") + P(10)
        tk.Canvas.configure(self, width=w, height=h)
        self.delete("all")
        base = self.cget("bg")
        tint = mix(self._dot, base, 0.16)
        self.create_polygon(rr_points(1, 1, w - 2, h - 2, h / 2), smooth=True, fill=tint,
                            outline=mix(self._dot, base, 0.30), width=1)
        self.create_oval(P(11), h / 2 - P(4), P(19), h / 2 + P(4), fill=self._dot,
                         outline=self._dot)
        self.create_text(P(26), h / 2, text=text, font=self._font, anchor="w",
                         fill=FG_MUTED if self._dot == FG_FAINT else self._dot)


class Switch(tk.Canvas):
    """A pill-shaped toggle; accent colour when on."""

    def __init__(self, parent, value=False, command=None, surface=None):
        super().__init__(parent, width=P(40), height=P(24), bg=surface or surface_of(parent),
                         highlightthickness=0, bd=0, cursor="hand2", takefocus=1)
        self.value, self._command, self._focus = bool(value), command, False
        self.bind("<ButtonRelease-1>", lambda e: self.toggle())
        self.bind("<Key-space>", lambda e: self.toggle())
        self.bind("<FocusIn>", lambda e: self._set_focus(True))
        self.bind("<FocusOut>", lambda e: self._set_focus(False))
        self._draw()

    def _set_focus(self, state):
        self._focus = state
        self._draw()

    def set(self, value):
        self.value = bool(value)
        self._draw()

    def toggle(self):
        self.value = not self.value
        self._draw()
        if self._command:
            self._command(self.value)

    def _draw(self):
        self.delete("all")
        k = SCALE
        self.create_polygon(rr_points(2 * k, 3 * k, 38 * k, 21 * k, 9 * k), smooth=True,
                            fill=ACCENT if self.value else BORDER, outline="")
        if self._focus:
            self.create_polygon(rr_points(2 * k, 3 * k, 38 * k, 21 * k, 9 * k), smooth=True,
                                fill="", outline=ACCENT, width=2)
        x = (29 if self.value else 11) * k
        self.create_oval(x - 7 * k, 5 * k, x + 7 * k, 19 * k, fill="#ffffff", outline="")


class RoundEntry(tk.Frame):
    """A text input with a 1px border, rounded corners and an accent focus ring."""

    def __init__(self, parent, width=22, surface=None, placeholder=""):
        surface = surface or surface_of(parent)
        super().__init__(parent, bg=surface)
        self._placeholder, self._showing = placeholder, False
        self._canvas = tk.Canvas(self, height=P(34), bg=surface, highlightthickness=0, bd=0)
        self._canvas.pack(fill="x")
        self.entry = tk.Entry(self._canvas, font=FONT, bg=BG, fg=FG, insertbackground=FG,
                              relief="flat", bd=0, highlightthickness=0, width=width,
                              selectbackground=ACCENT_SOFT, selectforeground=FG)
        self._win = self._canvas.create_window(P(11), P(17), window=self.entry, anchor="w")
        self._focus = False
        self._canvas.bind("<Configure>", self._on_resize)
        self._canvas.bind("<Button-1>", lambda e: self.entry.focus_set())
        self.entry.bind("<FocusIn>", lambda e: self._set_focus(True), add="+")
        self.entry.bind("<FocusOut>", lambda e: self._set_focus(False), add="+")
        self._show_placeholder()

    def _on_resize(self, event):
        self._canvas.itemconfigure(self._win, width=max(event.width - P(22), 20))
        self._draw(event.width)

    def _show_placeholder(self):
        if self._placeholder and not self._focus and not self.entry.get():
            self.entry.insert(0, self._placeholder)
            self.entry.configure(fg=FG_FAINT)
            self._showing = True

    def _hide_placeholder(self):
        if self._showing:
            self.entry.delete(0, "end")
            self.entry.configure(fg=FG)
            self._showing = False

    def _set_focus(self, state):
        self._focus = state
        if state:
            self._hide_placeholder()
        else:
            self._show_placeholder()
        self._draw()

    def _draw(self, width=None):
        width = width or self._canvas.winfo_width()
        self._canvas.delete("frame")
        self._canvas.create_polygon(rr_points(1, 1, width - 2, P(34) - 2, P(9)), smooth=True,
                                    fill=BG,
                                    outline=ACCENT if self._focus else BORDER,
                                    width=2 if self._focus else 1, tags="frame")
        self._canvas.tag_lower("frame")

    def get(self):
        return "" if self._showing else self.entry.get()

    def delete(self, *args):
        self.entry.delete(*args)
        self._showing = False
        self.entry.configure(fg=FG)
        self._show_placeholder()

    def insert(self, *args):
        self._hide_placeholder()
        self.entry.insert(*args)

    def focus_set(self):
        self.entry.focus_set()

    def bind(self, sequence=None, func=None, add=None):
        return self.entry.bind(sequence, func, add)


class SlimScroll(tk.Canvas):
    """A slim, quiet vertical scrollbar."""

    def __init__(self, parent, command, surface=None):
        super().__init__(parent, width=P(10), bg=surface or surface_of(parent),
                         highlightthickness=0, bd=0)
        self._command, self._first, self._last = command, 0.0, 1.0
        self._job, self._target = None, 0.0
        self.bind("<Configure>", lambda e: self._draw())
        self.bind("<ButtonPress-1>", self._drag)
        self.bind("<B1-Motion>", self._drag)

    def set(self, first, last):
        self._first, self._last = float(first), float(last)
        self._draw()

    def _draw(self):
        self.delete("all")
        if self._first <= 0.0 and self._last >= 1.0:
            return
        h = max(self.winfo_height(), 1)
        y1 = int(self._first * h)
        y2 = max(y1 + P(28), int(self._last * h))
        x = P(5)
        self.create_line(x, y1 + P(3), x, y2 - P(3), width=P(5), capstyle="round", fill=BORDER)

    def _drag(self, event):
        h = max(self.winfo_height(), 1)
        self._target = max(0.0, min(1.0, event.y / h - (self._last - self._first) / 2))
        if self._job is None:                  # at most one redraw per round: no lag build-up
            self._job = self.after(1, self._apply)

    def _apply(self):
        self._job = None
        self._command("moveto", self._target)


class ScrollArea(tk.Frame):
    """A vertically scrolling area (slim scrollbar, mouse wheel). Put widgets into .inner"""

    def __init__(self, parent, surface=None):
        surface = surface or surface_of(parent)
        super().__init__(parent, bg=surface)
        self.canvas = tk.Canvas(self, bg=surface, highlightthickness=0, bd=0,
                                yscrollincrement=P(28))
        self._pending, self._job = 0, None
        self.bar = SlimScroll(self, self.canvas.yview, surface=surface)
        self.canvas.configure(yscrollcommand=self.bar.set)
        self.bar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.inner = tk.Frame(self.canvas, bg=surface)
        self._win = self.canvas.create_window(0, 0, window=self.inner, anchor="nw")
        self.inner.bind("<Configure>",
                        lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>",
                         lambda e: self.canvas.itemconfigure(self._win, width=e.width))

    def scroll_by(self, steps):
        """Wheel notches are gathered and applied together, so fast scrolling never queues up
        a pile of slow redraws."""
        self._pending += steps
        if self._job is None:
            self._job = self.after(1, self._flush)

    def _flush(self):
        self._job = None
        steps, self._pending = self._pending, 0
        if steps:
            self.canvas.yview_scroll(steps * 2, "units")

    def fit(self, max_height):
        """Natural height of the content, but never taller than max_height."""
        self.inner.update_idletasks()
        self.canvas.configure(height=min(self.inner.winfo_reqheight(), max_height))


class Tooltip:
    """A small hover card."""

    def __init__(self, widget, text):
        self.widget, self.text, self.tip, self._job = widget, text, None, None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self._hide, add="+")

    def _schedule(self, event=None):
        self._hide()
        self._job = self.widget.after(450, self._show)

    def _show(self):
        text = self.text() if callable(self.text) else self.text
        self.tip = tk.Toplevel(self.widget)
        self.tip.overrideredirect(True)
        try:
            self.tip.attributes("-topmost", True)
        except Exception:
            pass
        frame = tk.Frame(self.tip, bg=BORDER)
        frame.pack()
        tk.Label(frame, text=text, font=FONT_S, bg=BG, fg=FG, justify="left", padx=P(11),
                 pady=P(7)).pack(padx=1, pady=1)
        self.tip.geometry("+%d+%d" % (self.widget.winfo_rootx(),
                                      self.widget.winfo_rooty() + self.widget.winfo_height() + 6))

    def _hide(self, event=None):
        if self._job:
            try:
                self.widget.after_cancel(self._job)
            except Exception:
                pass
            self._job = None
        if self.tip is not None:
            try:
                self.tip.destroy()
            except Exception:
                pass
            self.tip = None


def kbd(parent, text, surface=None):
    """A keyboard key cap."""
    return tk.Label(parent, text=text, font=FONT_MONO, fg=FG_MUTED, bg=BG_SOFT, padx=P(6),
                    highlightthickness=1, highlightbackground=BORDER, bd=0)


def wrap_px(font, text, max_px, max_lines):
    """Break text into lines no wider than max_px (words are kept whole); the last line ends
    with an ellipsis when there is more than max_lines of it."""
    lines, current = [], ""
    for word in text.split():
        trial = (current + " " + word).strip()
        if current and font.measure(trial) > max_px:
            lines.append(current)
            current = word
        else:
            current = trial
    if current:
        lines.append(current)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        last = lines[-1]
        while last and font.measure(last + "\u2026") > max_px:
            last = last[:-1]
        lines[-1] = last.rstrip() + "\u2026"
    return lines or [""]


def shorten(text, limit=46):
    return text if len(text) <= limit else text[:18] + "\u2026" + text[-(limit - 19):]



# ===================================================================================
#  The "signature" of the app family: usage counter, credit, install-as-app
# ===================================================================================
def add_months(d, n):
    year, month = divmod(d.month - 1 + n, 12)
    year, month = d.year + year, month + 1
    return date(year, month, min(d.day, calendar.monthrange(year, month)[1]))


def plural(n, word):
    return "%d %s%s" % (n, word, "" if n == 1 else "s")


def usage_summary(first, today):
    """-> (big text, small text, friendly line). Day 1 is the first day; after 30 days the
    big text switches to months / years and 'Day N' moves to the small text."""
    days = max((today - first).days, 0)
    n = days + 1
    big, small = "Day %d" % n, ""
    if n > 30:
        months = (today.year - first.year) * 12 + today.month - first.month
        if today.day < first.day:
            months -= 1
        months = max(months, 0)
        rest = (today - add_months(first, months)).days
        years, months = divmod(months, 12)
        parts = []
        if years:
            parts.append(plural(years, "year"))
            if months:
                parts.append(plural(months, "month"))
        elif months:
            parts.append(plural(months, "month"))
            if rest:
                parts.append(plural(rest, "day"))
        if parts:
            big, small = ", ".join(parts), "Day %d" % n
    if n == 1:
        line = "Your first day with %s, welcome!" % APP_NAME
    elif n <= 7:
        line = "Settling in nicely."
    elif n <= 30:
        line = "Good to have you around."
    elif n < 365:
        line = "Thanks for sticking around."
    else:
        line = "A whole year together. Thank you!"
    return big, small, line


def send_to_recycle_bin(path):
    """Move a file to the Windows Recycle Bin (it can still be recovered from there).
    Returns True only when the file is really gone from its place."""
    try:
        import subprocess
        script = ("Add-Type -AssemblyName Microsoft.VisualBasic;"
                  "[Microsoft.VisualBasic.FileIO.FileSystem]::DeleteFile($env:AT_PATH,"
                  "'OnlyErrorDialogs','SendToRecycleBin')")
        env = dict(os.environ, AT_PATH=path)
        flags = 0x08000000 if os.name == "nt" else 0               # CREATE_NO_WINDOW
        code = subprocess.call(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                                "-Command", script], env=env, timeout=90, creationflags=flags)
        return code == 0 and not os.path.exists(path)
    except Exception:
        return False


KNOWN_AGENTS = ("Claude", "ChatGPT", "Gemini", "Qwen", "DeepSeek", "Grok", "Copilot", "Perplexity",
                "Mistral", "Kimi", "Manus", "Llama", "Meta AI", "Poe", "Cursor", "Replit", "Lovable",
                "NotebookLM", "Genspark", "GLM", "Doubao", "Ernie", "Bolt", "v0")


def suggest_name(filename, known=()):
    """For a file NOT named 'Task - Agent (Account)': guess the task and 'Agent (Account)' from
    a trailing '(account)' plus a known agent name at the start, the end or inside the rest.
    Example: 'QwenWork Review Research (thomas).lnk' -> ('Work Review Research', 'Qwen (thomas)').
    Returns None when nothing can be guessed."""
    stem = os.path.splitext(filename)[0].strip()
    m = re.match(r"^(.*?)\s*\(([^()]+)\)\s*$", stem)
    if not m:
        return None
    rest, account = m.group(1).strip(), m.group(2).strip()
    if not rest or not account:
        return None
    names = sorted(set(KNOWN_AGENTS) | set(known), key=len, reverse=True)
    low = rest.lower()
    for where in ("start", "end", "inside"):
        for name in names:
            n = name.lower()
            if where == "start" and low.startswith(n):
                task = rest[len(name):]
            elif where == "end" and low.endswith(n):
                task = rest[:-len(name)]
            elif where == "inside" and re.search(r"(?<![a-z0-9])" + re.escape(n) + r"(?![a-z0-9])", low):
                i = low.index(n)
                task = rest[:i] + " " + rest[i + len(name):]
            else:
                continue
            task = " ".join(task.strip(" -:_").split())
            return (task or name), "%s (%s)" % (name, account)
    return None


def numbered_list(items):
    """['a', 'b'] -> '1. a' + newline + '2. b'  (ready to paste)."""
    return "\n".join("%d. %s" % (n, text.strip()) for n, text in enumerate(items, 1))


def append_log(path, text):
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(text + "\n")
    except OSError:
        pass


def five_words(text, limit=5):
    """The first five words of a note, then '...' (the whole note shows on hover)."""
    words = text.split()
    return text.strip() if len(words) <= limit else " ".join(words[:limit]) + "..."


def make_chime(path):
    """A soft two-note chime made from scratch (no audio file needed): gentle bell-like tones
    that fade out, instead of harsh beeps."""
    rate, length = 22050, 1.7
    notes = [(659.25, 0.00), (880.00, 0.24)]               # E5, then A5
    frames = bytearray()
    for i in range(int(rate * length)):
        t = i / rate
        value = 0.0
        for freq, start in notes:
            if t >= start:
                d = t - start
                env = math.exp(-3.0 * d) * min(1.0, d / 0.012)
                value += env * (math.sin(2 * math.pi * freq * d)
                                + 0.22 * math.sin(2 * math.pi * freq * 2 * d) * math.exp(-2.5 * d))
        frames += struct.pack("<h", int(max(-1.0, min(1.0, value * 0.32)) * 32767))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with wave.open(path, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(rate)
        f.writeframes(bytes(frames))


def play_reminder_sound():
    """Play reminder.wav from the data folder if it exists, else the soft chime. Does not
    block the window. Returns False when nothing could be played."""
    if winsound is None:
        return False
    try:
        path = SOUND_FILE
        if not os.path.exists(path):
            path = CHIME_FILE
            if not os.path.exists(path):
                make_chime(path)
        winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
        return True
    except Exception:
        return False


def format_born(d):
    return "%d %s %d" % (d.day, d.strftime("%B"), d.year)


def load_first_run():
    """The date of the very first launch. Written once to profile.json, never changed."""
    try:
        with open(PROFILE_FILE, "r", encoding="utf-8") as f:
            return date.fromisoformat(json.load(f)["first_run"])
    except (OSError, ValueError, KeyError, TypeError):
        pass
    first = date.today()
    try:                                  # an older install: its data file shows how long ago
        created = date.fromtimestamp(os.path.getctime(DATA_FILE))
        if BIRTH_DATE <= created < first:
            first = created
    except (OSError, ValueError):
        pass
    try:
        os.makedirs(os.path.dirname(PROFILE_FILE), exist_ok=True)
        tmp = PROFILE_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"first_run": first.isoformat()}, f)
        os.replace(tmp, PROFILE_FILE)
    except OSError:
        pass
    return first


def cli_text():
    return "\n".join(["%s v%s" % (APP_NAME, VERSION), TAGLINE, "", CREDIT, HANDLE, EMAIL])


def special_folder(name, fallback):
    """The real Desktop / Start-menu folder (also when the Desktop lives in OneDrive)."""
    try:
        import subprocess
        out = subprocess.check_output(
            ["powershell", "-NoProfile", "-Command", "[Environment]::GetFolderPath('%s')" % name],
            universal_newlines=True, timeout=60).strip()
        if out and os.path.isdir(out):
            return out
    except Exception:
        pass
    return fallback


def make_shortcut(lnk_path, target, arguments, workdir, icon):
    import subprocess
    script = ("$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:AT_LNK);"
              "$s.TargetPath = $env:AT_TARGET; $s.Arguments = $env:AT_ARGS;"
              "$s.WorkingDirectory = $env:AT_WORKDIR; $s.IconLocation = $env:AT_ICON;"
              "$s.Description = 'AgentTracker'; $s.Save()")
    env = dict(os.environ, AT_LNK=lnk_path, AT_TARGET=target, AT_ARGS=arguments,
               AT_WORKDIR=workdir, AT_ICON=icon)
    subprocess.check_call(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                           "-Command", script], env=env)


def install_shortcuts():
    """'Install as app': Desktop + Start-menu shortcuts that start this program."""
    write_icon(ICON_FILE)
    if getattr(sys, "frozen", False):
        target, arguments, workdir, icon = sys.executable, "", SOURCE_DIR, sys.executable + ",0"
    else:
        folder, name = os.path.split(sys.executable)
        pythonw = os.path.join(folder, "pythonw.exe")
        script = os.path.abspath(__file__)
        target = pythonw if os.path.exists(pythonw) else sys.executable
        arguments, workdir, icon = '"%s"' % script, os.path.dirname(script), ICON_FILE
    home = os.path.expanduser("~")
    folders = [special_folder("Desktop", os.path.join(home, "Desktop")),
               special_folder("Programs", os.path.join(os.environ.get("APPDATA") or home,
                                                       "Microsoft", "Windows", "Start Menu", "Programs"))]
    for folder in folders:
        os.makedirs(folder, exist_ok=True)
        make_shortcut(os.path.join(folder, APP_NAME + ".lnk"), target, arguments, workdir, icon)
    return folders


# ------------------------------------------------------------------ start with Windows
STARTUP_LNK = APP_NAME + ".lnk"
_startup_dir = None


def startup_folder():
    """The folder Windows starts programs from at log-in (what Win+R, shell:startup opens)."""
    global _startup_dir
    if _startup_dir is None:
        home = os.path.expanduser("~")
        default = os.path.join(os.environ.get("APPDATA") or home, "Microsoft", "Windows",
                               "Start Menu", "Programs", "Startup")
        _startup_dir = default if os.path.isdir(default) else special_folder("Startup", default)
    return _startup_dir


def startup_shortcut_path():
    return os.path.join(startup_folder(), STARTUP_LNK)


def startup_target():
    """(program, arguments, working folder, icon) of the start-with-Windows shortcut. The
    --background flag makes a start with Windows open quietly: only the edge line."""
    if getattr(sys, "frozen", False):
        return sys.executable, "--background", SOURCE_DIR, sys.executable + ",0"
    pythonw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    script = os.path.abspath(__file__)
    target = pythonw if os.path.exists(pythonw) else sys.executable
    return target, '"%s" --background' % script, os.path.dirname(script), ICON_FILE


def startup_target_text():
    target, arguments, _, _ = startup_target()
    return "%s %s" % (target, arguments)


def autostart_enabled():
    return os.path.exists(startup_shortcut_path())


def approve_startup_item():
    """Windows lets people switch start-up items off in Task Manager and then remembers it.
    If it has such a note about our shortcut, switch it back on."""
    try:
        import winreg
        path = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\StartupFolder"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0,
                            winreg.KEY_SET_VALUE | winreg.KEY_QUERY_VALUE) as key:
            winreg.QueryValueEx(key, STARTUP_LNK)
            winreg.SetValueEx(key, STARTUP_LNK, 0, winreg.REG_BINARY, b"\x02" + b"\x00" * 11)
    except Exception:
        pass


def remove_legacy_run_entry():
    """Versions 1.1 to 1.5 used a hidden registry entry; the shortcut replaces it."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, "AgentTracker")
    except Exception:
        pass


def set_autostart(on):
    """Start with Windows = a shortcut in the Startup folder, where you can see it yourself."""
    path = startup_shortcut_path()
    if on:
        write_icon(ICON_FILE)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        target, arguments, workdir, icon = startup_target()
        make_shortcut(path, target, arguments, workdir, icon)
        approve_startup_item()
    elif os.path.exists(path):
        os.remove(path)
    remove_legacy_run_entry()


def claim_instance(message=b"show"):
    """First copy of the program -> (listening socket, False).
    Another copy is already running -> it is sent `message` and we return (None, True):
    b"show" opens its dashboard, b"ping" only checks that it is there.
    If the port is taken by something else we carry on without the guard: (None, False)."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(("127.0.0.1", INSTANCE_PORT))
        sock.listen(1)
        sock.setblocking(False)
        return sock, False
    except OSError:
        sock.close()
    try:
        conn = socket.create_connection(("127.0.0.1", INSTANCE_PORT), timeout=1.5)
        conn.settimeout(1.5)
        conn.sendall(message)
        reply = conn.recv(8)
        conn.close()
        return None, reply == b"ok"
    except OSError:
        return None, False

class App:
    def __init__(self, root, instance_sock=None):
        self.root = root
        self.instance_sock = instance_sock
        self.data = self.load()
        self.rows = {}
        self.rows_sig = None
        self.row_order = []
        self.expanded = set()          # accounts whose "more tasks" panel is open
        self.check_expanded = set()    # accounts whose checklist shows every note
        self.deleted_all = False       # show every deleted task, not just the newest six
        self.narrow = False
        self.sidebar_open = False
        self.ui_frames = []
        self.switches = {}
        self.wrap_labels = []
        self.about_win = None
        self._toast = None
        self.reminders = []             # reminder cards on screen: (window, height)
        self.last_reminder = {}         # agent -> when its last reminder fired
        set_scale(root)
        init_fonts(root)
        self.first_run_date = load_first_run()
        self.theme_name = self.resolve_theme()
        apply_theme(self.theme_name)

        root.title(APP_NAME)
        root.configure(bg=BG_SOFT)
        root.minsize(P(560), P(380))
        root.attributes("-topmost", bool(self.data["pinned"]))
        root.report_callback_exception = self.on_callback_error
        root.protocol("WM_DELETE_WINDOW", self.close_to_widget)
        self.set_icon()
        self.build_ui()
        self.apply_geometry()
        self.build_widget()
        self.bind_keys()
        root.bind("<Configure>", self.on_root_configure, add="+")
        root.bind_all("<MouseWheel>", self.on_wheel)
        root.after(200, self.startup)

    # ----------------------------------------------------------------- theme
    def resolve_theme(self):
        pref = self.data.get("theme", "auto")
        if pref == "auto":
            return system_theme()
        return pref if pref in PALETTES else "light"

    def apply_theme_now(self):
        name = self.resolve_theme()
        if name == self.theme_name:
            return
        self.theme_name = name
        apply_theme(name)
        self.rebuild_ui()
        self.restyle_widget()

    def set_theme_pref(self, pref):
        self.data["theme"] = pref
        self.save()
        self.theme_name = None            # force a rebuild so the selector shows the new choice
        self.apply_theme_now()

    def check_theme(self):
        """In Auto mode the app follows Windows when you switch between light and dark."""
        if self.data.get("theme", "auto") == "auto" and system_theme() != self.theme_name:
            self.apply_theme_now()

    def rebuild_ui(self):
        for frame in self.ui_frames:
            frame.destroy()
        self.ui_frames, self.rows, self.rows_sig = [], {}, None
        self.build_ui()
        self.refresh()

    def set_icon(self):
        """Our logo: an .ico file in the data folder (taskbar, title bars) plus small in-app copies."""
        hi = SCALE >= 1.4                     # sharper pictures on high-resolution screens
        self.logo_top = tk.PhotoImage(data=LOGO_PNG_TOP2 if hi else LOGO_PNG_TOP)
        self.logo_credit = tk.PhotoImage(data=LOGO_PNG_CREDIT2 if hi else LOGO_PNG_CREDIT)
        self.logo_small = tk.PhotoImage(data=LOGO_PNG_SMALL2 if hi else LOGO_PNG_SMALL)
        self.logo_about = tk.PhotoImage(data=LOGO_PNG_ABOUT2 if hi else LOGO_PNG_ABOUT)
        applied = False
        try:
            write_icon(ICON_FILE)
            self.root.iconbitmap(default=ICON_FILE)
            applied = True
        except Exception:
            pass
        if not applied:
            try:
                self.root.iconphoto(True, self.logo_top)
            except Exception:
                pass

    def bind_keys(self):
        root = self.root
        root.bind("<F5>", lambda e: self.scan_now())
        root.bind("<Control-o>", lambda e: self.scan_now())
        root.bind("<Control-n>", lambda e: self.idea_entry.focus_set())
        root.bind("<F1>", lambda e: self.open_about())
        root.bind("<Control-q>", lambda e: self.quit_app())
        root.bind("<F11>", self.toggle_maximize)

    # ------------------------------------------------------------ dashboard
    def build_ui(self):
        root = self.root
        root.configure(bg=BG_SOFT)

        # top bar: logo, two-tone wordmark, tagline | About
        top = tk.Frame(root, bg=BG, height=P(56))
        top.pack(fill="x")
        top.pack_propagate(False)
        line = tk.Frame(root, bg=BORDER, height=1)
        line.pack(fill="x")
        logo = tk.Label(top, image=self.logo_top, bg=BG, cursor="hand2")
        logo.pack(side="left", padx=(P(16), P(10)))
        logo.bind("<Button-1>", lambda e: self.open_about())
        Tooltip(logo, "%s v%s\n%s\n%s" % (APP_NAME, VERSION, CREDIT, HANDLE))
        word = tk.Frame(top, bg=BG)
        word.pack(side="left")
        tk.Label(word, text=APP_PARTS[0], font=FONT_WORD, fg=NAVY, bg=BG).pack(side="left")
        tk.Label(word, text=APP_PARTS[1], font=FONT_WORD, fg=ACCENT, bg=BG).pack(side="left")
        self.tagline = tk.Label(top, text=TAGLINE, font=FONT_S, fg=FG_FAINT, bg=BG)
        self.tagline.pack(side="left", padx=(P(14), P(0)))
        Btn(top, "Quit", self.quit_app, kind="ghost", fg=C_DANGER, surface=BG).pack(
            side="right", padx=(P(0), P(16)))
        self.about_btn = Btn(top, "About", self.open_about, kind="ghost", surface=BG)
        self.about_btn.pack(side="right", padx=(P(0), P(4)))
        self.menu_btn = Btn(top, "Menu", self.toggle_sidebar, kind="ghost", surface=BG)

        # footer hint line: counts on the left, shortcuts on the right
        foot_line = tk.Frame(root, bg=BORDER, height=1)
        foot_line.pack(side="bottom", fill="x")
        foot = tk.Frame(root, bg=BG, height=P(34))
        foot.pack(side="bottom", fill="x")
        foot.pack_propagate(False)
        self.counts_lbl = tk.Label(foot, text="", font=FONT_S, fg=FG_FAINT, bg=BG)
        self.counts_lbl.pack(side="left", padx=P(16))
        keys = tk.Frame(foot, bg=BG)
        keys.pack(side="right", padx=P(16))
        for key, what in (("F5", "scan & organize"), ("Ctrl+N", "new idea"),
                          ("F1", "about"), ("F11", "full screen"), ("Ctrl+Q", "quit")):
            kbd(keys, key).pack(side="left", padx=(P(10), P(4)))
            tk.Label(keys, text=what, font=FONT_S, fg=FG_FAINT, bg=BG).pack(side="left")

        # everything else scrolls
        self.scroll = ScrollArea(root, surface=BG_SOFT)
        self.scroll.pack(fill="both", expand=True)
        self.content = self.scroll.inner
        self.sidebar = tk.Frame(self.content, bg=BG_SOFT)
        self.main = Card(self.content, fill=BG, border=BORDER, radius=16, surface=BG_SOFT)
        self.main.canvas.bind("<Configure>", lambda e: self.update_wraps(e.width), add="+")
        self.switches, self.wrap_labels = {}, []
        self.build_sidebar(self.sidebar)
        self.build_main(self.main.inner)
        self.ui_frames = [top, line, foot_line, foot, self.scroll]
        self.layout_panels()

    def heading(self, parent, text):
        tk.Label(parent, text=text, font=FONT_SB, fg=FG_FAINT, bg=parent.cget("bg"),
                 anchor="w").pack(fill="x", padx=P(16), pady=(P(18), P(6)))

    def setting_row(self, parent, key, label, value, command, hint=None):
        row = tk.Frame(parent, bg=BG_SOFT)
        row.pack(fill="x", padx=P(16), pady=P(5))
        switch = Switch(row, value, command, surface=BG_SOFT)
        switch.pack(side="left")
        text = tk.Frame(row, bg=BG_SOFT)
        text.pack(side="left", padx=(P(10), P(0)), fill="x", expand=True)
        title = tk.Label(text, text=label, font=FONT, fg=FG, bg=BG_SOFT, anchor="w",
                         justify="left", wraplength=P(250), cursor="hand2")
        title.pack(fill="x")
        title.bind("<Button-1>", lambda e: switch.toggle())
        if hint:
            tk.Label(text, text=hint, font=FONT_S, fg=FG_FAINT, bg=BG_SOFT, anchor="w",
                     justify="left", wraplength=P(250)).pack(fill="x")
        self.switches[key] = switch

    def build_sidebar(self, side):
        self.heading(side, "TASK FOLDER")
        self.folder_lbl = tk.Label(side, text="", font=FONT_MONO, fg=FG_MUTED, bg=BG_SOFT,
                                   anchor="w", justify="left", wraplength=P(300))
        self.folder_lbl.pack(fill="x", padx=P(16))
        row = tk.Frame(side, bg=BG_SOFT)
        row.pack(fill="x", padx=P(16), pady=(P(8), P(0)))
        Btn(row, "Change", self.change_folder).pack(side="left")
        Btn(row, "Scan & organize", self.scan_now, kind="primary").pack(side="left", padx=(P(6), 0))
        self.scan_lbl = tk.Label(side, text="", font=FONT_S, fg=FG_FAINT, bg=BG_SOFT, anchor="w")
        self.scan_lbl.pack(fill="x", padx=P(16), pady=(P(6), P(0)))

        self.heading(side, "ADD ACCOUNT")
        row = tk.Frame(side, bg=BG_SOFT)
        row.pack(fill="x", padx=P(16))
        self.account_entry = RoundEntry(row, surface=BG_SOFT)
        self.account_entry.pack(side="left", fill="x", expand=True)
        self.account_entry.bind("<Return>", lambda e: self.add_account())
        Btn(row, "Add", self.add_account, kind="primary").pack(side="left", padx=(P(8), P(0)))
        tk.Label(side, text="e.g.  Claude (GenAcademy)", font=FONT_S, fg=FG_FAINT, bg=BG_SOFT,
                 anchor="w").pack(fill="x", padx=P(16), pady=(P(4), P(0)))

        self.heading(side, "DEFAULT LIMIT")
        row = tk.Frame(side, bg=BG_SOFT)
        row.pack(fill="x", padx=P(16))
        tk.Label(row, text="For agents without their own", font=FONT, fg=FG, bg=BG_SOFT).pack(side="left")
        Btn(row, "+", lambda: self.step_default_limit(0.5), padx=P(10)).pack(side="right")
        self.limit_lbl = tk.Label(row, text="", font=FONT_B, fg=FG, bg=BG_SOFT, width=6)
        self.limit_lbl.pack(side="right")
        Btn(row, "\u2212", lambda: self.step_default_limit(-0.5), padx=P(10)).pack(side="right")
        tk.Label(side, text="Every agent can have its own limit: press the Limit button on its "
                 "card. You can even set one just for a single task.", font=FONT_S, fg=FG_FAINT,
                 bg=BG_SOFT, anchor="w", justify="left", wraplength=P(300)).pack(fill="x", padx=P(16),
                                                                             pady=(P(6), P(0)))

        self.heading(side, "SETTINGS")
        self.setting_row(side, "pinned", "Keep this window on top", self.data["pinned"],
                         self.set_pinned)
        self.setting_row(side, "widget_on", "Show the edge tab", self.data["widget_on"],
                         self.set_widget_pref,
                         "A thin line at the right edge of the screen. Move the mouse there and "
                         "the agent panel slides out.")
        self.setting_row(side, "widget_pinned", "Keep the panel open",
                         self.data.get("widget_pinned", False), self.set_widget_pinned)
        self.setting_row(side, "autostart", "Start with Windows", autostart_enabled(),
                         self.set_autostart_pref,
                         "A shortcut in your Startup folder (Win+R, then shell:startup).")
        self.setting_row(side, "sound_on", "Play a sound with reminders",
                         self.data.get("sound_on", True), self.set_sound_pref,
                         "A soft chime. To use your own sound, put a reminder.wav in the data folder.")
        Btn(side, "Play the sound", self.play_test_sound, kind="ghost", font=FONT_S, padx=P(8),
            pady=P(2), surface=BG_SOFT).pack(anchor="w", padx=P(54))

        self.heading(side, "APPEARANCE")
        row = tk.Frame(side, bg=BG_SOFT)
        row.pack(fill="x", padx=P(16))
        current = self.data.get("theme", "auto")
        for pref, label in (("auto", "Auto"), ("light", "Light"), ("dark", "Dark")):
            Btn(row, label, lambda p=pref: self.set_theme_pref(p),
                kind="selected" if current == pref else "normal").pack(side="left", padx=(P(0), P(6)))
        tk.Label(side, text="Private and offline. Nothing leaves this PC.", font=FONT_S,
                 fg=FG_FAINT, bg=BG_SOFT, anchor="w").pack(fill="x", padx=P(16), pady=(P(14), P(0)))

        # credit block
        big, small, line = usage_summary(self.first_run_date, date.today())
        card = Round(side, fill=BG, border=BORDER, radius=13, surface=BG_SOFT)
        card.pack(fill="x", padx=P(16), pady=(P(18), P(18)))
        row = tk.Frame(card.inner, bg=BG)
        row.pack(fill="x", padx=P(12), pady=P(10))
        tk.Label(row, image=self.logo_credit, bg=BG).pack(side="left", padx=(P(0), P(10)))
        col = tk.Frame(row, bg=BG)
        col.pack(side="left", fill="x", expand=True)
        tk.Label(col, text="%s v%s \u00b7 %s" % (APP_NAME, VERSION, big), font=FONT_SB, fg=FG,
                 bg=BG, anchor="w").pack(fill="x")
        tk.Label(col, text=CREDIT, font=FONT_S, fg=FG_MUTED, bg=BG, anchor="w").pack(fill="x")
        tk.Label(col, text=HANDLE, font=FONT_S, fg=ACCENT, bg=BG, anchor="w").pack(fill="x")
        for part in (card.inner, row, col) + tuple(row.winfo_children()) + tuple(col.winfo_children()):
            part.bind("<Button-1>", lambda e: self.open_about())
            part.configure(cursor="hand2")

    def build_main(self, inner):
        head = tk.Frame(inner, bg=BG)
        head.pack(fill="x", padx=P(18), pady=(P(16), P(8)))
        tk.Label(head, text="Agents", font=FONT_H, fg=FG, bg=BG).pack(side="left")
        tiles = tk.Frame(inner, bg=BG)
        tiles.pack(fill="x", padx=P(18), pady=(P(0), P(10)))
        self.tile_values = {}
        for col, (key, caption) in enumerate((("free", "Free now"), ("busy", "Working"),
                                              ("next", "Next free in"))):
            tiles.grid_columnconfigure(col, weight=1, uniform="tiles")
            tile = Card(tiles, fill=BG_SOFT, border=BORDER_SOFT, radius=13, surface=BG)
            tile.grid(row=0, column=col, sticky="nsew",
                      padx=(P(0) if col == 0 else P(5), P(0) if col == 2 else P(5)))
            value = tk.Label(tile.inner, text="0", font=(FONT[0], 20, "bold"), fg=FG_FAINT,
                             bg=BG_SOFT, anchor="w")
            value.pack(fill="x", padx=P(14), pady=(P(10), P(0)))
            tk.Label(tile.inner, text=caption, font=FONT_S, fg=FG_MUTED, bg=BG_SOFT,
                     anchor="w").pack(fill="x", padx=P(14), pady=(P(0), P(10)))
            self.tile_values[key] = value
        self.banner = Round(inner, fill=BG_SOFT, border=BORDER_SOFT, radius=13, surface=BG)
        self.banner.pack(fill="x", padx=P(18))
        self.banner_lbl = tk.Label(self.banner.inner, text="", font=FONT_B, fg=FG_MUTED,
                                   bg=BG_SOFT, anchor="w", justify="left", wraplength=P(500))
        self.banner_lbl.pack(fill="x", padx=P(14), pady=P(10))
        self.wrap_labels.append(self.banner_lbl)
        self.cards_frame = tk.Frame(inner, bg=BG)
        self.cards_frame.pack(fill="x", padx=P(18), pady=(P(8), P(0)))
        self.warn_box = Round(inner, fill=DANGER_SOFT, border=DANGER_SOFT, radius=13, surface=BG)
        self._unnamed_sig = None
        self.warn_shown = False

        self.ideas_sep = tk.Frame(inner, bg=BORDER_SOFT, height=1)
        self.ideas_sep.pack(fill="x", padx=P(18), pady=(P(18), P(0)))
        tk.Label(inner, text="Ideas for when agents are free", font=FONT_H, fg=FG, bg=BG,
                 anchor="w").pack(fill="x", padx=P(18), pady=(P(14), P(4)))
        self.ideas_frame = tk.Frame(inner, bg=BG)
        self.ideas_frame.pack(fill="x", padx=P(18))
        row = tk.Frame(inner, bg=BG)
        row.pack(fill="x", padx=P(18), pady=(P(8), P(18)))
        self.idea_entry = RoundEntry(row, surface=BG)
        self.idea_entry.pack(side="left", fill="x", expand=True)
        self.idea_entry.bind("<Return>", lambda e: self.add_idea())
        Btn(row, "Add idea", self.add_idea, kind="primary", surface=BG).pack(side="left",
                                                                            padx=(P(8), P(0)))
        self.render_ideas()

        tk.Frame(inner, bg=BORDER_SOFT, height=1).pack(fill="x", padx=P(18))
        head = tk.Frame(inner, bg=BG)
        head.pack(fill="x", padx=P(18), pady=(P(14), P(4)))
        tk.Label(head, text="Deleted", font=FONT_H, fg=FG, bg=BG).pack(side="left")
        self.deleted_hint = tk.Label(head, text="", font=FONT_S, fg=FG_FAINT, bg=BG)
        self.deleted_hint.pack(side="left", padx=P(10))
        self.deleted_frame = tk.Frame(inner, bg=BG)
        self.deleted_frame.pack(fill="x", padx=P(18), pady=(P(0), P(18)))
        self._deleted_sig = None
        self.render_deleted()

    def layout_panels(self):
        side, main = self.sidebar, self.main
        side.grid_forget()
        main.grid_forget()
        if not self.narrow:                       # sidebar + main card side by side
            self.content.grid_columnconfigure(0, minsize=P(340), weight=0)
            self.content.grid_columnconfigure(1, weight=1)
            side.grid(row=0, column=0, sticky="nsew")
            main.grid(row=0, column=1, sticky="nsew", padx=(P(0), P(16)), pady=P(16))
            self.menu_btn.pack_forget()
            if not self.tagline.winfo_ismapped():
                self.tagline.pack(side="left", padx=(P(14), P(0)))
        else:                                     # narrow: the sidebar becomes a drop-down panel
            self.content.grid_columnconfigure(0, minsize=P(0), weight=1)
            self.content.grid_columnconfigure(1, minsize=P(0), weight=0)
            row = 0
            if self.sidebar_open:
                side.grid(row=0, column=0, sticky="nsew")
                row = 1
            main.grid(row=row, column=0, sticky="nsew", padx=P(16), pady=P(16))
            self.menu_btn.pack(side="right", padx=(P(0), P(8)))
            self.tagline.pack_forget()

    def toggle_sidebar(self):
        self.sidebar_open = not self.sidebar_open
        self.layout_panels()

    def on_root_configure(self, event):
        if event.widget is not self.root:
            return
        narrow = event.width < P(800)
        if narrow != self.narrow:
            self.narrow = narrow
            self.layout_panels()

    def update_wraps(self, width):
        wrap = max(240, width - 90)
        for label in self.wrap_labels:
            try:
                label.configure(wraplength=wrap)
            except Exception:
                pass
        for w in self.rows.values():
            for key in ("task", "note_lbl"):
                try:
                    w[key].configure(wraplength=max(P(160), wrap - P(100)))
                except Exception:
                    pass

    # --------------------------------------------------------- account cards
    def build_cards(self):
        for child in self.cards_frame.winfo_children():
            child.destroy()
        self.rows = {}
        for worker in self.ordered_accounts():
            card = Card(self.cards_frame, fill=BG_SOFT, border=BORDER_SOFT, radius=13, surface=BG)
            card.pack(fill="x", pady=P(5))
            box = card.inner
            head = tk.Frame(box, bg=BG_SOFT)
            head.pack(fill="x", padx=P(14), pady=(P(12), P(0)))
            bar = tk.Canvas(head, width=P(58), height=P(58), bg=BG_SOFT, highlightthickness=0, bd=0)
            bar.pack(side="left", padx=(P(0), P(12)))          # the progress ring
            bar.bind("<Configure>", lambda e, w=worker: self.redraw_bar(w))
            col = tk.Frame(head, bg=BG_SOFT)
            col.pack(side="left", fill="x", expand=True)
            top = tk.Frame(col, bg=BG_SOFT)
            top.pack(fill="x")
            tk.Label(top, text=worker, font=(FONT_T[0], FONT_T[1] + 1, "bold"), fg=FG,
                     bg=BG_SOFT).pack(side="left")
            pill = Pill(top, "", None, fill=BG, surface=BG_SOFT)
            pill.pack(side="right")
            toggle = Btn(top, "", lambda w=worker: self.toggle_expand(w), kind="ghost", fg=ACCENT,
                         padx=P(8), pady=P(2), font=FONT_S, surface=BG_SOFT)
            task = tk.Label(col, text=" ", font=FONT, fg=FG_MUTED, bg=BG_SOFT, anchor="w",
                            justify="left", wraplength=P(400))
            task.pack(fill="x", pady=(P(3), P(0)))
            task.bind("<Button-1>", lambda e, w=worker: self.open_task(w))
            note_lbl = tk.Label(col, text="", font=FONT_S, fg=ACCENT, bg=BG_SOFT, anchor="w",
                                justify="left", wraplength=P(400), cursor="hand2")
            note_lbl.bind("<Button-1>", lambda e, w=worker: self.open_current_notes(w))
            check = tk.Frame(box, bg=BG_SOFT)        # the checklist rows (packed when there are notes)
            add_row = tk.Frame(box, bg=BG_SOFT)
            add_row.pack(fill="x", padx=P(14), pady=(P(8), 0))
            entry = RoundEntry(add_row, surface=BG_SOFT, placeholder="Add a note...")
            entry.pack(side="left", fill="x", expand=True)
            entry.bind("<Return>", lambda e, w=worker: self.add_from_entry(w, "task"))
            Btn(add_row, "+ Agent", lambda w=worker: self.add_from_entry(w, "agent"), font=FONT_S,
                padx=P(9), pady=P(4), surface=BG_SOFT).pack(side="right")
            add_task = Btn(add_row, "+ Task", lambda w=worker: self.add_from_entry(w, "task"),
                           kind="primary", font=FONT_S, padx=P(9), pady=P(4), surface=BG_SOFT)
            add_task.pack(side="right", padx=(P(6), P(6)))
            btns = tk.Frame(box, bg=BG_SOFT)
            btns.pack(fill="x", padx=P(14), pady=(P(10), P(12)))
            limit = Btn(btns, "Limit 5 h", lambda w=worker: self.open_limit_dialog(w),
                        surface=BG_SOFT)
            limit.pack(side="left")
            Btn(btns, "\u2715", lambda w=worker: self.remove_account(w), kind="ghost",
                fg=C_DANGER, padx=P(8), surface=BG_SOFT).pack(side="right")
            done = Btn(btns, "Done", lambda w=worker: self.mark_done(w), kind="primary",
                       surface=BG_SOFT)
            done.pack(side="right", padx=(P(0), P(6)))
            restart = Btn(btns, "Restart 5h", lambda w=worker: self.restart_clock(w),
                          surface=BG_SOFT)
            restart.pack(side="right", padx=(P(0), P(6)))
            notes_btn = Btn(btns, "Notes", lambda w=worker: self.open_current_notes(w),
                            surface=BG_SOFT)
            notes_btn.pack(side="right", padx=(P(0), P(6)))
            panel = tk.Frame(box, bg=BG_SOFT)         # packed only while expanded
            self.rows[worker] = {"pill": pill, "task": task, "bar": bar, "note_lbl": note_lbl,
                                 "note_shown": False, "restart": restart, "done": done,
                                 "notes_btn": notes_btn, "limit": limit, "toggle": toggle,
                                 "toggle_shown": False, "panel": panel, "panel_sig": None,
                                 "ratio": 0, "color": FG_FAINT, "check": check, "card": card,
                                 "check_shown": False, "check_sig": None, "add_row": add_row,
                                 "entry": entry, "add_task": add_task}
        self.rows_sig = tuple(sorted(self.data["accounts"]))
        self.row_order = self.ordered_accounts()

    def redraw_bar(self, worker):
        """The progress ring: the coloured arc fills as the limit window runs out."""
        w = self.rows.get(worker)
        if not w:
            return
        ring = w["bar"]
        size, pad, thick = P(58), P(6), P(6)
        ring.delete("all")
        ring.create_oval(pad, pad, size - pad, size - pad, outline=BORDER, width=thick)
        if w["ratio"] > 0:
            extent = -359.9 * min(1.0, w["ratio"])
            ring.create_arc(pad, pad, size - pad, size - pad, start=90, extent=extent, style="arc",
                            outline=w["color"], width=thick)
        small = (FONT_S[0], FONT_S[1] - 1, "bold")
        ring.create_text(size / 2, size / 2, text=w.get("ring_text", ""), font=small,
                         fill=w["color"] if w["color"] != FG_FAINT else FG_MUTED)

    def refresh(self):
        if tuple(sorted(self.data["accounts"])) != self.rows_sig:
            self.build_cards()
        order = self.ordered_accounts()
        if order != self.row_order:                 # someone was restarted: re-sort, keep the cards
            self.repack_cards(order)

        free = []
        for worker, w in self.rows.items():
            st, left, cur = self.state(worker)
            hours = self.fmt_hours(self.limit_hours(worker))
            own_task = bool(cur and self.data["tasks"][cur].get("limit"))
            w["limit"].configure(text="Limit %s h%s" % (hours, " (this task)" if own_task else ""))
            w["restart"].configure(text="Restart %sh" % hours)
            if st == "idle":
                color, label, ratio = FG_FAINT, "Idle", 0
                w["task"].configure(text=" ", cursor="arrow")
                w["notes_btn"].configure(text="Notes", state="disabled")
                self.set_note_line(w, "")
                w["restart"].configure(state="disabled")
                w["done"].configure(state="disabled")
                free.append(worker)
            else:
                task = self.data["tasks"][cur]
                w["task"].configure(text=task["name"], cursor="hand2")
                notes = task.get("notes") or {}
                nxt = (notes.get("next") or "").strip()
                has_any = bool(nxt or (notes.get("last") or "").strip())
                w["notes_btn"].configure(text="Notes \u2022" if has_any else "Notes",
                                         state="normal")
                self.set_note_line(w, nxt)
                w["restart"].configure(state="normal")
                w["done"].configure(state="normal")
                if st == "working":
                    color, label = C_WARN, "%s left" % fmt(left)
                    ratio = 1 - left / self.limit_seconds(worker)
                else:
                    color, label, ratio = C_OK, "Free now", 1
                    free.append(worker)
            w["pill"].set(label, color)
            w["ring_text"] = ("free" if st == "ready" else "\u2013" if st == "idle"
                              else short_time(left))
            border = mix(C_OK, BORDER_SOFT, 0.55) if st == "ready" else BORDER_SOFT
            if w.get("border") != border:                    # a free agent's card glows softly
                w["border"] = border
                w["card"].recolor(border=border)
            w["ratio"], w["color"] = ratio, color
            self.redraw_bar(worker)
            self.update_panel(worker)
            self.update_checklist(worker)

        busy = [left for st, left, _ in (self.state(w) for w in self.rows) if st == "working"]
        self.tile_values["free"].configure(text=str(len(free)), fg=C_OK if free else FG_FAINT)
        self.tile_values["busy"].configure(text=str(len(busy)), fg=C_WARN if busy else FG_FAINT)
        self.tile_values["next"].configure(text=fmt(min(busy)) if busy else "\u2013",
                                           fg=FG if busy else FG_FAINT)

        idea = self.next_idea()
        if free and idea:
            self.banner.recolor(fill=ACCENT_SOFT, border=ACCENT)
            self.banner_lbl.configure(bg=ACCENT_SOFT, fg=FG, text="Free now: %s     \u2192     next idea: %s"
                                      % (", ".join(free), idea))
        elif free:
            self.banner.recolor(fill=BG_SOFT, border=BORDER_SOFT)
            self.banner_lbl.configure(bg=BG_SOFT, fg=C_OK, text="Free now: %s" % ", ".join(free))
        else:
            self.banner.recolor(fill=BG_SOFT, border=BORDER_SOFT)
            text = ("All agents are busy." if self.data["accounts"] else
                    "No accounts yet. Add one in the sidebar, or drop a task file in the folder.")
            self.banner_lbl.configure(bg=BG_SOFT, fg=FG_MUTED, text=text)

        self.folder_lbl.configure(text=shorten(self.data["folder"] or "(not set)", 40))
        if self.data["last_scan"]:
            self.scan_lbl.configure(text="Last scan " + time.strftime(
                "%H:%M", time.localtime(self.data["last_scan"])))
        self.limit_lbl.configure(text="%s h" % self.fmt_hours(self.default_limit()))

        open_tasks = sum(1 for t in self.data["tasks"].values() if t["account"] and not t["done"])
        self.counts_lbl.configure(text="%s  \u00b7  %s  \u00b7  %d free" % (
            plural(len(self.data["accounts"]), "account"), plural(open_tasks, "open task"),
            len(free)))

        self.render_unnamed()

        self.render_deleted()
        self.sync_switches()
        self.refresh_widget()

    def sync_switches(self):
        values = {"pinned": self.data["pinned"], "widget_on": self.data["widget_on"],
                  "widget_pinned": self.data.get("widget_pinned", False)}
        for key, value in values.items():
            if key in self.switches and self.switches[key].value != bool(value):
                self.switches[key].set(value)

    def set_note_line(self, w, text):
        text = text.replace("\n", " ").strip()
        if text:
            w["note_lbl"].configure(text="Next: " + (text if len(text) <= 110 else text[:108] + "\u2026"))
            if not w["note_shown"]:
                w["note_lbl"].pack(fill="x", pady=(P(3), P(0)))
                w["note_shown"] = True
        elif w["note_shown"]:
            w["note_lbl"].pack_forget()
            w["note_shown"] = False

    def update_panel(self, worker):
        """The expandable list of this account's other tasks."""
        w = self.rows[worker]
        others = self.other_tasks(worker)
        expanded = worker in self.expanded and bool(others)
        if others:
            arrow = "\u25be" if expanded else "\u25b8"
            w["toggle"].configure(text="%s %s" % (arrow, plural(len(others), "more task")))
            if not w["toggle_shown"]:
                w["toggle"].pack(side="left", padx=P(8))
                w["toggle_shown"] = True
        elif w["toggle_shown"]:
            w["toggle"].pack_forget()
            w["toggle_shown"] = False

        sig = (tuple(others), expanded, tuple(self.check_summary(f) for f in others))
        if sig == w["panel_sig"]:
            return
        w["panel_sig"] = sig
        panel = w["panel"]
        for child in panel.winfo_children():
            child.destroy()
        if not expanded:
            panel.pack_forget()
            return
        panel.pack(fill="x")
        tk.Frame(panel, bg=BORDER_SOFT, height=1).pack(fill="x")
        tk.Label(panel, text="Also assigned to %s. Pick the one to work on now:" % worker,
                 font=FONT_S, fg=FG_MUTED, bg=BG_SOFT, anchor="w").pack(fill="x", padx=P(14),
                                                                        pady=(P(10), P(2)))
        for fname in others:
            row = tk.Frame(panel, bg=BG_SOFT)
            row.pack(fill="x", padx=P(14), pady=P(3))
            label = tk.Label(row, text=self.data["tasks"][fname]["name"], font=FONT, fg=FG,
                             bg=BG_SOFT, anchor="w", justify="left", cursor="hand2",
                             wraplength=P(300))
            label.pack(side="left", fill="x", expand=True)
            label.bind("<Button-1>", lambda e, f=fname: self.open_file(f))
            Btn(row, "\u2715", lambda f=fname: self.delete_task_clicked(f), kind="ghost", fg=C_DANGER,
                font=FONT_S, padx=P(7), pady=P(3), surface=BG_SOFT).pack(side="right")
            Btn(row, "Make current", lambda f=fname, a=worker: self.set_current(a, f),
                font=FONT_S, padx=P(9), pady=P(3), surface=BG_SOFT).pack(side="right")
            Btn(row, "Notes", lambda f=fname: self.open_notes(f), font=FONT_S, padx=P(9), pady=P(3),
                surface=BG_SOFT).pack(side="right", padx=(P(0), P(6)))
            ticked, total = self.check_summary(fname)
            if total:
                tk.Label(row, text="\u2611 %d/%d" % (ticked, total), font=FONT_S, fg=FG_FAINT,
                         bg=BG_SOFT).pack(side="right", padx=(P(0), P(10)))
        tk.Frame(panel, bg=BG_SOFT, height=P(8)).pack()

    # ---------------------------------------------------------------- ideas
    def render_ideas(self):
        for child in self.ideas_frame.winfo_children():
            child.destroy()
        ideas = self.data["notes"]
        if not ideas:
            tk.Label(self.ideas_frame, text="Nothing here yet. Jot down what to run next.",
                     font=FONT, fg=FG_FAINT, bg=BG, anchor="w").pack(fill="x", pady=P(4))
        for i, idea in enumerate(ideas[:MAX_IDEAS_SHOWN]):
            row = tk.Frame(self.ideas_frame, bg=BG)
            row.pack(fill="x", pady=P(1))
            Btn(row, "\u2611" if idea["done"] else "\u2610", lambda i=i: self.toggle_idea(i),
                kind="ghost", padx=P(6), pady=P(2), surface=BG).pack(side="left")
            font = (FONT[0], FONT[1], "overstrike") if idea["done"] else FONT
            tk.Label(row, text=idea["text"], font=font, bg=BG, anchor="w", justify="left",
                     fg=FG_FAINT if idea["done"] else FG, wraplength=P(380)).pack(
                         side="left", fill="x", expand=True)
            Btn(row, "\u2715", lambda i=i: self.delete_idea(i), kind="ghost", padx=P(6), pady=P(2),
                surface=BG).pack(side="right")
            Btn(row, "\u25bc", lambda i=i: self.move_idea(i, 1), kind="ghost", padx=P(6), pady=P(2),
                surface=BG).pack(side="right")
            Btn(row, "\u25b2", lambda i=i: self.move_idea(i, -1), kind="ghost", padx=P(6), pady=P(2),
                surface=BG).pack(side="right")
        if len(ideas) > MAX_IDEAS_SHOWN:
            tk.Label(self.ideas_frame, text="+ %d more" % (len(ideas) - MAX_IDEAS_SHOWN),
                     font=FONT_S, fg=FG_FAINT, bg=BG, anchor="w").pack(fill="x")

    # --------------------------------------------------------------- limits
    def default_limit(self):
        try:
            return float(self.data.get("default_limit", DEFAULT_LIMIT_HOURS))
        except (TypeError, ValueError):
            return float(DEFAULT_LIMIT_HOURS)

    def limit_hours(self, worker):
        """Hours before this agent pauses. The current task's own limit wins, then the agent's
        own limit, then the default (5 hours)."""
        cur = self.current_task(worker)
        own = self.data["tasks"][cur].get("limit") if cur else None
        try:
            if own:
                return float(own)
            return float(self.data.get("limits", {}).get(worker, self.default_limit()))
        except (TypeError, ValueError):
            return self.default_limit()

    def limit_seconds(self, worker):
        return max(60, int(self.limit_hours(worker) * 3600))

    @staticmethod
    def fmt_hours(hours):
        return "%g" % hours

    def rearm(self, worker):
        """After a limit or task change: remind again at the NEW time if that time is still
        ahead. If it has already passed, stay quiet (the card already shows the agent as free),
        so changing a limit or a task never sets off a second reminder."""
        clock = self.data["clocks"].get(worker)
        if clock:
            clock["reminded"] = time.time() >= clock["started"] + self.limit_seconds(worker)

    def set_limit(self, worker, hours):
        """This agent's own limit. hours=None goes back to the default."""
        limits = self.data.setdefault("limits", {})
        if hours is None:
            limits.pop(worker, None)
        else:
            limits[worker] = round(max(0.5, min(72.0, float(hours))), 2)
        self.rearm(worker)
        self.save()
        self.refresh()

    def set_task_limit(self, fname, hours):
        """A limit for ONE task only. hours=None removes it."""
        task = self.data["tasks"].get(fname)
        if not task:
            return
        if hours is None:
            task.pop("limit", None)
        else:
            task["limit"] = round(max(0.5, min(72.0, float(hours))), 2)
        if task.get("account"):
            self.rearm(task["account"])
        self.save()
        self.refresh()

    def step_default_limit(self, delta):
        self.data["default_limit"] = max(0.5, min(72.0, self.default_limit() + delta))
        limits = self.data.setdefault("limits", {})
        for worker in self.data["clocks"]:
            if worker not in limits:
                self.rearm(worker)
        self.save()
        self.refresh()

    def open_limit_dialog(self, worker):
        cur = self.current_task(worker)
        task = self.data["tasks"].get(cur) if cur else None
        win, body, foot = self.make_dialog("Limit window", 440)
        tk.Label(body, text="LIMIT WINDOW FOR", font=FONT_SB, fg=FG_FAINT, bg=BG,
                 anchor="w").pack(fill="x", padx=P(22), pady=(P(18), P(0)))
        tk.Label(body, text=worker, font=FONT_H, fg=FG, bg=BG, anchor="w").pack(fill="x", padx=P(22))
        tk.Label(body, text="How many hours can this agent work before it pauses? Its reminder "
                 "uses this.", font=FONT_S, fg=FG_MUTED, bg=BG, anchor="w", justify="left",
                 wraplength=P(390)).pack(fill="x", padx=P(22), pady=(P(4), P(0)))
        state = {"hours": self.limit_hours(worker), "only_task": bool(task and task.get("limit"))}
        row = tk.Frame(body, bg=BG)
        row.pack(pady=(P(14), P(8)))
        value = tk.Label(row, text="", font=FONT_BIG, fg=ACCENT, bg=BG, width=7)

        def show():
            value.configure(text="%s h" % self.fmt_hours(state["hours"]))

        def step(delta):
            state["hours"] = max(0.5, min(72.0, state["hours"] + delta))
            show()

        def preset(hours):
            state["hours"] = float(hours)
            show()

        Btn(row, "\u2212", lambda: step(-0.5), padx=P(14)).pack(side="left")
        value.pack(side="left")
        Btn(row, "+", lambda: step(0.5), padx=P(14)).pack(side="left")
        for hours_row in ((2, 3, 4, 5, 6, 7), (8, 9, 10, 12, 18, 24)):
            chips = tk.Frame(body, bg=BG)
            chips.pack(pady=(P(0), P(6)))
            for hours in hours_row:
                Btn(chips, "%dh" % hours, lambda h=hours: preset(h), font=FONT_S, padx=P(9),
                    pady=P(3)).pack(side="left", padx=P(3))
        show()
        if task:
            tk.Frame(body, bg=BORDER_SOFT, height=1).pack(fill="x", padx=P(22), pady=(P(10), P(0)))
            line = tk.Frame(body, bg=BG)
            line.pack(fill="x", padx=P(22), pady=(P(10), P(0)))
            Switch(line, state["only_task"], lambda v: state.__setitem__("only_task", v),
                   surface=BG).pack(side="left")
            col = tk.Frame(line, bg=BG)
            col.pack(side="left", padx=(P(10), P(0)), fill="x", expand=True)
            tk.Label(col, text="Only for this task", font=FONT, fg=FG, bg=BG, anchor="w").pack(fill="x")
            tk.Label(col, text=task["name"], font=FONT_S, fg=FG_FAINT, bg=BG, anchor="w",
                     justify="left", wraplength=P(340)).pack(fill="x")
        tk.Frame(body, bg=BG, height=P(18)).pack()

        def save_and_close():
            hours = state["hours"]
            if task and state["only_task"]:
                self.set_task_limit(cur, hours)
            else:
                if task:
                    self.set_task_limit(cur, None)
                self.set_limit(worker, hours)
            self.toast("Limit saved: %s h%s" % (self.fmt_hours(hours),
                                                " for this task" if task and state["only_task"] else ""))
            win.destroy()

        def use_default():
            if task:
                self.set_task_limit(cur, None)
            self.set_limit(worker, None)
            self.toast("Using the default limit")
            win.destroy()

        Btn(foot, "Use default (%s h)" % self.fmt_hours(self.default_limit()), use_default,
            kind="ghost", surface=BG_SOFT).pack(side="left")
        Btn(foot, "Save", save_and_close, kind="primary", surface=BG_SOFT).pack(side="right")
        Btn(foot, "Cancel", win.destroy, surface=BG_SOFT).pack(side="right", padx=(P(0), P(8)))
        self.center_window(win)

    # ------------------------------------------------------------- settings
    def set_pinned(self, value):
        self.data["pinned"] = bool(value)
        self.root.attributes("-topmost", bool(value))
        self.save()

    def set_widget_pref(self, value):
        self.set_widget(bool(value))

    def set_widget_pinned(self, value):
        """Pinned = the panel stays open instead of hiding when the mouse leaves it."""
        self.data["widget_pinned"] = bool(value)
        self.save()
        self.refresh_widget()
        self.sync_switches()
        if value:
            self.show_panel()

    # --------------------------------------------------- toasts and dialogs
    def toast(self, text, ms=2600):
        """A small confirmation that fades away by itself (never a blocking alert)."""
        try:
            if self._toast is not None:
                self._toast.destroy()
        except Exception:
            pass
        win = tk.Toplevel(self.root)
        win.overrideredirect(True)
        key = "#010203"
        for attribute, value in (("-topmost", True), ("-transparentcolor", key)):
            try:
                win.attributes(attribute, value)       # the transparent corners are Windows-only
            except Exception:
                pass
        font = tkfont.Font(root=self.root, font=FONT_SB)
        w, h = font.measure(text) + P(44), font.metrics("linespace") + P(22)
        canvas = tk.Canvas(win, width=w, height=h, bg=key, highlightthickness=0, bd=0)
        canvas.pack()
        canvas.create_polygon(rr_points(1, 1, w - 2, h - 2, h / 2), smooth=True, fill=FG, outline=FG)
        canvas.create_text(w / 2, h / 2, text=text, font=font, fill=BG)
        try:
            if self.root.state() != "normal":
                raise ValueError("dashboard is hidden")
            x = self.root.winfo_rootx() + (self.root.winfo_width() - w) // 2
            y = self.root.winfo_rooty() + self.root.winfo_height() - h - 60
        except Exception:
            x = (win.winfo_screenwidth() - w) // 2
            y = win.winfo_screenheight() - h - 120
        win.geometry("+%d+%d" % (x, y))
        self._toast = win
        win.after(ms, lambda: self.close_toast(win))

    def close_toast(self, win):
        try:
            win.destroy()
        except Exception:
            pass
        if self._toast is win:
            self._toast = None

    def make_dialog(self, title, width, topmost=False):
        """A themed window: body on top, a tinted footer strip at the bottom."""
        win = tk.Toplevel(self.root)
        win.title(title)
        win.configure(bg=BG)
        win.resizable(False, False)
        strip = tk.Frame(win, bg=BG_SOFT)
        strip.pack(side="bottom", fill="x")
        tk.Frame(win, bg=BORDER, height=1).pack(side="bottom", fill="x")
        body = tk.Frame(win, bg=BG)
        body.pack(fill="both", expand=True)
        tk.Frame(body, bg=BG, width=P(width), height=1).pack()       # minimum width
        foot = tk.Frame(strip, bg=BG_SOFT)
        foot.pack(fill="x", padx=P(16), pady=P(12))
        win.bind("<Escape>", lambda e: win.destroy())
        return win, body, foot

    def center_window(self, win):
        win.update_idletasks()
        w, h = win.winfo_reqwidth(), win.winfo_reqheight()
        x = max(0, (win.winfo_screenwidth() - w) // 2)
        y = max(20, (win.winfo_screenheight() - h) // 3)
        win.geometry("+%d+%d" % (x, y))
        self.raise_window(win)

    def raise_window(self, win):
        """Bring a window in front of the others ONCE, without leaving it 'always on top':
        a new window (a pop-up, the notes, the About page) sits above the window it came from,
        and you can still click the windows underneath."""
        keep = bool(self.data.get("pinned"))
        try:
            win.attributes("-topmost", True)
            win.lift()
            win.focus_force()
            if not keep:
                win.after(300, lambda: self.release_topmost(win))
        except Exception:
            pass

    def release_topmost(self, win):
        try:
            win.attributes("-topmost", False)
        except Exception:
            pass

    def is_installed(self):
        here = os.path.normcase(SOURCE_DIR)
        return bool(self.data.get("installed")) or here.endswith(
            os.path.normcase(os.path.join("Programs", "AgentTracker")))

    def install_app(self, win):
        try:
            install_shortcuts()
        except Exception:
            self.toast("Could not create the shortcuts.")
            return
        self.data["installed"] = True
        self.save()
        win.destroy()
        self.toast("Installed. Shortcuts added to your Desktop and Start menu.")
        self.open_about()

    def open_about(self):
        if self.about_win is not None:
            try:
                self.about_win.deiconify()
                self.about_win.lift()
                self.about_win.focus_force()
                return
            except Exception:
                self.about_win = None
        win, body, foot = self.make_dialog("About %s" % APP_NAME, 560)
        self.about_win = win

        def on_destroy(event):
            if event.widget is win:
                self.about_win = None
                try:
                    self.about_btn.focus_set()
                except Exception:
                    pass

        win.bind("<Destroy>", on_destroy)
        area = ScrollArea(body, surface=BG)
        area.pack(fill="both", expand=True)
        box = area.inner
        tk.Label(box, image=self.logo_about, bg=BG).pack(pady=(P(10), P(0)))
        word = tk.Frame(box, bg=BG)
        word.pack()
        tk.Label(word, text=APP_PARTS[0], font=FONT_WORD_L, fg=NAVY, bg=BG).pack(side="left")
        tk.Label(word, text=APP_PARTS[1], font=FONT_WORD_L, fg=ACCENT, bg=BG).pack(side="left")
        credit = tk.Frame(box, bg=BG)
        credit.pack(pady=(P(4), P(0)))
        tk.Label(credit, text=CREDIT_LEAD, font=FONT, fg=FG_MUTED, bg=BG).pack(side="left")
        tk.Label(credit, text=CREDIT_NAME, font=FONT_B, fg=FG, bg=BG).pack(side="left")
        tk.Label(box, text=DESCRIPTION, font=FONT, fg=FG_MUTED, bg=BG, wraplength=P(460),
                 justify="center").pack(pady=(P(10), P(0)))

        big, small, line = usage_summary(self.first_run_date, date.today())
        card = Round(box, fill=ACCENT_SOFT, border=ACCENT, radius=16, surface=BG)
        card.pack(fill="x", padx=P(48), pady=(P(18), P(0)))
        tk.Label(card.inner, text="You have been using %s for" % APP_NAME, font=FONT,
                 fg=FG_MUTED, bg=ACCENT_SOFT).pack(pady=(P(14), P(0)))
        tk.Label(card.inner, text=big, font=FONT_BIG, fg=ACCENT, bg=ACCENT_SOFT).pack()
        if small:
            tk.Label(card.inner, text=small, font=FONT_S, fg=FG_MUTED, bg=ACCENT_SOFT).pack()
        tk.Label(card.inner, text=line, font=FONT_S, fg=FG_MUTED, bg=ACCENT_SOFT).pack(pady=(P(2), P(14)))

        facts = tk.Frame(box, bg=BG)
        facts.pack(pady=(P(18), P(0)))
        rows = [("Created by", CREDIT_NAME, None), ("Email", EMAIL, "mailto:" + EMAIL),
                ("Social", HANDLE, None), ("Born", format_born(BIRTH_DATE), None),
                ("Version", "v" + VERSION, None)]
        for r, (label, value, link) in enumerate(rows):
            tk.Label(facts, text=label, font=FONT, fg=FG_MUTED, bg=BG, anchor="w",
                     width=11).grid(row=r, column=0, sticky="w", pady=P(3))
            cell = tk.Label(facts, text=value, font=FONT_B, bg=BG, anchor="w",
                            fg=ACCENT if link else FG, cursor="hand2" if link else "arrow")
            cell.grid(row=r, column=1, sticky="w", padx=(P(10), P(0)), pady=P(3))
            if link:
                cell.bind("<Button-1>", lambda e, u=link: webbrowser.open(u))

        keys = tk.Frame(box, bg=BG)
        keys.pack(pady=(P(16), P(0)))
        for key, what in (("F5", "scan & organize"), ("F1", "about"),
                          ("F11", "full screen"), ("Ctrl+Q", "quit")):
            kbd(keys, key).pack(side="left", padx=(P(8), P(3)))
            tk.Label(keys, text=what, font=FONT_S, fg=FG_FAINT, bg=BG).pack(side="left")
        tk.Label(box, text="Private and offline. Nothing leaves this PC.", font=FONT_S,
                 fg=FG_FAINT, bg=BG).pack(pady=(P(10), P(18)))

        if self.is_installed():
            tk.Label(foot, text="\u2713 Installed", font=FONT_SB, fg=C_OK, bg=BG_SOFT).pack(side="left")
        Btn(foot, "Close", win.destroy, kind="primary", surface=BG_SOFT).pack(side="right")
        if not self.is_installed():
            Btn(foot, "Install", lambda: self.install_app(win), surface=BG_SOFT).pack(
                side="right", padx=(P(0), P(8)))
        area.fit(min(560, int(win.winfo_screenheight() * 0.9) - 90))
        self.center_window(win)

    def close_to_widget(self):
        """The X button closes the dashboard window: it leaves the screen and the taskbar, and
        the edge tab keeps watching. (Quit closes the program for good.)"""
        self.save_geometry()
        if self.data.get("widget_on"):
            self.root.withdraw()
        else:
            self.root.iconify()          # no edge tab to come back with: keep a taskbar button
        if not self.data.get("close_hint_seen"):
            self.data["close_hint_seen"] = True
            self.save()
            self.toast("Closed. %s keeps watching at the right edge of the screen. Quit closes "
                       "it for good." % APP_NAME, ms=7000)

    def on_callback_error(self, exc, val, tb):
        """Never crash silently: write the details to error.log and tell the user once."""
        log_error("".join(traceback.format_exception(exc, val, tb)))
        if not getattr(self, "_error_shown", False):
            self._error_shown = True
            try:
                self.toast("Something went wrong, but the app keeps running. Details: error.log",
                           ms=6000)
            except Exception:
                pass

    # -------------------------------------------------------------- reminders
    def notify(self, worker, task_name):
        """The 'agent is free' reminder: a sound and a small card in the bottom-right corner
        that says who is free and which task it has, then goes away by itself."""
        now = time.time()
        clock = self.data["clocks"].get(worker) or {}
        elapsed = (now - clock["started"]) / 3600.0 if clock.get("started") else 0.0
        stamp = time.strftime("%Y-%m-%d %H:%M:%S")
        facts = "elapsed %.1f h, limit %s h" % (elapsed, self.fmt_hours(self.limit_hours(worker)))
        if now - self.last_reminder.get(worker, 0) < 120:
            append_log(REMINDER_LOG, "%s  %s  SKIPPED (reminded under 2 minutes ago)  %s"
                       % (stamp, worker, facts))
            return                       # never remind about the same agent twice within 2 minutes
        self.last_reminder[worker] = now
        append_log(REMINDER_LOG, "%s  %s  reminder  %s" % (stamp, worker, facts))
        if self.data.get("sound_on", True):
            self.play_sound()
        cur = self.current_task(worker)
        task = self.data["tasks"].get(cur) if cur else None
        name = task_name or (task["name"] if task else "") or "No task is waiting for it"
        note = ""
        if task:
            note = ((task.get("notes") or {}).get("next") or "").strip()
        more = len(self.other_tasks(worker)) if task else 0
        self.show_reminder("%s is free" % worker, name, note, more)

    def show_reminder(self, title, task, note, more, ms=9000):
        """Draw the reminder card. Click it to open the dashboard; it closes by itself."""
        win = tk.Toplevel(self.root)
        win.overrideredirect(True)
        key = "#010203"
        for attribute, value in (("-topmost", True), ("-transparentcolor", key)):
            try:
                win.attributes(attribute, value)       # the rounded corners are Windows-only
            except Exception:
                pass
        win.configure(bg=key)
        f_title = tkfont.Font(root=self.root, font=FONT_B)
        f_text = tkfont.Font(root=self.root, font=FONT)
        f_small = tkfont.Font(root=self.root, font=FONT_S)
        width, pad, gap = P(400), P(16), P(12)
        logo = self.logo_credit
        text_x = pad + logo.width() + gap
        max_px = width - text_x - pad
        blocks = [(title, f_title, FG)]
        blocks += [(line, f_text, FG_MUTED) for line in wrap_px(f_text, task, max_px, 2)]
        if more:
            blocks.append(("+ %s waiting" % plural(more, "more task"), f_small, FG_FAINT))
        if note:
            blocks += [(line, f_small, ACCENT)
                       for line in wrap_px(f_small, "Next: " + note, max_px, 2)]
        text_h = sum(font.metrics("linespace") for _, font, _ in blocks) + P(2) * (len(blocks) - 1)
        height = 2 * pad + max(logo.height(), text_h)
        canvas = tk.Canvas(win, width=width, height=height, bg=key, highlightthickness=0, bd=0,
                           cursor="hand2")
        canvas.pack()
        canvas.create_polygon(rr_points(1, 1, width - 2, height - 2, P(14)), smooth=True,
                              fill=BG, outline=BORDER, width=1)
        canvas.create_image(pad, pad, image=logo, anchor="nw")
        y = pad
        for text, font, color in blocks:
            canvas.create_text(text_x, y, text=text, font=font, fill=color, anchor="nw")
            y += font.metrics("linespace") + P(2)
        sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
        stacked = sum(h + P(10) for _, h in self.reminders)        # several cards stack upwards
        win.geometry("+%d+%d" % (sw - width - P(20), sh - P(72) - height - stacked))
        entry = (win, height)
        self.reminders.append(entry)

        def close(event=None):
            try:
                win.destroy()
            except Exception:
                pass
            if entry in self.reminders:
                self.reminders.remove(entry)

        def open_app(event=None):
            self.show_main()
            close()

        canvas.bind("<Button-1>", open_app)
        win.after(ms, close)

    # ------------------------------------------------------------------ notes
    def open_notes(self, fname):
        """A themed window to write what happened last time and what to do next time."""
        task = self.data["tasks"].get(fname) if fname else None
        if task is None:
            return
        notes = self.get_notes(fname)
        win, body, foot = self.make_dialog("Notes", 560)
        tk.Label(body, text=task["name"], font=FONT_H, fg=FG, bg=BG, wraplength=P(510),
                 justify="left", anchor="w").pack(fill="x", padx=P(22), pady=(P(18), P(0)))
        tk.Label(body, text=task["account"] or "", font=FONT_S, fg=FG_MUTED, bg=BG,
                 anchor="w").pack(fill="x", padx=P(22))

        def box(title, text, height, editable=True):
            tk.Label(body, text=title, font=FONT_SB, fg=FG_FAINT, bg=BG, anchor="w").pack(
                fill="x", padx=P(22), pady=(P(14), P(4)))
            frame = tk.Frame(body, bg=BORDER)
            frame.pack(fill="x", padx=P(22))
            widget = tk.Text(frame, height=height, width=62, font=FONT, bd=0, relief="flat",
                             bg=BG if editable else BG_SOFT, fg=FG if editable else FG_MUTED,
                             insertbackground=FG, wrap="word", padx=P(9), pady=P(7),
                             highlightthickness=0, selectbackground=ACCENT_SOFT, selectforeground=FG)
            widget.pack(fill="x", padx=P(1), pady=P(1))
            widget.insert("1.0", text)
            if editable:
                widget.bind("<FocusIn>", lambda e: frame.configure(bg=ACCENT))
                widget.bind("<FocusOut>", lambda e: frame.configure(bg=BORDER))
            else:
                widget.configure(state="disabled")
            return widget

        last_box = box("LAST EXECUTION \u2013 what happened, where it stopped", notes["last"], 4)
        next_box = box("NEXT EXECUTION \u2013 what to do when it continues", notes["next"], 4)
        if notes["history"]:
            lines = ["%s   %s" % (time.strftime("%d %b %H:%M", time.localtime(ts)),
                                  txt.replace("\n", " ")) for ts, txt in reversed(notes["history"])]
            box("HISTORY (every 'last execution' note you saved)", "\n".join(lines), 4,
                editable=False)
        tk.Frame(body, bg=BG, height=P(16)).pack()

        def save_and_close():
            self.store_notes(fname, last_box.get("1.0", "end"), next_box.get("1.0", "end"))
            self.refresh()
            self.toast("Notes saved")
            win.destroy()

        def copy_next():
            if self.copy_text(next_box.get("1.0", "end")):
                copy_btn.configure(text="Copied \u2713")
                self.toast("Copied to the clipboard")

        copy_btn = Btn(foot, "Copy next note", copy_next, kind="ghost", surface=BG_SOFT)
        copy_btn.pack(side="left")
        Btn(foot, "Save", save_and_close, kind="primary", surface=BG_SOFT).pack(side="right")
        Btn(foot, "Cancel", win.destroy, surface=BG_SOFT).pack(side="right", padx=(P(0), P(8)))
        self.center_window(win)
        next_box.focus_set()

    # --------------------------------------------- edge tab + slide-out panel
    TAB_W, TAB_H = 5, 96

    def build_widget(self):
        """A thin line on the right edge of the screen (the tab) and a small panel that slides
        out of it when the mouse touches the edge."""
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        self.tab_y = int(self.data.get("tab_y") or max(P(40), (sh - P(self.TAB_H)) // 2))
        self.panel_open = False
        self.panel_x, self.panel_y = sw, self.tab_y
        self.panel_w, self.panel_h = P(240), P(120)
        self.panel_anim, self.panel_leave_at, self.panel_hold_until = None, None, 0.0

        tab = tk.Toplevel(self.root)
        tab.overrideredirect(True)                 # no title bar, no taskbar button
        tab.configure(bg=FG_FAINT)
        try:
            tab.attributes("-topmost", True)
        except tk.TclError:
            pass
        tab.geometry("%dx%d+%d+%d" % (P(self.TAB_W), P(self.TAB_H), sw - P(self.TAB_W), self.tab_y))
        tab.configure(cursor="hand2")
        tab.bind("<Button-1>", lambda e: self.show_main())      # click the line = open the dashboard
        self.tab = tab

        w = tk.Toplevel(self.root)
        w.overrideredirect(True)
        for attribute, value in (("-topmost", True), ("-alpha", 0.98)):
            try:
                w.attributes(attribute, value)
            except tk.TclError:
                pass
        w.configure(bg=BORDER)
        self.widget = w
        # The content lives on a canvas, so it can scroll if there are many agents.
        self.widget_canvas = tk.Canvas(w, bg=BG, highlightthickness=0, yscrollincrement=P(24))
        self.widget_canvas.pack(fill="both", expand=True, padx=P(1), pady=P(1))
        self.widget_body = tk.Frame(self.widget_canvas, bg=BG, padx=P(12), pady=P(8))
        self.widget_body_id = self.widget_canvas.create_window((0, 0), window=self.widget_body,
                                                               anchor="nw")
        self.widget_body.bind("<Configure>", self.on_widget_content)
        self.widget_canvas.bind("<Configure>", self.on_widget_canvas)
        self.wbar = tk.Frame(w, bg=FG_FAINT, width=P(3))     # slim scroll indicator
        w.geometry("+%d+%d" % (sw, self.tab_y))
        w.withdraw()
        if not self.data["widget_on"]:
            tab.withdraw()

    def restyle_widget(self):
        """After a light/dark switch: recolour the tab and the panel, then redraw its rows."""
        self.widget.configure(bg=BORDER)
        self.widget_canvas.configure(bg=BG)
        self.widget_body.configure(bg=BG)
        self.wbar.configure(bg=FG_FAINT)
        self.refresh_widget()

    def update_tab(self, any_free):
        """The line glows green while at least one agent is free."""
        self.tab.configure(bg=C_OK if any_free else FG_FAINT)

    def on_widget_content(self, event=None):
        """The rows changed size: update the scroll area and (when open) the panel size."""
        body = self.widget_body
        width, height = body.winfo_reqwidth(), body.winfo_reqheight()
        room = self.widget.winfo_screenheight() - P(160)
        self.widget_canvas.configure(scrollregion=(0, 0, width, height), width=width,
                                     height=min(height, room))
        self.update_widget_scrollbar()
        if self.panel_open:
            self.fit_panel()

    def panel_target_x(self):
        return self.widget.winfo_screenwidth() - self.panel_w - P(8)

    def fit_panel(self, park=False):
        """Size the panel to its content and put it back next to the edge (park = just off-screen)."""
        w = self.widget
        w.update_idletasks()
        sw, sh = w.winfo_screenwidth(), w.winfo_screenheight()
        self.panel_w = self.widget_canvas.winfo_reqwidth() + 2
        self.panel_h = self.widget_canvas.winfo_reqheight() + 2
        self.panel_y = max(P(20), min(self.tab_y, sh - self.panel_h - P(60)))
        if park or not self.panel_open:
            x = sw
        elif self.panel_anim is not None:
            x = self.panel_x                      # in the middle of sliding: keep going
        else:
            x = self.panel_target_x()
        self.panel_x = x
        w.geometry("%dx%d+%d+%d" % (self.panel_w, self.panel_h, x, self.panel_y))

    def slide_to(self, x_end, done=None):
        """Move the panel sideways with an ease-out, about a third of a second."""
        if self.panel_anim is not None:
            try:
                self.root.after_cancel(self.panel_anim)
            except Exception:
                pass
            self.panel_anim = None
        x_start, started = self.panel_x, time.time()

        def step():
            t = min(1.0, (time.time() - started) / 0.34)
            eased = 1 - (1 - t) ** 3
            self.panel_x = int(x_start + (x_end - x_start) * eased)
            self.widget.geometry("+%d+%d" % (self.panel_x, self.panel_y))
            if t < 1.0:
                self.panel_anim = self.root.after(16, step)
            else:
                self.panel_anim = None
                if done:
                    done()

        step()

    def show_panel(self, hold_ms=0):
        """Slide the panel out of the right edge. hold_ms keeps it open that long, whatever the mouse does."""
        if not self.data.get("widget_on"):
            return
        self.panel_hold_until = max(self.panel_hold_until, time.time() + hold_ms / 1000.0)
        if self.panel_open:
            return
        self.panel_open = True
        self.refresh_widget()
        self.fit_panel(park=True)
        self.widget.deiconify()
        try:
            self.widget.attributes("-topmost", True)
        except Exception:
            pass
        self.widget.lift()
        self.slide_to(self.panel_target_x())

    def hide_panel(self):
        if not self.panel_open:
            return
        self.panel_open = False
        self.slide_to(self.widget.winfo_screenwidth(), done=self.finish_hide)

    def finish_hide(self):
        if not self.panel_open:
            self.widget.withdraw()

    def hide_panel_now(self):
        self.panel_open = False
        if self.panel_anim is not None:
            try:
                self.root.after_cancel(self.panel_anim)
            except Exception:
                pass
            self.panel_anim = None
        self.widget.withdraw()

    def edge_poll(self):
        """Watch the mouse: touch the right screen edge near the tab and the panel slides out;
        move away and it slides back (unless it is pinned open)."""
        try:
            if self.data.get("widget_on"):
                px, py = self.root.winfo_pointerxy()
                sw = self.root.winfo_screenwidth()
                zone = (px >= sw - P(3)
                        and self.tab_y - P(40) <= py <= self.tab_y + P(self.TAB_H) + P(40))
                if self.panel_open:
                    inside = (px >= self.panel_x - P(12)
                              and self.panel_y - P(12) <= py <= self.panel_y + self.panel_h + P(12))
                    keep = (inside or zone or self.data.get("widget_pinned")
                            or time.time() < self.panel_hold_until)
                    if keep:
                        self.panel_leave_at = None
                    elif self.panel_leave_at is None:
                        self.panel_leave_at = time.time()
                    elif time.time() - self.panel_leave_at > 0.7:
                        self.panel_leave_at = None
                        self.hide_panel()
                elif zone:
                    self.show_panel()
        except Exception:
            pass
        self.root.after(70, self.edge_poll)

    def sink_widget(self):
        """Called now and then: keep the tab and the panel above the screen edge."""
        for win in (self.tab, self.widget):
            try:
                win.attributes("-topmost", True)
            except Exception:
                pass

    def set_widget(self, on):
        self.data["widget_on"] = bool(on)
        self.save()
        if on:
            self.tab.deiconify()
            self.sink_widget()
        else:
            self.tab.withdraw()
            self.hide_panel_now()

    def toggle_widget_pin(self):
        self.set_widget_pinned(not self.data.get("widget_pinned"))

    def draw_mini_bar(self, canvas, ratio, color):      # kept for compatibility; not used any more
        pass

    def refresh_widget(self):
        body = self.widget_body
        for child in body.winfo_children():
            child.destroy()

        items = []
        for worker in self.data["accounts"]:
            st, left, _ = self.state(worker)
            key = (0 if st == "ready" else 1, -self.last_activity(worker))
            items.append((key, worker, st, left))
        items.sort(key=lambda it: it[0])
        free_count = sum(1 for it in items if it[2] != "working")

        head = tk.Frame(body, bg=BG)
        head.pack(fill="x")
        logo = tk.Label(head, image=self.logo_small, bg=BG)
        logo.pack(side="left")
        quitter = tk.Label(head, text="quit", font=(FONT_S[0], FONT_S[1], "underline"),
                           fg=C_DANGER, bg=BG, cursor="hand2")
        quitter.pack(side="right")
        quitter.bind("<Button-1>", lambda e: self.quit_app())
        opener = tk.Label(head, text="open", font=(FONT_S[0], FONT_S[1], "underline"), fg=ACCENT,
                          bg=BG, cursor="hand2")
        opener.pack(side="right", padx=(0, P(10)))
        opener.bind("<Button-1>", lambda e: self.show_main())
        pinned = bool(self.data.get("widget_pinned"))
        pin = tk.Label(head, text="pinned" if pinned else "pin", font=FONT_SB,
                       fg=ACCENT if pinned else FG_FAINT, bg=BG, cursor="hand2")
        pin.pack(side="right", padx=(0, P(10)))
        pin.bind("<Button-1>", lambda e: self.toggle_widget_pin())

        for _, worker, st, left in items:
            if st == "ready":
                color, text, text_fg = C_OK, "free", C_OK
            elif st == "idle":
                color, text, text_fg = FG_FAINT, "idle", FG_FAINT
            else:
                color, text, text_fg = C_WARN, fmt(left), FG_MUTED
            row = tk.Frame(body, bg=BG, cursor="hand2")
            row.pack(fill="x", pady=(P(7), 0))
            dot = tk.Label(row, text="\u25cf", font=FONT_S, fg=color, bg=BG)
            dot.pack(side="left")
            # the status is packed before the name, so a narrow panel cuts the name, not the time
            status = tk.Label(row, text=text, font=FONT_SB if st == "ready" else FONT_S,
                              fg=text_fg, bg=BG)
            status.pack(side="right")
            name = tk.Label(row, text=worker, font=FONT_SB if st != "working" else FONT_S,
                            fg=FG, bg=BG)
            name.pack(side="left", padx=(P(5), P(14)))
            for part in (row, dot, status, name):                 # click = open its current task
                part.configure(cursor="hand2")
                part.bind("<ButtonRelease-1>", lambda e, a=worker: self.widget_click(a))
        if not items:
            tk.Label(body, text="no accounts yet", font=FONT_S, fg=FG_FAINT, bg=BG).pack(
                anchor="w", pady=(P(7), 0))
        self.update_tab(free_count > 0)
        self.sync_switches()

    def on_wheel(self, event):
        """The mouse wheel scrolls whichever scrolling area the pointer is over."""
        widget = event.widget
        try:
            if widget.winfo_toplevel() is getattr(self, "widget", None):
                self.scroll_widget(event)
                return
        except Exception:
            return
        steps = -1 if event.delta > 0 else 1
        while widget is not None:
            if isinstance(widget, ScrollArea):
                widget.scroll_by(steps)
                return
            widget = getattr(widget, "master", None)

    # ------------------------------------------------- checklists (notes you can tick)
    CHECK_VISIBLE = 5

    def checklist(self, scope, key):
        """The checklist of one task ('task', task file) or of one agent ('agent', account)."""
        if scope == "task":
            task = self.data["tasks"].get(key)
            return task.setdefault("checklist", []) if task else []
        return self.data.setdefault("agent_notes", {}).setdefault(key, [])

    def check_summary(self, fname):
        items = (self.data["tasks"].get(fname) or {}).get("checklist") or []
        return sum(1 for i in items if i["done"]), len(items)

    def check_add(self, scope, key, text):
        text = text.strip()
        if not text or (scope == "task" and key not in self.data["tasks"]):
            return False
        items = self.checklist(scope, key)
        self.sort_notes(items)                          # gives old notes their numbers first
        items.append({"text": text, "done": False,
                      "seq": max((i["seq"] for i in items), default=-1) + 1})
        self.sort_notes(items)
        self.save()
        return True

    @staticmethod
    def sort_notes(items):
        """Ticked notes sink to the bottom, and every note keeps the place it was written in:
        un-ticking one puts it back where it was, so a copied list is always in your order."""
        for n, item in enumerate(items):
            item.setdefault("seq", n)
        items.sort(key=lambda i: (i["done"], i["seq"]))

    def check_toggle(self, scope, key, index):
        items = self.checklist(scope, key)
        if 0 <= index < len(items):
            self.sort_notes(items)
            items[index]["done"] = not items[index]["done"]
            self.sort_notes(items)
            self.save()
            self.refresh()

    def check_delete(self, scope, key, index):
        items = self.checklist(scope, key)
        if 0 <= index < len(items):
            del items[index]
            self.save()
            self.refresh()

    def add_from_entry(self, worker, scope):
        entry = self.rows[worker]["entry"]
        text = entry.get().strip()
        if not text:
            return
        cur = self.current_task(worker)
        if scope == "task" and not cur:
            scope = "agent"                              # no task yet: it belongs to the agent
        if self.check_add(scope, cur if scope == "task" else worker, text):
            entry.delete(0, "end")
            self.refresh()

    def toggle_check_expand(self, worker):
        if worker in self.check_expanded:
            self.check_expanded.discard(worker)
        else:
            self.check_expanded.add(worker)
        self.update_checklist(worker)

    def checklist_row(self, parent, scope, key, index, item):
        done = item["done"]
        row = tk.Frame(parent, bg=BG_SOFT)
        row.pack(fill="x", pady=P(1))
        Btn(row, "\u2611" if done else "\u2610", lambda: self.check_toggle(scope, key, index),
            kind="ghost", padx=P(5), pady=P(1), surface=BG_SOFT).pack(side="left")
        Btn(row, "\u2715", lambda: self.check_delete(scope, key, index), kind="ghost",
            fg=FG_FAINT, padx=P(5), pady=P(1), surface=BG_SOFT).pack(side="right")
        font = (FONT[0], FONT[1], "overstrike") if done else FONT
        label = tk.Label(row, text=five_words(item["text"]), font=font, bg=BG_SOFT, anchor="w",
                         fg=FG_FAINT if done else FG, cursor="hand2")
        label.pack(side="left", fill="x", expand=True)
        label.bind("<Button-1>", lambda e: self.check_toggle(scope, key, index))
        if len(item["text"].split()) > 5:
            Tooltip(label, item["text"])                 # hover to read the whole note

    def update_checklist(self, worker):
        """The notes of the current task and of the agent, as a checklist on the card."""
        w = self.rows[worker]
        cur = self.current_task(worker)
        task_items = self.checklist("task", cur) if cur else []
        agent_items = self.checklist("agent", worker)
        expanded = worker in self.check_expanded
        w["add_task"].configure(state="normal" if cur else "disabled")
        sig = (cur, tuple((i["text"], i["done"]) for i in task_items),
               tuple((i["text"], i["done"]) for i in agent_items), expanded)
        if sig == w["check_sig"]:
            return
        w["check_sig"] = sig
        box = w["check"]
        for child in box.winfo_children():
            child.destroy()
        groups = []
        if task_items:
            groups.append(("THIS TASK", "task", cur, task_items))
        if agent_items:
            groups.append(("THIS AGENT", "agent", worker, agent_items))
        total = sum(len(g[3]) for g in groups)
        limit = total if expanded else self.CHECK_VISIBLE
        shown = 0
        for title, scope, key, items in groups:
            if shown >= limit:
                break
            ticked = sum(1 for i in items if i["done"])
            head = tk.Frame(box, bg=BG_SOFT)
            head.pack(fill="x", pady=(P(6), 0))
            tk.Label(head, text="%s   %d/%d" % (title, ticked, len(items)), font=FONT_SB,
                     fg=FG_FAINT, bg=BG_SOFT, anchor="w").pack(side="left")
            Btn(head, "Copy", lambda s=scope, k=key: self.copy_checklist(s, k), kind="ghost",
                fg=ACCENT, font=FONT_S, padx=P(8), pady=P(2), surface=BG_SOFT).pack(side="right")
            for index, item in enumerate(items):
                if shown >= limit:
                    break
                self.checklist_row(box, scope, key, index, item)
                shown += 1
        if total > self.CHECK_VISIBLE:
            Btn(box, "Show less" if expanded else "Show all (%d)" % total,
                lambda: self.toggle_check_expand(worker), kind="ghost", fg=ACCENT, font=FONT_S,
                padx=P(6), pady=P(2), surface=BG_SOFT).pack(anchor="w", pady=(P(2), 0))
        if groups and not w["check_shown"]:
            box.pack(fill="x", padx=P(14), pady=(P(4), 0), before=w["add_row"])
            w["check_shown"] = True
        elif not groups and w["check_shown"]:
            box.pack_forget()
            w["check_shown"] = False

    # ------------------------------------------------------------------ sound
    def play_sound(self):
        """The reminder sound: your own reminder.wav if there is one, else a soft chime."""
        if not play_reminder_sound():
            try:
                self.root.bell()
            except Exception:
                pass

    def play_test_sound(self):
        self.play_sound()

    def set_sound_pref(self, value):
        self.data["sound_on"] = bool(value)
        self.save()

    # ====================================================== finished / deleted tasks
    CARRY = ("notes", "checklist", "limit", "blob")      # what travels with a task that moves

    def scan(self):
        found = self.list_files()
        if found is None:
            return
        tasks = self.data["tasks"]
        now = time.time()

        # A task whose file was put back where it was (for example moved out of the holding
        # folder by hand) is active again.
        for key, task in tasks.items():
            if task.get("deleted_at") and task.get("stash") and key in found:
                self.reactivate(task)

        vanished = [k for k in tasks if k not in found and not tasks[k].get("deleted_at")]
        new_keys = [k for k in sorted(found) if k not in tasks]

        # A file that only MOVED (same file name) keeps its notes. If it is still with the
        # same account (e.g. after "Organize") it keeps everything: timer, order, done.
        by_name = {}
        for k in vanished:
            by_name.setdefault(os.path.basename(k).lower(), []).append(k)
        carried, relocated, moved_away = {}, set(), set()
        for k in new_keys:
            olds = by_name.get(os.path.basename(k).lower())
            if not olds:
                continue
            old = olds.pop(0)
            folder_account, fname = found[k]
            worker, name = self.describe(folder_account, fname)
            if worker:
                worker = self.canonical(worker)
            if tasks[old]["account"] == worker:
                tasks[k] = tasks.pop(old)
                tasks[k]["name"] = name
                for acc, pick in list(self.data["current"].items()):
                    if pick == old:
                        self.data["current"][acc] = k
                relocated.add(k)
                vanished.remove(old)
            else:                                           # moved to another account's folder
                moved_away.add(old)
                carry = {f: tasks[old][f] for f in self.CARRY if f in tasks[old]}
                if carry:
                    carried[k] = carry

        for k in vanished:
            task = tasks[k]
            worker = task["account"]
            if worker and self.current_task(worker) == k:
                self.data["clocks"].pop(worker, None)
                self.data["current"].pop(worker, None)
            if k in moved_away or task.get("done"):
                del tasks[k]                                # moved elsewhere / already finished
            else:                                           # deleted behind our back: keep it
                task.update(done=True, deleted_at=now, reason="file deleted", stash=None, lost=True)

        for i, k in enumerate(new_keys):                    # genuinely new files
            if k in relocated:
                continue
            folder_account, fname = found[k]
            worker, name = self.describe(folder_account, fname)
            if worker:
                worker = self.canonical(worker)
            tasks[k] = {"account": worker, "name": name, "added": now + i * 0.001, "done": False}
            tasks[k].update(carried.get(k, {}))
            self.log_new(k)

        for k, task in tasks.items():                       # keep a small copy of every task file
            if k in found and not task.get("deleted_at"):
                self.remember_file(k)

        self.sync_clocks()
        self.data["last_scan"] = now
        self.save()

    def reactivate(self, task):
        task["done"] = False
        for field in ("deleted_at", "stash", "reason", "lost"):
            task.pop(field, None)

    def remember_file(self, key):
        """Keep a copy of the (tiny) shortcut file, so a task can be brought back even if its
        file is deleted by accident."""
        task = self.data["tasks"].get(key)
        if not task or "blob" in task:
            return
        try:
            path = self.path_of(key)
            if os.path.getsize(path) <= 65536:
                with open(path, "rb") as f:
                    task["blob"] = base64.b64encode(f.read()).decode("ascii")
        except OSError:
            pass

    def stash_file(self, key):
        """Move a task's file into the holding folder (made again if it is missing). Returns the
        name it has there, or None if the file is gone or could not be moved."""
        holding = os.path.join(self.data["folder"], HOLD_DIR)
        try:
            os.makedirs(holding, exist_ok=True)             # every time: it always really exists
            src = self.path_of(key)
            if not os.path.exists(src):
                return None
            name = os.path.basename(key)
            dst = os.path.join(holding, name)
            if os.path.exists(dst):
                stem, ext = os.path.splitext(name)
                dst = os.path.join(holding, "%s (%s)%s" % (stem, time.strftime("%Y%m%d-%H%M%S"), ext))
            shutil.move(src, dst)
            return os.path.basename(dst)
        except OSError:
            return None

    def remove_task(self, key, reason="done"):
        """Take a task off its agent: its file moves to the holding folder and it waits in the
        Deleted list (30 days) where it can be restored. Returns True if the file was moved."""
        tasks = self.data["tasks"]
        task = tasks.get(key)
        if not task or task.get("deleted_at"):
            return False
        worker = task.get("account")
        was_current = bool(worker) and self.current_task(worker) == key
        self.remember_file(key)
        stash = self.stash_file(key)
        task.update(done=True, deleted_at=time.time(), reason=reason, stash=stash)
        if worker:
            if self.data["current"].get(worker) == key:
                self.data["current"].pop(worker, None)
            if was_current:
                self.data["clocks"].pop(worker, None)       # its next task starts its own clock
            self.sync_clocks()
        self.save()
        self.refresh()
        return stash is not None

    def mark_done(self, worker):
        cur = self.current_task(worker)
        if cur:
            moved = self.remove_task(cur, "done")
            self.toast("Done. It waits in Deleted for %d days: restore it any time." % RETENTION_DAYS
                       if moved else "Done. (Its file could not be moved and stays in its folder.)")

    def delete_task_clicked(self, key):
        moved = self.remove_task(key, "deleted")
        self.toast("Moved to Deleted for %d days." % RETENTION_DAYS if moved
                   else "Removed. (Its file could not be moved and stays in its folder.)")

    def holding_path(self, task):
        return os.path.join(self.data["folder"], HOLD_DIR, task["stash"]) if task.get("stash") else None

    def restore_task(self, key):
        """Bring a deleted task back to its agent, with its notes and checklist. If its file in
        the holding folder is gone too, it is recreated from the copy kept in the app."""
        task = self.data["tasks"].get(key)
        if not task or not task.get("deleted_at"):
            return False
        dest = self.path_of(key)
        if not os.path.exists(dest):
            src = self.holding_path(task)
            try:
                os.makedirs(os.path.dirname(dest), exist_ok=True)   # the agent's folder, too
                if src and os.path.exists(src):
                    shutil.move(src, dest)
                elif task.get("blob") is not None:
                    with open(dest, "wb") as f:
                        f.write(base64.b64decode(task["blob"]))
                else:
                    return False
            except OSError:
                return False
        self.reactivate(task)
        if task.get("account"):
            self.canonical(task["account"])
        self.sync_clocks()
        self.save()
        self.refresh()
        return True

    def purge_task(self, key):
        """Send a deleted task's file to the Windows Recycle Bin and forget the task. If the
        Recycle Bin refuses, nothing is lost: the task stays in the list."""
        task = self.data["tasks"].get(key)
        if not task:
            return False
        path = self.holding_path(task)
        if path is None and not task.get("lost"):
            path = self.path_of(key)
        if path and os.path.exists(path) and not send_to_recycle_bin(path):
            return False
        del self.data["tasks"][key]
        self.save()
        return True

    def purge_deleted(self):
        """After RETENTION_DAYS the file goes to the Recycle Bin and the task is forgotten."""
        cutoff = time.time() - RETENTION_DAYS * 86400
        purged = 0
        for key, task in list(self.data["tasks"].items()):
            if task.get("deleted_at") and task["deleted_at"] <= cutoff and self.purge_task(key):
                purged += 1
        return purged

    def migrate_done_tasks(self):
        """Tasks finished with an older version still sit in their agent's folder: move them
        to the holding folder once, so the folders only hold active work."""
        moved = 0
        for key, task in list(self.data["tasks"].items()):
            if (task.get("done") and not task.get("deleted_at")
                    and task.get("account") in self.data["accounts"]):
                self.remember_file(key)
                task.update(stash=self.stash_file(key), deleted_at=time.time(), reason="done")
                moved += 1
        if moved:
            self.save()
        return moved

    def housekeeping(self):
        """Once at start and then hourly: move old finished tasks, empty the 30-day shelf."""
        now = time.time()
        if getattr(self, "_last_housekeeping", 0) and now - self._last_housekeeping < 3600:
            return
        self._last_housekeeping = now
        moved, purged = self.migrate_done_tasks(), self.purge_deleted()
        if moved:
            self.toast("%s finished task%s moved to Deleted. Restore any within %d days."
                       % (moved, "" if moved == 1 else "s", RETENTION_DAYS), ms=6000)
        if moved or purged:
            self.refresh()

    def deleted_items(self):
        items = [(k, t) for k, t in self.data["tasks"].items() if t.get("deleted_at")]
        return sorted(items, key=lambda it: -it[1]["deleted_at"])

    @staticmethod
    def age_text(deleted_at, now=None):
        days = int(((now or time.time()) - deleted_at) // 86400)
        return "today" if days <= 0 else "yesterday" if days == 1 else "%d days ago" % days

    @staticmethod
    def days_left(deleted_at, now=None):
        return max(0, RETENTION_DAYS - int(((now or time.time()) - deleted_at) // 86400))

    # ----------------------------------------------------------- the Deleted list
    def render_deleted(self):
        items = self.deleted_items()
        sig = (int(time.time() // 86400), self.deleted_all,
               tuple((k, t["deleted_at"], t.get("reason"), bool(t.get("lost"))) for k, t in items))
        if sig == self._deleted_sig:
            return
        self._deleted_sig = sig
        for child in self.deleted_frame.winfo_children():
            child.destroy()
        self.deleted_hint.configure(
            text=("%s  \u00b7  kept %d days, then sent to the Recycle Bin"
                  % (plural(len(items), "task"), RETENTION_DAYS)) if items else "")
        if not items:
            tk.Label(self.deleted_frame, text="Nothing here. Tasks you finish or delete wait here for "
                     "%d days, so you can bring them back." % RETENTION_DAYS, font=FONT, fg=FG_FAINT,
                     bg=BG, anchor="w", justify="left", wraplength=P(480)).pack(fill="x", pady=P(4))
            return
        for key, task in (items if self.deleted_all else items[:6]):
            card = Round(self.deleted_frame, fill=BG_SOFT, border=BORDER_SOFT, radius=13, surface=BG)
            card.pack(fill="x", pady=P(3))
            line = tk.Frame(card.inner, bg=BG_SOFT)
            line.pack(fill="x", padx=P(12), pady=P(8))
            Btn(line, "\u2715", lambda k=key: self.delete_now(k), kind="ghost", fg=C_DANGER,
                padx=P(8), pady=P(4), surface=BG_SOFT).pack(side="right")
            Btn(line, "Restore", lambda k=key: self.restore_clicked(k), kind="primary", font=FONT_S,
                padx=P(10), pady=P(4), surface=BG_SOFT).pack(side="right", padx=(P(6), P(6)))
            text = tk.Frame(line, bg=BG_SOFT)
            text.pack(side="left", fill="x", expand=True)
            tk.Label(text, text=five_words(task["name"], 8), font=FONT_B, fg=FG, bg=BG_SOFT,
                     anchor="w").pack(fill="x")
            reason = {"done": "done", "deleted": "deleted", "file deleted": "file deleted outside the app"}.get(
                task.get("reason"), "removed")
            facts = "%s  \u00b7  %s %s  \u00b7  %d days left" % (
                task.get("account") or "no agent", reason, self.age_text(task["deleted_at"]),
                self.days_left(task["deleted_at"]))
            if task.get("lost") and task.get("blob") is None:
                facts += "  \u00b7  no saved copy"
            tk.Label(text, text=facts, font=FONT_S, fg=FG_FAINT, bg=BG_SOFT, anchor="w").pack(fill="x")
        if len(items) > 6:
            Btn(self.deleted_frame, "Show less" if self.deleted_all else "Show all (%d)" % len(items),
                self.toggle_deleted_all, kind="ghost", fg=ACCENT, font=FONT_S, padx=P(6), pady=P(2),
                surface=BG).pack(anchor="w", pady=(P(4), 0))

    def toggle_deleted_all(self):
        self.deleted_all = not self.deleted_all
        self.render_deleted()

    def restore_clicked(self, key):
        task = self.data["tasks"].get(key) or {}
        if self.restore_task(key):
            self.toast("Restored. It is back with %s." % (task.get("account") or "its agent"))
        else:
            self.toast("Could not restore it: its file is gone and there is no saved copy.", ms=5000)

    def delete_now(self, key):
        task = self.data["tasks"].get(key)
        if not task:
            return
        if messagebox.askyesno("Delete task", "Send '%s' to the Recycle Bin now?\n\nYou can still "
                               "get the file back from the Recycle Bin." % task["name"],
                               parent=self.root):
            if self.purge_task(key):
                self.render_deleted()
                self.toast("Sent to the Recycle Bin.")
            else:
                self.toast("The Recycle Bin did not accept it, so it stays in the list.", ms=5000)

    # ------------------------------------------- order: most recently used on top
    def last_activity(self, worker):
        """When this agent's 5-hour clock was last started or restarted."""
        started = (self.data["clocks"].get(worker) or {}).get("started", 0)
        return max(self.data.get("activity", {}).get(worker, 0), started)

    def touch_activity(self, worker):
        self.data.setdefault("activity", {})[worker] = time.time()

    def ordered_accounts(self):
        """Agents you keep restarting stay on top; those left alone for long sink to the bottom."""
        accounts = self.data["accounts"]
        return sorted(accounts, key=lambda w: (-self.last_activity(w), accounts.index(w)))

    def repack_cards(self, order):
        for worker in order:
            card = self.rows[worker]["card"]
            card.pack_forget()
            card.pack(fill="x", pady=P(5))
        self.row_order = list(order)

    # ------------------------------------------------------- start with Windows
    def log_start(self):
        """One line per start in startup.log: when, how, and from where."""
        stamp = time.strftime("%Y-%m-%d %H:%M:%S")
        how = "with Windows (background)" if "--background" in sys.argv else "by you"
        append_log(STARTUP_LOG, "%s  started %s  v%s  %s" % (stamp, how, VERSION, startup_target_text()))
        try:
            if os.path.getsize(STARTUP_LOG) > 200000:
                with open(STARTUP_LOG, encoding="utf-8") as f:
                    tail = f.readlines()[-200:]
                with open(STARTUP_LOG, "w", encoding="utf-8") as f:
                    f.writelines(tail)
        except OSError:
            pass

    def ensure_autostart(self):
        """Start with Windows is ON unless you switched it off. Every start checks that the
        shortcut in the Startup folder still exists and points to THIS copy of the program,
        and repairs it if not."""
        first_time = "autostart" not in self.data
        if first_time:
            self.data["autostart"] = True
        if not self.data["autostart"]:
            return
        target = startup_target_text()
        if autostart_enabled() and self.data.get("autostart_target") == target:
            return
        stamp = time.strftime("%Y-%m-%d %H:%M:%S")
        try:
            set_autostart(True)
            self.data["autostart_target"] = target
            self.save()
            append_log(STARTUP_LOG, "%s  start-with-Windows shortcut %s: %s"
                       % (stamp, "created" if first_time else "repaired", target))
            if first_time:
                self.toast("%s will now start with Windows. Turn it off in the sidebar."
                           % APP_NAME, ms=6000)
        except Exception as exc:
            append_log(STARTUP_LOG, "%s  start-with-Windows FAILED: %r" % (stamp, exc))
            self.toast("Could not set up Start with Windows. Details: startup.log", ms=6000)

    def set_autostart_pref(self, value):
        self.data["autostart"] = bool(value)
        self.save()
        try:
            set_autostart(bool(value))
            if value:
                self.data["autostart_target"] = startup_target_text()
                self.save()
            append_log(STARTUP_LOG, "%s  start with Windows switched %s by you"
                       % (time.strftime("%Y-%m-%d %H:%M:%S"), "on" if value else "off"))
        except Exception as exc:
            append_log(STARTUP_LOG, "%s  switching start-with-Windows FAILED: %r"
                       % (time.strftime("%Y-%m-%d %H:%M:%S"), exc))
            self.data["autostart"] = autostart_enabled()
            self.save()
            self.toast("Could not change the start-up setting. Details: startup.log", ms=5000)
            if "autostart" in self.switches:
                self.switches["autostart"].set(autostart_enabled())

    # ------------------------------------------------ logic (unchanged)
    def load(self):
        data = {"folder": "", "accounts": [], "tasks": {}, "clocks": {}, "notes": [],
                "last_scan": 0, "widget_on": True, "widget_pos": None, "pinned": True,
                "current": {}, "geometry": None, "widget_size": None, "widget_pinned": False, "theme": "auto", "default_limit": 5,
                "limits": {}, "installed": False}
        try:
            with open(DATA_FILE, "r", encoding="utf-8") as f:
                data.update(json.load(f))
        except (OSError, ValueError):
            pass
        # older versions stored ideas as plain strings
        data["notes"] = [{"text": n, "done": False} if isinstance(n, str) else n
                         for n in data["notes"]]
        return data

    def save(self):
        tmp = DATA_FILE + ".tmp"
        try:
            os.makedirs(os.path.dirname(DATA_FILE), exist_ok=True)
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=2, ensure_ascii=False)
            os.replace(tmp, DATA_FILE)
        except OSError:
            pass

    def log_new(self, filename):
        try:
            os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)
            with open(LOG_FILE, "a", encoding="utf-8") as f:
                f.write("%s  NEW  %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), filename))
        except OSError:
            pass

    def canonical(self, worker):
        for existing in self.data["accounts"]:
            if existing.lower() == worker.lower():
                return existing
        self.data["accounts"].append(worker)
        return worker

    def current_task(self, worker):
        """The task you picked for this account, otherwise its oldest unfinished task."""
        pick = self.data["current"].get(worker)
        t = self.data["tasks"].get(pick) if pick else None
        if t and t["account"] == worker and not t["done"]:
            return pick
        found = [(t["added"], f) for f, t in self.data["tasks"].items()
                 if t["account"] == worker and not t["done"]]
        return min(found)[1] if found else None

    def other_tasks(self, worker):
        """Unfinished tasks of this account other than the current one, oldest first."""
        cur = self.current_task(worker)
        found = [(t["added"], f) for f, t in self.data["tasks"].items()
                 if t["account"] == worker and not t["done"] and f != cur]
        return [f for _, f in sorted(found)]

    def set_current(self, worker, fname):
        """Choose which task the account works on now (its 5-hour clock keeps running)."""
        self.data["current"][worker] = fname
        self.rearm(worker)               # the new task may have its own limit
        self.save()
        self.refresh()

    def queued_count(self, worker):
        n = sum(1 for t in self.data["tasks"].values()
                if t["account"] == worker and not t["done"])
        return max(0, n - 1)

    def state(self, worker):
        """-> ('idle'|'working'|'ready', seconds_left, current_filename)"""
        cur = self.current_task(worker)
        if cur is None:
            return "idle", 0, None
        clock = self.data["clocks"].get(worker)
        if not clock:
            return "working", self.limit_seconds(worker), cur
        left = clock["started"] + self.limit_seconds(worker) - time.time()
        if left <= 0:
            return "ready", 0, cur
        return "working", left, cur

    def sync_clocks(self):
        now = time.time()
        for worker in self.data["accounts"]:
            if self.current_task(worker) is None:
                self.data["clocks"].pop(worker, None)
            elif worker not in self.data["clocks"]:
                self.data["clocks"][worker] = {"started": now, "reminded": False}
                self.data.setdefault("activity", {})[worker] = now

    def path_of(self, key):
        """Task key ('Claude (X)/Task.url' or 'Task.url') -> full path on disk."""
        return os.path.join(self.data["folder"], *key.split("/"))

    def describe(self, folder_account, fname):
        """-> (account or None, task name) for a file found in the task folder.
        Inside an account folder the FOLDER decides the account."""
        if folder_account:
            stem = os.path.splitext(fname)[0].replace(" \u2013 ", " - ").strip()
            suffix = " - " + folder_account
            if stem.lower().endswith(suffix.lower()):
                stem = stem[:-len(suffix)].strip()
            else:
                # moved here from another account: drop its old trailing "Agent (Account)"
                task, worker = parse_name(fname)
                if worker and worker.endswith(")") and "(" in worker:
                    stem = task
            return folder_account, (stem or fname)
        task, worker = parse_name(fname)
        return worker, (task or fname)

    def list_files(self):
        """-> {key: (folder_account or None, filename)}; looks in the task folder and
        one level down (the account folders). Returns None if the folder can't be read."""
        folder = self.data["folder"]
        found = {}
        try:
            for entry in os.listdir(folder):
                path = os.path.join(folder, entry)
                if os.path.isfile(path):
                    if not is_ignored_file(entry):
                        found[entry] = (None, entry)
                elif os.path.isdir(path) and not entry.startswith((".", "_", "~")):
                    for sub in os.listdir(path):
                        if not is_ignored_file(sub) and os.path.isfile(os.path.join(path, sub)):
                            found[entry + "/" + sub] = (entry, sub)
        except OSError:
            return None
        return found

    def files_to_organize(self):
        """Files lying loose in the task folder whose name says which account they belong to."""
        found = self.list_files() or {}
        return [fname for key, (folder_account, fname) in sorted(found.items())
                if folder_account is None and parse_name(fname)[1]]

    def organize_files(self):
        """Move every loose task file into a subfolder named exactly like its account."""
        folder = self.data["folder"]
        moved = 0
        for fname in self.files_to_organize():
            worker = self.canonical(parse_name(fname)[1])
            target = os.path.join(folder, safe_folder_name(worker))
            dst = os.path.join(target, fname)
            if os.path.exists(dst):
                continue                                      # never overwrite anything
            try:
                os.makedirs(target, exist_ok=True)
                shutil.move(os.path.join(folder, fname), dst)
                moved += 1
            except OSError:
                pass
        self.scan()
        return moved

    def restart_clock(self, worker):
        if self.current_task(worker):
            self.data["clocks"][worker] = {"started": time.time(), "reminded": False}
            self.touch_activity(worker)
            self.save()
            self.refresh()

    def drop_account(self, worker, move_files=False):
        """Remove an account from the tracker.
        move_files=True : its task files are moved into a '_removed' subfolder, so the
                          tracker keeps no memory of them at all (an emptied account
                          folder is removed too).
        move_files=False: the files stay where they are and are simply ignored."""
        tasks = self.data["tasks"]
        mine = [f for f, t in tasks.items() if t["account"] == worker]
        if move_files and mine:
            target = os.path.join(self.data["folder"], "_removed")
            try:
                os.makedirs(target, exist_ok=True)
            except OSError:
                pass
            for f in mine:
                base = os.path.basename(f)
                dst = os.path.join(target, base)
                if os.path.exists(dst):
                    stem, ext = os.path.splitext(base)
                    dst = os.path.join(target, "%s (%s)%s" % (stem, time.strftime("%H%M%S"), ext))
                try:
                    shutil.move(self.path_of(f), dst)
                    del tasks[f]
                except OSError:
                    tasks[f]["done"] = True      # could not move it: just ignore it
            for sub in {f.split("/")[0] for f in mine if "/" in f}:
                try:
                    os.rmdir(os.path.join(self.data["folder"], sub))   # only if empty
                except OSError:
                    pass
        else:
            for f in mine:
                tasks[f]["done"] = True
        self.data["accounts"] = [a for a in self.data["accounts"] if a != worker]
        self.data["clocks"].pop(worker, None)
        self.data["current"].pop(worker, None)
        self.data.setdefault("agent_notes", {}).pop(worker, None)
        self.save()

    def next_idea(self):
        for idea in self.data["notes"]:
            if not idea["done"]:
                return idea["text"]
        return None

    def apply_geometry(self):
        """Open at a size that always fits the screen (leaving room for the taskbar)."""
        root = self.root
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        w, h, x, y = P(960), P(780), P(40), P(20)
        saved = self.data.get("geometry")
        if saved and len(saved) == 4:
            w, h, x, y = saved
        w = max(P(640), min(int(w), sw - 20))
        h = max(P(400), min(int(h), sh - P(90)))
        x = max(0, min(int(x), sw - w))
        y = max(0, min(int(y), sh - h - P(70)))
        root.geometry("%dx%d+%d+%d" % (w, h, x, y))

    def save_geometry(self):
        try:
            if self.root.state() == "normal":
                self.data["geometry"] = [self.root.winfo_width(), self.root.winfo_height(),
                                         self.root.winfo_x(), self.root.winfo_y()]
        except Exception:
            pass

    def toggle_maximize(self, event=None):
        try:
            self.root.state("normal" if self.root.state() == "zoomed" else "zoomed")
        except Exception:
            pass

    def ideas_changed(self):
        self.data["notes"].sort(key=lambda n: n["done"])   # finished ideas sink to the bottom
        self.save()
        self.render_ideas()
        self.refresh()

    def add_idea(self):
        text = self.idea_entry.get().strip()
        if text:
            self.data["notes"].append({"text": text, "done": False})
            self.idea_entry.delete(0, "end")
            self.ideas_changed()

    def toggle_idea(self, i):
        self.data["notes"][i]["done"] = not self.data["notes"][i]["done"]
        self.ideas_changed()

    def delete_idea(self, i):
        del self.data["notes"][i]
        self.ideas_changed()

    def move_idea(self, i, delta):
        notes, j = self.data["notes"], i + delta
        if 0 <= j < len(notes) and notes[i]["done"] == notes[j]["done"]:
            notes[i], notes[j] = notes[j], notes[i]
            self.ideas_changed()

    def on_widget_canvas(self, event):
        self.widget_canvas.itemconfigure(self.widget_body_id, width=event.width)
        self.update_widget_scrollbar()

    def update_widget_scrollbar(self):
        first, last = self.widget_canvas.yview()
        if first <= 0.0 and last >= 1.0:
            self.wbar.place_forget()
            return
        view_h = self.widget_canvas.winfo_height()
        top = int(first * view_h) + 1
        length = max(14, int((last - first) * view_h))
        self.wbar.place(x=self.widget.winfo_width() - 6, y=top, width=3, height=length)
        self.wbar.lift()

    def scroll_widget(self, event):
        self.widget_canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")
        self.update_widget_scrollbar()

    def widget_click(self, worker):
        """A click (not a drag) on an agent in the widget opens its current task."""
        if getattr(self, "_moved", False):
            return
        cur = self.current_task(worker)
        if cur:
            self.open_file(cur)
        else:
            self.show_main()          # nothing to open for an idle account: show the dashboard

    def toggle_widget(self):
        self.set_widget(not self.data["widget_on"])

    def show_main(self):
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    def quit_app(self):
        self.save_geometry()
        self.save()
        self.root.destroy()

    def check_reminders(self):
        now = time.time()
        for worker, clock in list(self.data["clocks"].items()):
            if (not clock["reminded"] and now >= clock["started"] + self.limit_seconds(worker)
                    and now >= clock.get("snooze_until", 0)):
                clock["reminded"] = True
                self.save()
                cur = self.current_task(worker)
                self.notify(worker, self.data["tasks"][cur]["name"] if cur else "")

    def snooze(self, worker):
        """Hide this reminder and show it again in SNOOZE_MINUTES."""
        clock = self.data["clocks"].get(worker)
        if clock:
            clock["reminded"] = False
            clock["snooze_until"] = time.time() + SNOOZE_MINUTES * 60
            self.save()

    def copy_text(self, text):
        text = text.strip()
        if not text:
            return False
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.root.update()      # makes the clipboard content stick
        return True

    def copy_next_note(self, fname):
        notes = (self.data["tasks"].get(fname) or {}).get("notes") or {}
        return self.copy_text(notes.get("next") or "")

    # ============================ files that need a name; the one Scan & organize button
    def scan_now(self):
        """The one button: look at the folder, then file every loose task under its agent's
        folder (a new agent gets a new folder, a known agent gets the task in its folder)."""
        self.scan()
        moved = self.organize_files()
        unnamed = len(self.unnamed_files())
        self.refresh()
        bits = ["%s moved into agent folders" % plural(moved, "file") if moved
                else "everything is in place"]
        if unnamed:
            bits.append("%s need%s a name" % (plural(unnamed, "file"), "s" if unnamed == 1 else ""))
        self.toast("Scanned: " + ", ".join(bits) + ".", ms=4500)

    def unnamed_files(self):
        """Loose files whose name does not say 'Task - Agent (Account)'."""
        return [(k, t) for k, t in self.data["tasks"].items()
                if not t["account"] and not t.get("done") and not t.get("deleted_at")]

    def name_suggestion(self, key):
        """A guess (task, 'Agent (Account)') for a badly named file, or None."""
        known = {a.split(" (")[0] for a in self.data["accounts"]}
        return suggest_name(os.path.basename(key), known)

    def rename_to(self, key, task, agent_label):
        """Rename a loose file to  'Task - Agent (Account).ext'  and return its new name."""
        old = self.path_of(key)
        folder, ext = os.path.dirname(old), os.path.splitext(key)[1]
        dst = os.path.join(folder, safe_folder_name("%s - %s" % (task.strip(), agent_label.strip())) + ext)
        n = 2
        while os.path.exists(dst):                       # never overwrite another file
            dst = os.path.join(folder, safe_folder_name("%s (%d) - %s" % (
                task.strip(), n, agent_label.strip())) + ext)
            n += 1
        os.rename(old, dst)
        return os.path.basename(dst)

    def apply_suggestion(self, key):
        guess = self.name_suggestion(key)
        if guess:
            try:
                self.rename_to(key, guess[0], guess[1])
            except OSError:
                self.toast("Could not rename the file. Is it open somewhere?", ms=5000)
                return
            self.scan_now()

    def open_name_dialog(self, key):
        guess = self.name_suggestion(key)
        base = os.path.basename(key)
        stem, ext = os.path.splitext(base)
        win, body, foot = self.make_dialog("Name this task", 480)
        tk.Label(body, text="FILE", font=FONT_SB, fg=FG_FAINT, bg=BG, anchor="w").pack(
            fill="x", padx=P(22), pady=(P(18), 0))
        tk.Label(body, text=base, font=FONT_B, fg=FG, bg=BG, anchor="w", justify="left",
                 wraplength=P(430)).pack(fill="x", padx=P(22))
        tk.Label(body, text="TASK NAME", font=FONT_SB, fg=FG_FAINT, bg=BG, anchor="w").pack(
            fill="x", padx=P(22), pady=(P(14), P(4)))
        task_entry = RoundEntry(body, surface=BG)
        task_entry.pack(fill="x", padx=P(22))
        tk.Label(body, text="AGENT (ACCOUNT)   for example  Qwen (thomas)", font=FONT_SB,
                 fg=FG_FAINT, bg=BG, anchor="w").pack(fill="x", padx=P(22), pady=(P(14), P(4)))
        agent_entry = RoundEntry(body, surface=BG)
        agent_entry.pack(fill="x", padx=P(22))
        preview = tk.Label(body, text="", font=FONT_S, fg=FG_MUTED, bg=BG, anchor="w",
                           justify="left", wraplength=P(430))
        preview.pack(fill="x", padx=P(22), pady=(P(12), P(18)))
        if guess:
            task_entry.insert(0, guess[0])
            agent_entry.insert(0, guess[1])
        else:
            task_entry.insert(0, re.sub(r"\s*\([^()]*\)\s*$", "", stem).strip())

        def update(event=None):
            preview.configure(text="It will be named:  %s - %s%s" % (
                task_entry.get().strip() or "...", agent_entry.get().strip() or "Agent (Account)", ext))

        def save():
            task, agent = task_entry.get().strip(), agent_entry.get().strip()
            if not task or not re.match(r"^.+\(.+\)$", agent):
                self.toast("Type the agent like  Qwen (thomas)", ms=4000)
                return
            try:
                self.rename_to(key, task, agent)
            except OSError:
                self.toast("Could not rename the file. Is it open somewhere?", ms=5000)
                return
            win.destroy()
            self.scan_now()

        for entry in (task_entry, agent_entry):
            entry.bind("<KeyRelease>", update)
        update()
        Btn(foot, "Rename", save, kind="primary", surface=BG_SOFT).pack(side="right")
        Btn(foot, "Cancel", win.destroy, surface=BG_SOFT).pack(side="right", padx=(P(0), P(8)))
        self.center_window(win)
        task_entry.focus_set()

    def render_unnamed(self):
        """The 'needs a name' box: what is wrong with each file, and a one-click fix."""
        items = self.unnamed_files()
        sig = tuple(k for k, _ in items)
        if sig == self._unnamed_sig:
            return
        self._unnamed_sig = sig
        box = self.warn_box.inner
        for child in box.winfo_children():
            child.destroy()
        if not items:
            if self.warn_shown:
                self.warn_box.pack_forget()
                self.warn_shown = False
            return
        tk.Label(box, text="%s need%s a name" % (plural(len(items), "file"),
                                                "s" if len(items) == 1 else ""),
                 font=FONT_B, fg=C_DANGER, bg=DANGER_SOFT, anchor="w").pack(
                     fill="x", padx=P(14), pady=(P(10), 0))
        tk.Label(box, text="A task file must be named  Task - Agent (Account),  for example  "
                 "Work Review - Qwen (thomas).  What is missing or unclear here is the dash "
                 "between the task and the agent.", font=FONT_S, fg=FG_MUTED, bg=DANGER_SOFT,
                 anchor="w", justify="left", wraplength=P(470)).pack(fill="x", padx=P(14),
                                                                      pady=(P(2), 0))
        for key, _ in items:
            guess = self.name_suggestion(key)
            row = tk.Frame(box, bg=DANGER_SOFT)
            row.pack(fill="x", padx=P(14), pady=(P(8), 0))
            Btn(row, "Name it...", lambda k=key: self.open_name_dialog(k), font=FONT_S, padx=P(9),
                pady=P(4), surface=DANGER_SOFT).pack(side="right")
            if guess:
                Btn(row, "Fix name", lambda k=key: self.apply_suggestion(k), kind="primary",
                    font=FONT_S, padx=P(9), pady=P(4), surface=DANGER_SOFT).pack(
                        side="right", padx=(P(0), P(6)))
            text = tk.Frame(row, bg=DANGER_SOFT)
            text.pack(side="left", fill="x", expand=True)
            tk.Label(text, text=os.path.basename(key), font=FONT_B, fg=FG, bg=DANGER_SOFT,
                     anchor="w", justify="left", wraplength=P(300)).pack(fill="x")
            if guess:
                tk.Label(text, text="Looks like:  %s - %s" % guess, font=FONT_S, fg=FG_MUTED,
                         bg=DANGER_SOFT, anchor="w", justify="left", wraplength=P(300)).pack(fill="x")
        tk.Frame(box, bg=DANGER_SOFT, height=P(10)).pack()
        if not self.warn_shown:
            self.warn_box.pack(fill="x", padx=P(18), pady=(P(10), P(0)), before=self.ideas_sep)
            self.warn_shown = True

    # ------------------------------------------------- copy a checklist as a numbered list
    def copy_checklist(self, scope, key):
        """Copy the notes still to do as  1. ... 2. ...  (all of them if every note is ticked)."""
        items = self.checklist(scope, key)
        todo = [i for i in items if not i["done"]] or items
        if todo and self.copy_text(numbered_list([i["text"] for i in todo])):
            self.toast("Copied %s as a numbered list." % plural(len(todo), "note"))

    def pick_folder(self):
        path = filedialog.askdirectory(parent=self.root,
                                       title="Pick the folder with your task shortcuts")
        if not path:
            return False
        self.data["folder"] = path
        self.save()
        return True

    def change_folder(self):
        if self.pick_folder():
            self.scan()
            self.refresh()

    def add_account(self):
        name = self.account_entry.get().strip()
        if name:
            self.canonical(name)
            self.account_entry.delete(0, "end")
            self.save()
            self.refresh()

    def remove_account(self, worker):
        count = sum(1 for t in self.data["tasks"].values() if t["account"] == worker)
        if count:
            answer = messagebox.askyesnocancel(
                "Remove account",
                "Remove '%s'?\n\nIt has %d task file(s) in your folder.\n\n"
                "YES  = remove it and move those files into a '_removed' subfolder "
                "(nothing is deleted, and the tracker forgets them completely).\n"
                "NO  = remove it, but leave the files where they are "
                "(the tracker will ignore them).\n"
                "CANCEL  = keep the account." % (worker, count),
                parent=self.root)
            if answer is None:
                return
            self.drop_account(worker, move_files=answer)
        else:
            if not messagebox.askyesno("Remove account", "Remove '%s'?" % worker,
                                       parent=self.root):
                return
            self.drop_account(worker)
        self.refresh()

    def get_notes(self, fname):
        task = self.data["tasks"].get(fname)
        if task is None:
            return None
        notes = task.setdefault("notes", {})
        notes.setdefault("last", "")
        notes.setdefault("next", "")
        notes.setdefault("history", [])
        return notes

    def store_notes(self, fname, last, nxt):
        notes = self.get_notes(fname)
        if notes is None:
            return
        last, nxt = last.strip(), nxt.strip()
        if last and last != notes["last"]:                 # each new "last execution" note
            notes["history"].append([time.time(), last])   # is also kept in the history
            notes["history"] = notes["history"][-20:]
        notes["last"], notes["next"] = last, nxt
        self.save()

    def open_current_notes(self, worker):
        cur = self.current_task(worker)
        if cur:
            self.open_notes(cur)

    def open_task(self, worker):
        cur = self.current_task(worker)
        if cur:
            self.open_file(cur)

    def open_file(self, fname):
        try:
            os.startfile(self.path_of(fname))  # Windows only
        except Exception:
            pass

    def toggle_expand(self, worker):
        if worker in self.expanded:
            self.expanded.discard(worker)
        else:
            self.expanded.add(worker)
        self.update_panel(worker)

    def startup(self):
        first_run = not (self.data["folder"] and os.path.isdir(self.data["folder"]))
        if first_run:                       # the very first time we need to ask for the folder
            self.show_main()
            if not self.pick_folder():
                self.root.destroy()
                return
        self.scan()
        self.refresh()
        self.check_reminders()
        self.set_widget(True)               # the edge tab is the face of the app; the
        self.show_panel(hold_ms=3500)       # panel slides out for a moment: it is running
        self.root.after(70, self.edge_poll)
        self.housekeeping()                 # move old finished tasks, empty the 30-day shelf
        self.log_start()
        self.ensure_autostart()             # start with Windows: on unless you turned it off
        if not first_run and "--background" not in sys.argv:
            self.show_main()                # started by you: show the dashboard
        self.root.after(TICK_SECONDS * 1000, self.tick)
        self.root.after(SCAN_MINUTES * 60 * 1000, self.scheduled_scan)
        self.root.after(400, self.poll_instance)

    def poll_instance(self):
        """A second launch opens the dashboard of the running copy; the installer can also
        ask the running copy to quit before it replaces the files."""
        if self.instance_sock:
            quitting = False
            try:
                conn, _ = self.instance_sock.accept()
                try:
                    conn.settimeout(0.3)
                    message = conn.recv(16)
                    if message.startswith(b"show"):
                        conn.sendall(b"ok")
                        self.show_main()
                    elif message.startswith(b"ping"):
                        conn.sendall(b"ok")
                    elif message.startswith(b"quit"):
                        conn.sendall(b"ok")
                        quitting = True
                finally:
                    conn.close()
            except OSError:
                pass
            if quitting:
                self.quit_app()
                return
        self.root.after(400, self.poll_instance)

    def tick(self):
        self.check_theme()
        self.housekeeping()
        self.refresh()
        self.check_reminders()
        self.sink_widget()
        self.root.after(TICK_SECONDS * 1000, self.tick)

    def scheduled_scan(self):
        self.scan()
        self.refresh()
        self.root.after(SCAN_MINUTES * 60 * 1000, self.scheduled_scan)


# ---- embedded logo (your neon robot) -------------------------------------------
LOGO_ICO = (
    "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"
    "YP9PTGD/SUpk/0lQdf9BTIf/QVut/z6S6/8vpfj/LK31/yzF//8bj9//BiBO/wAAF/8BDiv/AQwk/wFM3/8BKoT/AAAA/woK"
    "Dv8OCwv/Dg0N/wcEBf8AEDT/ASyC/wILJf8BAAT/EjBR/0djkP9OSV7/RkFL/3h1hv97eIn/cW9//3Fwgv9wcYr/aG2N/1Vh"
    "h/8xQWn/FSVL/wo5kP8BMZv/D0V8/xqK2/8Rgtb/BDVu/wACIP8BCB//ARQ4/wEKIP8ABBD/CgkL/w4LC/8ODAv/BwgN/wAA"
    "Bf8BDCj/ARRL/wMVM/8BSuf/AiGL/2plbv9nZnT/amdz/yUlKP8NDg//DhAR/w4OEP8JCAr/AQAB/wAAAP8AAAD/AhE0/wJF"
    "r/8BBh7/CRYz/xpkmf8gpvb/DnPB/wATQP8AAxX/AQcU/wACCf8KCQn/DgwL/w4MC/8HBgj/AAIL/wEDCf8BAAD/BC1k/wRN"
    "+P8BMcj/XWV7/5uXpP8NDQ//AAAA/wAAAP8AAAD/AAAN/wAJF/8BChf/Cy5K/wgpSf8JO3L/BkiW/wYNHf8DBhP/AAAO/woc"
    "O/8bgsP/FZnx/wImX/8AAhT/AQQK/woJCf8ODAz/DgwM/wcGB/8AAAT/AgQL/wAAAP8LKED/BmD+/wBC0/9neIv/ubbC/wQC"
    "A/8EDhn/HGiU/wsoSP8fc6X/Dzte/wMGDf8baJb/GXGk/wc0bv8KKk3/BAEK/wUHEv8FBQj/AQEL/wEAEP8RWpH/E5r5/wEd"
    "TP8BAgf/CwoK/w4MDP8ODAz/BwYH/wAAAv8BAgT/AQIH/wYJCP8la7n/GGax/8DDyv+5u8j/AQIC/wECBf8TR2z/Joq3/xla"
    "if8ABBb/AAAA/wAAAP8ACCT/Ei5R/wMBCf8FBxL/BAQK/wMPO/8DBQ3/AwcS/wAACv8NYaX/Cm7F/wAACP8LCgn/DgwM/w4M"
    "DP4IBwj/AQAB/wABAv8DBAb/AAAA/yoqK/+wsrj/u7zF/zg4Pf8BAAL/AQEC/wAAAP8AAAD/AAAA/wIDCP8hJS//Qk1l/1iJ"
    "vf8QJ0j/AQUT/wQCBv8CF07/AULu/wEVUf8BAgT/AAAK/wQnVf8NfNj/AAEM/wsKCf8NDAz+DQsL/wwKCv8FBAT/AQAB/wAA"
    "Av8DBAb/AAAA/2hobf+kpK//TEpT/yMiJ/8ICAv/BQUI/yMmKv9pb3n/pq7D/7/M7v+44///O1t3/wAGJf8DGkr/AR1S/wFU"
    "3/8BVv//AD3d/wEVQ/8DJFP/Clmh/wQvWv8DAQH/DAsM/w0LC/8MCwveDgwM/gsJCf0DAgL/AQAB/wEAAv8CAwT/AAAA/25u"
    "cv/V1eH/0tLf/7W2w/+RlKL/4Of1//H5///k9P//vd73/0Zgcf8AAAL/BAgQ/wEBDv8FTZ3/Bnf6/wI/o/8BTfH/ATay/wMe"
    "Q/8BDif/AAAA/wkICP0ODAz+DAsL3g0LC4kODAz/DAsL/AcGBv8CAQL/AQEB/wAAAf8CAgP/AAAA/yMjJP98fYL/vb/I/7m+"
    "yv+1wtb/q8HQ/3OOmv8gLzf/AAAA/wMFDP8CBxL/AAES/xuEx/8Pes7/AAAA/wFHuf8AQsn/AAAB/wABB/8GBwj/DQsL/A4M"
    "DP8NCwuJDAwMFQ0LC+UNCwv+CwkJ/AcGBv8CAgL/AQEB/wEAAf8DAwT/AAAA/wAAAP8AAAD/FBMW/w8SF/8BBQn/AAAA/wAA"
    "AP8DBAj/AQIG/wIGDf8AAQ7/I1Z3/znK//8UhdH/CYT//wIwev8AAQT/AwUJ/wsKCvwNCwv+DAsL5QwMDBUAAAAACwsLQw4M"
    "DP8NCwv/DAoK/AgGBv4CAgL/AAAB/wAAAP8BAQL/AwME/wAAAf8AAAD/AAAA/wAAAP8CAwT/AQED/wAAAf8AAAL/AAEF/wAE"
    "Df8BAxT/I1Bq/x1/q/8GO2z/AAEJ/wECBv4JCAj8DgwL/w4LDP8LCwtDAAAAAAAAAAIAAAAACgoKRg0LC+EODAz/DQsL/woJ"
    "Cf8JBwf/CAcH/wcGBv8HBgb/BwYH/wgHB/8IBwf/BwYH/wcGBv8HBgb/BwYG/wcGBv8HBgf/BwcI/wcIC/8CAAL/BQAA/wYA"
    "AP8HBgj/CwkJ/w4MDP8NCwvhDgoKRgAAAAAAAAACAAAAAAAAAAIAAAAACwsLFw0LC4kNCwvXDgsL/g4MDP8ODAz/DgwM/w4M"
    "DP8ODAz/DgwM/w4MDP8ODAz/DgwM/w4MDP8ODAz/DgwM/w4MDP8ODAv/DgwL/w8ODf8ODg7/Dg0O/w4MDP4OCwvXDQsLiQsL"
    "CxcAAAAAAAAAAgAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAACgA"
    "AAAwAAAAYAAAAAEAIAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAACAAAAAAAAAAAQCgovDQsLlQ0L"
    "C80NCwv7DQsL/w0LC/8NCwv/DQsL/w0LC/8NCwv/DQsL/w0LC/8NCwv/DQsL/w0LC/8NCwv/DQsL/w0LC/8NCwv/DQsL/w0L"
    "C/8NCwv/DQsL/w0LC/8NCwv/DQsL/w0LC/8NCwv/DQsL/w0LC/8NCwv/DQsL/w0LC/sNCwvNDQsLlRAKCi8AAAAAAAAAAAAA"
    "AAIAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAMAAAAACgoKGQ0LC5sNCwv1DgwM/w0LC/8NCwv/DQsL/w0LC/8NCwv/DQsL/w0L"
    "C/8ODAz/DgwM/w4MC/8ODAv/DgwM/w4MDP8ODAz/DgwM/w4MDP8ODAz/DgwM/w4MC/8ODAv/DgwL/w4MC/8ODAv/DgwL/w4M"
    "C/8ODAz/DQsL/w0LC/8NCwv/DQsL/w0LC/8NCwv/DgwM/w0LC/UNCwubCgoKGQAAAAAAAAADAAAAAAAAAAAAAAAAAAAAAwAA"
    "AAAOCQk1DQsL5w4MDP8NCwv/DQsL/A0LC/0NCwv/DQsL/w0LC/8MCgr/DAoK/wsJCf8JCAn/CAgK/wgHCv8IBwr/BwYI/wcF"
    "Bv8HBAX/BwQF/wcFBf8HBQb/BwUI/wcGCP8HBgn/BwcK/wcHCv8HBwr/CAcJ/wkHCf8KCAn/CgkK/wsJCv8MCgr/DQsK/w0L"
    "C/8NCwv9DQsL/A0LC/8ODAz/DQsL5w4JCTUAAAAAAAAAAwAAAAAAAAACAAAAAA4JCTYNCgruDgsM/w0LC/oNCwv+DAoK/woJ"
    "Cf8IBwj/BwcJ/wUFCf8FBQr/AwQL/wIEDP8BAg7/AAIP/wAEFv8ACCL/AA0y/wATQ/8AF1H/ABpZ/wAaWf8AGFb/ABVN/wAR"
    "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"
    "CP8AAQb/AwML/wAABP8jJzf/PD9S/yMhLf8iIy//ISAp/yEbHP8fHib/Ghge/xYUGP8VEhX/FRIV/xUWHP8YFBb/IxoW/yYj"
    "KP8XFR3/GBMV/xBKtf8HT97/GRgf/x0aHv8YFhr/Ghcc/xsbIv8XDQv/FkqF/xOL//8Mdf//CzV8/w8HCf8UGi//Excs/yxB"
    "b/8nOWb/Bi12/wBs//8BHlX/AQQS/wAEE/8HBwz/DgwL/w0LC/8NCwv/DgwL/wcGCP8AAQj/AgMM/wIDDv8GCRT/PEle/0ZP"
    "Y/81OEr/Kik3/yAfK/8eGyX/Hx0m/yAdJv8fHib/HhUT/xQxYP8IRZ//CDJ4/w0dPv8ZExT/Gx0q/xBe3/8KVNL/HBga/xoY"
    "Hf8XFBn/Hhsh/x0cIv8cFx7/His5/yB0tv8Xjfn/Dnbq/wwfRP8QDxz/FBo0/yIzXf8eLFX/BEGf/wFt9/8BEDT/AQYX/wAE"
    "Ev8HBwz/DgwL/w0LC/8NCwv/DgwL/wcGCv8AAw3/AgYT/wIIGv8BBBL/AgUO/x8qPP8zQ1b/Pk9j/0FOYP88Q0//MjI3/yci"
    "JP8eGiD/HBEQ/xM3bf8Nef//DG3//xYlRf8bFBT/HylE/xRv+f8MXdP/GBUa/zQxOf9HRlD/IB0j/x8dJf8gHij/HRsm/xsR"
    "F/8gSWf/G53+/w934/8NGTr/EhQp/xIcO/8NFDn/A2Le/wJbxf8ABBz/AQkb/wAEEf8HBwz/DgwL/w0LC/8NCwv/DgwL/wcH"
    "Df8ABhf/AQYX/wAEGf8CFUn/ARxa/wACGf8AAAX/AgEI/w8UHv8hMU//M1GQ/0BdnP9CWH3/ODlB/xhTl/8Eff//BmHk/xMY"
    "Kv8fGR//NVKK/xR///8ScOj/Fhkq/1VTXP9KSVX/IR8m/yQiK/8hICr/ISEt/x8jMv8aEx7/Ik5u/xyn//8NctT/DRg5/xYd"
    "Ov8LKm3/A4H//wIzc/8ABRz/AQkd/wAFE/8HBw3/DgwL/w0LC/8NCwv/DgsK/wcJEf8ABhv/ABlW/wE6mP8BYe7/AVD//wIv"
    "pP8CJ4D/AUG1/wBJ0/8AQtX/ADKv/wckd/8GFTf/UFZj/22Msv9Djs//MX/O/0BNaf9MUm//JI7j/xSL/P8Xhv3/FjBZ/x0V"
    "Ff8gHyj/IyEp/yEgKf8lJTH/JCQx/yIjM/8gJTj/HBYm/yNVef8cr///EnDH/xIQM/8FY9D/Bnfh/wALLf8BCyX/AQoi/wAG"
    "GP8HCA7/DgsL/w0LC/8NCwz/DgwK/wcHEP8BM5H/AGD+/xua//8cqf7/AHD7/wJW/P8DW+z/BWbf/wI5iP8HH0j/CAsT/wAA"
    "AP83NDX/m5iq/5KLnP+Hf43/eXiH/2luh/9RSmT/MYrB/yKu//8ck/7/GGSz/xsTGf8mJzD/Pz9M/09QYP8jIzD/KCk3/ycp"
    "Of8lKDr/ISc//x0aMv8nYo//GUh7/wg3gf8Mnf//BDBq/wAOPf8BETf/AQUT/wAFFv8HCBH/DgsK/w0LC/8NDA7/DggB/wcc"
    "Sf8BbP//BXj0/xZetf9OtuT/IKj8/wNIq/8CFEP/EDVp/x86Xv8ZGyf/HBki/2ZncP/AwtT/ubrL/6qrvf+dnrP/k5Gm/4B+"
    "lv9aWnr/LUFi/zm86f8lqP7/Hpj8/xU5av8YDRH/XmNy/0RGWP8kJDT/Jyk7/3F2jP8uMUj/IypE/yQwTv8ZFDD/Cidf/xGh"
    "//8KX6j/AAIZ/wEkd/8BRej/ASyR/wARPv8HCRL/DgsK/w0LC/8NDQ//DgUA/wcxe/8Cef7/BTqJ/wAKS/8IJWn/DjJv/wAS"
    "Q/8BDC//BAwl/ylEWv9tkaH/rcbc/9fh+P/Kzd3/wcHR/7a2yP+jorX/gH+R/0VGVP8OEhz/AAAH/yFIZP9V1f7/JK7//x+a"
    "7/8SMl//FQwX/yQhLP8rLDz/LzNF/292jf8pLEP/IiE4/xQSMP8MP3r/Gaz//xFzuP8ADDf/ATCo/wEPNf8BJHf/AE///wBP"
    "//8HH17/DggB/w0MDv8NDA//DgUA/wcucP8Bavn/ARVI/wEUQP8AEDv/AAoy/wENLf8BCiT/AQca/wAAC/8BBA7/GB8h/zFE"
    "Tv9PZYL/XWR+/0RCSv8gICT/AQEC/wAAAP8AAAD/AQYS/wAAF/8rTnD/Xcfp/zDC//8hq/n/Fl2b/xAjSv8UFi//GBYt/xQU"
    "L/8RGz//DzZn/xeBxP8kv///E2yn/wEMNv8BCyb/AT3P/wEztP8AAQb/AR5j/wA4t/8HDSH/DgoH/w0LDP8NCw3/DgkE/wcS"
    "Lv8AXu7/ARtQ/wAML/8BDi//AQwo/wIJIP8CBxn/AwcW/wAABv8DBwr/DSc9/yJFc/8zQGj/NjZM/ywqNP8iICj/HBoh/xYV"
    "HP8QEBb/DxAa/xMZK/8TFzr/NlCL/1ip3f9Axfr/M8v//yu3+f8glNX/HIHA/x+Jxv8lpuT/LMX//yal4/8OQHL/AAYt/wAP"
    "Mv8ACR//ASh//wBT//8BHmj/AAQQ/wAFFv8HBwz/DgsL/w0LC/8NCwv/Dg0N/wcBAf8ANpf/AT+p/wADF/8BDCr/AQkf/wIH"
    "Gf8CBhX/AAAF/xcwP/8uYI3/SWSX/1VVdv9OSFv/T0tc/1BNXv9RTV7/UU1g/05LYP9MS2X/S01u/0hPd/9GU4b/NkmL/y9H"
    "nP88cs//N57x/zWj5f83vP3/Nsz//y3B//8hl+f/EkF2/wEGLP8AByr/AREw/wENLP8BCCD/ARlL/wBd//8BSN//AQok/wAF"
    "Fv8HCA7/DgwL/w0LC/8NCwv/DgwL/wcIDf8ABBP/AUCy/wEkbP8BAg3/Aggc/wMHGP8BAAT/LUhT/12Qy/9FSnT/LCYv/05L"
    "W/9iX3H/Yl9v/2djdP9taHr/bWl8/2pnff9oaIP/ZmmJ/2Zsk/9ibp7/XXGt/05rsv8xUJr/IVy5/wtIsf8EPL7/D06R/xqL"
    "4f8Vmf//CHLW/wM5fv8BDjP/AAYh/wENKf8BCiT/AQ4s/wEvg/8BGEn/AQcZ/wAEEf8HBwv/DgwL/w0LC/8NCwv/DgwL/wcI"
    "Df8AAw3/AQYZ/wExmP8BHF3/AgQN/wEACP8IID7/GVWq/yYnQf9fXHL/XFpu/zw6Qv93c4P/hoOU/4B+jf9vbnv/aml1/2xs"
    "ev9sbH//Z2p+/15ief9LUWj/LzdM/xQaJv8DBQf/BAcO/w46cP8AQ8v/AB5e/wcVNv8eY5f/Karz/xyy//8MedX/BC9o/wAH"
    "Jv8ACiP/AQwl/wEEE/8BBRH/AQYT/wADDf8HBwr/DgwL/w0LC/8NCwv/DgwL/wcHCv8AAw7/AQMN/wEDDv8BH2b/AhRN/wIJ"
    "E/8CTMf/AEH8/wAeiv9GQkb/iYWb/1NRXP94dYL/ZWRv/xMUFf8BAQH/AAAA/wAAAP8BAQH/AAAB/wAAAP8AAAD/AAAA/wAA"
    "AP8AAwr/AAAE/wINKf8DRrn/AjmI/wEDFf8AAyH/CRtC/yBqn/8osv7/GK3//whfsv8BFET/AAck/wENJf8BBxj/AQUP/wAC"
    "Cf8HBgj/DgwL/w0LC/8NCwv/DgwL/wcGCf8AAQn/AQQN/wEEDv8CAgb/AgUd/wMkU/8CVfL/AzXb/wE94P8jL03/mpSg/4SC"
    "kv9EQ0r/AwMD/wAAAP8BAgT/AQIG/wABBf8ABAn/AAAE/wAABv8CBAv/AgQP/wAADP8AAA3/AxIp/wMYPf8DSa3/BT1//wQC"
    "Dv8FDiD/Agca/wAAG/8NJU3/IoC+/x+4//8Oiej/Aytq/wAHJf8BCx7/AQUQ/wACB/8HBgj/DgwM/w0LC/8NCwv/DgwL/wcG"
    "CP8AAQb/AQII/wEDC/8CBRD/AQAA/wcnR/8DYfj/ATfZ/wBH6/8UN2r/pJyj/6ysvv8cGx7/AAAA/wMECf8AAAr/AAAK/wEI"
    "E/8AAA//ByJA/wUZL/8AAQP/Cy9M/xttm/8DDzD/Gn60/wctYv8KW6//CStO/wQBDf8FCBX/BQgU/wUKF/8AAxT/AAQh/xRJ"
    "fP8gq/b/E6H+/wM1ff8ABiP/AQgX/wACCP8IBwj/DgwM/w0LC/8NCwv/DgwM/wcGB/8AAAP/AQEG/wECB/8CAwr/AAAG/wsf"
    "Lf8LcfP/AD3k/wFV7/8aRnD/tq61/8DC0v8kJCf/AAAB/wEDC/8feqb/D0Br/wAAG/8HJE//MLDl/wgmSv8AAgn/Ag0k/yCD"
    "tv8prNz/FFyP/wIfW/8QToL/BAUR/wUHE/8EBQ//BAUP/wQFD/8EBhH/AwkV/wAAFP8II1D/G5jh/xKh/f8DKmr/AAQY/wEE"
    "DP8IBwj/DgwM/w0LC/8NCwv/DgwM/wcGB/8AAAL/AQEE/wEBBf8BAgf/AQML/wUFBv8dbbT/AF///wJx4/85UV//2dfj/8PF"
    "1P8YGBv/AAAA/wABBP8SSHD/M7nu/yyb0f8zuO3/GF6S/wAAGP8BBhD/AQIN/wEGHf8FGjn/AAAd/w44af8ECRn/BAQP/wUF"
    "D/8EBQ//BAQL/wMCBf8DBAz/AwUQ/wQJFv8AARP/BRpH/xab6v8Lg+T/AQ0y/wADC/8HBwj/DgwM/w0LC/8NCwv/DgwM/wcG"
    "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"
    "CTYNCgruDgwM/w0LC/oNCwv+DAoK/wsJCf8GBQX/AgIC/wIBAf8BAQD/AAAA/wAAAP8AAAD/AAAA/wAAAP8AAAH/AAAB/wAA"
    "Af8AAAH/AAAA/wAAAf8AAAH/AAAA/wAAAf8AAAH/AAAC/wABA/8AAgf/AAUN/wAGE/8AAA//DRwv/w0sQP8DESX/AAAD/wAC"
    "Cv8BAQX/BgYH/wwKCv4NCwv6DgwM/w0KCu4OCQk2AAAAAAAAAAIAAAAAAAAAAwAAAAAOCQk1DQsL5w4MDP8NCwv/DQsL/A0L"
    "C/0MCgr/CggI/woICP8JBwf/BwYG/wcGBv8HBgb/BwYG/wcGBv8HBgb/BwYG/wcFBv8HBQb/BwYG/wcGBv8HBgb/BwYG/wcG"
    "Bv8HBgb/BwYG/wYFB/8HBgj/BwcJ/wcHCv8ICg7/BAQI/wQAA/8GBAf/BwgM/wcGCP8JCAn9DAsK/A0LC/8ODAz/DQsL5w4J"
    "CTUAAAAAAAAAAwAAAAAAAAAAAAAAAAAAAAMAAAAACgoKGQ0LC5sNCwv1DgwM/w0LC/8NCwv/DgsL/w4LC/8ODAz/DgwM/w4M"
    "DP8ODAz/DgwM/w4MDP8ODAz/DgwM/w4MDP8ODAz/DgwM/w4MDP8ODAz/DgwM/w4MDP8ODAz/DgwM/w4MDP8ODAz/DgwL/w4M"
    "C/8OCwv/DgwM/w4NDf8ODAz/DgwL/w4MDP8ODAz/DgwM/w0LC/UNCwubCgoKGQAAAAAAAAADAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAACAAAAAAAAAAAQCgovDQsLlQ0LC80NCwv7DQsL/w0LC/8NCwv/DQsL/w0LC/8NCwv/DQsL/w0LC/8NCwv/DQsL/w0L"
    "C/8NCwv/DQsL/w0LC/8NCwv/DQsL/w0LC/8NCwv/DQsL/w0LC/8NCwv/DQsL/w0LC/8NCwv/DQsL/w0LC/8NCwv/DQsL/w0L"
    "C/sNCwvNDQsLlRAKCi8AAAAAAAAAAAAAAAIAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAoAAAAQAAAAIAA"
    "AAABACAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAABAAAAAgAAAAAAAAAADAwMPQ0L"
    "C4gMCgrGDAoK8Q0LC/8NCwv+DQsL/w0LC/8NCwv/DQsL/w0LC/8NCwv/DQsL/w0LC/8NCwv/DQsL/w0LC/8NCwv/DQsL/w0L"
    "C/8NCwv/DQsL/w0LC/8NCwv/DQsL/w0LC/8NCwv/DQsL/w0LC/8NCwv/DQsL/w0LC/8NCwv/DQsL/w0LC/8NCwv/DQsL/w0L"
    "C/8NCwv/DQsL/w0LC/4NCwv/DAoK8QwKCsYNCwuIDAwMPQAAAAAAAAAAAAAAAgAAAAEAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAACAAAAAAAAAAAOCwtXDQsLwg0LC/4ODAz/DQsL/w0LC/8NCwv/DQsL/w0LC/8NCwv/DQsL/w0L"
    "C/8NCwv/DQsL/w0LC/8NCwv/DQsL/w0LC/8NCwv/DQsL/w0LC/8NCwv/DQsL/w0LC/8NCwv/DQsL/w0LC/8NCwv/DQsL/w0L"
    "C/8NCwv/DQsL/w0LC/8NCwv/DQsL/w0LC/8NCwv/DQsL/w0LC/8NCwv/DQsL/w0LC/8NCwv/DQsL/w0LC/8NCwv/DgwM/w0L"
    "C/4NCwvCDgsLVwAAAAAAAAAAAAAAAgAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAADAAAAAAkJCRoNCwu3DgwM/w4M"
    "DP8NCwv/DQsL/A0LC/0NCwv/DQsL/w0LC/8NCwv/DQsL/w0LC/8NCwv/DQsL/w4LC/8OCwv/DgsL/w4LC/8OCwv/DgsL/w4L"
    "C/8OCwv/DgsL/w4MC/8ODAv/DgsL/w4LC/8OCwv/DgsL/w4LC/8OCwv/DgsL/w4LC/8OCwv/DgsL/w4LC/8OCwv/DgsL/w0L"
    "C/8NCwv/DQsL/w0LC/8NCwv/DQsL/w0LC/8NCwv/DQsL/Q0LC/wNCwv/DgwM/w4MDP8NCwu3CQkJGgAAAAAAAAADAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAADAAAAAA4JCTUNCwvmDgwM/w0LC/wNCwv8DQsL/w0LC/8NCwv/DQsL/w0LC/8NCwv/DAoK/wwK"
    "Cv8LCgr/CwkK/woICf8HBgj/BwYI/wUFCf8FBgv/BQYM/wQGDv8EBg7/BAUO/wQFDf8EBA3/BAQN/wQFDf8EBQ3/BAUO/wQF"
    "D/8EBQ7/BAYO/wQGDv8EBQ3/BAUM/wUFC/8FBQr/BgYJ/wYGCf8IBwn/CQgJ/wkICf8KCQr/CwkK/wwKCv8MCgr/DAsL/w0L"
    "C/8NCwv/DQsL/w0LC/wNCwv8DgwM/w0LC+YOCQk1AAAAAAAAAAMAAAAAAAAAAAAAAAAAAAACAAAAAA4JCTYNCgruDgwM/w0L"
    "C/sNCwv/DQsL/w0LC/8MCgr/CwkJ/wkICf8IBwn/BwYJ/wYFCf8FBQn/BAQK/wMEC/8CBA7/AQQR/wAEE/8ABBP/AAMT/wAD"
    "FP8ABBn/AAYh/wAKKv8ADTX/ABE9/wASQf8AEkH/ABFA/wAQOv8ADTX/AAwv/wAJKP8AByP/AAYg/wAGHv8BBhz/AAYa/wEF"
    "F/8ABBT/AQQS/wEEEf8CBRD/AwQN/wQFDP8FBQr/BgYJ/wgHCf8KCAn/DAoK/w0LC/8NCwv/DQsL/w0LC/sODAz/DQoK7g4J"
    "CTYAAAAAAAAAAgAAAAAAAAACAAAAAgoKChgNCgrpDQsL/w0LC/wNCwv/DQsL/wwKC/8JCAn/BQUI/wQECv8DBA3/AgUR/wEG"
    "Fv8BBhj/AQcc/wEIIP8ACCP/AQgk/wAJJ/8BDDP/ABNH/wEdY/8BKIH/ATGa/wE4rf8CPbn/Aj++/wI+v/8CPLv/Aji0/wI2"
    "rv8CM6X/Ai6W/wIpif8CJXn/Ah9o/wIZV/8BFUz/ARJD/wEQPv8BED7/AA85/wAMM/8ACy//AAst/wAKKf8BCST/AQge/wEH"
    "Gf8CBRL/AwQM/wYFCf8JBwn/DAoK/w0LC/8NCwv/DQsL/A0LC/8NCgrpCgoKGAAAAAIAAAACAAAAAwAAAAANCwu5DgwM/w0L"
    "C/sNCwv/DQsL/woJCf8GBQn/AgQM/wEFFP8ACR7/AQsp/wELLf8ADTX/ARFB/wEUSP8BFU3/ARdW/wEcZf8CJnz/AS6W/wIy"
    "pP8BNan/ATOk/wIvlv8BKoj/ASZ9/wEicf8BHmf/ARxg/wEbW/8BGlf/ARdR/wEXTf8BFkv/ARdK/wIWR/8CFkX/ARRD/wIU"
    "Qf8CE0H/AhVI/wEaW/8BIHH/ASJ7/wEgc/8BG2P/ARdV/wATS/8BED3/AQ0u/wEJH/8BBhX/AgQM/wYFCf8LCQr/DQsL/w0L"
    "C/8NCwv7DgwM/w0LC7kAAAAAAAAAAwAAAAAMDAxUDgwM/w0LC/sNCwv/DQsL/woICv8EBQr/AQUR/wEIHP8BDSv/AAs0/wES"
    "RP8BI2j/ACRz/wEfbf8BG1//ARpZ/wEbXP8BHV7/ARta/wEYTv8BFEP/ARE6/wEPNP8BDi//AQwr/wELKf8BCiX/AQsj/wEK"
    "If8BCR//AQgb/wEHGf8CBxj/AQYV/wEFE/8CBBH/AgQR/wEED/8CAwr/AgMH/wEDB/8CBQ//Agsi/wEWRv8BJnr/ATCb/wEs"
    "lv8BI3z/AR1m/wEXUP8BETn/AQwn/wEHGf8BBA7/BAQI/woICf8NCwv/DQsL/w0LC/sODAz/DAwMVAAAAAAAAAABDQsLyQ4M"
    "DP4NCwv8DAsL/wkICf8DBAr/AQUT/wEJHf8BDiz/AQw1/wEqa/8DVcT/Aka+/wI7q/8CMZL/AyZz/wQcUv8EFDv/Aw0n/wMI"
    "Gv8CBRP/AAQP/wADDf8AAgz/AAIL/wACCv8BAgr/AQIK/wECCf8BAgn/AQIJ/wECB/8BAgb/AQEG/wEBBf8AAQX/AAEF/wAA"
    "AP8AAAD/AQQX/wEJNf8BDVD/ARBf/wESYv8BEFn/AQ5P/wEUU/8BH27/ASiD/wEkef8BHGH/ARVI/wEPMv8BCiP/AQYW/wED"
    "Df8EBAf/CggJ/w0LC/8NCwv8DgwM/g0LC8kAAAABDAwMPQ0LC/sNCwv+DQsL/wkICf8DBAn/AQQQ/wIIGv8BDSf/AQwv/wIi"
    "Wf8EXNb/Ajit/wIkeP8EHFn/BhlI/wkXPv8LFzn/DBYz/w0VLv8NEif/DhEh/w4PGf8MDBP/CQkQ/wcHDP8EBQn/AgMF/wEB"
    "A/8AAAH/AAAA/wAAAP8AAAL/AAAB/wAAAf8AAAL/AAAA/wAAAP8AByb/ARFj/wEclf8BKbz/ATLU/wE24f8BOun/ATzs/wE7"
    "6P8BNdT/ASir/wEghP8BG2P/ABhT/wEVSf8BDzX/AQsm/wEIG/8BBRP/AQML/wQEB/8LCQr/DQsL/w0LC/4NCwv7DAwMPQwL"
    "C4sODAz/DQsL/AoICf8DAwj/AQQO/wIHFv8CCR//AQ4s/wELLP8CQZ//Ajuv/wIhav8EHlb/CBlA/woUMf8LECX/DA4c/w0N"
    "Fv8MCxL/DAsQ/wwKD/8MCg//DQsQ/w4MEf8ODRP/Dw0U/w4OFf8NDRX/DA0W/wsMFf8FBw3/AAAA/wAAAP8AAAL/AAAA/wAD"
    "EP8BEVz/ARyX/wEsxv8AN+P/ATzr/wE+7f8APvL/AD/3/wBB+P8AQfj/AEL6/wFE+/8BQvT/ATbP/wAddP8ADzT/AQ4z/wEL"
    "KP8BCB3/AQYV/wEEDv8BAgj/BQUH/wwKCv8NCwv8DgwM/wwLC4sMCwvFDQsL/w0LC/0GBgj/AQML/wIFEv8CBxj/Agog/wEM"
    "Kf8BEzj/A0Gr/wImeP8FHlT/CRc9/wsVLv8MEiX/DA8d/w0NGf8NDRX/Dg0S/w0LEP8MCg3/CwkM/woIC/8JCAr/CQcJ/wkH"
    "Cv8JCAv/CwkO/wsKEf8NDBb/ExUm/wwQHf8AAAH/AAAA/wEGIP8BFnj/ASOu/wE13P8BOun/ATvt/wA/+v8AQ/b/AkHh/wQ8"
    "y/8EPcX/BEHP/wNG6P8ASP3/AET8/wBD+P8BRfj/ASiR/wEJI/8BCif/AQgd/wEGFv8BBBD/AQML/wICBv8JBwj/DQsL/Q0L"
    "C/8MCwvFDAsL8w0LC/8OCwv/BQUJ/wEDDv8CBRP/AgcZ/wIKIP8CCiL/ARhH/wM2mv8HHlT/CRk+/wwWMv8OFCr/DhEf/w4O"
    "Gf8NDRT/CwkO/woIC/8JBwr/CggJ/woICv8KCAr/CggL/woICv8KCAv/CggL/woIDP8KCA3/CgkP/wsJEP8VGjL/BQcJ/wAE"
    "Hv8BGID/Aiq6/wE35P8BOOf/AD72/wNA5P8IMJf/DB9R/w4UKf8ODxn/Dg4X/w4RHP8KFCz/Cylm/wZDvf8BS/3/AEL3/wBI"
    "//8AKJL/AAcZ/wEJIP8BBhf/AQQS/wEDDf8BAQf/BgUH/w0LC/8NCwv/DAsL8w0LC/8NCwv/DgsL/wUFCv8BBA7/AgUT/wIH"
    "Gf8CCiH/Aggc/wEeVv8ILnv/DBk8/w0YNf8QER7/EAwS/xARHv8ODRb/EA4U/ywqNf8sKTL/IR8k/xkXGv8SEBL/DgwO/wsJ"
    "Cv8LCgv/CwkL/wsJC/8KCQz/CgkN/wsKEP8KCQ//ExYp/w8XOf8AD2T/Aiq6/wM54/8BOeb/AUHz/wgynf8NFCz/EAsL/w8K"
    "Df8ODBT/Dg0X/w4NGP8NDRj/HBoo/xALEf8ODRT/Cy5o/wRQ7P8ARff/AUr//wEebv8BBRP/AQgb/wEFE/8BBA//AQIJ/wUF"
    "B/8OCwv/DQsL/w0LC/8NCwv+DQsL/w0LC/8FBQv/AQQP/wIGE/8CBxj/Awof/wIHGf8EH13/DiVb/w8YM/8REiD/CiZc/wYq"
    "a/8PCAX/EBAY/xEPE/8uLDX/ODU//zk2P/86Nj//NzM8/zQwOP8lIij/CwkK/wwKDP8LCQv/CwkM/wsKDf8MChD/CgkP/xUY"
    "Lf8OHV//ACCd/wM44P8COub/AkDn/wsjYP8UDg3/GBUd/w4OGf8QEBr/Dw4W/w8OFv8MCxP/Gxoo/z5AWP8MDhz/DhAg/w4J"
    "EP8NJUn/A1Hp/wBI/f8BQ+f/AA0x/wEGF/8BBhX/AQQQ/wACC/8EBAj/DgsL/w0LC/8NCwv+DQsL/w0LC/8OCwv/BAUL/wEE"
    "D/8CBRP/AwcX/wMJHP8BBxv/CyJZ/xQgRP8SEyP/DidT/wRW2P8DW+r/ByVa/xEHAf8PDxX/CggJ/wsJCv8ODA3/FBEU/xoX"
    "Gv8iHyT/Hhwf/w0LDP8NCw3/DAoM/wwKDP8MCg7/DQwR/wsKD/8ZHzr/CiOB/wEz1P8DO+X/BEDm/w4eTP8RCgf/ExMe/0tJ"
    "XP8aGCD/Dw0T/xEPFv8RDxf/CgkQ/yoqOv8sLT//CQkV/w8QH/8OEib/DgoW/wsvY/8BUvn/AEz//wEqkf8BAxD/AQca/wEE"
    "Ef8BAgz/BAUK/w4LC/8NCwv/DQsL/w0LC/8NCwv/DgsL/wUFC/8BAw3/AwUR/wMGFf8DBxf/Aggc/xIkUP8XHTP/FRYl/xMd"
    "Nf8TGCf/EiE//wNh8P8JGjv/HBYU/zk3Qf8tKzH/IR4j/xcVF/8QDg//DAkK/wkHB/8LCQn/CwkJ/wsJCv8NCw3/DQsP/w0M"
    "Ev8NCxD/GyhV/wUts/8CON7/BEHu/w4iV/8TDAj/EhIc/wsJDf83NUH/MS86/wwKD/8TEBf/EQ8W/xAPF/8REBr/EA8b/w8Q"
    "Hf8PEB7/EBIk/w0RJv8MDBf/B0et/wBR//8BRNz/AQon/wEGF/8CBRL/AAMN/wQFCv8OCwv/DQsL/w0LC/8NCwv/DQsL/w0L"
    "C/8FBQr/AQMN/wMFEP8DBhP/AwYU/wQLH/8ZIkT/Ghsq/xcYJ/8XFR7/FxIX/xYODf8RLFf/DyNF/x0WFf9DQU3/SEVR/0lF"
    "Uf9HRE//Qj9J/zo3P/8vLTT/JyQq/x8cIP8YFRn/EA4Q/w4MD/8ODRP/EQ8U/xgygP8CMcf/AkDz/worhf8UDQb/EhIb/xMQ"
    "Ff8TEBX/Eg8U/xUSF/8SEBb/ExEX/xIQF/8SEBj/EBAZ/xAQG/8QER7/ERIi/w0PH/8ZI0L/HidJ/wknVP8BV/n/AFD8/wEa"
    "VP8BBBH/AQYW/wEDD/8EBQr/DgsL/w0LC/8NCwv/DQsL/w0LC/8NCwv/BAUJ/wECC/8CBA7/AwUQ/wIED/8JDiL/ISQ8/xsc"
    "Kf8aGCH/GBQZ/w8XLP8VERP/FxAQ/xYPDv8TEhb/EhAS/xcUF/8cGR3/IyAl/ykmLP8wLTT/NTI7/zk2QP88OUL/PztF/yIf"
    "JP8NCw//EA0T/xUXJP8ROKL/ADne/wY+zP8VFBn/FhQY/xUTGP8UERb/FBIW/xMRFv8SEBX/ExEX/xMRGP8TERj/EhAY/xIR"
    "G/8RER3/ERMh/w8QH/8eJUD/P1eS/xwoUP8KFTD/BFTV/wBb//8BJ3z/AQMQ/wEGGP8BAxD/BAUM/w4LC/8NCwv/DQsL/w0L"
    "C/8NCwv/DgsL/wQECf8BAgn/AgML/wMEDv8AAgz/EBIk/ygpOf8eHSj/HB0q/wpNrf8FZPD/DBs5/xgRD/8WFh3/FRIV/xQS"
    "FP8PDQ//DQsM/w0KDP8OCw3/DgwN/xAND/8TEBP/FxUY/x4bIP8UEhb/EA8U/xAMD/8XIj//Cz/B/wFC7v8PKGj/FQ4H/w0L"
    "Ef8SDxP/FhQY/xYTF/8VEhf/FBEW/xMSGf8QDxH/DwwO/xAPGP8SERv/EhMf/xITIv8REyP/Fhsx/xMYMP8MEiz/DhMs/wVI"
    "rv8AY///ATKV/wADE/8BBxn/AAMQ/wQFDP8OCwv/DQsL/w0LC/8NCwv/DQsL/w4LC/8EBAj/AQII/wIDCv8DBAz/AAAJ/xkZ"
    "J/8sLTr/IR4n/x4oPv8WQH//Fzxx/wpk4v8QFif/FhIT/0VDTv9VUV//Qj9J/zYyOv8pJSz/Hhsf/xYTFv8RDhD/DgwN/w0K"
    "DP8NCwz/EQ8T/xIRF/8SDA7/FjBk/wdH4f8HQ9X/DxAZ/0NASP9eW2n/KSYs/xUTFv8XFRn/FhMY/xYUGv8NCQb/BAQQ/wUI"
    "HP8LBwb/EREa/xQUIP8TFCP/EhUm/xEVKP8RFy7/ERo5/w4TLf8GQZr/AGb//wE3n/8ABBX/AQgb/wAEEf8EBQz/DgsL/w0L"
    "C/8NCwv/DQsL/w0LC/8OCwv/BAQH/wEBB/8CAgn/AwML/wAACP8iIi//MDA9/yQlMf8iICn/IRkc/yATDv8XTpX/DlKu/xkP"
    "DP8yMDr/SEVQ/09MWP9WU2D/VlJh/1FNW/9KR1P/QD1I/zUyOv8rKC//IR4j/xQSFv8UEhn/FRAS/xVAj/8ET/f/Czia/xgR"
    "Cv8iICj/TUpW/z89Rf8TERT/GRcb/xgWHf8TDg3/BhQ9/wZM0/8FVur/Bydq/xALD/8UFST/FBYm/xMWKf8TGC3/Exs1/xIc"
    "PP8PFjL/Bj+Z/wBs//8BOJr/AQQV/wEIG/8ABBL/BAUN/w4LC/8NCwv/DQsL/w0LC/8NCwv/DgsL/wQEB/8BAQb/AgII/wMD"
    "C/8AAAT/Jyk4/zY2Rf8oKDT/JiYy/yIiLv8fHyn/Hxwi/x8nOf8dGyH/GBUa/xYUF/8YFRn/HBkd/yMgJf8pJi3/MS40/zs4"
    "Qf9BP0v/SEVT/0RASv8YFRr/FBIZ/xcWHf8QS7b/BFT9/w8sZv8cFA7/GBcd/xIPEv8VExb/Ghgc/xkXHP8ZFx3/EA0T/wtX"
    "zv8OdP//Cm3//whS1f8ODRb/EhQj/xMWJ/8UFyv/FBkw/w4TKv8NFTP/DxY2/wZDpf8Bb///ATKH/wADFf8BCBv/AAQS/wQF"
    "DP8OCwv/DQsL/w0LC/8NCwv/DQsL/w4LC/8EBAb/AQEG/wECCP8CAwv/AAAG/xYbKP9JT2f/JiUy/ycnM/8mJjH/JCUw/yIh"
    "K/8gHSP/Hx4l/x8dJP8eGyH/HBke/xoXG/8XFRn/FhIV/xETG/8NDA//FQ4L/xkRDf8ZFxz/FhUb/xYSGP8aIDP/DlXW/wZY"
    "+f8TJEn/HRcV/x0bIv8eGyD/HRof/xsZHv8bGR//GRcd/xUWH/8agOL/EYD//w11+f8NZ+H/CxAl/w8OGf8TFyr/FBgt/xYc"
    "Nf88WJH/N1mY/xAbQv8CSrz/AHD//wEnaf8ABBb/AQgZ/wAEEP8EBQz/DgsL/w0LC/8NCwv/DQsL/w0LC/8OCwv/BAQH/wEC"
    "CP8BAgr/AQMM/wMFEP8AAQn/NEFT/1Fddv81OEv/KSc3/yMgLP8hICn/ICAq/yIhKv8jISr/IR4m/x8cI/8dGyH/HBoi/x0T"
    "D/8TOXT/CEus/w0ZNP8INoL/EhQe/xkXHv8YExf/HC9T/w1h8f8IYPT/FSE8/x4YGf8gHiT/Hhsg/x0aIP8dGiD/HRsh/x0c"
    "JP8ZEhn/IlJ0/yCS6f8Wi/z/EIL//w1Yt/8MCxn/ERMl/xMYLv8WHDf/JDZh/yU7bv8NHUv/AV7h/wFv+v8BGEX/AAYb/wEH"
    "GP8ABBD/BAUM/w4LC/8NCwv/DQsL/w0LC/8NCwv/DgsL/wQECf8BAgv/AgQO/wIFEf8CBhT/AgcW/wAEEf8mNET/Slxv/05g"
    "df9JWG3/PUVY/y4wQP8kIi//Hxwn/x4bJf8fHif/IB8n/yAfKP8eFRL/EUCH/wx3//8La/z/Clzg/xUUHP8bGiT/GhQY/x4+"
    "d/8Oa/7/Cmf0/xQgO/8gGhv/FRMY/x4bIP8hHyT/Hhwi/x8cI/8fHSX/HR0n/xsXIf8cICr/ImGN/xqZ//8QiP//DlKn/wwL"
    "Gv8RFi7/FBw2/xAZN/8PFzb/CCZl/wF2/f8CYNH/AAko/wEJIP8BBhb/AQQR/wQFDP8OCwv/DQsL/w0LC/8NCwv/DQsL/w4L"
    "C/8EBQv/AAQQ/wEGFP8CBxn/AQkf/wEHGv8BBhb/AAAP/wADFP8LFCL/IC89/zVJWf9HW2v/TV9u/0lWYf8+Q0z/Li0y/yId"
    "If8cGSL/GxEQ/xFLmf8Mdvz/DHH//wxRu/8aFRj/Hh4q/xwXHv8pVaL/DnP//w9z/P8UJkr/HxgZ/1tcaf97fIv/Liw0/x4c"
    "I/8hHyj/IB8o/x8eKf8eICz/Gxsp/xkRGv8lZ5H/G5///xCN//8OSpP/DQsc/xMbN/8VIUT/Ehs9/wQ+oP8Dhv//Az+Q/wAE"
    "Hf8BCyL/AQYX/wEFEf8EBQ3/DgsL/w0LC/8NCwv/DQsL/w0LC/8OCwv/BAYO/wAGF/8BCR//AAgf/wAHIP8BF0v/ASd2/wIa"
    "Tf8CCR7/AAQU/wAAA/8AAAD/AAIL/wwXMv8gPHT/NVqs/0lrsP9MaZn/S152/zU4Q/8RY77/BXj//wdw//8KRaD/GA8Q/xcY"
    "Jf83Nk7/L3jc/w15+v8TgP//FDhu/yEZGP9aW2n/NzU+/yMgKP8kIiv/IyIr/yIhKv8hISv/ISEt/x8hMP8dHzD/GhMg/yZt"
    "mP8bpf//D47//ww/f/8PDyj/FiRJ/wwcTv8Caun/BYD1/wIbTP8ACSX/AQoh/wEHGP8ABRT/BAYO/w4LC/8NCwv/DQsL/w0L"
    "C/8NCwv/DgsK/wQIFf8ABx3/AAkm/wEYVP8AMov/AmHu/wFR//8CRu//ASJy/wEYWf8CLIf/Ajiq/wJBzv8AROL/ADzZ/wAt"
    "sv8AIX//Cx5R/x0qNv9zfpP/XJLB/z6X3/8olff/JmSr/zo/Uf9MUGv/Qn/B/xOU/f8Xg/b/F4r//xRWqP8ZERT/HBoi/yIf"
    "J/8nJS7/JCQs/yIiK/8lJC//JCQw/yMjMf8jJTT/ICM0/x4iNv8bFyn/KHSg/xup//8OkP3/E0F+/xMUMv8FP5z/B5T//wRT"
    "qf8ACCv/AQ4u/wAJIv8BBxv/AAYW/wQGD/8OCwv/DQsL/w0LC/8NCwv/DQsL/w4MC/8EBxX/ABE+/wFDuP8AV/b/EYr//wiK"
    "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"
    "mv8ABRj/AQgd/wADDv8EBxT/DgsK/w0LC/8NCwv/DQsL/w0LC/8ODA3/BAEG/wA4m/8BWOP/AAon/wANLv8ACyf/AQki/wEI"
    "Hv8CBxn/AgUT/wMGFP8AAAH/Dx4l/y1mjP9Fe7v/VGKT/0tGYP9IRFf/SUdZ/0lHWP9KRlb/TEhY/09LXf9OS1//TUpg/0tK"
    "Y/9LTGv/SU1y/0dPe/9FUYX/QVKN/zFIkf8pRp//Omq//0Ke6v89suz/Qbz0/z3K/f85zv//Nsb//zLA/P8srvD/IGyj/w0u"
    "Xf8ADDj/AAsx/wERMv8BDSz/AQ0q/wENLP8BBxv/ATOT/wBa//8BVv//AR5i/wEFE/8ABxv/BAYP/w4LC/8NCwv/DQsL/w0L"
    "C/8NCwv/DgsL/wQGEP8ABRj/AUzS/wE5mv8BAhL/AQwo/wEIHf8CBxn/AgYV/wMHFP8AAAb/LU5d/1GX1f86UYj/JSEz/0M/"
    "Uf9WVWv/VVJk/1pWZ/9cWGn/XFhp/1tXaP9bV2j/WVZp/1lXbP9ZWHD/V1h1/1VZev9SWX7/TliE/0pYjv9IXJ7/Q2Gw/zhg"
    "wv8rZt//GnPj/w8/ov8WZOP/HHC2/ySh+f8Wmf//CH32/wRXwP8BKWr/AA0z/wAMLP8BDy7/AQ0r/wEMJ/8BDCf/AQcc/wEh"
    "XP8BWez/ATml/wETQP8BBhT/AAUU/wQGDf8OCwv/DQsL/w0LC/8NCwv/DQsL/w4LC/8EBhD/AAMQ/wELJv8BSdL/ASZ0/wEC"
    "Cv8CCB3/AgYW/wMHFf8BAAf/IzlC/1qRwP9TX5X/UlBt/01NY/8hISj/V1Nj/2pmeP9taHj/bGh5/3Juf/94dIf/eneJ/3d1"
    "if91c4n/c3OO/3Fykf9wdJf/cXih/3B7qf9peq//XnSv/0dgmf8qQW3/HjNU/yBcqv8ISJn/ADbQ/wAqgP8IKFj/H32+/yiw"
    "/P8br///DpP//wpoxP8DKmT/AAco/wAKJ/8BDiv/AQsl/wEKI/8BDSr/ARE1/wEEFP8BBRT/AQYV/wADDv8EBQv/DgsL/w0L"
    "C/8NCwv/DQsL/w0LC/8OCwv/BAUM/wAEE/8BAw7/AQkh/wE6tf8BJHX/AgMK/wIGFP8CAg3/BBUn/xRgxP8DG2L/JiMp/1xd"
    "d/9oZXv/VlNi/zQyOP9+eYr/fXqJ/42Lm/+EgpH/cG98/2tqdv9ra3b/bW16/21tfv9qbH3/Zmp7/1hcb/9ESVr/LDI//xMW"
    "Hf8CAgP/AAAA/wAAAP8AAA3/EEJ6/wI5tP8CTMX/AAYg/wAJM/8TN2j/K4rC/yu1/f8Zrv//D5T7/wpgsf8DHk//AAYm/wAN"
    "Kf8BDCb/AQoi/wEIG/8BCBz/AQYW/wEEEP8AAwz/BAUJ/w4LC/8NCwv/DQsL/w0LC/8NCwv/DgsL/wQFC/8AAw3/AQUS/wED"
    "Dv8BBBD/ASeA/wIhcf8CBhf/AwUK/wNOu/8ARvf/AEP6/wAQU/9IQkT/eHaL/398jv8+PET/cW57/5iWp/9ISE7/Dw8Q/wAA"
    "AP8AAAD/AAAA/wAAAP8AAAD/AAAA/wAAAP8AAAD/AAAA/wAAAP8AAAD/AAAF/wEDCf8BBQ7/AAIM/wQbRP8DNpf/AVjc/wIS"
    "Lf8CDin/AAck/wAIMP8VP3H/LZTO/yq5//8Xrf//D4zu/wdFjf8ACzX/AAsq/wENKP8BCh//AQcY/wEGE/8BBA7/AAMJ/wQE"
    "B/8OCwv/DQsL/w0LC/8NCwv/DQsL/w4LC/8EBAn/AAIK/wEDDP8BBBD/AQUQ/wEAA/8CETz/AQ5B/wQiSP8CW/f/ADfd/wM6"
    "4f8BOc//Gxwl/4aCk/+RjqD/ZWNu/2Jga/9IR07/AAAA/wAAAP8BAAL/AQED/wEBBP8BAgT/AQIF/wECB/8CBAn/AgMH/wID"
    "B/8CAwn/AAEI/wADC/8BBA3/AQYT/wAACv8BEzn/AjSN/wJh2v8DESz/BAkf/wUNIf8EDSL/AAUg/wELM/8aToL/LaPh/x+0"
    "//8Qnv//C2vG/wEcU/8ACiv/AQ0o/wEJG/8BBhP/AQQN/wACB/8EBAb/DgsL/w0LC/8NCwv/DQsL/w0LC/8OCwv/BAQI/wAB"
    "CP8BAwr/AQML/wIEDf8BBRD/AgQK/wIABP8FNW3/Al39/wA73/8BNNT/AU3y/wUbRf+EfYT/pKK1/46Mm/8wLzT/AwID/wIC"
    "Av8BAQP/AQQH/wEECP8AAgf/AAIJ/wADC/8BBA//AAAH/wADDP8AAwr/AAQO/wIOI/8ABRv/AAcY/wAGIP8PTnr/AhlF/wM7"
    "k/8KbMv/Awgb/wUJG/8FCRj/BAgY/wULG/8DDB//AAEd/wYWQf8gb6n/JrH6/xar//8OiOj/BC5x/wAJLf8BDSb/AAcX/wEE"
    "Dv8AAgf/BAQG/w4LC/8NCwv/DQsL/w0LC/8NCwv/DgsL/wQEB/8AAQb/AQII/wECCf8BAwr/AgMM/wIGEf8BAAL/Cjhe/wRo"
    "//8AQeT/ADPV/wNW+P8AKWL/gnl9/7a2yf+rqrr/Hx4i/wAAAP8BAQP/AAMI/wAABv8AAA3/AQkV/wEIFf8BCBj/AA4q/w04"
    "W/8BCyD/AQYR/wAACv8ee6f/HHOk/wAAHf8PToH/IJfU/wELPP8IWbH/D1mT/wMADf8FChj/BQcT/wUHEv8FBxL/BAcT/wUL"
    "Gf8BCRz/AAIi/xA6b/8knuP/GbH//w6R9v8ENX3/AAgr/wALIf8BBRH/AAII/wUFBv8OCwv/DQsL/w0LC/8NCwv/DQsL/w4L"
    "C/8EBAX/AAEE/wECBv8BAgf/AQII/wIDCv8CBQ3/AAAE/w8vR/8Kdvz/AEnq/wE42f8GYvn/ATNm/4yChv/GyNn/urrH/ygo"
    "K/8AAAD/AgMF/wABDP8dbpf/EEhz/wAAGP8AByL/AAAb/xxsnv8wtOf/AQYl/wEHFP8AAw//Ci5U/zC98v8sseT/Krfz/woz"
    "ZP8CGVf/Fm6z/wcZL/8DBBL/BQcT/wQFEP8EBQ//BQUO/wQGEP8DBQ//AwcT/wQLG/8AAxv/BRhH/xyGy/8ZsP//DpH2/wMr"
    "bf8AByP/AQgX/wEDCf8FBQb/DgsL/w0LC/8NCwv/DQsL/w0LC/8OCwv/BAQF/wAAA/8BAQT/AQEG/wEBBv8BAgf/AgQK/wAB"
    "C/8LExn/G4Hg/wBX+f8APeD/Dn7//w82U/+poqr/0tXm/8DBz/8gHyP/AAAA/wIEB/8AAAf/G2mX/zzX//8dZpz/Djhx/x90"
    "qv8+1///EUl//wACGf8BBhL/AAUR/wAAE/8FIEb/FFmD/wcqV/8AASH/DEKC/wkgPv8CAQ3/BAcU/wQFD/8EBQ7/BAQN/wQE"
    "Df8EAwr/AwQO/wMFDv8DBRL/AwoZ/wAHHP8BCzb/F3zD/xav//8LfuP/ARRF/wEIGv8BBAz/BQUH/w4LC/8NCwv/DQsL/w0L"
    "C/8NCwv/DgsL/wQEBP8AAAL/AQED/wEBBP8BAQX/AQIG/wICCP8DBg3/AAAB/yVUcP8Pf/7/BG7//xOJzf8vNDz/293q/9re"
    "7f+3ucb/Dg0Q/wEBAv8AAQP/AAQL/wABG/8ZYpX/N8X2/znL/f80vvD/FFOK/wAFKP8BCBj/AAMM/wACC/8BBhD/AQQT/wAA"
    "FP8AAA3/BiBN/xQ/af8BAAf/BQgV/wUFD/8EBQ7/BAUO/wQEDv8EBA7/AwcZ/wMDCf8DBQ//AwQO/wIFEf8CCRj/AAge/wEQ"
    "Pf8Widj/EKf//wVJmv8AAhn/AAYO/wQFBv8OCwv/DQsL/w0LC/8NCwv/DQsL/w4LC/8FBAX/AQAC/wEBA/8BAQL/AQED/wEB"
    "Bf8CAgb/AgMI/wMFDP8EAgH/YYil/0GSv/8eN0X/pqSt/+bs+P/y9///gIKK/wEABP8HBwn/AAAB/wACBv8BBQ//AAAX/wET"
    "Ov8GKFL/AA85/wACHv8BCRj/AQUP/wMEC/8CBAr/AAIJ/wAACP8AAAf/BAss/zR0rf8NHjP/AgMO/wQGEf8EBRD/BAUP/wMG"
    "E/8DAQD/Ahlg/wE1y/8DBhb/AwML/wMEEP8CBRH/AgUU/wIKHf8AAx//CDVw/xSn/v8Jc9X/AAgm/wAEC/8FBQf/DgsL/w0L"
    "C/8NCwv/DQsL/w0LC/8OCwv/BgUF/wEBAv8BAQL/AAAC/wABA/8BAQP/AQEF/wICBv8FBQn/AAAC/zo3O/+6t8T/v73F/+/1"
    "///x9v//x8vU/xwbHf8ODBL/CwsN/wAAAP8AAAP/AQIG/wEGDf8BBA7/AAEN/wEFEf8ECBL/AQQL/wAAAP8AAAD/AAAA/wED"
    "Df8UGi3/M0Nq/2im4/82aIb/AAAA/wUIFP8EBhT/BAcV/wMHFv8DBA7/Aw4w/wE+3v8BQ/r/AiiZ/wICBv8CBhX/AQUS/wEG"
    "Ff8BCBv/AAsm/wETQP8Sjur/C4Ln/wELKP8BAwf/BgYI/w0LC/8NCwv/DQsL/w0LC/4NCwv/DQsL/wkICP8DAwP/AQEC/wEA"
    "Av8AAAL/AQEC/wEBA/8BAgX/AgIF/wUGCv8AAAD/jI+V/6usuP97eoD/a2xy/w0MDv8FAwj/FRMY/xQSGP8EBAX/AAAA/wAA"
    "Av8AAQT/AgMH/wMFCf8AAAP/AAAA/wAAAv8bHSf/SU5e/3B8lf+OoMT/mLXk/5vL//9utOT/BR5Y/wMVQv8DDCT/AgUQ/wIC"
    "DP8CBhP/AQYW/wE9v/8BS/v/AEDl/wBA9f8BGmT/AQML/wEIHv8BCR7/AQwk/wADHv8CGEj/E6L+/wdjuf8AAQ7/AgUJ/wcG"
    "CP8NCwv/DQsL/w0LC/4NCwv/DQsL/w0LC/8LCgr/BwYG/wMDA/8BAQL/AQAB/wAAAv8BAQP/AQED/wICBP8DAwb/AwMG/xAQ"
    "Ev/Gxsz/rq28/3l1g/9UUlr/HRwh/wQCBv8GBAn/CgkP/wMCBP8BAQH/AAAA/wAAAP8AAAD/DQ4V/0tOWf+TmKv/vsnh/8rY"
    "9f/D1vj/tMz0/6PD9v+PzvX/HzVI/wAGIP8EHFH/AiRs/wIpb/8CJGP/ARE7/wIzif8CXv//AU7v/wFJ7/8AQ/D/AT/l/wEP"
    "OP8BBBX/AAUe/wAKKP8FJFT/EoTU/w6E2v8BFDf/AQII/wMEB/8KCAn/DQsL/w0LC/8NCwv/DAsL8w0LC/8NCwv/DQsL/wsJ"
    "Cf8GBQX/AgIC/wEBAf8BAAH/AAAC/wEBAv8BAQP/AQED/wQEB/8AAAH/JSUm/9XW2v/Pz97/s7HB/6qptv+BgYr/UVBW/zAu"
    "NP8cGyH/EBAV/xkZIP89Pkj/eX2K/7zD0v/e5vj/2eP4/8vX7v/B0Oz/tsjq/63G8v+o4P//OFhr/wAACf8FCBP/AgMJ/wIF"
    "EP8BEC7/ARlM/wIziv8Dbfz/AWH3/wFY+P8BUvz/AEfu/wBI/P8BM7j/AiZn/wRAjP8IV6X/DG2+/whKjP8ACij/AAIM/wID"
    "CP8GBQb/DAoK/w0LC/8NCwv/DAsL8wwLC8UNCwv/DQsL/Q0LC/8NCwv/CQcH/wQDA/8CAQL/AQEB/wEAAf8AAAH/AAAC/wEB"
    "Av8BAQP/BQUI/wAAAP8hISH/vb7B/93e6f+9vcz/w8PS/87O2//GxtP/wcPQ/4mJlP+Zm6f/6vH//+jv/v/f6Pj/1N7w/8/b"
    "7//K2O//xdHw/8Td/v+y5fz/QF5u/wAACP8ECBT/AgUQ/wIHFP8CCBj/Agod/wEDFv8GVqr/Bn3//wNw/P8DZPX/A1Xe/wFV"
    "/f8ASfH/AUr+/wEtif8CIE3/ARlD/wAFIP8AAAr/AQQO/wADCv8DAwX/CggJ/w0LCv8NCwv9DQsL/wwLC8UMCwuLDgwM/w0L"
    "C/wNCwv/DQsL/wsJCf8HBgb/AwMD/wICAv8BAQL/AAAB/wAAAf8AAAH/AQEC/wEBA/8FBQf/AAAA/wcHCP99fX//2tvh/97f"
    "6//Nz93/ycza/9LV5P/DxtT/gYSU/+jv+//d5PH/3eTx/9vj8//Z4vX/1+j//870//+Yytb/Kz9N/wAABf8ECBL/AgUO/wIE"
    "Dv8CBhL/AgkZ/wEJHv8DGj7/EYnu/wuK/v8IcuX/AiBS/wILIv8DN4b/AVb6/wBO/v8BK5f/AAEO/wAFGv8BBhT/AQUP/wAC"
    "CP8CAgX/CAcI/wwKCv8NCwv/DQsL/A4MDP8MCwuLDAwMPQ0LC/sNCwv+DQsL/w0LC/8MCgr/CQgI/wQDA/8DAwL/AQEC/wEB"
    "Af8BAQH/AAAB/wAAAf8BAQL/AQEC/wQEBf8CAgT/AAAA/x8fIf9/foH/xsjN/+Pm8P/m6/f/7/b//6+2x/+mr8b/3Ov//93v"
    "///Y8v//x+z+/5rF0/9LbHj/BQsZ/wAABf8EBw//AQMK/wEDC/8CBA3/AgYQ/wIJGf8ABRz/CSpR/x6k9f8Vof//C1mm/wAA"
    "Gv8BDiv/AQwn/wFX4v8AWP//ATi2/wAGGP8BBxn/AQQO/wACCP8BAgX/BwYH/wwKCv8NCwv/DQsL/w0LC/4NCwv7DAwMPQAA"
    "AAENCwvJDgwM/g0LC/wNCwv/DAoK/wsJCf8IBwf/BQQE/wICAv8CAgL/AQEB/wEBAf8AAAH/AAAB/wABAv8BAQL/AgID/wYG"
    "B/8AAAD/AAAA/wgICv83Nzr/aGlt/42Plf+tsLX/lZyq/4GTqv9xiZ3/T2l5/yY5RP8DBxH/AAAA/wICCf8EBgz/AQIH/wEC"
    "CP8BAwj/AQQK/wEFD/8CCRf/AAge/wkfQf80tOz/HbD+/xeF0/8AEDj/AAEb/wIlW/8DafP/AWL+/wE2o/8AAhD/AQYW/wAC"
    "C/8AAgb/BAQF/wsJCf8NCwv/DQsL/w0LC/wODAz+DQsLyQAAAAEAAAAADAwMVA4MDP8NCwv7DQsL/w0LC/8MCgr/CgkJ/wgH"
    "B/8FBAT/AwMD/wEBAf8BAQH/AQAB/wAAAf8BAAH/AQEC/wEAAv8BAQL/AgME/wUFB/8BAgT/AAAA/wAAAP8AAAD/AAAA/wIC"
    "Bf8BAAH/AAAA/wAAAP8AAAD/AgMH/wQGCv8CAwf/AQIG/wECBf8BAgb/AQIG/wEDCP8BBQ3/AgcU/wINH/8AAyH/QJCy/zjR"
    "//8esPr/GYrS/w9iqP8Kfur/BXn7/wJs//8BHlr/AAIN/wAEEf8BAgj/AgIF/wkICP8MCgr/DQsL/w0LC/8NCwv7DgwM/wwM"
    "DFQAAAAAAAAAAwAAAAANCwu5DgwM/w0LC/sNCwv/DAoK/wwKCv8MCQn/CwkJ/wYFBf8CAgL/AQEB/wEBAf8BAQH/AAAB/wAA"
    "Af8AAAH/AAEB/wEBAv8BAQL/AgID/wMDBf8FBQb/BQUH/wQEBv8CAwb/AgMG/wMEB/8EBQj/AwQH/wECBf8BAgT/AQID/wEB"
    "BP8BAQT/AQEE/wEBBf8BAgf/AQQK/wIGEP8CCRj/AQcd/xAfPf9Zv9z/P9X//yS9//8ZsP//EJr//wuP//8ERpv/AAIR/wAF"
    "Ev8AAgr/AQIF/wYFBv8MCgr/DQsL/w0LC/8NCwv7DgwM/w0LC7kAAAAAAAAAAwAAAAIAAAACCgoKGA0KCukNCwv/DQsL/A0L"
    "C/8NCwv/DAsL/wwKCv8JBwf/BgUF/wQDA/8BAQH/AQEB/wEBAf8BAAH/AAAB/wAAAf8AAAH/AQAB/wEBAf8BAQL/AQEC/wEB"
    "Av8BAQP/AQED/wEBA/8BAQL/AQEC/wEBAv8BAQL/AAAC/wAAAv8BAQL/AAED/wEBA/8BAQP/AQEF/wEDB/8BBAv/AQYQ/wIK"
    "Gf8ABRr/DRo2/0GDnf87rdn/JKLi/xWCzP8HPHL/AQMQ/wEEEP8AAwv/AQEG/wIDBP8KCQn/DQsL/w0LC/8NCwv8DQsL/w0K"
    "CukKCgoYAAAAAgAAAAIAAAAAAAAAAgAAAAAOCQk2DQoK7g4MDP8NCwv7DQsL/w0LC/8NCwv/CwoK/wsJCf8HBgb/AwIC/wIC"
    "Av8BAQH/AQEB/wABAP8AAAD/AAAA/wAAAP8AAAD/AAAB/wAAAP8AAAD/AAAB/wAAAP8AAAD/AAAA/wAAAf8AAAH/AAAB/wAA"
    "Af8AAAH/AAAB/wAAAf8AAAH/AAAB/wAAAv8AAQP/AAIG/wEECv8BBQ7/AQgV/wAEFP8AABD/BQ0g/wUTJf8BBRL/AAAE/wAD"
    "Df8AAgn/AAEF/wQDBf8KCAn/DQsL/w0LC/8NCwv7DgwM/w0KCu4OCQk2AAAAAAAAAAIAAAAAAAAAAAAAAAAAAAADAAAAAA4J"
    "CTUNCwvmDgwM/w0LC/wNCwv8DQsL/w0LC/8MCgr/CwkJ/wkHB/8IBwf/CAcH/wcFBv8FBAT/BQQE/wQEBP8EBAT/BAMD/wQD"
    "BP8EAwT/BAMD/wQDBP8EAwT/BAMD/wQDBP8EAwT/BAME/wQEBP8EAwT/BAME/wQEBP8FBAT/BAQE/wQDBP8EAwT/AwMF/wQE"
    "Bv8EBAf/BAUI/wQFCv8FBw7/BQoR/wMGDf8DAwr/BAYM/wQHDf8EBQj/BAQG/wYGB/8LCQn/DQsL/w0LC/wNCwv8DgwM/w0L"
    "C+YOCQk1AAAAAAAAAAMAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAMAAAAACQkJGg0LC7cODAz/DgwM/w0LC/8NCwv8DQsL/Q0L"
    "C/8NCwv/DQsL/w0LC/8OCwv/DgsL/w4LC/8OCwv/DgsL/w4LC/8OCwv/DgwL/w4MC/8ODAv/DgsL/w4LC/8ODAv/DgwL/w4M"
    "C/8OCwv/DgwL/w4MC/8OCwv/DgsL/w4LC/8ODAv/DgsL/w4LC/8OCwv/DgsL/w4LC/8OCwv/DgsL/w4LC/8ODAv/DgwM/w4M"
    "C/8OCwv/DgsL/w4LC/8NCwv9DQsL/A0LC/8ODAz/DgwM/w0LC7cJCQkaAAAAAAAAAAMAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAgAAAAAAAAAADgsLVw0LC8INCwv+DgwM/w0LC/8NCwv/DQsL/w0LC/8NCwv/DQsL/w0LC/8NCwv/DQsL/w0L"
    "C/8NCwv/DQsL/w0LC/8NCwv/DQsL/w0LC/8NCwv/DQsL/w0LC/8NCwv/DQsL/w0LC/8NCwv/DQsL/w0LC/8NCwv/DQsL/w0L"
    "C/8NCwv/DQsL/w0LC/8NCwv/DQsL/w0LC/8NCwv/DQsL/w0LC/8NCwv/DQsL/w0LC/8NCwv/DQsL/w4MDP8NCwv+DQsLwg4L"
    "C1cAAAAAAAAAAAAAAAIAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAABAAAAAgAAAAAAAAAADAwMPQ0L"
    "C4gMCgrGDAoK8Q0LC/8NCwv+DQsL/w0LC/8NCwv/DQsL/w0LC/8NCwv/DQsL/w0LC/8NCwv/DQsL/w0LC/8NCwv/DQsL/w0L"
    "C/8NCwv/DQsL/w0LC/8NCwv/DQsL/w0LC/8NCwv/DQsL/w0LC/8NCwv/DQsL/w0LC/8NCwv/DQsL/w0LC/8NCwv/DQsL/w0L"
    "C/8NCwv/DQsL/w0LC/4NCwv/DAoK8QwKCsYNCwuIDAwMPQAAAAAAAAAAAAAAAgAAAAEAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAA"
)

LOGO_PNG_TOP = (
    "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"
    "lqaty+ftj8YYDAzLls3hi19aw+qLvkQq28rx46MMHx9i98cf8+Y7b7Fj50dcf+V0Hr63h+CTPdzzWJlX9mTwEi4zu6Yye3o3"
    "7769lbZ0yN1ftZw5XfjOP+WY71mOhMKji5VdY8Ka9zNYEZxEInF/oWq5dlrIN1e4nH/9Eq5aWKbz+ARnzkhQDpVHX9zNc69v"
    "YUZ3N61NZzCSL+P5abqaz2BhJ9x3I6T6+njg6SpP785y7ZWrKBZyoCHNjWlq1TxqkrzzoXLulDKXrXD50RshN80UHj8sPLBf"
    "qBoPQXBSicT9lciy/XBIgxUWuCMkP8hzPGeY0xSyyC2xxCuT6x/hlS1bmdoxlalyEC+3kx37Cqw5K8/iZB/7d8X8zRsOyaTD"
    "yGiOWhhTKlUYGjpGvmhZ1CP8/E7hH58JWTs3JOkrf/eeZV9VCFWIjAciSCbTqEYj3FoZsbC0CbqS8NowOKkkCzqbuKi7mVlT"
    "mthRNBwtlnn+kiPkhqtc+KsWrljQymNfHOKp7WUe7l9IT3sTO3d/TMJ1cEUZm7As7RE23Brx/OZxHvh1gm/Mq3Lj+VXW/twy"
    "FkEpFoKTUSb1KFOFlGvYNm7pzLSz+o9mYYxDsRqzOVdjrLdArRJgooB9PTFeJGSkxuY9eUbnh4wVhf7hUdKmhiJEsSXE8oWz"
    "hUe+FvLqr4v89SaHmS2GrYM+NwcVlnfDC5+AcT/lIbdeaEOkQjG0tDY3suKs+fQNjzE6XmKsEuFLRBBGxCiuEW77L59CnEU9"
    "Q7EU8fGxiLRViuUy+w+Okk4nGZpQbl6u/OSrMR/uKPOtjYZMyjC7rZGEMewbHOeCNnh2DyTlNEAnWharkEyk6R0aZyBXIOXB"
    "ullVXh9sYM60VnzfRxAqkaUZJZcboZIfYeeoYb5XJeEa5kybxcDQcZCIvQfLDP13wH9+aKhIhhZX2NOfpxop65pdZiRrOKf1"
    "VydzmUEwotSCCmOlgPmNAbfMK/Hk7yGSZlxHGBweZqJUohpUiKIY1xgclC3DDmunh8zLCrgJarWQlANvDXksfy6kajwafahG"
    "FtcTqlGMVfDtpDH0cyzkCIgYCKt4YZneqvL3Oxz2Tng0eqMcOFomnUrS3NiIa5pxXZdqEHCor49d4z5Bu8vViSH+9qNxuhtc"
    "ymFMyjWUaMDTGGstVbWcO62VoWKFGX6RAyMQngoCMGg97RsB3whGI7JUCKOYlGf4zsIijb4wtbUN3/UoVyocz42yv/cIh/qO"
    "ImoZCWLeyPvc0lLlqk6hvxQyu2Mq2XQKiWo4YnCMgyfKtsOjZKXE8pTym8H6cVk9FdBkrykorgFRpc2USGjEl9tL/PYY7M+H"
    "FMdHqUUhvueR8HyqQYBaCyhRGPHWmENvEf5lRoF1rTHHKpaxUnXyOJTp7e2MVsG4lu/1lDgyqrx8HFIORJ92wur4icT9qhYT"
    "RyQMiChLmy0CbOzzODjhknbB95NUgipjhQLF0gRq7cnePe0axqwyUghYnYX17RHJqMBAAEVrCCJLVCtzwZSIx8+ucK4bcfOH"
    "wp5y3SI1BPE8BBFXLUOItMWIgopa8FxlZSogV4kZiT3GQ2FoZJhY6wEgInjGfKbs7SuWeTKs7/S2LuUv2kK+1RFxqGYoIbR5"
    "lplJy2gJbt8jbBuHjAPjoaKOq0aMWKtDju/75xtjzrJg1VqTcupef9Vcoc1YRLVe2hpDrIZQ641jZGNqUUQQhYxXqkTWYoGd"
    "Fdg6DgNlQSNoVIsXW46VlXdywlPHhV2lOvBCBIE4OH7CihgBNn+mlbZR5CQ1oMkoi6bAhVOhWoW+ilCMlNBCOYaJSClG9Tom"
    "sELEpB9M+kJ1sv9odoR2D2anlblZcA0MVGFvCQ6XYTw2WC+JMSYGHFW5QiZ7sydE5GZVDW0ce44NcWxMAqXJUxocyLrQnhRm"
    "pKErDQ1unSpChUoEEyGMnXIVw3pZnHSgwShVCyM1GA2FfGyo4oDrMyk2eKr6r6VS8ZZJOYZkoZD9VI4BxVqjqKitJzpVC9bi"
    "qJKaBNjoKWmn7pixCtVYKcf131CFGKhpPZtbkbpyJQZxjBoxdlIJ+4wc84eCFXLrSZHnhN51mhKlqsQK9jSWNVL/M5ETOpGc"
    "Mj9N4BKZlJf+ULD6P0h6nxXJ+NyHP1TPPufViccBkc+X9P4Xokef8cBn+yIAAAAASUVORK5CYII="
)

LOGO_PNG_CREDIT = (
    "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"
)

LOGO_PNG_SMALL = (
    "iVBORw0KGgoAAAANSUhEUgAAABQAAAAUCAYAAACNiR0NAAAE7UlEQVR42m2V329WZx3AP8/znOec9+3p+6u0vNCywQZqHWJY"
    "2SYNM6NlF5vZLjBootnUkSUu48bFGDMXFy6Ei+k0bmZZdItxxqjEGTFLMHMsiwJhtkEFQpY4hLZAbQtv3/54+55znuecrxcm"
    "u/Li8wd8PjcfBdDX11dNU/9cUeRPFUVeUYDSWuXeI4AxBhCKvEArRe4LytYIgWI5KVbiUvBqFEVHWq3WMrVarR7HlVPlcixa"
    "a9FKC/B/CY2WUCE7b+uVP/9wu/zlG70y0oeE1kq1UjlVq9XqKo6rLxSSfyvprjkNNhdhx/btfP3gE3xi6x006xFXrn3IS6+8"
    "xskzFwHFC19sMDwIs2cX6QEePysuCsvWhvb7xlr7xyxLtQKTi6jxvfs49ORBbs4vcOKdd+g4zefG9/H044+Qt6e5dPEyDZdx"
    "sN5l2Alvziq2bbZ6seOlnep7iKKSaKVEg6xv9MqJY6/LD44e/UhzU4ysK0cydt89cvSJh+XBrVWJlJLDH9Pyk7v+l+erO6y8"
    "/PmSQCiBSCGhEpWI5ju7hA1vP0vpC2/Q7N/I6B0rHPjset6bvMVv/jrJtqhEsxIQRwEvXoUV5+kvGR4b7+HN0x2U0hIEKOUL"
    "qIaKkbzD0j/XeP/2czQH6hyfmOUPE6sMlKHSC1PLml1xxu6m8Kcp4cBIL88+WubdiRV+MemJokgpE0Qy3pfSTjW31zVjIzuZ"
    "CO5iqNlg6vo1cpehfMbiwg3OXfg3X7szJew1DA5X+GRT+NmJNic/yDERtPMItWdjJPdWU371L+gaw67hDWyu1cjsBhJlMBTU"
    "DAxXDF8aywjDGyTakawkfPPlBd6+4nl9t+J3U8Lx+QjzzK7gcEkLHV3COM9sotn70DgPjI4y2+7w3vt/44Mrl3j+UJ2Fzk2+"
    "++uEkxfqnJ8W9u8JGAo8izc89/ZBbA0mLNThb4+VePrhBnd2ltnSH3LucoetOz/D6N3bGShXeX5/yrpkji+/ZChKGwHFpas5"
    "ruM4MOI5O+2ZWRROLweo0ESyo5IyNgDTecxgf0xQWCZ9lZ8/uML3Thkeu1tzfqrLT2e2ECVzXGvlfGVU2Ls54di7CQ99fI2D"
    "x3OCKCKwFv7RhtX6Fhr9A5xvr5G5DJes8tqZDhPXQxo+p2RhoTWPSh3P7BEObFtj/y8LBut16pLyqUbOhVXQeQGRhh4bMpDO"
    "sc3M0VsqM7S+n98ubOKaj7nc9jS8o1wu4wvP7EybI2+l3HSWhU6X9qqiWQJXQGAUEihUZ2mRRCmSzNNVa7hMExSeWDkmbyme"
    "XJfR21mgLYo3PiyDeJqlHDEl+lTBcgpKIVqBslpRl1VwjqbN8N4TBIaVtYT24i3+k+Zcait+vOEm63sCUq0x1jLjQkbjJcqJ"
    "5+9tKBmUiqOoa30W7htUqmRDdWLOom1IDrgsAykoB5rAZ7w4lLJ7QHOsHTLjDJ+uFjzQm3DoInK6LaJtlJkgLNUQuT/WuX90"
    "U276TEHqPLnL8HmOyz3dLGMpc/y+pVjswv2x577YMWA8r0wrziyJz7UNCmt/pGq1Wt05/5bO/Z4h6xiMBBHoD4X+CKyGNIdV"
    "D/OZ4moX8hxuKwtGK66ninlvSXVwOrTBI+qjBTj/XOaKpwqRiqEgkEL1BFA1EGrIBZJccKJwAqkoyUSDUivGmFfLUXCk1Wot"
    "/xexrlTJdCZn1gAAAABJRU5ErkJggg=="
)

LOGO_PNG_ABOUT = (
    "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"
    "AAAASUVORK5CYII="
)

LOGO_PNG_TOP2 = (
    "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"
)

LOGO_PNG_CREDIT2 = (
    "iVBORw0KGgoAAAANSUhEUgAAADgAAAA4CAYAAACohjseAAAbJElEQVR42t2bd5RdV5Xmf/uce++LlVRSSbKCLdmyZRvLAclg"
    "G4fGGANS2xgGMMyAmWHRQJs4DKEZMGmanKYJTVhAQxMbDNiADRhwxMY5KbpkWamkqlKFV/Xeu+/Gs+eP+0rBkflr1pq31lul"
    "eve+umefvc+3v733J+GJLwM4gGq1usgY76WqehmwHDgBEP7fvhTYBuwWkV86l/0qDMPRx6997vX4xVogHxwc7Inj9F2q+g8i"
    "sgRAVZ/kWYLIE58uT7GqJ/1AnunGJ3nqYd9R1RER+Wap5H9xcnKyOWfDkxnoAVm1Wj1dxH5bRE7vGtXdERXVQ/cX1xQ9bKHS"
    "XeCTb8VTfKBP/Fy6l40V5LDNdW5uMaJGRLuWGhFBVe9Xzd8QhuH9c7Yc/hgL5JVK7zpj9PciMqCqafdGUVWcc+R5inPFI5wq"
    "6Jw1+pROkKfx6uH3CGANWAHPCL6BOFZc9/sxUBIwBhIVjPXw/AARo0AmIr6qTjsnF3c6s3fP2SRz/6jVaqeAuRkY6LrYFh5S"
    "8jzvGpgdCtUnMQwRUJ4QtkdarodZXoS4SLEIz0BghLKnECkXXbiKi8+rU00m2LZpmn/7c8iuGYe1EOcC1uL7JcQYDq2ZaXDn"
    "t9vthyn2CzswMFCP4+xWY+QUVc1V1c6FoaojTVPUOXRucapPOIdGBGMMiKDO4fIcBawxGCOISLFJTp/gTSOFcSUjVH0wkfK+"
    "d5/DlW+YB9OPwlQDRkN2bYx41fcjNk8pKkLswPgB1vORYldzEbHO6cOlknfu9PR0ywJqjPdeY8zlh4Ulqo48z7te6xr3OA+I"
    "CJ41WGNI85zcOXLncKrUq1UqlQpZkpLkOVn385LvYURQFNP13pyBZd8gkePCc5bwiQ8sRXdu4u5bZ/jjjS2WuJSjvJRjRPnF"
    "jiKccwWnIMYWm1ugaGqMLM6yPEzT5CavVqsNqcpbVdUVxh0Wlt1FP/50iRQesdaSpCkAK1es4ILzzmPt6adx0kknoFlCZ3wP"
    "fTXYNbaXex/ayA1/voeN28fwgFLgkWX5oRAVwZNiEy88s4yOb+eRB0Pe8YUJdjSUh081fOYs5fQKHFuD4VDwRXEux2VpN0oM"
    "gFfYIm+t1Wrf8ETsy0QY6hooIKjm5HlO8ZEegRwigjUGVSVJU9atXcuVb3kz5511FoP9PfjGMNuY4pYbb+RFL7mInr5ezraO"
    "V0tEc2oXv77+Oj7zmR+w8dED1EuWPHMIgpkDIgvVcBpGLeH+kIlISazQiMA0QSIo2wKELEKOkriMPDN4vj+XRNQYGQL7Mut5"
    "/ieBFV0TzByYOJcfBijFuREBayzOOazv8/GPfoRPfvjDrFi8mDyOiToRnudx0y23c/KaZ7H0xJNoTk0TNjvEzZTA1Tjj9NN4"
    "1SvOYnTPHu7fuJtKyQOnWIGShSSDxRXH8xfmLMhSlldhaVV45yroS5SdTeHf9ypZCq0UFMG3kOUOxMyFquuif9kGQXAVyOAc"
    "Wh86d0W4FBDeDUljUVWq9To/+eEPeelFL2TvjsfYPzbOQ1u28rs//YlfXvNrrr/hBvbv20/abDK0YAGDA33gMjphi9aBGcpp"
    "wCsuW8eBiRHuvG8n5cDSyZQkh74SSCdn/VFKEOecXFYunKeUQ4VEuGVGOGqx5cJneZx1rEccOkZmFNM9k2IMUiCOiOCkVus5"
    "CIl5npNlaeG9ObST4uRKFyUd8MPvfY9jFy/hpltuYcv2YW694w5G9u0jT1M6WXoE51u9cgUvXf8iLrn4IlYfu4yyJ+TtBiZs"
    "YHsmufzKz3HLbcOcPOixrOqYV4XZjnJ0n3DV6dBqKEkEPU75a0N4w8PQE8D8unDu6oArXljhZzeHfPz6mNgYxCtQ9SA1C4LS"
    "R+Z+ybIUl2ddkNTCqG5oetYjyjLe/bYrWbtmDb+/6WbueuBefvTzn5NGMbVKhSTPyFyOQfCtwXrC6OQ0t951Dz/9+S+49Y67"
    "2LV7D3EnxBNlyPe4+LwlPPKXe0jjjEc7wl3jsGVWuHUUjvaVtTVoh9CO4B+2CHtjSHOY7sAdwxmzs8rH31hl29aU+8cUzwpi"
    "vUO4WKv1aK3Wq5VKVY0xakTUgFpBPRH1jWjZ89QDPfaY4/S3P/u5/uHa32rWOKDaauiH3v9eLXu+zuvtU0AtaMUTrVvRCmgd"
    "dKDsadWi3XOuFnRZX1VfvGaV3vbpy/Wb7zlXAe0PfJ0XWB0qeTovsLq0bPXu54rqhaJvOMqoNUYXBKLzfdElZdGVFfTS5Z5m"
    "352n335poB5oJbBa2FS8ux6UIu9l6UEwkbkEToFYEYYPv/Y01tVu5gvf+T5efTUnrl7JSccfzzW/uZ79Y2OoKiULfg4nzzO8"
    "5qIB1iwNmNnXIXHg+xYrBgOEScqjo1Nc/ceNnH1MmVaUsW8iwlhLpgVxOJDArhAamfDp3ULdCHn3WuALeaj81wurnHm65bqb"
    "I/6y26HGINZDunTCO4IwasGzpHtZAM9CO8152blH8bb+e9FbG1z1vDpX/eAbPO/M0/HEcMapa9iyfZiSZ9E855K1PXz5UyeQ"
    "p1AqCaNjMVe+azP3T2ZkCJ4Fk0GfhU4OP/ztI6x9Vj/3DRfJ36mQqdLjFaByY0OpGNAuYwo8SMKc9aeUeN3L6szsbnHztpyS"
    "B505fiyHcOAIKmm61Ml0+aFVxYrltSdlyK4GO3cKS8civOYwD2/ZQdTp0D8wgCA4hbonfPCdy7n212O8+LJ72HDZvUw1Uj79"
    "0VWUcgg8IFU2rKtz/fdWc/XnjsH3LAN5xOXn9JIkOb45tOe+KfKeUJDwigeEOetPqfLp/76Amkn42jUR26YVYwTVI0s48/hK"
    "1xxmpDUFee6pGo6VNp1pSDPQqQxptxmbmGRmeoYkjg/y1AR4zXuHed+X97BbYVPT8fYPbePuLS1qdUOUKMvme3zifcfwq19P"
    "sHck4qNvX8SD2yJeu87wrOUBWaZ4RrAiGBE8gUog+JpTS3Ku3DDIVz44xPxKhx/8pMWP78lwvpC4J/J7b46lyGFeK6hTsYth"
    "LizylFI7ptMGVaHTVBpRibQTMjKynzDsYIxBu/c/sC+h7AnkYC08MqO860t78P0iA7cz5Y0f3M6dWyJ6BP7H6wfJy5ZkX5uL"
    "T/B4eJdSLQmZ66KiKhrmrFlW4Z2vXcjFzxMYn+Fb/9Hm6zcldDwhTgpeqt0adc6L3uM9KAKBgcQVBp4/D0ZTx2jTsMBBb2DY"
    "Ou6YLi2GOOSR7RNYY7n8ssv40dVXH/xbnUyPaBNYU3jfGGF01rG3EVErCW2Fq747yUnzhGRGOdrmlGwRirlT8k7GorrHKy9f"
    "xutfWmd+bYbR+5t88RcdrtuUkfhCmELaLQRE5QlV/EGcMQIlA60Mjq7CG45WbjkgbJuCH+yArx4Hyf6Mz+8SVp53PLNTU2zd"
    "uZMoivhP6zfgWcufb7uNyelpsizFGIs1BlDSLCdN04JudF/NWKl4Qg7Uqh41l3MgVUqeQyJlwDdc/IJFXPHyQVaviGH/OL+5"
    "PuRrv495dNphSkKSdRkMBeIb0SMK7CM8GAi0M3jOPPin1fC5bXD7NPQH8L2Hc44/eogZa5g+aimn9ZUYGRnhvo0Pc/badezY"
    "uYvnrDmDdaecSrsTkqYp1hh8AaMOl6dEYYtGY4o9+/aybdceHt03TivOWDWvzPknlljgZrlmP9QRLjl3Pq++dIgzVqXQGOfB"
    "37X5xh9TbtqWkhswgRCn0EwLpLdSlO9Gj+wedKmaYDUji0LOGBC+fha8469wXwPqHkROyBxQr/KN91/MwrDM9247wH0je1m6"
    "cAEnrFyFA4wxWGvxPa84A3mOh8NDKRlH1RPqxtFjM8raoTE9xsTkOGsXNhl+eC+rjXJ1HnDp8wc4+8QA4hbD2yN+fHvOtQ+m"
    "NBKlVBJyB3EOR1Vh3QL4wwhMJ5C6op3hgurBQ3jQQFzGPBdy43rhq5vhx9uVgbLQyoTUQS5ClOSUesu851UnM6iG7WM9TOsA"
    "zTQm8D2QAmiKqsPgieALlExhoK8ZJZdSJqEWzzIkMacfF2AXd5gKLYuXG3qGLGXt0Nnd4Dc3tfnq72bZM6v090NOEZICNBJ4"
    "9bHwubOU4X3CK26HfRFkKiT+IQO9uZZBM4HPr4XEwm93KktqEGbF4owIca6UfEs8G/G+b97L2acMctkZSzipatgyVuKx2YjE"
    "Fd26zDniOCbshGRpgsURiDJQsgxVfRZlIUuPX8Apz1/O/OUNarWApRUHUQytBDU+lbWLePka5aSLO/zslwf43U2TpE4pBUKe"
    "K76BZ/cItODOMZhKFFXBoHOtocKD9VqPpir0m4zhV3T42Q74l7uVehliV3gvyiF2xe8ZgoowERWkfFk/nLdqAZVgIcNNYfOe"
    "ESamp45oRxkK8Oox0I/hfe/dwH95xSB+6wEki9j/aMyNdzR5YHvCVAs0z1g8aHn2SQEXntND78oK990R8pmv7GPzngS/XByZ"
    "3z5HSXJhw53KVApr++GBWWHS1PBE0C45IM7guH7o6YegZOg1Ob2BEHaUOIUgEDoOrFNmI0cnh2efuIRzzlrDsqXHMNg7n95K"
    "L+tmEnaNjvPYrl08vGUz23bsIM0yekoevRYGFT77xQ284PyAdPONKD7/ds0M3/pDxHhSwa8MEHiGvnqNh4ZbXPtAm//98wku"
    "OVN4+xV9fPtTi/ngZ8b5zX0dzj9KWOrBKx9WxhK48hjhwycr394Bb30EPK/I797hnS2NlBec7HHXTjgwmnP66nn0LvC594Fx"
    "9rQhy+H4ZX2sv/S5nPbsdSxfeiorVpxCO8o5MN0gS1NObYW0Wy0mJ6fYsmUzN952Mxu3bqYRpnzyk2fxgvNSOrffQ6lW4cPf"
    "muLbfxX6F8xn0fwyJc/Sbja54tWXcN+9D7B582Z8r59/v2OGOzZO8tk3l/n8e/po/XNOe2/CJx8V7p5RvnCycMUKJU1gSQBV"
    "r8iLMheiGUKfZNz5opCjj7PsSQxbO8s56w1nUt93J5uu3cvHrktpW48zThjknj05D+xqEmM487lrec/b38bCBUNMTk0TdzqE"
    "zRatdpvZmVnS5jSPPLSJ5UtGeO87Boju3kvZh3+9ts2Hfq+cePwSLr34In5z/Q0kaUKn3ebSDS9i6sAEd911F321MlVfGZ+I"
    "KEfTfPsdlvlHeVzxv2b560jOJ04UXroIfjgC14wq980aQr96sJqQWq1HRYQszXjVopB/ucDQW3dw0cnEYQP34D5K+4XRJrDI"
    "cuse5VfDwoNTATtbQqfTYmD+Aj73gX9iaHAB4+OTNFsRzTAk70wxNT5JMjvGJ940SW84i0xl7BhXNnw9wusfxOQpFzzvbKam"
    "pti4ZSvlICg4KIrLUsrW0ZxJefHZNdJOyGMPHeD77/PYvNvxxq91OKoGY7GyI5SDnYdZr3ow1dsgKH1EEUri2D2TcscI0BbK"
    "01MMzbTwdyr7x+CWEZiH45whwyuXCZcuyFnlp/gqjBxo8+c77+Tk41dSsTMsLu3kxNp2JhshUV5izeIDnD1/J9EIBOR85caU"
    "P44EDFQ8jPV55NEdTDUaRc/HOVyekeU5VpTJRsJzTyvzz6/LOX9hm2/9JaC1J+SSC2DsAPxu2JEaIZCC58ZOyIz/xDwoLqOe"
    "h1gRrCpHleGKVcJSX/jJCNw4rphcKSksK8Np84Vzl/Uyf8F8xusLuC+vMJHV+McThjmtPIqbill/bZ3Hoh5ecMoy3n/mARbr"
    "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"
    "AKDicI0URp31AAAAAElFTkSuQmCC"
)

LOGO_PNG_SMALL2 = (
    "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"
    "vZ0AAAAASUVORK5CYII="
)

LOGO_PNG_ABOUT2 = (
    "iVBORw0KGgoAAAANSUhEUgAAAWAAAAFQCAYAAACBG6ThAAEAAElEQVR42uy9d4Ak113t//nequruSZuDcs7Rkqxky9nYcs44"
    "4IQNGIzJYDIPMDyCeWTMj/TAwMMYG2xwzpZkybKtnNNKu6vNeVKHqrr3+/vjVuzp2Z2ZnV2tpG0Ya7anp6e7uurcc8/3fM9X"
    "OHo7pDcBecq/R3nqv8dBN1X0Kf8eeeq/xycYH47enk5g+3QFy6OgfhSUjwLwUdA9CqpHb08psD4KxkcB+GkBuEdB9ujtyQDO"
    "RwH5KAA/qYH3aQC0R/r7e0oDyOEC5qNAfBSAj3jQfYLB9uhnfxT4DwsoHwXjoxfhEQG8hwFwj36eR8H6iAXko0B89II97MB7"
    "CED36Gd29HbYwPlQgPFRID56MR8y0F1kwD3kn4+IHAX0JxItVQ8HGOnivd5FBvinORjL0/iNL9p7XwTQPQTM+yiwHgXqQwvM"
    "iwnGT1cglqfpm16U930QwLtIf//IA9mneuffkQgUiwjOurC/vzjH5OkIwvI0eqNPStA9VCArR+WnpwWwHwQ4HwXjowB8ZIDN"
    "4QTdgwXco8B6FKgPASA/IWD8dABheYq/uScCeGXuz78wsD1kNrmj4P3kZrsLBsp5gbLO//mPAvHTDoAPBkwWALyHDHQP6n0c"
    "BdSnPWDP93cPJRgfDBA/VUFYnoJv6IgD3rmC7kJe+6KD7NHMiUONpk+4jWuuvzMPMD4KxEcBeOFgNE/gXTTQnc/rXTDQHgXU"
    "pyVgzweo5vLYQwHGehje21EAfhoB72KB7rzfzyKB7FHJ4siXFA4GnOcEtIsHxkeB+OkAwIcBfOVQg+6c34McARLFoV/ojhyg"
    "fLLm7c7xdR/ouRcJjPVQHusnOwjLk/iFH9HAe9CgK4dBnuBozvCTGeTnBT56cGB7wJ8fBeKnDwAvqFh1GID3oEBXFleaOBTA"
    "Khxtb54j1i1+gI0urqa7P0A+GDB+IoH4yQjC8iR8wYcKfA8J8C4UdOekFc8TZI8C6FMTwOcCVvsFpwWC8aEG4qcDCMuT7MUe"
    "CvBddOBdCOgekD3PiSHLUc/wkwZkD0Z60IMGr1n//gLA+FAC8VMdhOVJ9ELnx/YOkvXOBrwLYrsLAF3ZLzs+dL7ihcojR2/z"
    "A7NDASj7A2ZdCMvVBQDubCC9fyBedDb8ZAFheZK8yMUG30UD3sUCXZn18YvoJz4MQHo0De3wAffcbGWq8wG0xQLjQwHET0UQ"
    "lifBC1zswtO8wHcxgHfQYxfCcBfTOXFUdngSg/oC5YX5MuSBz7MIQHw42fCRDsJyhL+4xQTfRWG9A1/THEF3ttc5b8CVQ9DM"
    "cRSQj2gWfTDOhvkA8ryY8RxB+4lmw0cyCMsR/MIOOfgeLuCdK+guBHAXrcljYbuJo7e5gsAh8rcuxN0wGCTnBsaHGYif8iAs"
    "R+iLekLAdzGBd85MVwkUNSBqBFt9/rDRWpZYOSsMzYWqnAxcDCxXZUSEs47C2tFbBYweEmEa2AvcKcKGNHV3R4E+lMbdfVWg"
    "dEoAKoI48nNunmC82ED8dAXhJ/VImwOA70FrvTPuWwDwzsZ0/UUARrD58waN5nLrgqtEeA7IRSKcA6zNX64/RY8OlD162/8V"
    "lJ9xGaZtV+UB0LtUuSEw9mYb9/bmgFk9D+fCjBcCxIsAwvs98Z/MICxH2Is5pOD7RAKvgCiIKkYEV/w0iI4XE71AhFepcrUx"
    "ZnnlhMy/ddkJKJX3d1QiOHrrByitfC+Ayc774kHOub0ifFuVz6hLvoFNNueLe3FuZv88AoH4KQfCcgS9kCccfOciN8wHePPH"
    "5sBrDC7/mYlGXojIW0FfISJjFcB12Vd+AR0F2qO3gwXmfAE3gCl3VDoJ8jlUP+aS6a+XIF0CcT9gzRuI5yBLPJ1BWI6QF3FY"
    "wXchrHd/wDuI7RYnsxLkwGudNsLmyJtFeBeYK0UK0M11uKOAe/R2uAAZIBCRDFLdd1T5aNqb/nhgJM6B2FQ04v2x4vkC8VzY"
    "8NMBhOUIeAGHDHwXxHoXCXhVMCgigrOqUdgYeSvIjxsj51VOLncUdI/ejgAwNvm14pzeB/pXaTz9sUAkUcUgqGi5ezuUQDwP"
    "NvyUAOEnDQA/0eA7F6kh/4FTDY1IWpEafl2EZ1bYbqHPHb0dvR0ht1ymyFnxLah+KJcminNaq3LE3KSJIxmEn9YAfKSC71xZ"
    "bz/wKgiKGEE1iI4V0/hdY+SN2Ql0FHiP3p40QCwiQcaIP6ku/lWxyVanCIKKh9ADAvF+2fBREH5iAfhwge8B9d45st79Aa9n"
    "CASB+G2aRCNvRPhdETlWVfOt21HgPXp7sgExImJUdSvKr2oy/UkAqxVteJ5AvD82fBC68JMWhOUJ+qNPCPgeCtabb88CERs1"
    "h0ZTNb8nIu/KzpMUCI9ey0dvT+JbCoReltCPhuJ+Oel1pqxqkMtsh5sNP5VA+IgF4CcKfOcDvNmHGxkhJWxeLCb8KxG5KJMb"
    "ngLFtcV4+Vp7nrJJILtby/urZ78s+tWg83t/Unnp2nffQR6DxTqWs/9s8QdyAE5EAlW9S13646S9O50SipAciM3OiQ0fASD8"
    "tADgRWC/Bwe+85QcZvtdAbGqUSCSSDTyeoQ/FZFlqrpIrHdgQ2j1VC4aNaqPqy0Z2eOcc9UTF533xBw9OEipPDj/07Ph2/zP"
    "zrmgohzgdel+365UfyD+NPC/Wr6xgV03Uv6+9D1of29NZ0GCotNCZ75MpXxdiG++EIw/qUXK/9bOk3lf/qmIhKq6D+WnNZn+"
    "r/wamA1MtXjJBy9JHAwIH6ksWJ6u4LtQ1lvtaAsEp9HQu4wJ/rzicAgWF3wHfa8DgVRVZ1xYqjkAa/Hv/r/TD+Cq+TNkvyP7"
    "O1n8Za85ENbAIQeng0smzz8ekXLByRlz+dqlAng64EqqnxmioFJ5sRVq3t9yWACW1he5/hW6fKxkoKvZY7wnsf47/gkrTRHZ"
    "S5HK9/nBV1/5yr+vvDdXfM5SX+REEGMQ/H+NMdkLL4F4gSBsyZwSztmflKTzUTuog26R2PBTHYSPOAA+4sC37/eya18EVJoj"
    "v6QqvwyLWWirM9/q+aXqMuDNmayrnWuqdRDtB+1+ljXbubqgjWyGWqpaO+i1Z+r75yAWrVVgyFcC7YNjYQbzX9BKP+N4aI0l"
    "+hejFY7rbQD580v2WqQAVykeX3wJtX/nv2tEBjLvnOVqcYzK5Su/X7U8POXjNXts/4HIXqkxiBFEDMYEB8uEs/NdjIj+nvam"
    "f1/zNa2fwOv+u+mORBA+nAAcHAXfmZJDP/jm92U2s1AElcbIn4vIB6DQexcdfGeCpivYbAnA9LHYnBl7p9BCAnykb6tLBQCq"
    "rHaQHNFfyaz+bekTegdd+wuTIfZzMkn9NZbvq7Jpl75wDamcEZoDqRRstgRXKViuybb9Qfa2A/H31b6Mvz+ofG/EX4TF9wVA"
    "Z0WE7P4ZgK4V4NcSSD37r7UEFbJEyeD75YiFREd7IBaR5xJEx2GTL6KEmU2N2a6hGURntkL4/grkM06zgW9A5okxB7N+H9kA"
    "fKiLbosJvoMkh/y/zutdqTSGf1nEfEBVYyBanJ3EgUYtKs5VQVdrzG02RjffS0r3w05rTG7WD0gqe4T9nQ0zdQ3dj8xRfQEy"
    "J4CWgbRGagtC+TdFKqeKVGWPHKBKpboARMkBUhCEQLQA28CUwBuIEGSAG4r3cIWUYBwIhEaIAiEMhMgIoRFC459HMvnFVP62"
    "Z+tVuUMKiabEN6kcNlMeRjEZWz9oEDZALCKXEYSIS653qpERcfvbRR4KEF7I2nwkgPCTAYBnrHb7Y7/zAV/JuMCMk2Ug+BKG"
    "RqxGQ+8WCX4XimKbLDbwFgy2j4E65/okicHFMeYLvlr/5blFrdWFBpHq0Sq36jnvqQHFLIWz/abRD/iVckHoY3QHOInyVyDS"
    "R32lziSL580opohgRAvpwRTMNwfhEnBzsAwqbNiDcAnGjVBoBl4fTntK3FWS2H/1EiVOwKX+d6MAosB3+5Q6c87gpTjU5Wvv"
    "h+D+82Um+C5QjjBeFzbPVRNsCzS93SmhqdQDZ7+uKtffAkD4QLjAk2Pk2lNHepgv+M6m90pffcUpYWCwREOvQYKPZs0Vsvjg"
    "W2e5VU6YF9OKn2kpkw1ySxxIq81/X2ZjnnUhua4Z5NJs7hXLDqovAuYlOamx8KLYlD+N1v+qZjhX+s/yO6roK5nG3F8R00rh"
    "sFBq/evI3odW3qjM4sGQ2vf1k6Nfww2kfJwxWkbXSUU+oJQUqpJEaMAYIW47bAzLl8Jppy7nxJOWsHp1g1ZTSToxu3d32bKt"
    "w4bNHTbuSJlOoNn08kWSlrF5eeHO+XMV1bKv2GWfjxZHxDNgMgA3QeA14YMDYcV3zxnUvouk89/WERghrWqq/QW6QbrwfDXh"
    "J7se/IQD8JEOvnjS4jRsno+EnwOWLLzgNptUUJ6Cpc47SIIoi3DMAF8drOPOAtCzAe6sYJw/UXU7ruWBq57L0i/wqnLA4c7V"
    "x9QerzUALi0QZWHP39XvwijZYb7USLWo17do1N+vItqvAVfcDwXAekZs+nRbY/x/gwoYm0x+aISGtOvQBC66aDUvf/1FPPv5"
    "Z3DKCSGRTkBvL/SmoduGdgfaPcb3xdy3rssXb5rk099us37cMdr0ryVRKbR+p2BVcPm/c2TMOHFZzCvdECYIMEFYA94FyBGV"
    "whwTaPoKSXv3qubs+MkLwk9qAF5s6WExwfdAem8u96limq2hVs+arxgj52VNFsFCwXc2nbfUdB3W2oE/rxbeqjrvILLaL0nk"
    "l5/M4VUW8kHGUiVr/i8Jb/ZsFSCjb3tb1VcHkO8+Xlu6H2o+Ya3LvzpQKa4Ac79krKWFruZiqPh/i+MzQwOuW9CqDNhk7y/I"
    "dVgqei9lMc2DbvnvKBDSScdF563g3T/5El74qotojHRgxwbS7RtwE3vQbgfSBE0dJBZjLYEYghBwjk2bEv72i23+/ltdLNCK"
    "oGc9+HoGLNn3WtznwViKnYYW/EExQUAQRvUrY+EgbEUkcE7vawbu+3rdTlf8euD2B8L1nx0yED4iWfATCsCLAb4HEvsXCr4i"
    "fmxQIOJcNPSXIuYH5t9ksX/QHaT5OudwzvZzgr7/DvbWDma9euBalQ7QXaVauCoL63VZgRke2vwISn8xfhDLXnBnWT/81o+F"
    "DDK36WxnY2WRyWWMCgOWyq8ZKYHa2160JjlUXQ25y6FhIDK+QJe2lXe/+3J+7H+9ieGVEen620i3P0TQm0KcgrVgE0gdmqQQ"
    "W4gtGltc4tDYes24Ybj+zoQPfnKadfuUkQb0nOA0A10Fmx0Vz4pLmUKLNJ2yIGfCKGP5BjHmYApzUDRruP9nks4HrKoxgtU+"
    "xrsYILwAe9oRx4KDJwp89wPAB+14WFzwHX6diPn1hYDvfBrOCveBuuwrfw7tOwv0gDiqWjYBVJnc/hmw1FBR6gevzgYLG5MU"
    "WmKVKsqALUpNtu2/v++DlxlFNmrmCulTRqo1Hul3V0i/njyoJFcvZEkG1qavk81kxbac7UpecKu4HnKLmRGIsuLZUCA0E+VX"
    "f+dVvPe3X4+0t5I8dANmfCPGJn6xcoqk1oNwYsE6xCokDlL/vXEO23Mk05Yz1govP7vJbest68eVocADb16cK3Yo+YLY7zYp"
    "Lj6puSbEyMGyYONB2DxDTfRQ4NL7nRL0F+Xm4pCQAxTgFuCMkEOFZUcUA34ipYfFAF9UAgQliFY7ib4lwsr56b7zBd8ScJ1z"
    "OGtLenAAu9mMpolKcW22+lv16OU6aFGEKR44a4NwxnwrRZ1+VM09qtJf4psJglLTJcvXnXd9eSlDaky+lFUqEoP2SRtSSgv+"
    "7VVY8IzaotKvmZQuiLr/Ngfcqgsit58FORM2fqWOjNIMDNJ1/Obvv45X/sTL6D12C7L9LiRJEXWQpkiaoKn1lbU0RVKLJtbf"
    "FzsPwolFUvXSRKrY2NGKDHsnDG/6lzZ37XYMR0LswKlinWfBng2TsWHJCnPZvkEAMVDrmAsO1iNc6MGq7DaaXINNdmYi/OIx"
    "4aeIFPGERCQeSt13fwW3/YGvFJ4Ykbym4yT6Q2NkNeU8rQVukqsabqnl5nJD7nxwLiu0VYtyeaGov8hVAaOic0qVOlzNfnAl"
    "E3TzIpRUO9hEBx5Yoa+3QvpqZVTsUBXbWVH2KQ5yub0vOrWKLjT/g4Jl4m1ahop9jMEsu3zOymO0HvcwsMhfcQDkx6E0SJWs"
    "sp8RS8XtkHfiBJKBr0ArMvQmHT/y48/ile//PuLHbsPsuNMDrk1wcez1XpsxX+dQ53Cp9UBr8fpB/pWJumqVQJXuVMLyMOYj"
    "LzGsbPjPMqp4kY0oIn7scX4ciy48qWyXXHZOOleTxPaDV3PBFTVGVjuJ/jBb2/wnX/n4Z2PCfULYYLyYTW48cJPGghs0njQS"
    "xAK134VJD4O2MPN0O1Qf7yA0Bqdh8xok+K2s0y1YKPj2M9cq062CcXnSa/339ABblWqDgdTPTh14XtcDWaRa2meQNiD1QJfC"
    "vanlpj+/qqrfS4mIpgDcUibwhSxT+xBMteAlJVDUOrcqf6f6sqsCRL1TrURLqRTnROrOhgI5xBTPaypst7gv9wCLek9vhf2G"
    "+OaJEKUZCrajPO9Zx/Mrf/ED2N3rMFtu8wzXpl7rzUBXrJccXOpwPQuJQ1OHph54JXUZCHtQltT/3KRK0nasHRWWAZ/fWEoR"
    "WmkkqVUBpL/8WS1U4luWpS5BHIw/WETOxZgbjdoNDkKTre4D5YVBu9g+ED4Q8TqUUsShuJkjBHzZH/jO5W/0g+/+wHqwTCmi"
    "/npT67SlBB8SWUiO4Eywnanz7l8Lrv/efpTf/u6u/Rbe6qAq+7ExSx/jNQwyPUsfGyy7tAz1LjAPZAaDVP4t+YhejEileaEK"
    "6DM12FIO0BkO/1pjRvU4aD/7L9c6qfy86DDLn7v4wGRGK7CRMhOtZL9avneFJS3DB37t1QRBF/f4bbi4C2mCpCmkzgNwmmLj"
    "FNuzNERpDYc0Rxo0hyKaAZA6bAbEpJqBc/Z9qhiF3rTjzWcKz1ordKzvqjPV5pB8xyN9x6jvfdfDJmbWJxa02RVUCT5knbay"
    "PCEziBjtD4Rn7mrnMFR3jlgyH2w6FFrwkRIWvmi674yVc47MN7OJmkBwLhx+nYhcvFDL2aATtu5K0IGpZNRiV+a6+dNZz6Rq"
    "X0Np8dIZwoIM0GaNMFj7nYVbS1VDlgoIipRsVvuS1QqxL7PXSd9CJNVQZS0bLLT+oTuqTo0SRiVvwJilWOlbdzMYLS0Q9EdM"
    "SsVuNjNgR/sYMTRCLz1c++rTOPuK4+k9fDOmOwkqqLWoOsQ6JLW4xBKoEjaEhx/tcfsDCdt2W5qBcs4ax5WnGVqR0O0ogVVf"
    "kEsVtdnezCqaKlEI7z5L+M4OJRSwKCpeA85BuJhPL9U0OKkc0DJHxJfxTC2tbQF6sFFVKyIXazT8OmM7/54lp6lopTCqpU9F"
    "Swt3+TIR6a+q9D+2dl/f9zmm6MxWwCd8KnK4yCi6KOx3sXTfuTLfnAwYQVOnDQJ+Zkar1kEU3vqtZM5pX7uxDm6o0APhrtYi"
    "ELUSk5Xv8zRT32ogXM1AqBXSZFYaU27RpWbpym1ZIoIxJgMjH76omb7tUotVh3Uzm0VM9ntB4L+MMZWuv+pxMgVY55+iyw6a"
    "kX5OnungmbY90K4n1cVGZoTDV08Uker7pKYNm4yNVzvfIqOEAbz0NefA1AbYswGjiktTLzU4h3He3RAITHeUj/z7Hj5/0zTj"
    "bSXNkCM0cN4JAR98WZNLj4VuxxE4Ra0iNvtvqoiDpOd4wVrDmWOwvu1fh1MtOvbylDqpLVHV4qz/o85Znzsh3hGhCy/EVauy"
    "CvxM6vS/AiNJXmMR30RSA8wDgfDAj3SOIDxXFry/gtxCnvNIZ8BzSTY6IEDPF3zzglsF0AIRrETDbxRjzpgf+52r66Gq7Wqt"
    "2Db/z3SWx+ena394bR+YmqJulneIycCZTP26TqHlGkOQeUattSRJQlrx+LYEhoeHGVsywujYKEPDwww3m7SaDcCRJgnT3S7T"
    "nQ696TbtqWmmptu0rZJkz9EEGs0QE4QogrM20zc9EGf729pxLC5pqfuXKXywMwWZ8szRmRJM5XBLNQiHMvM3Lxbm1jWNlXPP"
    "HOWSy1eRbHwAibueTVqLWF9kc4lDVOk5+OU/3cW37uoyNgajo7mfV7Aot2+yvOf/dvjL1ze45iTo9sDkcoT1lFacN1AsieCa"
    "NYaHHnGMNjKJGSrvK9vmIbgCtbznWYtmG3+fI/M55+Atszatz4EFY40xZ2g0/EaxnX9TJSBrU/aXoebd4vMC4fmC4ZHIgg8b"
    "AB8K9rs/3fdA4NunVVR2sPLeQ/Gh6MBoR52XjDGIIJfF7FzvzC6rA25HqolfA4J1agWvTAs2AcYYnLX0er0ifX7p6Cjnnnk6"
    "p51+Oqeeejqnn3k6p5x8KsccdxzLli1jbOlSmq0WYRgSRVFh9k/p0u0ldKfb7Nu7h527NrLh0Q08+tBjPHT/Azx8/wNsfGwj"
    "eybbpEBDoNlqIEZIU4dTV/cyyeApEVUJRaskunLsZgtXz5+jGvYuWsoX0qdLh4Eh7SgXP/NYRscs3cf2YBKHqs2aLRwSW28j"
    "G7L81ccn+fodXdasFLqxVjrYFKvCUAume8pvfD7mE2+NWBo4bFICcBEJbT2WPHMp/HM1KChbk021E64aZdl33Kps2D+wmkdy"
    "4I7y/TIGkfcKfCzfQ1WcjPSD6iCJYRBTna8UsRgs+IgE4AUK1PNnv7K/pi45oEjfr/tmSWdBIDgbNK4BuShbJYODA9yqu4FK"
    "voPOmnY2kwjrgKV6ph2tvo5XNF6tGWFrckX/UStCbqR6kITAGIIgwFpLp9vFAcuHhrnk8mdy9bOexeVXXMG551/AKaefxujo"
    "WN9RsOASVIU07hBFCq7H5MZH6Wx6EJ3cjKQ9GsZyQqScsaTF1Zcuh+dfDa0X0UmV9Zt2c9dd93Pj9Xdxy3fu4KEH1jNloRka"
    "Go0IdQ7rXNbpVQUS7ft3uRuuk7nMgifVY6MDSpfltJGSUdabXfLCY6Jw0mkjMLUXuh3v97UWZzVzMVgaAju3KZ/9doeRUejE"
    "SupKH0yOq6mF4Ybw8ITyP/dYfvBiSGLFZMxXrYLzhUAS5dRhyqaMYqcjWVqOLw7myGSKvAgtmk+0tjMzfndEpQV9YVpw4AOs"
    "5CIbNK4JbPwt65szrFakiP0x2/3pwYOkiEPJghdThjgsDHhR2e8CpYfZwLdakHOE7zQ+/yHloB0iWouP7Afd2RwSNcIwU/Kd"
    "XZ+VARS5xmQrcgMzH2KMqbTcGkzg336v2yNFWTm2hOc+61m85KUv5fkvehEXXHQxUSMqniftTtHZtwOXxDibojZF08RrO40W"
    "w2Mj3P+Nr/H1//h3dj62jjNOPZ6zLr6ANSedhA4NYwW6PSXY6ZCdjxMwQRhZzh0OOPeFa3jzq9/KVOdt3HLXBr74mZv44udu"
    "5NENOxCBoaEGTpXUlh5qhw8hkP5jK+W+trpISd8HMaPQNmPaRIU6Sp6u4J8lCmH1cgd79xAkCYLgEuudDw5cYomGGjy4MWWq"
    "rTQaQmyz15wBYHUJUPVFvlu3KT94rvggVM3Bl8IfbC2saASMhJbxtHQ7GPGMWiqgbCst47kUUYU3FfHedK1HXR5EQc6JEDoN"
    "3xlKfKNUNh2DQHhQoW0+UsSThQUvCgAvNvtdiOthvo6HqkZlBGslPAZ46WKw30FseJAMUbih5qwBz7SXaWUOkWifA0LqtgKp"
    "yAp1W2jp0w2DEHXKdLdLBFxx6aW89nWv42WvejUXXHxR8XRJt8307t3EnTYuScBZnHOV5ysv1uZQg0989N/4l498hGNPOIl3"
    "fOBXufiqKxkZHUXUoWmKUwcm8Nq4c4gmqOsR2w4a74W92xmye3n+hUt4/rPeyi/8whv47Gdv5mP//CVuveVhH0wzHGEdpNYi"
    "FX+HVmhRDi5SbaejMmBTpMJupZQaKuOI6q3NM8f5tiJY1khhYhxNrD8WqcusZ4qLFaKUXXt7pM4n+rusKab08GrRwafqH7PP"
    "eiA1acZaszxK9RsNrAqR8fr7BH2NJVD73HMmrNUBotXsjyx1r0yQk5ocsQA9OMiurZdaCdcaSbepXwtcsRGrgPCBnBGzstI5"
    "SBFHEgs+5Ax40TpM5tnttj/HA+WlJlY1CI1YJ9ELjZGRhaed9Rfb+ttvB3dE6gBA5gDMd0ZymJRn2aDDJbXSfj/w+keGYYhz"
    "jqlOh2VDQ7z5Na/hnT/4Hl74ku+jNTQEQNyZojsxTtJpk8Yx1toiCjI38JusWQHxWvHo2Cj/8S//yt/86Z/wqje/mQ/80i8y"
    "Otwibk9jJ/f2ZRJnHtRc2wUww9AaRUZPxpkYm+xDp7azcijhXT/4PN76psv5+lfv4h///kt887p7sAKt4QZJarGukpdLySyl"
    "78hLpVonfZ+Z1LzTlCHozPRf588YGAiTBDoO7flEdWPLNmJSB11LpCltC8NZn0VuEUMrsoH6bmEUxoYCJARc6l+HVVxmR9P8"
    "ObJOylqjifrYTEcGqHnBkMoAz4reW7Syq0OdX7CMATQorXsVHXwehMsaIyPORS8MJP2YdRoEIqWMXwHhgc6IPuFsLq6Ig8Wu"
    "Q82Cw4PHxcPEfucpPQwsug2YT2W8Rcsg5tWLxHf7JhfPdDrkwOlmY76l/38Aylaq8n1wKxVnQ42lSP3AVDvLgsD3/k91OiwZ"
    "GuIH3/YDvP8nfoJnXnWlV3GTHpM7t9KdnCDpdEnSNLsgw2zIY+7NdRlgGO8vdSkjY6Pccdsd/On/+WNedO21fPB3fgfbnmJ6"
    "3z5MGCImKBwhtcbqnI45Bzb1wNW1HhjCEUx0GkkQo70pTGOca19/NS95+WV86Yu380f/+z+47Z4NtFoBQWhIUuv9sJWdRvUY"
    "yaAzUrwOVe0mq4+wzzRTo7WrPf+KHbT3dWBVAIlFEYw6SECtI8ikiFOXCRJAYv3fcrlFUOqh6gHQdsLZqwSxzgf3ILg0Y78K"
    "6oRQIE6FWL0zowzd0awQR+FuyBcmf58W8/q0L5fZVYYDBFmXYKkH59r4PCFAzKsVPm7Kz0CqIJxZmGfKC4soRRwpLPhIacRY"
    "cOFtf66H/QJ1ufO2BNEyVXdFjsmL4XaY7ZzsB2QZAL4lAxlki6ikhPex3GoypNT+t/LfvO3XCGEQMd2eJhThLW94Az//wQ9y"
    "2RVXeO13eor2vr1MT+6jN93FOuetZ4FBxGDVIdYfwNzSJEYwRrEZ07Kp8nd/8w+YqMmP//RP4jptup0OQRiWF3vh2NCicFQb"
    "XwEgAWrE07zUoXGKqsOEw2hrmDhuI+E4L3vTs3neC87n7//qs3zkz/6HnZMxw2NN4sRmDLM+Fa62KNIXRpQBVe4sEcllnL5B"
    "Vn3yhlOYjmHHzhhOa6JJlq+QKmodOO/h7SVwznK45uSQr61LWTYMnbTcOeXPGRohto6lw4ZXnqbYfam/6nP2q5K5IZQoECYS"
    "iJ1vCEmc9vU/arY7qUjXUnbFlbuB7AzMLRSVnBGdIUXM62Yyb/cVEkRLxCb7slNFBxXa9qcHzwkL9IlvtDjgAXkC5IdDx37n"
    "qPtWfwZIonKFMWaMsqlqUXTfeqgJMySJQSPZtQiumXm0+luBtVIwmgm3dYmhCr5hEIAKk+1prrz0Uv77v/+Hj33yk1x2xRV0"
    "pybYvfExtq57mK2Pb2J87xRxaos8WWt9YLzL/mutdyE4pzjrm0xsamkMDXPXnXdz00038fq3vIlTTjqB6ckp7+ktHCJl2V/z"
    "WTr5v1UqkxxKcPP1Jh/PYxNwExb2hUhnBb2ppbSWHcNPfui9fPpLv8OLnn027ckejdDQDISAsgW6aNGtgFO/L7hfL5/1rKx8"
    "fk6ha+GRDR1IU4gVYocmFlKLJs6DciZH/MqLmpywRJjoKo0gD9DxQe7NwD9hLxb+10sbnGGUbgfE+omEmgGxZpsFRNjQVmJV"
    "Aql270mRa1HLLEZrx8HMaDbRQkPOs6rzz0xnGP7mvPN1xpixROWK/hJE3ZgjM342+DrfT1bEAXBlLkE9hzqk56AA+LBMDp1r"
    "f/as6Ugzdd8+E4Eo5nn5ybFwySGfZpFibVobK6RaBeRKUW4/q1PBpLUvgquiS0rlu+LNVACkmveaF9miMKTT7dKMQn7/Qx/i"
    "azfcwLWveiVxt82+rZvYtm4dWzZtYXx8ymu8zpWg6zKAzQC4iM60FutsFoOoWKsEJuArX/kqRBEve/m19HqJL7KRqwuKOi3S"
    "3vL/OnWeqWr28wJdsiaB/DhWRg+5GNK9FtljsBNNeuOGc666hI996Y/49V9+K7Rj1CmNyJQj4PMJw7WwoJL01dLoqiBbrhHV"
    "RtdiGoV1EARwz2Mxtu0InA9S18ShsUKsSOIw1pL0LCcvs/zN65tcfEzAnjbs6Xjf71RX2TPtQ33+8HVN3nKcZXpb6iWDNPP/"
    "Zo0YPs3Mv/Dv7fN3SzEQVAmMZt8LgfGtykEG8kH/OKW+mXZlTkSW3GctzqVFgtoCGom8FI15nsiMfhipXs8Dw7TmUIyf9875"
    "CcTAQyZBzJf9HuhN7S/pbPDqNjM9re858rwVg5gLZlsB5yo5VIG2xmdrE6/qxbZBWb59MEx/dkMthLxClWc2U9QPgm/3DZnq"
    "tLnqmZfzF3/1Fzzziitx1jK5axt7t+9gfO+EdxBkL9A6yWQFwTrjMwxEEONzBIqWY7QWU2nEsHfPXq674UbOOe88zjjzHDqd"
    "LiYM0bxIlPtOXWW2myu7tlTV+2fL3W+WGUGRHSFa0Y/F4GKH7LZIQ4m7CcFowE//7x/m7PNO4ed/8s/ZPTnNcKtBN7HFamu0"
    "by9SFDeF/qHJ/fp7PlnCVT5Tp9CI4MFNMVu39Th+RIlTi9gcML24K1YRp/Sm4Oyl8M+vD/n8IwE3bHTs7cLYkHDm2oBXnyGc"
    "alPa61Nfr8gYby4QS3YIGiLsSeDGPUpkyKxreZSn76rzNjfxPRvUg+3z5g/PdqUi10jpI9HMb+0MYsrBq7XM5TlNfAcwF1Rm"
    "xlVnp9ZiQvqLYXMpyB1IC+7HoANpwYeyGHfEaMADV5J52s5mY78DgLkE4qCxRJTTs8/goL2/fXpC7X7ZH9Otq4kVC9VMPbku"
    "/5bB4YUjoVaQg8AEqMJ0p80HfvTH+P0P/yEjo6N0pyaZ3Lmd7Vu20m73yqJaRbHxVXODMZp5SbMwSaNZGkx1KrEFkzA0MsLj"
    "j29l/YaNvOBFL2BkbIy9OzuIc17nzTIG1OXLqCuB1ZUOA80q8XlCVw7KUgHiUnz1wCHOIO0A6SpuOsaOTfOyt7+Qk05fzfvf"
    "8Qc89Nh2hkYadOO0YK79n0eRzd7X+lX4Y7MiVkAlQMwfLA/AobBrWrn+nh5ve3aAxs5DWSq+eSKTa3C+oaI76QhSyxtONLzh"
    "FOPnAYiDXordZZma9tkS6vwx87uCsiibOmVZS7h5r7CtZxkNPRvPzw6bDeu0mc3NOA/OLpNjcgeGhVpRTtTnSeTHyGkpTRSr"
    "Yt/xmUM9zngfMadL2FiCjfflHexSjTHp8wfPANEF2NIWs3j2hAPwwVLv+bDf2QpqByq8IfsLavb/37PmFAwrYaHRkzqQ/Rb+"
    "0xmz3CqQXCsCVcE1B7+ckmV+0KqTIQOD2pnd925zvTdJUqIw5P/7q4/wI+//MVRhctcOdm16nD2795GktrjCvJ3MVEYPmQwU"
    "86vL+QxbEUzgfcNRGBGFIYERnDpWrVzF9757K9PtaS55xsWYVpMgCrFpgqp3XuSNHkJdniniEKVENs2sab4q7yv6ua9ZcveU"
    "VoytgKaC7gPTFnrxLs6/8gw+/sXf531v/hA33/YorbGIXlJW+J0OmNchtSFH5ZDnAnDysKOS/Rrxsb1hCJ+6pcdrzm/QcM6v"
    "VUXzRBam4zz6GaeoE9oTKSSCcXHRWCHqJ2y4fAY91WOSLToq9MTw7+sdaQqT1p97DalaFL1LIk+Nzyco+4RLJc24bg6yUklI"
    "QyXLlKj//YIiiGEe/uCcG6yMrTmlidyZZ0EMBMg+V8Rs4LpfW9r8WfC8sXChgB4cCgBelOLbLHay/XW8DSq8DSjK1R6jQePl"
    "iLxkIQCcY0WphWkdhLUeO1kdp1Otx9dahPuD0Wt56WaGgG2gwlircoQQRiG9OGbZsqV8/D8+zve/7a3EcY/xrZt4/JF17Nk7"
    "Qeqs112dZguGVt6Tfx6v7ToCY2i1mgwPDzM8PEwQBLS7XXbs3s1j69dz+113c/Mtt3Drbbfzxa98hfsfeoiLzj+fZUuWEEUN"
    "lo4MMzoyRBAY0tTrxupyX6mrHSvV8vUUUxtwBRBL5ZiXLNkV8oTLHADEKTKdkna7LDtlGS995dXcdv3drFu/i+GhiiRSS4jr"
    "s+ypzpyLR9Vrq32FLGiGwoY9ypph4ZIThaSTyR2pB99ChrB+sfCSRNZSTBmYVHnLheaR5z+oE1ILzRAmVCBQnnWMcNEq4dJj"
    "DOevNpywxLC8aRgK/IbFJhAnHtBDUaJACY3U3B1V/pIv8oXPXAcl2c97orKKSGCM3BdoekeNXMkA2bG0A+6XtMmscX7zyw8+"
    "nMU4OZIAeC6BOzUAHlBcK0B6FmCGcvSQgPRM69cR8/6Fpp9VMx/UVXyTGWgNzHPQ+iTf+pk3s9to0KwKreXvzvT4hkFIp9fl"
    "hGOP4xP/+Z9cftWVdKan2Lv5cbY8voVOp+tBqqojU/GOCogJaDSbDA8PEYUh0+0OW7dt45FHH+Xe++/jgYceYtOWLezes4d2"
    "u01ibW1lbzabdHo9lg4Pc+wxx3D66ady1RWX84LnPJvzzjuHZUuX0ut2mZ6exqZpZnGTynFylVXOVb601rQh2RfO+pwv59vD"
    "RC3G9RAXYySBJSmNk1rs3DbJD77+d7nlzvW0RiN6ia1ND849Wto/rr4yWsngsuKdElK6CyKByHhwix2sGhL+7R3DHBNakm7i"
    "teCscOazHCSbduHZsLOUIJvmAKwVEM7ftvj7UKwxPBILZ62BJcuEYLnA0hAa3sJHqkx0HTsnlO3jjsd2wQNbHPdssazfrUxZ"
    "CCKv7cdWifOsHxVsJnEkGQsuqhImQPLpIcWuac4AbEUkQN1Hmq77oUJgqnRhFzygFnZXPIaZPxs8R27/M+cq981hdtz+dOCF"
    "MuAnBIAX0nZcBeB6pXR229mgwls/i+6a1r+DPC+vyczVYlZ+7wrHQ2HTyYHZOXQA+FYrOVKdFTtAapjtwM4QtStAEYQhvTjh"
    "2GPW8j+f+QzPuPRS2hPjbFv3CFu3biNOvLtBMz22mKSbNVNEYcTIyAhhI2Lv+Dj3PXA/3731Vm65/XYefWw97W6neElDUYNm"
    "o/yqTsBQZ7PimiNJU6babdrdLiOjo5x+2ik87znX8Mprv49LL76IoVaT6elpur1eMRUDSrkhlz60sEblLcu2KMYJ1oMvDnHW"
    "d4y5mACLkGBsDzfapXXaENu2TPPOV32Ie9dtJWyF9FLni0/VgZVam9JZ5CYUU0IKN0HpLADoWSW20AyEJaL89NUR77o8pDfe"
    "9b0brlK9y8DXB6x7KQJXYb4ZWBfArCX7TRysbML/3Sz85Xrl+CEYawrLRgzLx4S1S4UTV4ectlY49VjD0lWhFx0TYDplzyQ8"
    "uNnxjbt7XPeAZcO4IiFo4K10sRNSfEhQkg/5JPN9F4CbdUFmDpfa+Kj9OyEM6HUt131LFTy1bowpgVbRKrjWQLT22LkD8AFA"
    "+MgF4AUEry9Iflhk9lt7TH5/R1pfBLlobgCsfVqvD7CuJp5VfZJV10PdMaElU6g0gVWb3aS/0tB3GMsdnynns2UFtyS1LBkb"
    "4/Nf/AKXX3kl7Yl9bH7oITZv2kqS2ix0W4qLRlUxxjA8MkKjEbF7zx7uvPdebrz5Zm6943Y2b93qCwYmYGRomGYjIgpCgqAM"
    "SQ+MIRCDdanvPqt4lI0IzShiuNUkCgLSJGFiappd4+MQBFx66TN44+tew8te/EJOOv5YkrjH1HQbm80zNxkbzuUIk1NEzWaq"
    "kbNi5yMfXeoBWBMMFqMWQ5ppqz3cSI+hs5ex7t5NfP/Lf4dtE22C0JC6PApSZkwsKUSeLEUmkLwI55luaqFp4JghOHkEzlsK"
    "V62EK1YKoyG0VhssFmezHAolm2aRMV/ngTkP2FGVgvnmsZOFPK6+yNYMYJsV3nqrMplqNtbJf56pPzQE4tPUTlhuOP+kgMvO"
    "anD5OQ1OWCMQ+2kaYpRdOx2f/26Pj30n4ZG9jrAJPSd0nZLkHdSZzc4WO7Bs5p8JMCbI/mnmA8B3DWn32pLtajWyWQ8VC54j"
    "AM8A4QM5IRYCwnK42e/Byg+LwX6r97dp3SAip89FAy59vK6iAc8crlkUSGpj1isXswyKi5wJslWtd+Y2ojINLbsWguzkFxE+"
    "8clPcu0rXsH0nl1sefQxNj2+hV63h0olp8JAGISMDA3jVHl4/WN85Rtf5/pvf5stW7cA0AgjRoaGiKIII2UVymRH22SiZ7cX"
    "0+526SVxJr0MKDgY44G40WCk1WK01URVmZiYZKLdZuWaNbzoBc/jLW94DZdfegmNKGJqapK41ytmnOX7c+PKQaaiNhugo37A"
    "pWbsV20BwOISjCYIKYYEHe7ROmeMb33+Tt7x9r/EBRlwaR6MU+0My9hu1haSKnQsOKssbwhnL4ErjzG88ETlkpXC8khJYmXz"
    "lHDvHuHmbcqEwIeeJ7ScQ60gLh8rlAFtLk1YsmJjeX9V4i7b1IVlLeH9dylf2qksiTxABlJ6efPXbvAA71LPMNYsMTzv4gZv"
    "evESTj+5QW+8S+gcgXHs2un4x6/2+Lebe/QC6KnQTpUkA+B8PqiTMozTBFUAlkKaOED1WlR13TDd52gfgz2cLPiJliHkMLDf"
    "+ckPc2G/FQAexH4PVHir3t+Roc1zL7rNzPbNR8p7kuYKDVgq3UI15psBbrWg0z/jrFZOqKIAM6h8waJFhDAMme50+JuPfIQf"
    "+rEfY3L3DjY98CBbd+wh7sWkSeKbJ4BGo8nIyDDT09N89/bb+MLXvsrtd99FkiS0Gk2GWy3CIKglueV6cS4zBMYQpyn7pqfo"
    "xXH/eVAYGaTflZcDsgjDzSZLh4cYaTVJegm79o0TRCGXXXYJb3zdq3nxc57NMWtX49KUdqdDmqYYdVmbsGShuHlhzksQRksN"
    "WNQSqAMXexaM80DsOriRDkMXLOef//Qr/Mov/wfDSyLaiSPVsjE5b0fuOehaL4kc24LLVwovO0m45ng4eVjoOnhgQrlpG9yx"
    "S3lsAnZ1lYlEsQrtBH7jqoCfeIZhel9KgBTSghaRklICbcF+vX3Muyj8Z54orGnBp7cLP3mPYyzyuJ2bskzfBBODL7QZ4xUI"
    "cZD2lDUjwve/dAlvfc0QYWzpjFtaoSNohHztxja/+ck22xNIBbpWiC0kqp4JV7oUxQQEQVBhxHN3cw5p5/g6262Bpw4C2oEs"
    "uA9sF4kFzwuAFwLChwOAF01+mI/zYX+Ft6okMV8AzueV5RV451zlbHGV2VvVqMmS+RbB51UZop9+1yrRgxw8ZRdX/vtRFDHR"
    "bvPD7343f/uP/0i3Pc3j993HhvWP0+32stfmz7+R0VEmp6f5+nXX8bmvfJnHNm5AEMZGRmg2Gj7oRSsMM/cGSAmcQRDSiXvs"
    "nZwoJ0r0xcbLjFftAaK6K8iB2QgMN5ssHx6hEYZMTU0x3etx/PHH8aLnP4dXXvsSLrngPMZGhuh1OnS7HZx1iPHdXv7JUg/A"
    "eROzWsSliDoMKQEOcbH/sh3EdWGFpXXWMfzSD/8t//rvNxONRSSJh5eeEyazXN3TR+GFa5SXr4FnrhaWDAc81oNvbbN8Ywvc"
    "vUfZ2va/MxTAcASRKQPgDUooho++JODisZTpdub0zpSUsiW74nrIdGGXa8F46WEohD1WeMOtyu5UCbOwoerYpPwCyac3m8yt"
    "EYoQZW3OgfpGkMvPj/iVH1vB6mGH7fjMimbkuP32Nj/5/2J2Jl6OaFuInZK4fJ6QZNkQfpYfmay1AACmH4RnLcgNYMGDwPXJ"
    "IkMsKgDPh/0OlB/mYT3rZ7n7035nY79eghjaNB8Ads63ZFb/XQSV1OnuDK+viBSzfaVP7Z2p7Q4WJMrch6x4ZrzjodvrcdEF"
    "F/DVb17HyHCLzY88zObHt2BTh0sTpianGJ+cQgLDd2+/jU/+96fZvG0roQlYOjqGMQbrbF2Blv5Bl/6O0AT0kpg9kxOzn0TV"
    "IZeDTwaqETiucmaHxjA6NMTYUAucoz3dRgLD2WeewYuefw0veu6zOPfM0xkeGiLu9eh0pkmTJANal7XXKgaHOM+YBYcRD8Am"
    "7SKui3E9ICE8ZZipKOSNL/kt7nx0N4RCoMoxQ8IVy+GNx8PVa7we+t1d8LUdcPNueGxK6Vi/eDQD74AITb/klLkjDPSscN5S"
    "+NgLlNCVMZJqfYNL7vXVrFXba79Z9xtlh9qqlvDD98BndirLIyFRLyv1WbjKkUSSSyh5e7JvQw6N0jAwNQlXnxnx4V9dQ1Mt"
    "2omJp1OGWynXfdfycx/vMS0+6KfnlNhKZtDIzmIx2ZipTA8O5u5uHaZzQj/bnY0FD9KCZ5Mh+op6dWCc8bh+kD18xbgnDIAP"
    "VfFtruw338FPM/T4/ADYzmDAZRNBvaWiZJADjobOtOsMOiCDDnr+Ro2UU4jDIOALX/4yVz77WWy8+0527tzDVDfmtttv5+vf"
    "/Ca33X0Xe/fuQ1G6cQ+DYcmSMSITlO+jFjpOzRuaSwmB8Ulou8f3+aaIAeL5rCfBoOEdM8KG/HHLRZ5mGDI61GIoCknimG43"
    "ZnTJKOeedQZXXfFMrr7sGZxz+sksXzqGEYh7HZJuB2dtNoDSEuB8OE2uBbseoj0CTTHiUNq0LljGjdffww+94++58hjhDccq"
    "5yyBiQTumYCv7oSbdsG2ngewpijN0O8G8jZeXP/7rLJPITLKrg584Gzhty9xjLeFwGZg67I4yjyYyILLut5yRpwoHNOCj24V"
    "fu4BWN5QUlc6aIox89nnWAVgH8Djc4GDDJzDjBGPROCmlB95/TJ+4K1L6W6bQGKHiy1DQwG//6/T/MN3U9JImE593GaaFStd"
    "HnAvQcaAfcv7XG8jdE7UehzInFnwYSrGPakB+JDID/Nlv1UAPxgAztmvqxSAqlaz/rlCZTtrqeXmLcdS35jXWGN1tSmaAzKH"
    "hKkcDcGH60x0Ovzmr/wKv/G7v8vezRvZ+OCDfOkb3+Jf//3jPLb+McaWL+OEU05mzarVTE5NsX7DY2zc6N/28rGlZQRhMS+c"
    "GXpzzuQCMeyZmqCXJH3yQh9L13pKWx5/KHlOQd/ZXTWE1BLG8vZZgWYU0WpEBGJI44QkSRkaanLSCcdx/jlnctlF53HRuWdw"
    "4jFrWTY6TDMKcS4hjbukvQ6axoimBFgCEkKxGBLEdpFwmsZFo3zjDz7Ori/cxb5myOe3Kt/Zq0yknjG2TMlwXTVDojaPr5zE"
    "nA/vzKWXvFkjtsK/PRuet9Kxb7qSR5GHE7mS+Tr1QGwdjEXK4zG86nah5+quGa2G3lbOGR+wUy4EpsKCA/Hdcq1AGDbKCcPC"
    "H/7qapa3UtKOQ6wjCuDRRxPe9tcddmfFx471HXQpnrWryVrsssGtQRgdNAAPsqXNlwU/ETLEIQXgQ6H/zuZ+WGjxbX/Oh37w"
    "FUSmaG2c6/v3SWe27NrKC239wzXzRotBb46ZPl+pgq9UJzDojINfdL1lbca9JOHcs87iuptuYsmSMR7+3rf5/d/7MN/49s08"
    "/8Uv5u3vejeXPfMyloyNYlA6+/ayc8c2vnPHXfztP/wTX/3GN2hGTQ9suY5XA/7KgM7A0O312Dc1WWPFyszQGhkwYXjQ1OF+"
    "zaIqTBQzafrAGIEwCBhqNIiM4JwjjRNUHUtGhjl27RpOO+kELjr3TC457wxOPmEtq5cOM9YUjFriuEfa64DrEZISuC6SThMc"
    "6+iMCW959d9yx2Pj2NAUTRY2Y3w2R8i+2RmFRFOZMZfb1qrvMBTf7HDasPCpa5QhpyRpmYOseVZExv2s9aFIqsrShvCWe+DG"
    "cRgLvTe3HyFU6516puJZNggBWoBvKEJolFYAo6FAR/nl9yzlhVdHdMd98VJjS5hYfuofunzxMSUNYCoREvXSh81iQ4tFOgjn"
    "BcCjdE8q+h33w4Jnc0TMpxi3WG6IxdSBg0PIfg+5/HCA4tt+td8cgGPCn5kPAy4yfmv65szhmjLjgPQPt2FGFl+/9CBobSXJ"
    "s2xN1jwRhSGdXsyf/Mmf8MwrruCR793EH/3u/2bFcSfyxx/5a977o+/jtNNPJ0g7tPfsYmL3brqdDkPNFpde/Aze/s63s3Ll"
    "Sr701a/SSxJaUcPrd5X3ljd4SBY0MT41WUgPUn/pte+rlc487tFkDL6wSuEdFdU4xPI5ylysYhpxpRCoqnSTlE6ckDqHCUOi"
    "qIFTx/j4OI+t38BN372Nz3/1m3z+y9/ka9/6Hnfc+zC79ozTbDRZvXIZY8MRJD3ibtcHwk91GTlpJUtWLeUrn7mb1pD3QKQq"
    "GdCw3xRcVanEUUiFE0uRMe8UGoGwoSPs7sKrj/UOCVEpcn1VJfMB+/MptrCmKfzZZsM/bVWWhV6OyF0IrvJ9fjFq7TjWpayq"
    "LpyfU6EIaQLnnNTgwvNbpF2LcYpLlShS9o3DzescGlasaH07GMjT8+YOKw3SP5kLqZvNWryfy2x2/DpAa/KBprMvZlvyoUxD"
    "k0V8otlDdQaw3/6fzwa+MnjU7X7XNlWX5djqQNmhAE7qCR1FkEkVYqtDr2qMt3QeqNYF75wBR2FIu93mpc9/Hm9869vYcse3"
    "+PTf/BXf/7738+JXvBKA7t7tdMf3EacOFUNgAsIwxJiAiakJjDH85Ad+lDUrlvGD7/txD8LZbDetTODwLgXPfvOBl1XW238E"
    "xFCMevegW34ApqKniNFas9mMeWiV4+UqO4o8MjEQ/wjnHJ1eTCeXSYyhGQYEjZAYZcf4JLv27uPOex7iPz/7dZaPDXHeaSfw"
    "/CvP5wXPPIszj1uGakCvE9N7YDsvf9kZfOzZJ/KNGx9naCQk7ZuaUSj7M1IM++QTSjOxT5HzzxA7WNJQ/m2z8Jzl8P3Hws6u"
    "b2l2ed5DpoWnKiwPlW/tE/5oo7I0hFj7p3qUf0sq3j+XPaAq97iMlUvxN7KeEMo2akxQjhxyCkHAKWuFoSAhRouFNM+SHDi4"
    "Za7XtlRWJ6nYHTU/91QHYUF/Ulr1cur/fpGw7KkXR3lASWNA6tkcmfghCc5wzqHOFVkOta1fXlirDGvTfutCv8KZoY/0e9Aq"
    "7zIfi26qvk4Bg2M4ivjV3/oQdnIXm+++hR/9g79gbNUq71vdt4OJ3btx1vfqB6H3ahpjsi9/ge/dupW3/MBb2bl7Hz/5cz+f"
    "pZsFtakceXByJ+4O2m71Vd4zoMkHdIoWIFwN+8Zky0wtwbPcJ+Yz3Bz1fpUcE6ouEs30zfw6ceroxtXhlEIghlbgJ2NMdHt8"
    "5+6H+c7tD/OPy1u8+Mrz+YFXP5tzz1pNd/dmZPsWfuoDl3HTdzZXPNtZQaxgwm4g6Ep1H5yftFpnprndrBHArz0onDcCJzeV"
    "thUCygnJKoZGqEw74efXeeAOjZdBhL6weK3INxWro0qZ0qYD8USLBb5lYPXyMIsFrdQvMIwM+ZzhYkHNz8WKlVBVD2UCei2u"
    "chCW9Ceo5Rii+1kWnuhoykMpQczbfjZf+WEuxbf9sl+QmPCn564BZ228A96lVGe8SX0NmNXtgPRZNuq/kwNv/sLzrXwUhkx3"
    "erz85S/nZ3/pl+jt3oQ2R7npphv52uc+w+bHHmR0ZAkrVqzyXWSBIYq8xmuySrXJmG4QBMTTbZ7zgudzx223c+e999JsNAmy"
    "zibwweups0x32zOKbsVIm0oHVlnk8RJDaEp21cgKWZFAI7NCRQFEIr5ZIJvAW2yPZcDKapjl2EqliCm18TqKD5XpWUvXQioG"
    "0zC4NGH9o1u54YZbaU91ecY5x2ImJjnhgmU8umGC2+/ZRbMVYN3M0bv9klMZ7pH7YysMVaixepfpwXtSeHgKXrfGtzNXUzlT"
    "YHVL+NV1hi/shqWRkNQmMEvFa+6Ty6oLp/bJDfmJWjbSZJ+FEVoGlkfw2muXsHwJuJ73VKv1oL9lh+MLdyb0RLwLwidvVIqR"
    "2RlsBDMPF0RT0j+TARYZmQvdygBgLqg/Y2TRgSbtzHvS6BPIgA9UfJsP652P/FC9XwbJrot9074mgyoto5LWpwfeuJTXg8y0"
    "Z1FneFJgTvaXnSUS+LGf/QV2P3Q/n/jNX+DjX/gm1++bBmBpKCxduYYffPc7+Lmf/ACJ9WMzvVm+ssHPGLhVJWm3+dVf/AW+"
    "9NWv0+l1GRseqYkivTieySOqUzAyi1MlcrYo9AQm851m1qeqJiwZR8nTyPLQcJ9RI1inpKbUHF0WD2krh7/KhEXqu4uatiFS"
    "BHqmTpmOlZ4R0oYQpZaPfuJG7rz3MX713Vdy/HEtfvgdF/OFL68rOuOKFLqiO7Ac4a6VKZfVRHGt+MOl75ONFUYD+Noe+PP1"
    "ws+dpOyJoRF6trsygo9vgb/fpCyPvBasfYW/uuOm1J+lclJWg/3L9azMKQkMGKucclLE8Sc2SXvd+okrjslph3NgQi3anEvX"
    "2+EjkFXZcL9B7Atgtwd4vDDLlI4nnAEvpvuh5mxgQd7fgZkPi8OA/TTefNXNMxWqhFekPmiobo6fmWYmRb6BZw+5BSS3feVF"
    "sJxdRmHAdCfhWVdew0/9yPdzyyd+m6ETEy5/0RquOr0JsbBpb0icdPnCN69j544dvOa1r8GpxWQMM39RhYVOodue5tQTTuDu"
    "+x7grnvvZbjV8iNw1MsJ7W6nyHiYWXAr7U6ByVhvxmhD40Nqhgy0AmUoFIYjaIUwHMJICK1QaAS+QytnwkGRdVxtKBiUiSEg"
    "g4s01YGk+f5VKuCfM/XEQtuCNAO2bJ/gjns288xTV3D2Vcfw8IO7uev+PTRaYRZXWX7g+Rk6Y+MtdVmqlqObW8Zym6H61LSb"
    "xuEZo3D2iA9UHwlhY1d47/35EDUZ2M5dP5cqnwmlVbF2DlGdBydEBkZCoZHA679vKRdcGJFMxL55JWsSCUO46a6Emx5zJFlD"
    "SZaeST6cI69XGDHzZcB/emDMmSPLHWQ6Yj85wQskhUecBHHI7WezuR8kh6xBHt8Dyw8iSE8XAsDZaJqc1Uif80G00ibcP5W4"
    "7m6o+jT6rVvSd39kPJvUVPmt334zF59yN6eu2MG5p0ece+oEV53nePOzh1kyEnHrIwErl4zx9Zu+TTOKePG1L6E7NYUYk0VR"
    "Zq3J1qHOYlNLYAwjIyN88lP/TWACgixUxan6CEqZCbz5awsq8kNohIaBSJSmEYYDZTQSRgyECbQSWCGwIoQlAlEC2lUi55O7"
    "mlFFO5aZLovZdOhiDp5U4zkrHtjKsTR5t5xI0abbSRUNDdPTPR65awvPu3Q5J5+7mv/6zDrUSM1wOuiF5Cy46jzQA2wMNTtu"
    "sYM7J4VXroThwG9Nf+xBwz3T/t9p35mR81eTLQC1Dsr8fWYD3ovZcNkxCEUIAw++Q4EwLMpZywPe9c6VNFwMSQrZzDqcH2H0"
    "nzckPLxXSSSLqazo8bkWrZkEEQRzt6G1TPpnVRfFYBliP3iUHea57H5FnjigPWgAngf4zgrAh6L5YiHe34MF4JzRiFDb8PSP"
    "h6/+r4j0ASu1kTfSz2D6nA9BVt13ccrf/d27+P4rdhN//B9x199L57r7iR/cAStHMSNNrrpilGFJ+Oy326xcMsRXrruBFz77"
    "ak464Xg63V5h43Kpbyqx1k+Q6PVijjv2WL74la+zedtWGo1Gof924l5xHGoFQUpACwWCDHxbAbSMMBYpS0IY6sGxY8Lzr1zK"
    "a1+7hte96The9urjeMGLlnH1VUu54JwRVjSFdHeXuA1Rwz9XdVdRbuEHG+CkujhQ7RgsC4TVQmBuhSuaXCSb1hwZpsdjpjbs"
    "4o1vOYVv3bqXRx+fJGqEWV5wCcI646yXOh0twLg059b3st5f3DKwORbWd+Gly+H31wsf32kyy5nMHOBKPXCHKuPNpnXWrIv5"
    "AmnywHhfBBxrwtIevPONKzn3kibpeM974bweRBQKW3Yo//LNHlMK3awjz2aeaKUfgM28ALgpHoAPzhkl85It52pHWyigz+c5"
    "DrkLYjHF7Lm4HwaAbx3U+wB5QU4UrTYNDBqaWb3E8v2oK5mRUB25WWl7qHSRVf6sAaJA6HQSfudDr+RNz0rofPRTmCmH1RAT"
    "gd3cJf7qRoZedSrxrg4/8vKIr35X+OpdQrfb4Y/+7C/52D/8LTZNIQy82d9pESjvnJIkCStWrODqq6/k7gfuy+QHSCuTLqQm"
    "p2jNmZFf3A3jK+pjDWimcEIAr3zLGl7wyrWccMYwNCPQTNhNLYjjssDwKgubHpnm6/+1ha9+aSe7UIKmIL2KBptV6AvXRKY/"
    "V7MkaotcpZBpKqHpQbF4aG1hCQSSxNFuGa6/ZR8vu34d7/r+E7nulh0E4icMO9EZSR5KNVhJK7poOWGjZOzVx/nzIVFhJICv"
    "7BOee7uyK8maLSrjWmUAey6yhUVnLD79LpqiQGqEUNTLPz3lmguHeO7LlpBMtL1nwHnDsnNgGsL37rPsaoM0QNM+z/Gsnph5"
    "XNM1+5m3lhUTjqUmqlcdMfOa+7ZQ7DqYWXFzuZmDBb7FBNL9Dd2cserMfTshB1wJ51qDq+41Z+Q8VAZ0VvXJCtB6dWKmkleC"
    "eN0olFt+olCY7qS84iXn8VNvO43ev/8XQU/8FZj6nn1CIVnfIf7ONtRZtN3jg6+NCMWyeukyvnHdDdz/yDqazSZJkhSOjjT1"
    "8oO1KdYpSZJy2UUX+UKVtd49kAGwDLjMSreCFNMhmkYZiYRmrFx15jC/838u5B0/eyYnnDJCrw29vSnxvpTeeEp3SulOQHfc"
    "EveUE84c5Z2/cha/9uELuOSkFsM9ZawhDJlK4E0RLCMFiBbstm9blOvSoWjxuw2jRXBO7gJoZJqoye6fTpTtBj71r+t4ztkh"
    "Z584TBqnhKbCpGu7lcqCVGPmOrMYK3XW6LJho1ahIcqu1L+G+kzBAaCnfeS6cqcUhdFssakUQgNRWiE0FE4bM7z1PcdgNEUz"
    "6cF7/7zc1Z5QvnFXDCGkLnNz6KB4Ua1ZCg8GC2T/itNAN8RARjpAB14M1rqYmGl4EtwGNl/0FeUOyy33/IjWbTLUpYTyKtPZ"
    "tkh1oK2Gt2i+ZZZiCylOWdIK+cWfvRy9/gvo7i7EFu1YXJLlj8eeVLbvGkd2delNJlx2kvKi8w1qhuhNT/H1679Fa8gDSZpa"
    "kjghTVOSNCVNLGotnXabc848g6HWEHHmfChT0uoXenWApcGHvERGGG4IYdfx0meO8dt/chFnPmMJ3YmEuCegAWEjojHWpLks"
    "orUsoLW0QaPVRBB6HUtvKuWsq1byi396Kc+7aJSxWBlpeJCMDFmRru4trrb+lr5jJRDfehsZiAJfEGwZYcioLwwaaOZWOONH"
    "C+Wf3VQgXHdfj+13b+VVz1tOGiuNgCzusq/wJTqABEoNFGct3VfOCqu+EJmnn4kyUHzIB7LCzGJKeVxK5huixe5kNIAlIRyj"
    "ynvfdwxrT4R4X9cPC80yj12qRA3hpjsTHtjucFn3ncsnQev+GK8eNlyYbSDnE1lYW3QGPP/jMudHLgo7nc39sD/tdyEfkMig"
    "F6YzZArpg2XpK1zRp1WCDMhS8EWTKDB0epaXXXsml6zcR/fORzAEaMeS9hSbKJoKLpsnloxbeo9OIalDUsdLz/ctuyYM+Ob1"
    "N9CZbpPalDTxYTZpkmDT1LPg1NFud1i9ahXHHrOWOE1QvDyxvw87L3IFxrsbpKc8+8JRPvg7FzA0KsRTKSYwBM2A5rIW3Snl"
    "gZv3cNN/b+OmT2/lwW/vYWpfSjTapNEMEQ2I98WMLQ/4yT+4iCvPGaKVKsOR15dDUW+dyhbCaoW/Nqk4Y3858DRFGQq9NLKk"
    "KYxGMBKJ/wqFVkDmRc4uDIUtCl/7+m5ecEHTv1NniUzFikUleKeiUEtlkZZq87nMdEpIbR+VD7/0BbQZGZNVaUHKnVNxDIz0"
    "+bE9228Y7zIZDmBpA45JlPe9Zy0XP3eUeHcH4zSPOEMdBIEyMQ6fuikhiXwesFWpZKDQl47DgiHvQAX0ammxP2bgoFn2/Apz"
    "iw7qB6UByzzMzHMFvNksI/P2Dx/otdVdYQtYY/pTAaTwfuaVcM3SsHKdr971lTEYmcluTE2CUFqB8NbXnwr33ZPN8bLYWHEJ"
    "uFiw1mFTf+GkFrqPd2me2IQYLj0GIunQRrj7vvvYsmkLraEmtrCgaWWkEtjY0Ww2WLNqFY+uX++11UEymFDJavAe4ND48eon"
    "rQj5xV89i+awEHcSxBgawxETuxxf/buHufGb29m4PaaXlFrximUBF161imvfchJrTh4mnuoRTycML2nwQx88h80/eycPTfv8"
    "2sRBkheX8vH1hV4utbltkXiGG4ofFd80EPaUCDChL7q51H9vmj7vtpfmczMVmnDrA21e8XL4oReO8T+3TLG362hEAbEFJ3l0"
    "plQKc9qnlmvfJ6wzhrXKzI1T316jwrRrs0J1RvhOUPkKKYeGDgU+enJZV3n7W9dwzWuWE2+bwA9680NPcQ6XKq2W4WOf6fLY"
    "HotrQBxDmskkRftx3q5ckUgWEK+YvyXd37U8H8/tbDrwgbriBv3+gXTgg/UDP6GtyHNlyAeh/x4CCaJeUKldJio1kW9QmHm5"
    "G9V6ilgxWqiCbwZ63ZTzzlrBVadYki9u8t7cxIOGSwWXZolZVrLkLOjuSlkyFeMETh0NOH4MHuiGbN++nQ2PP86ZZ55OkiRF"
    "v7+rAHGapERRxIrlywu3hMyGvcVK5re6oYGkDT/4geM55pSI7ngPMdAYDnnw1n38zR88zMOPd4mbYANBQkgNdICd+yz3fno7"
    "192wix/96dO5/MWr6U1Z4smUYy5YzmvffAJ/+pGNNFtCz3q5Q3K7X0V/zBloDkCN3JURgekpxw7Di166nIueMcbSlRHqhD3b"
    "utz+3XG+c+skuxWCCBInOKfYEB7Zp2x9dJwrTwq4+pkn8Hv/so2Nu2IajZCe9Zqwyz47V+nwLa2/Qi2zK/cAZ5d5CcLal4FX"
    "KdJKdYpKRgFVMdniXrJeLboQc907Ej9FYySEZR3lnW87hu/7gdUkW/cgPYumvsVenGJTaA0L37s14bO3JLgmdBP8dOTM/aDU"
    "NWBFDh1FnA9WZEU7nX29O+Ju4eE/TvMD0QPpv3Py/y2C/NB/dsmBHlLriKsH8EDVN5fHGFa2k9mLDY3QVrj0stWMTe2kM97D"
    "JIKLwabgrGclms+htB4A7KTFjsdIUxgRWDsC9+8JSeIpdu7ezZlnnUmcpt5DWnR1eQBOUotTGBsZhaxApH18Qqvb7krTSLen"
    "XHZ6ixe/eCXdfQkKtMZaPHD7BL/5C/eyJ1HSYaGbKpr0OSiAcEjYOGn5/d98iA865cqXHUcyHmMnu1zzstV8+n+2cfe2mCiA"
    "wGnflr+ctVcUL8Xruq1QkI5yzUUj/PTPnMzp57b8dsECJoBwBS99w7Hcdv0O/uqvtvDIzoQwwjNhBztSuOfhNkuGlNSFfOzP"
    "LuC177uH7e2ERmBIMvStVvLrIekVtit1L4TWNlRSo4RUFu28yJUfr+poJ5N5fUvwVaKM9TYMjETKqBHWJMo733M83/fmVcSb"
    "9yBdi6Z+1ZaMADdahu07LH/7uR4TAtM2035zZ1oWlalaDjOsuYEOQoYY5IY44C5Xq+tdneHO2RFRGT5+uHMhnvAiXL//d4EC"
    "+n69v7PJD4LIwjC4z3varzz3eZRmaL25Ks3MLqaauTRLsrrivBZs3oGm4GLPftVCmo0118okX5x/jJ1K0V6KSbssb6akWbjK"
    "3okJRIQ08cW3JEmJk4QkTnwxzvqR8kuXLvEAnIUPzbYZKERAA3ECz7lqBUtOXUKrYRlaZpjcHfOHv/sQGzrKhBH29ZRO6v2k"
    "Hec70KZS3/012VN6IkyFwt/8yTq2PDRNOBKRdBNGVgW88KUrkV7pDza1ZpZ6FKbJHA5DkRDGysuuXsof/sl5nH7eKN0JS3vc"
    "0e1A3FE6e7q0Jzpc+twxPvS/T+HS4xqMOKURZsW+AO54tMfJq5T/+uxOVjWm+MvfPJmm+uJW3rlX+KJzS1http8M0P6phfAX"
    "J24FaPPvResV5zzWMzB9kkOWsZHr3mORMIZwiio/8VMn8X1vW0OydR8Sp6jNt08OlzqMMaQp/N0nOmyacsQi9Gw2DZlMA5ZK"
    "WBJ+RFI9kErmeT3VB+nuXxuu68ALLeTLfmpPT4Ui3KJbPI6YimZf/GCtPUDrfrcZLcfIjGaLYos5YH6a4MeejzUN5x8XwfZx"
    "z6id4Ky/btT5iQSpBWt9dqufqito13mxNHUsbSguTXHZCHibWtIkJbWO1HobWmJTf1+SYm1Kq9UqGHD1PWvfqof4izJx0GgI"
    "X/jWHv7iw4/yif/Zzfe+Pc7v/8EjfGd9TCcSxmPoOug6KSYrtG02ZSH1P2snSkfgsb2O//uXD+ESH7RuE+Gq565ldESI08ro"
    "HalwsOz1GNQHzIRCYJVLThvi137jDFotoTee0GgYhlc0aA21CIKAoVFlqAnTO1OOO2WIn/vV0zhp1DCU7UKGIti4RzHOMeXg"
    "8/+5iauf0+Jn3n0iadvRCL1Wb6iHoUvFKVI7LyR3MUitcFhKTzJjYTZSbSwpO9vyOW9hUWzzTTDDASxrCWOp48Ilhp/7X2dy"
    "xbUriDfuQuIYcZle5fwQTpwSBco//WebWzak0BC61o+jT5zm9bks/6La5TdgqOwRoV4+OTAnXPz3PbMAN6/VcBb994D3z7Ew"
    "d1AHVmSGzFBlvKL1mcD9yphI/9CdShPGgC44Z5XVa4Y4rpni9vUwmgFtPiU3izV0NtODs1HmNlU0ARL/hBF+D2mBdrtNt9Ml"
    "iRNMUEZqu4xGp2lK3I2xleaLQY4PzeagSTa6PbVCEMADm7r85t9sZER81kMqELaEXk+LaEntY025X9e6rMgTK82m8NkbJ3jV"
    "7Xu4+Pmr0EnlxLNHOfmMUR64ZZKgVfGjVrT5POUrdz80U/iRHz6WkRWGzl7L0KhhajzlKx/fyT13jDM5bTn+xIhXvmoFp583"
    "RmfccsL5I7z6tav403/YQdDyi9zenrJvyrB8qeG2+xJe/+Ae3vOWY/jydbu489EOYTPIwhH8h+eq9FbzgaxleI/fZWeyQq4H"
    "V9XUAb36JRhXxguhhKYsOEZGGQ68u2NJx/GcC4Z5+y+exeq10F2/G2O93VBTi1hFvbBLsyn8v093+ewtMbbpQ+ITLb9Sl8lb"
    "aNl+rJWGEmbPqliADKELfILBeu884ilnMxNo1ZC9iDLFkV2Em8XVMHdHxexblsr981pdqgynmrg1S+JvxSOa67yDf0cGaCqp"
    "daxaFrHMTWHbCc4KLs3ST5yW48wzZFPnQcyBt6HFAhJi01KjdNbS63aJk5hQw2rwNaBYm9LrdmhPT5fb/ErrkfTBscuSyUCJ"
    "nWdgw8MeBOMMbONUi9wAV2sS05LVqeIErPgYxhTvOf3I327iR5xh6bKQRqRMdvwoeleZyKBZ9aUYR58x107b8bwrx3jms5bR"
    "m3C0ljbYsn6C3/q1dTy0rgsNz9z1LvjWDRP89E+cyLOvXUWyr83zXrqET31xL/dsTTABTFnYPe04a63hvg0pU+v2MjYK737L"
    "Kn7mtzfSHFI/RDMPsM8HdVY72SoJaf01gUG1hdK2WMlX1rLY5jv3vNYbZaFHI5EwhGN1T3n1q9bw2h8/jSieordhH8Y5SNMM"
    "fP1kTc3A99Nf6PFfN3ZxLT9yqKue/aZaEOXa5I0yNrMyMWAhnXBZIHsfKEqhpfcN/Zqbc2FxksqeckW4g98W1G1tM0cPcUCf"
    "4MHZz2apwMl+764V3criS/XErZPsvLiUAiuXQCtp042931eteC3Yeikicw4V42vUZQMgnaI9j857O1q0cbZaQ6Rpik1sNgSy"
    "5mkiTSw2SmlPt0uGKiZDeQa24LoK0yN7TWI8WFRXT6cle8p/2VQGWNoMgG12YTcjuPnuab77gfsJGj6QJrZK1ICOzdhyBg6I"
    "Ft1lDl+cNA5e9Yo1EEW4Xo/2ZI/f/V+PcusjXVpjUrC6Zgv2WeVP/ngjo0tDLr60SbRUeOmLlvHAP+6EhjChyu6u4cSVhs/e"
    "kbJ5c8zZrd285BnHcslZQ9yzvkMUhX5HopU9kNS36SXNq583BSRrPUWvGnLvx1FlBcvM5WBMbrWD0YYwEjvOXmb4gfedw6XX"
    "riHZvIV43yRGFE1dVnDz36vNdhpf7fEfN3TRIejko+ddlvmgVLr1Ss1X+97bYrgYZrOjZYBKJThQB923UIY7G5Af0RrwQSUL"
    "zWYvY275vweULw7dAuK3jJoXTqQvAnDAl5QWpLr2W69kU4uYkWzLCmHoIImzMNzM+WAVZ7PhjWkJvvnzmEAwDogVO52yY8oC"
    "jkBgydgYcZKQ2pQk04LjXkzci+n1YtI0RUWY7nTK55PBrSe5Ed/hL86MVBFnumF+IccOes7nHeQhLlZ9pGGqPps3zX43yWag"
    "dR20rdALhHZD2GthPFW6QDv1zNWqlCw40yZzkE8tNCJYtaqJaRiGVgqf+LctXHd3h2BUmOzBVAKdVJmKlWkVtqbw53/9OFMT"
    "MaoBV1y1jLVjvsnFAtsnvJ6+O4H1u0AmUka7KS97wQo09kU/rwVnEoGpBNZX3BmDUt5yPThv6fbyQs50ve3OA6/SMEpDlEag"
    "DAW+0LY8hOUdx0suW8ov/vlVXPrSlcTrH8dNTPlg9dgiGfN1qS+sNiP45Ge7/PPXunTCjPlmwJu4/BjnIOyPdc6EC4dMdSTS"
    "YSNysqAmjEGFuMWSNp+UEsRcAHYxxfCZlraD74aTQUy3LhlXPiEtLRs6oEgn9W45wDPVbuzvd4pL88m5HowLEFQpJiNEIb6z"
    "KYGJVNkybUAdzUaT0eFh3w0XJ4ixlSaMUr2O44Q94/sA6PViojAc2HpS/YcjlzkUo1oX2wd6ibUWIgM+9tCIV1g8mKsfv15Z"
    "onzPgGZgoOW2WLUICM/ZWiLwS7/9EBeeM8zypSFfvn4CRmEyzkLfs+dOxf+tRiDc/FDCTTe3efHLVrJ6bcTaYxs8+nAPF8De"
    "aUvTCaHAjglAAnTrJFedv5LRYSFW5/NwyQGqtJ6ZLFmmmKSdyRRa3b1XtmeiWgB40WmYtxRnWm/TQDMyjCaOM0bh9e89i+e+"
    "5VSY2kW8bgfGOZz1hVhxnpq7xBaOjY9+qsv/fDcmbQpTidLJFssq8NoMcG0+njj/9LR8rapVi53O+5rsa6ZbvDCdOTzXEz2S"
    "KDycAHi4V5jZWhcXov/uT4GouRlqwCx9tWKKCQIig7Tj+tYkAFzsPB20XnbQnAm7/lAUf4Fb9U0HWM/Itk0LW3oBaMKSJSsY"
    "braYnp6up3dVWIyqMjE+ztZt22g2m5x7xpnc9+CDGGOKQPYZVe8MSFwGvFq4Qur7SpHK/LK+rBoykcMgmEwrT6HW8qtZJ5ar"
    "zI2r7lnzI+1U/fihAB7cnnLXxgkUWDLiX4NVLXytucUryt5DInDz96Z4yWvWMLy6zYq1IZP39DBZQ4JRb/Oa7ABBhN3T5pTT"
    "GxyzOmL9toQg9M9bLcTm+dFSGSyaCw85E1bpc04IfdOjfa5FI9N6W6HQBJZ0Hc+9ZIw3/dQFHHfeGMmjG3Djkxj1TFcyjUYc"
    "pKmj2TB0OsLffWySb9yXoC1vA+y4Unqw2TikfLeSnXIVTTs/V6RSBtH8A5x3napfB67LCwf2A8/2nE+0DjwXcA8PDWAeIjlg"
    "ji6GA/l/DwZ4dRBgiqmk1FY636qdS0rZ5yTlwEOpxlBSxiY6vJ0oSr3DgKzZIm+myluH0bLEqxljaTUETZUgEu7cbZiMfelk"
    "7eo1fppyp0MQBEVgvDEBKn7mnaiya9dutm7fwcrlK3jbm76fX/rN/+XH1eMGHpdqSLlqn5tDpaiRazXARasukGpsjeIqUepC"
    "PnKhnEysWSW+/PvlIufUa8UOL9OEBqJhf0w7lTnqxSwz9c0LTv3xbbbgyzdPY39lHcceJ3z3wR6m4Z+7kS0ICTDe8Ycj6VqW"
    "xl1OPjbi4U0xjYZ6Zps5BJxUmxWqQzq1VgIopn9QnTBSppflbofhEJ+J0XGcvlR444+ey7PfcDKms5fePQ8haYKkFk28GJ8P"
    "17RWaY0Ytm+Fj/z7JLdvTHAZ842dn7ScZAtcoj5wPZcbHGV0ZnUGns5cig/WBjFQB56rOyJPAjgUesihiqYMDzX7XVAGxFxy"
    "HMrzoF/XkUO8qpXMrRjIqbXe/OK/laIblfSqyrJfAnTGdFL1F8QxTTirBctTZcoJw0GFamp1LhmF5UmzK7kV+ZAeUL65BbxZ"
    "CU4+4QREhDiOMUFQzIkzgS+tpElKM2qwfdcuur0uS0ZHeeZFF3HqKSfz6IYNBANYcB+xL3+WLzJ9UF1j/Hm+a8aupOiE0sqQ"
    "U6nPd6tMTu6fTV1lyvnYH5vp0TLbqiFFHwlY78RI1fFPX54iURhpQhT5zsOGgSjwzHxfW6GX+o6+acupq/yqKZRWsWpq8ozp"
    "KX0ncy41VCeLBNm/Q6M0BJqREKWO1V3lxS9Yy6t+9CJWnxKSPLoeu28C0dL7nc8LcqnD4Ittt96W8HefbrNp0uEimE79dItc"
    "8811eKvqB25mn4tnulLnoQM9ZwdrRJsLDpZAnDNlmEMX2wKsaIshTxzoOcJDgU2HRq+V/RTuZGHpZixU2pj5bs0AJ0M9cF2r"
    "G9KaNBFkGNNTZWkIp7WUYxowZYVbtlm2dwPOahniSVekUdVC3zM5wjloNTxjklTYk8BXdhSbdc44+WS6vS5pmnqNGPygzjQF"
    "AWsdrWaLjVs2A7Bm1So0TXnHm9/Mb/7BHxBFDWzcqwXI6ICdgfZJAzXrWjELTWv7hRxYpXJVIYK4OtxXf6tKSES8Li55EFI2"
    "6NNQaZKZ4TnwWrzLQM+qH7mTKDSG/ZQKtep1Z60E3hjoxQ6dinGJg07C8UtD7z/Oipaq3hbnO8dyeFWqncpVsC79vWVLcZRF"
    "SLZCIVLHcEe56LQhXvfeC7ns2uPQPTvp3bUJkyZe0I5Tcuoq6v3gjcjT/f/4XIdPXBfTDiANvdshzvy9iSqJy7rdKBsu8knQ"
    "g7+0nkgpC6tjLQTkypEGOtB2tuCW5IVthg+tBnw4C3CHSm8eJEkcDPiWGVXV6Rbl/LF6J5zWGJ/0Lcn51rhl4DlLlctHlPFE"
    "uG4SHo8hjh0P74o5e9ig6ggMWJHaBARUCp/tWBNc4qMWv75TeHQawLJ2xUpOPvY4pian/AExZUHQZL4eFZ/9+8DDDwFw+kkn"
    "s33HTl597bV857bb+MJXvkIUhiRpWp9IXNFzdcBZ2q8X19pVtFqwzAc7ZkdXK1vfCkMe9FeKQlAlN8FIdWx8He6Lz0qkuDod"
    "UhTLnFbm3OG36MNhNozSQaCKdn1RlLZlaTOgEUjREoyq/5wqaGv6rGdldq/Ww3RQn2ER+AzkRtdxxgrDq3/4PJ7z5jNphdP0"
    "Hn4ApqYw1qFxiliLWkWs4rJmndawsGOb4+8+3eZbD6cELaHnoJuUHt8ki8TI35ejnE5dDY2ftSDdtyjKArGgvxB3UA0Z8wT8"
    "J7IQFz6RgHswBbZ5FO8OugFjoMOhJkjn/+tmiMz1DOC8fdZfqNZ5P+tFo/DK1cKZLeWOSeFL48KmnjIUeEP81x9IeOVV/ncw"
    "ZfqYzZmk+L12M/Rxg0nqL6h/3FBsrrng7HNoBCGdTocgDIu4tergzzCK2Du+jwfWPYKIcOpJp+CA9Rsf51d++qe55bbb2Ll7"
    "N2EQ1KZkzJZWOSCws7J0lRylpg+L7zxDdMb49cGbxhJ8i4NdqdjnzgjROlRUpSKTNakYtNA7c8tV7srAKSuHhXFr6Fg/ncOk"
    "WddITwnEZhY0LzW5SnOJqfWZl3GZ1dS2PEQnFGgFQhQKUdexxsALX3YCL/+xi1l7aot0/Xp6u3Yj1kLitV6x1g/QtIpN1cdP"
    "Ng033pLwT59r8/ikgxZMpurtZRnzTSkHYOQxk07r9kLtz3YoFri8e6+q3uvBXauzNGQcqmLabIW6wwnI4RHtflg4Sx0ctLMY"
    "YJ/14s/QM6nOIWM/gzaFAGXawvJQeO9JcO0KpZvCv24VvrTHXwTDgdfgGkb56n2WfVc3GGml2KSsnJcTN/yFsLTltcolRrlp"
    "l/C5HYoRRxCEXHL+hbR7PR/G7lyZRyCCiME5ZTSMePjRR9mzdy+nnHACx6xdQy+Omdo6TUOEv/79P+A9P/szTExOEoURaZrM"
    "KkH0SxR13qoDLW1SnSSss4h4MugXK+3IKH0Gfd/wQd+E+OpzOr8o5t10VrMZc+IZcRBAS+CYpQG7ekIMjGVb+8CS5XP44iGV"
    "7IayTlAN6tdaO3FuLQvyiR2B0LCOZTE867JVvPw9z+DMZy1Hd24lvu0+xKYYq2icZCEg2fy2LAuk1YTJCfjop6b57PdipAGu"
    "IbQTzTzXWbhOxVFSDNjUatBORTzra7HPT3KDYGsfvhw8ag1oJ87Hpi4EFJ9om9mBXkP4BLwaOWLAXOYd8l4EbufV6qqs3y89"
    "SI0p+84lhy9+vHA1vPdE5fxRuHdc+PB6+M6EMJp1OqXZxzUSCY/udHx9q/L6NQGdiZQg8Mljgk/DshaWDntW1kv8IMs/WA+x"
    "+g62Z5x1NmtXraLd7fgkMVcyXxVBjJCmll434ObbbgXgsosuptVoMjk5STOKeGz9Rs4//1w+8X//gR/9+V/gsQ0bfAFPBHVl"
    "J4jOULlnnnnV+ELVmpCwn6Nfao5VcJV+Y0XRIlvXWl2+p5V6Zkc50ULLNuJMGnKVz3lYYO3KiPu3JgTAmobfdYj1aBv36sFF"
    "Bh+qo6q1HGjPevMgHe9saBofFh85x1hPuejMYV7x9gu55BWnI7099O69E9ptz+JT32UiWYSkqpLGzjdnDAXcck/M//1chwd3"
    "WKQFSeq7B/PmlyTzUBfMF/qmG1eOuNYRpBrIXS2g9tU0FwFwnyDQfAKyg4/4LIh5hrDLoZM0tOZ+kFoaV19jRuaHKd0NvpLd"
    "dTAk8HPnCG86XhkR4bNb4H+vU7b3YFkgRepUkdEgflDjX1+X8vL3NIk2Wjpdz5xsdpUsGRaGI5joKmsi+OvH4Qu7sy1t1OCa"
    "Sy+jPT3tcxuM8WlbYorhkogQmICt27dy1333EoYh559zPp1OB+cscQLNZpP77n+QM884jf/6h3/gw//fX/Ox//wULpsXFxhT"
    "NGLUQtwH7vH6R6pXVshqSr1Wm7Yrm1OtXyc6i/RRFxZ15sdZo+hSWAUdZWZHvrCOhcLK1UNsuDdhNIATh/I9OxAKu9vVidaV"
    "YHWjFb2ZYuhnPqOtGQgNdbTayrknN3nFOy7i8leeTNNMkay7GyYnMHn3WmpR59vMUbKONmVoyLBnl+X/fXWaL97aowto0xfa"
    "UlVSlaKZomxgKTvbNOtkrIUbVXcWA64FqRYVswXHzbrkLqpkcOA/MFs4+xF4O/IAWAYV5wYP4Rw0gv7QyRtS6qWUhZ4cYOkb"
    "DFnM6MqCUsYT5dwR4cMXweUrlG4Cf/Eo/Mk6z7LGQm8HIjuRc+3SOu/rveUxy299M+X3nhOS3Jmi40Ij8oMTQ6OkPTh+CL68"
    "Ez74iBIFhsQ6nn/JZaxcsoROewoThBgTIIFBMvZqjFeux0Za3HbvvXS6Xc498yxWLV/OZHuawBg0m9prAsPd997P8qVL+OD7"
    "f5x3vPkt/NsnPsEXvvpVdu3ZM+eScdW9oMxyzfbpEPloeYrcXVNqw3m1fparrfpU+YSo6gmgueZcH2hSno5WOWttwLIVARt2"
    "pYy14PgGuF72uNCwZV9lEkf+GWYTO0z2fTmjTmiFhoZaGm3llFUBL3nHWTzv7eczthLSxx6lt3OX7yh06nXeJOtmU0Wdz3Fo"
    "NPxu5uvfjfnol9us22VpNL27IU7KTrZUS5+4y5tmKlJDmWrW3+Go1Ho4tSw157bBfMGpLabzbcSYJ+MdMKpe+9ZwHWg1OwKn"
    "Yzxp0tAOpnA3E7QXwpJ1Zs5vdbqBltON/fYz7933nUavWyv81rlw4qiyLxV+7V7hnzcpY6F/UamraMxZ8HV+Sx0MtYQ//1pM"
    "EIX8xosDRnY5gt0GJhy0/R/64jbDO+/zVqrUOs466SSuvOB8pqanEfFxlcZYxGYgnOm/YRiyY89ubr79NgAuv/gSPzHZpmgQ"
    "+MERxoEVwjBkfGKSr379Ok45+SR+6od+iB9++w/wwLp13H3/fdx1731s3LyZiYlJ4jim2+uRpKm3V4UBgQmIwpAwCgmM/9vG"
    "GAJj8ggsnHU454qA+DhO6PV6vvC3H/umj6L0TTEua1YpdOEq4e33KxcOjCqoZL7cQGjE8KpnjjKZpmzeazljKRwbQjcGCSF2"
    "jvU7vFZMBsKG0i0TVgptUeilqFbXcdpywwveeAbPfeu5rDze4B7fQO/RXRibYKxmXWxZN5v1J4JNHWGgRC3Dug3Kv35piuvv"
    "i0kCCFpe3krzXKRKK7F3yUjhKhlY1KxMcclbjXPlNXf8qM6UivKmDHEHUYTrcz4sBJSfLAlohw2AD3YQ5zxMCYsG1vv7c5q1"
    "oYkpZ76ZykTaopMp03utCj0n/MrZygdOVcIAtnbhx2+Hr+50rGgKqSvniVXng1VvDj+jbEkLfv+LCZFbxg9e2KVDQmO4wUO7"
    "Ev7fI8J/bTE4lNSmnLhmLa+88irSTps0a7hADC4IfKtvFllmNWHEGL55801MTE1y6kknc+bJpzI1PUUYht5TagSnzhfrcp0n"
    "MDzy6GM88NDDrFi2jJNOOIELX3MW73zjm7DWkTqLVaUXx955IYZGs4GIB/EgCIrYSFQzOSQrtzjPzZxzOPVA3O10mOq0mZyc"
    "ZPeevezYsZMNW7awZdt2tu/cxbZdu9k3MYnryzEORDBiiuKc9gmX0ueKyFUDY/zkDWeVY5c1eOmzhvi3b++jk8Dly4QVTWXK"
    "wvAQbJqGx3Y4GqE/L0LRYjHJ32MzFJqiBF3HqhF44RtO42XvvJjVpzRwmzfSvXU7Jo29vGCdD0zP0stUFbWeibeayt69jv/4"
    "XJf/+U6PfbESNYXEQpp6KSGtZGTkckMtx6HvIip2dRmC2RnqjFRAedD+QmbsHA6lS2EOm6w5Yc7hasZ4yjHghYL0YiSm5b7R"
    "6uj5KviabCRM7Px///hi5fUn+86ijW147/fgrnFY1RKSAZ291aG3NT0O3xCwsmH42K2Way67nO9967v817oed2Th2SGW0AiX"
    "n3UG11xwIUYtSewgDD2YiSFwDjUOjHc+NBoR6x7fyG1330VgDM+/6lmZid+zTZuxU2MMYlxtP2+MoRk1mJya4u577sFZiwki"
    "Ws0GzSgkajYIg8gH5OSAmlrU+ukcqL9P1GUJcy7b9ubB6p41h1FIs9FgqNng+NYwp5+2jKHzzsYEASYwGCNMTk+xffduNmzZ"
    "wgPrHuOehx/lkY1b2LZ7L7ZynUWZ7KJOK3nEWlT1S3eC/1zTGD7w0uMZHutw8wMxSxtw5bJsYXQQjBge2QsT08pQC6wrpafQ"
    "CGEghCim4zh2FJ73mtN40Tsu4ISzhnDbNtG7ZSsSx35RTK13NqQOVYeo4hKHOqXZMKRq+PyNMf/y9Q7r9jiaLdBIaCellcxl"
    "7oacqeYyg+u7GLTmDNFi5+Yyh0Yx9UKlaEA3aNYVXjdaVhsVD/YKGwCMixqA/pRgwIdabz1cFrh5v67cA1kxGPfbzBriQ01W"
    "NYS/eyZctcq3rm5oC+/6tvLwFCxvkKV8VVpptU+qkrqNIL+QotCwbfck/++effzFR9/Hmj/9Cp/9zja2JhGjo0s495STOXb1"
    "WsanO37rHwZYZzM25FBjkMDPkhMjdLopX7nxepI05bILLuLEtccyNT1FEBicFcQYUmMIApMxyfqWX0yeZWEII1+Ii5OEXq8L"
    "U2V2QyXBG9RlY3f87weZ3csf4yxpKB/3kbkJDJ61i/X5m8bkAeWOZrPBcKvJ6FCDq04+lhefeyqqz2O602bTjl3c9chjfPe+"
    "R7j94Y1sH5/O03JoCoSBB94im1iEyAhqHZM9+LVXnMKbnjvC+m0TrNviOG4EzhlRJnte0mEUbr3Leq0/yMHXM95IFO04VjXh"
    "WS89jpf/wDmccsFK2Led3q33Ir2ujw1N/GRisd7h4FwWvuQczYZ/bd+7J+bfro/57voUDX2nXi8tGyacShkbmWeFSCUlr4+d"
    "9tsltZbMJsW8P5e10DutFGj6rA/7tw8+sQxzwTrzYZJAnpIMeGCzxSJ5gHP2m3txc9Zrsgu6bZXjmsI/X61cuAoSC5umhXfe"
    "pKxvK0sbQuyksF2VecF9vURaMwIUW9rUOoaHI/7jM3dz2jnH82v/9D6+/2NfYt2tykOsZVeny57pNg0DahTrPJMiC+5xJiyC"
    "2INGxBdvvJHtu3axctkyrn7GpUxNTnrJwfqCYxCEiDGoNWCkjNIUD87YPOPA1GIVfYi4oFjfIlyseJnn1nmAVQsua2Axuauk"
    "MPu7sqqSGX2NEQITEhgpfm7TmMmJLhN7ErZu9A21IY7hVsTKJSO88dJzeOc1F9DuTHPf+s1cf+9jXH/vBh7asofptGR/kjHA"
    "FsrxYw1++5Vn8MOXDUN3E9fd22X9PuX1pwqrG0rbKktawh6Fm9f5zIhQoBEJIeC6jqVNuOaFx/Kyt53F6eePwd5dxHc8isQJ"
    "gYJa54NzsrET6rM2cYmjGQoSCg+tt/zL9V2+eX9KAkQtbyuLk0rjRA66VL28lbyQoiw1YFah+OYRH2Lv339A2TKeBxz5MUta"
    "aWiRwvcrlYCeRSvEV1uLBzdpPH0Z8GI6HA4HC14MDzAVsJUK+ObWoqZ4m9npo4aPXg1nLlF6CJNO+OFvKxvaylgkxI5KIpqU"
    "Fh6pFIFmkuJSllAhTh3DrZD//eEvctyaUd7z3hdyil4Pd20iCVbQCQXnLGogxRFnUyr8ttkLnK1Wi2/cehsPrX+MZhTxfc9+"
    "DqExJIkP6nFC1qDhfHCPMYiYSmdfvd1FcnasrpwSTW5LcwVjLnXWfIRzOQvNIH6SRh7ZmW3DjeRaezZJvhp8jmJw/vnUFZqv"
    "Ueh2e2zrdti2dTuBOMZaIaeNtbj0+RfxUy86n42793HbY9u4e8tetu2bIo5T1ixvcfUZK3nVBcs5KdlNZ8OjBCck/Pd3ukQR"
    "vHilFvPmhtcKN+4Qdo07lo56EIvbjtEWXPOiNbziDadx5vnDMD5BfPdG6PkcDcmAVtIcdH21zKWOyEDUDNi41fGpmzt88a6E"
    "3T2lkSWydRIPrqWVrG9EUG3jJLN2KeaSWWKFtlWaATSCzK5GmXunWXdfLgDnrgmpNSCXUobKwQPuYjPjeT3XYXZKzBuAF6Oo"
    "NWgU/WKJ9odDvqgyX8GPhOk54eQR+NfnwmlLfLi1EeGnblAenFKW5ODb13wgNR2uv3esunXM1v9cIVMYagT8/C//F6tWr+bV"
    "b3w5Z49+haV3TfK9rS3WpwJBlgOLkjiHVYgaAWrg+jtu4/YH7icMAl5y9TUcu3wl3W7Hg6/zBTcxDuuMnyWWAZtUt6EF0M4M"
    "oq/mZFQtTKplkLGvv2XMVvIc4CxJTDUDXy2mREgmZfhGiXwgqMOoT/wSVaw4AjSzSTlCo0TiQ+Knp7tMjU/ymLUMhcrKkZBX"
    "n76at124lqgVIJLQNI7AJkxv38rO3bs54cyYL6/r8eBmy3OOEa5YqvQUhhuQLhE++10PjtpTxhpwxXOW8crXnMjZ54/A1CS9"
    "uzZCL/XyTQa8mSkXzVivOiUKwETCzn3wyZt7fObWLvu6SqMJjbzIVsRDag14iyYKnb33sEoi8qzhnlXOXGZ4xmrh5i3KIxO+"
    "I68VlBKELwLnZ6gUbdVlwpuUcat6yK+7Rc+IyKWDRUk+W4AMES4iJh0RzPlQnwFGq9NpM50PZWko/PWVcNoSx7SFkdGAX/+W"
    "cv12ZXnLj9kJJO+WksyL6dmFP9mlZnyX/kAJlxVGtFIAMoIEwvt+5G/odN/Dm9/1Co5f/g0at+1mxeNNHp0M2dVTnFoiY3Am"
    "YOfUNN+8404e3bqNZiPihZddzqnHeN3XGM94JbeEOUFMgLEV/23OdEUqTDe3fGltOF++wla7wXCuEmZUYWPZYw0l0ErOfLN0"
    "MJM1eQRoZjfz3ticBQfZZyE4bAbSKb6gZdQSqsPgu8YCHJPTHSbGE0IsLeNoSEKDhFaUMhalLFsFydKQL3y7w7ImvPYYpWWg"
    "7YShNcI3t8K31jlOWia84NJRXvbSFZx59gi02/Tu3YHESbaQZIHDzhVGXHU+tyEyStAy7N7n+MwtPT57R8KmfUrUxHt6rS+w"
    "alZgc4XckC/IUmvDrrscpM/7UGZPi8BoKPzRNcJ5q5Vde4WvPw6f2Qi37PJSWiv0BcTYUnSAauZYcVnaWzaC0HcO6hFUMTv0"
    "THZR3uoRowEfzsLbQSWhiWSBK+p7+AWcE/7kcrhklTKRwJJlwiceUP75EWVFy7uJihO00Ea1ACeTA7JSS+eqVqxnIrJPvAoC"
    "Xx1/34/9PTu2j/MTP3s1a8Nv03SPc3x3NffubnDftoSNu8a5//HN3PHY40ynlmNXreJ5Fz+D1UuX0u1Me/DVbJpmBpK+Tdn6"
    "eBnJoisr7JbsWHgDgwdKLVLi8p9lTofMZpY9ODsO1ekPJZMWzacba/EzK5rd70ejh+ITa0U9mJqMp/kcXm9fC/DBNKhF1XqJ"
    "AouI4owjMp4hB6IExhKIo0nKkIlpmi6jJys33KvctVG5bG3AM5Y4pq0yMqbsCOBfbna8/IKAt3/fKGefMwxxm959E56lm8yW"
    "kLrSI5uFN1v1EkYUwO4J4Ys3xfzP7T027PVsujXkW4YTKwWuutzRUFibyxS4YsHWvuIt/eOOKBa1JIXzVhrOGIPehGOJEb7/"
    "dHjTqYbv7oSPPeLb3/ckfjBAvsjmTRz1EKp8QdZZIvvnfv0fiQW5p44GfCiKbbNP9TkkS14xowsflDOZCr9xIVx7KkzFMDoi"
    "rBs3/NGtjrFIa9Xj8ssVpL7awpnroP0D4GcuteX8tdRajDGEjZCf/1+f4KGHN/NbH7yCoZP3sOs/buLmu9p8c6eyud1FTcCx"
    "y5dx2okncdZJJ2HEEKcxxhjU2WxpcjhMeWGbIoKtT3KQYjXLt8L5/qtkxloU0HIAziUIUynoiZHMKqYFA66G1rha0VOxKDZj"
    "xUHGlhWHKhkLdgTqQVjFEeEyq1nW/6UpVhypWBCLMRYTpASBJTQpkY1ZsjZmopvyL5+aZGUMbx+D4RgYM4Qntrh13zDveoXh"
    "uRc0IQjo7k4QF/j84qSHdrqQpN7TLLndIiQKgVDZtU/48j3KF+5N2LDPYSLvKU6cL9zmOq9mC6G60h1TumSkloVRC3uXsmaQ"
    "f0aFXVJ8LOX5K6GBo+NAsmS+AMeVK+HKlcJD+wz/8ojjYxvKrr5iMG12jhoodnPCYWPAlUylJ3dxLlykg1FZcWXRpiUfTl16"
    "jn8HkzHWRuCn8776BPjR86ET+2vMCXz4O47xVBmOIHXeW6pa+k1F65109QGdlUJGLQylNsy+1s5rM4a5ZCji//vXm7j51sf4"
    "3d95GS/5g6s4/rrv8cJvPUInXslOWcOOJCS1Ssc6euqn7VqX7TGLAG5XbHPFeTlCK2MIqDg3jJjKgA5Xi53PGyDyDyjNCnLF"
    "qHUpfdS5PS2fDJz7casXt/+ZD60NUAhyf3E2OTgDX5P9nQCHMY40A2D/PClOUzAWJ9Yf0dAigSPSmFY8wejQHsIh+NKNS1l1"
    "xhm85/kncNlFJxGvaBEus+hokxcHQsQkvW6KhE1C45sn1Do07kG7C+1p2DuB7tyD270PM9Vm0+aUL9/v+MZjsC+BoCmMjQid"
    "RCvdkKVvLFdcC49udloU7SZazvGp8bvK+ZMHDEnxf/7YXrZKIPV1ApM7cpzS7XrJ66xh4UPPDFg3YfnGbmUo0CJwVaTUgHPW"
    "nY/SOkzX4sI63w5Cmhgwluig15sjmgEfLLD2F+UO9vlycAiNlwuOHxJ+4zJQ4/W5kRZ88mH45hZlSZOs6FYdSuk1ZJdnxlLe"
    "T5X9lq6xQlejL3ymZn7PEDtJHcuGIh64fytvfsP/5U1vvZJf/qln8LLvOxVu3cbGm3fy3c1DPOKGcKHB5GPjFSy+ycJpOW7c"
    "xytmHXDVFBQpV0srpQThcmnBmKIjsCzKVVqDC7+p1rzVJpMeAsHbzaRsjhDVTDPXcgZeBhxOnc9KxmUacTlG0rhME84kC9Ri"
    "8AAcRj4kycRtWp1xlo4JS85YxfDFl5CecCYvuHY5b1zWRcI2Nu7Q7GyG7gTsi3Fxl16aZm3nppJTkdnzohBd3UBOWIGyCu3G"
    "SAd23p2ys72d0antmB0TTEwpGkEYCYH6ic9ppulW5QSthJ9bLZsmcrDVfJGWsnKron3dfp4vWgdrW/CMpYqL/TTqitaBeLWG"
    "2ClTXdje85JJzqJBs+kj2XTkShi+MZXF4SCBdTGKbkd6i/KRn4ZWMT0dqueey00pt8CRCN1U+IWL4MSlynSiNJrCpBX+5X6l"
    "FVJMdnB9ExmkYDNa2LLyuW6SjdGpTiv289GkNutHVbKpEX29+SokqSNqhIjAP3zsO/z3/9zOu3/gEn7oTWdy5iu7nPjgPu5f"
    "p9y9Y4T1bcM4Kcb6jNg4H2PuymhG/zdsPqaiLOlIWVzz45AyP60IIq68CPvS4mrhLflYobwVOY+BzBhwPhU5yObLGTxjN1Je"
    "oYjzi5ooqTpC8RKPUeuZvPgvNRkgYzHiEJfCdJvQxCw/eTXHPOtFLLn0XIIVPbS9BTOxnZXTt5M8Mg5W/FBSATVBZScSZJ9T"
    "XgjLs9RStNNDmMpFbf9ZhxGXXDHKJc89ienJk3n0kS533LSTb1+3lXXrJyCA1pCPjeympe2umq/sil1PGZRTDESVfIYeRY2h"
    "pgGLEojQtXDOcmFtE+KePx+Lz9Z5IPddksKH73HcN+Xzj+MKUOfykcmnYS/w8pxrS/BCNN5D8dyHQkuZV1FsAIucVYKQuhxV"
    "baSp2dAKLbfy8zzhzP9/sfGtNliIETGV+/LBDpI3YohUbLtSeXz+b8TsSBr3zg2AhZG0zQgpPSe84Bj46Au9xcsZGB4xfPoh"
    "4TdusIy0fEdpoTpqRc/Lnisf/4JUw1LKn1dZqFZA2mX/KAGyXvnWyicSBAFp6phOLavGmrz+5SfyQ68+lstOWwqblO/d1OU7"
    "mxvsciE9hV6S0o4dPeeKFtQiKzYLctHKUExXUd+KGW+mAgBZa5UpKXABuNX9cT56PczyF4JsLlrO/AN8AphRLbJ0S+cDNIy3"
    "o4k6GkYIxWvAAY4GjkAsUeAYCoQGFjM9zljDctzl53HMC65i6bnHEZhxdPudsOthNOkCASoBSFDJKi7Dery3ub7V959L9pjC"
    "IG2KsQ5Y6+M7FcKGYIabMDzKxFSDO26d5IbPb+SuW7eztwMM+bDzNC1HBOVFOJdNMC7jOrMJzNSdMv0T+0QgFGEqgZ86H37i"
    "NKXd8w0kVaZhHQxFwuc2Ce+/0zEUUom0LM/VMugni7l04ExI2hie8858TRSf71BXRHWAOq3/OwvjK8+eSvhd8XgK55xWOrH9"
    "71TvgzIWJJ/Don1jDPv+XRV4BkxG7g+QmyXAc/D9hwyAZebg18UEYBkQRXnIAXjMTjMqFqfCvz0PrjpO6QBBJEhD+PHPKd/d"
    "obSiPlDVclumBSBXevVVsosnN8+XM95c5TnKvv6KTFEkpynq/JgYrYzs9N1shjixTFvHsijimZeu4u2vPJ53XbaEiXWW790b"
    "cPeeIbbF0E1TuoklsYoVUyRq2ax7zuVXA+VrzrXjHHBU8zZiqUzeMEXGQxG6kwGWOlf+jrrMZeIQtT7MRiAMAh9qI+qjHE0+"
    "1ihrXVbvB24YR0OUAEsDpWEckVEicUTdaZYOwUlXXcgpr30FS846AXbfiFt/PW5yNyIBEjTrGRxZE0lVD6iGx0tlAnN+iUtl"
    "HEbZWKOFbJT1l+GsRZ0jiAzh8jE0HOHBe7t87lObuOH6rUx2HNGID2xKrMuGHUsl07dvUKZWvMGVWVHVEeJBhs9/e7VwxYjS"
    "Tf2uokg6c37685aO8IabYVfqJSGbnaP5BG5bk6vy81VJTUgaHV4AzkG2ft/iAXANjI8C8BMHwCtdG7UprzjB8NfPVXqqEAqt"
    "EeG+XYb3fSbFmvpYF1c58q5yorpss6rVQOzcYF9Jr/KdSf6KKhhw/vwum1BP3ZBP9SKsfAKhAWuVqcwade1Va/mNd5/G1ccO"
    "s++BNt+4r8Vd+1rsTRyxtSR4C13slNRmYTrU82Vtdllo1QqVz0YzPizHqZKmKb24R6/Xo9Pr0e11/H/jmDjx0ZfWuSwBrXT1"
    "51X7MAhoBoZGYBhpRixptVg+1GT5UIPRZoOlrZDlzYihAERTsAmhOEZCIexNE7iY0648j/Pe9iqWn38auuMO3PpvwNQWVEKQ"
    "sK9RpOJjLoV4/32ebVEJoPGujhIxCjzWikdaTDnEVVxl9yKZNQ+i0Qa0RnjwoYT//o8t3PjNrbQdmCFDnDjifCEuADDLgSgW"
    "5crOqPCW+11DmAHpCSPCv12ljKSZj1fKXYtz0AwM779N+cJOZSTMpAfy3VhJGix1f7KqkkpIchSA5wzAT80siFmGcR7s8xpR"
    "Ggbefoa3y2peAQ7h1q1KO4XRlrcSSTbZ11Q/0VKZoxxsmPt/tZwELFpMZqDCciWb1FsZDJFNz9DqoLPSrVA9n9QP61QRRhoB"
    "gvDFm7dz3Xd38fLnreX9Lx3j1S8Mef6Opdzy6Bjf2dZk03SCVUvko8pIKjm7ThXrfNZEPhg0DH1uhLUpnV6XqW6HyakpJqan"
    "mO606eaZvvPUxwTokdCmXHwAIvw06Sg0DDcaHLdkmDNWjnHy8iFOWRoxqo7e3r0cc87xXPjOV3HcNc+C9kbSWz8C+x5DggZi"
    "WqizPgQIqkbbLKEta57JCkxRBBIZ8oQal0ASQ6+nOOdByGQe36hhCBvkCe2+8zqxpFnEpDEUXmey4Pvevhihy9nHRXzw10/i"
    "9leu4WP/sJ5b7xgnGoIo8iE8Lgvrt1pOedbM6ZHX5qq7oTwsvmOVC8ZgKdCxEASlXOQQhhrCRx+FL+xUlmS6r6mcZ1IpCgci"
    "xfSWXJ9ejDiIQYloh3I459Ei3GGo5M2V4e8PDGInXLFSeOYx0FPFBKABoIb7dvp20kDAmtIr6Sp+TAzFwEjRimZXcTWIlFs7"
    "77HMquMUdbBy9pbk1fC+d6N9+l9thI/iskmKo40A65T//MYW/vMbhudeOMq7njPFS85ZxSVnjXHnIwHffhw2tg0dtcXFboyQ"
    "Jo40TTOiaLDOMTk+zu7xvewZ38dku02SpoNBdeC81GqxToqMjUK2yACk35XiC3SObq/Luh1dNu7aw+qRiLXG8cLTl/G697+K"
    "U1/zEhpLR0nWfQ42fhNJY59e7hzOJZX5clK01OY7FWOEZtNACEnbsW1Tj02Pd9n0eJfdO3rs2ZswNe3odT2wBiJEgc9LbrQC"
    "li8zrFnb5Jjjhzj+hAZrj2kytiyAQKHnSOJshJNkeRnqwTiZTNDxnVxyVovzP3w6X/jsHv7jXzaxczxlZETopUosoNncOVOJ"
    "MXWV3Y9k+dVVJ82VKyWbrpEV3TIgbUXwwD7hTx9xDIe+9blw6OR6czbxI9ecAyCpDOM0B1E0Wyy72FEAPkROhCeYVZM6eNHx"
    "0GpC2/otvYmExBl2TadEQc6US1Ax1MNKyCICjfgiS96kUHFo9aX9+UhAn3NQYcOUurJ3AVQrcCXYai29qhzJowqp9fePZC/8"
    "W3dPcf3dbdYs3cLzzhnh2tPHeP6xI6TpKI91l/DYVINNHcNknGIiwVnL7skJdo7v86A7Pd0HkFJmWVQJTe6EkHqzSaklZe2t"
    "mauisP+JDzvPGzDCLBQnyKcZiyFFGN+bcMULz+XVv/c+zr7iQuz44yS3/SOy816QECVE0sRf365c/TSzV6lTwiggGI1IpxLu"
    "v2Ocu+6eZN2D02zd0mOyrSTWM1tnCiGsGEFv8N13SdrDWgiYIjLQCGHF8ojTT2tx7vnDnH3OEMce14TIYDuWNHUE2YfpF2pD"
    "b3cXE8W85nVLufzKMf75bzZzw7f2EDR9/GWeRmeppKBlO5WiFpgt7FaFsQguWCao88fMOzj8ORinwm/f55h0ylDgd3JlGp8W"
    "7eKCMp368y7Bd8qlWeJdyow0kyPaYfVEuyTCJxDQ5MmySknGhsYacNUx/oQNfIEcI0In0wYb2fJfxvlVtFnR+rj2zFrlMlnB"
    "oUWFOY/504p9KEdNJ2VBzkhd63U56Eq+VZRSI645JCpSSJaqZYxhtOVBcO+U4xPfmeAT35lk+ZBy7qoGzzhuKWesGGNFaxk7"
    "wmG+u3WCezc8zq59e7PEtGzqRsUNkPt++/v6pNKFkgMvlWaLbEdOkAekZ/JPIB50G8YHIIWitIwwHMKKlqFpHbun4bW/8Are"
    "/6vfTzCyhGTbrZhHv4CMb0WkhVofV1m8lkJuVpyFIBDC4ZCJvSk3fnkP37phDxs2+tzeRlPohCF7myH7UsO0NcSpZHq+UAqU"
    "jgC/OBgsDaMMB8pScUzvTdl88yTX3zTJ8Ihw3pnDXP2sZVz8jGFGloVonPoQ/bzzL2Ov8Y5pjlsa8ku/cTznfXqEj/7TFsZ7"
    "llZT6CVexkg1S5mrLLT5LcBnUJ8xBic3HHFaps4lCiMN+LNH4KZxZVnkwddILrN5jAoynjoew3tOEV53UsA/POL45BbHkgi6"
    "licJnZqJRU+UvPH0kCAWgf3GFo4fE05d4o3yJjQQKGoy3S0rcuW2MpfbyWqb/wwwTclQAlP2j+Xrsa1Yy/IwbJdt/aTihjCV"
    "AYv50EpXCQdQrS8imhVKQAgMRYavKjjr6MaWuO+97+vCtzfHfG/rbprhXla0NjESRazbM01sy74nZ+sjHYOs3KmqtTG7VZmh"
    "6PiirMBWg47y/wZZZq1nwN5q1jDQwIPxSMPQSi2nrxji1//qh7nwVReSTGwmffx7BBu+g2u3UQkxSVLRQbTmWXIqtIZDpvel"
    "fOFz2/jGN/eyc2eKNgy9oRa7XciuOGA6NsTOfzYBnn0HRrKIzMwJYB1OoAeoGqYSZXeibDGSOTMsI6FlSS9l313T3H7XNMet"
    "ibj6WUt5/gvGWH5MhG0npDEEoW8TDgTiyRgm2rz6FS3OPvtU/vj/PM6DG3q0MkkiJ/SCFM1BedO7yQqqlyyBlsKUVaLssx8J"
    "4du7hL/e4HXfNCs4VLN/8yCpnoNfP1f40VMBYzn/YmF7F761F0YMM86fo7cnGQDLEbh7EXxL8ckjypKm0s3sPLneEEqZVRBm"
    "qYOO+kiYMvW27DtWKe1mNmOq1nm9zZhyfHh/QcoXzTM2DJVQd1/tzgsqIv2jaMQjPtDrJfTUYoEhYO3apZx20ipOP30tp560"
    "jDXLhlgztoLlo6sYagyTxgHtXsC+jmXHnim6iaWnwkSnw56942zftZOt27exY9cuduzZxeTUdA2QQ2MGUAwppx3DzCkjldzl"
    "IN/e55OmM//vWNMQT1vWnrGC9//dz3LCxSfR27MJ095A8PANuBhEAoxLfWBQzdfiG0jC0GACww037OXj/7WdndsTWsMh+0ZG"
    "2NCLmJgOih1HaITRKCAIs6GiRgiCgDCbMq2aa7p+UQ2y92RtSi9N6cQJ3SRlKnXsUGU4sCwNLLt3Jqz75C6+8rU9POeapVz7"
    "kqUsXxuQTvtBnMaUxbbuti5nH2f4vd8+ng//2U5uumWSoTEPwrlnOM0yIIyW0ZWBgauWl9Ycp/58nYgNv/uQVrowtQxcyqSe"
    "rvMe4j+9SHjVcdCLfbzpUAP+7BmGV9+kbIuVyBzBROoICuE5yoDne3PKSaMZzXWuZLQiDA0bVo0Z1u9zhKHfPhdbUqHm18z3"
    "O0VjgkhpbkdIUVJVjApOpBiQmFe3XW4vymMWcmtbxSGgUpmqIT4xDaDbTZhy/kM/+fhVXPbMs7j6mvO56IKTOeOEMdYMDxO6"
    "EVwcMD0ZMN4xTCch04likxRJLaOJY2hV6oHGGFxqSZKUNElJkh7dJGViapKNmzfz8KPrePDRdWzYtJk4iTNmbAgyr7D2RyQy"
    "U0PPbWiB5F1wUkgSI80AN20599xj+PV/eh+rTx4h3n4fgR2HR25G26nXiTQpq1MVAmydozEasWdnzD99bDM33zKJiSL2DY+y"
    "vhMy5QyhCFFgvA85DInCkEYUERZTpcsITdUyUMlkW5dGaDJJpsGwsyxxfmBpklh6cUK7F7O5l2AIWdGwtKd6bPmfvXz72xO8"
    "+uVLecELltBoKL22K/RcI9Ddm7KsafmtX1rDX/99yGe/tJfWqJ+WgSulbclknFSF1U04d0Sx1lvSUgtDgfAHj8JDbWUsgl7f"
    "bPqGEaZSWBUJf3yhcvVKpdNTQuOft5coxw/DH18gvOs2xYkiR9HiKAAfituKJmXWbYHLijSEi04IuHOjn2jgC8yl19dJvQBV"
    "ZCHkmi1gs+640GQg7Mqe/zzZECq2pVyOEC3ZbhYU5NSzFgkD1Dmm2wkGOPXk1Tz7uRfxkpddztXPPofVa9eCjWBXwvjOLtt2"
    "OKaSgK42cBKgRaKYYqKQKLCYwKLawKn6sfHiM2OtSzEaMBQGDA21WLNyJZddcAHdXo+tO7ZzzwMPcOvdd/Hoxo3ELkUQmlFY"
    "BLKL5lGfWpEgtDZ5IW9LBghC8/+z997hkmVnee/vW3vvCid1DjM9OQeNRjOSZkZZRJlkMCIbG4MxtnHAOF7M9bUvJtr4uTbX"
    "F5NtjI0MBoEACYEEEqA8kkYTNDn1TE/nPn1iVe2w1nf/WGvvvXad0z09M90jCU49T/dJdepU7dr7Xd96v/d7X8arlte8+lL+"
    "zS98N9t3jimO3ktiHDz1OLpeoiQ+fSLSFNcSXuegN5dy7z1r/Jf/epT11QpmZ7l/PWNxZEgTYSZLPOD2MnpBYmfCAhIvEtQq"
    "l1oxYPwiO5gZMB6tk5gEqy4siIZeahhkGfPDAWVVMpoUrOc5i0XJKZewu1dhl3L+yy8t8mcfWeM7vnU7V10/oFj1Omlj/PGp"
    "CkjshO/7OzvZuT3hl3/9JNlMULxZbXZYRoSxhZsXhL2peOpIYC6F9x6F/3nEc7h1HJEN52XPCCsVXD8n/NQrlKtnlfXC1yDq"
    "2mM6mihv2QM/dC38k8fw+kDdwotzuSUvlAo4X4MY8RBGc5/IPOclDWKEPJz262g4Y2rIY90lf+/5DpIR38D4motK7tjvJ5KS"
    "hCYWw2SGhfmMTz5Shu4/TThjzROmoXGUGX8CpyHAMzVCGjr8Jmo+NfZ/osQ6Ou00r6JOd9Px9kMLIjAaVSSivOnNr+Bf/p/f"
    "yr/5se/m7d/2Zq6/ai+9tR7LBy2nDionT2eslUPyZADZgLSfkfZSkjT1aoAkJUkTjElIEuM/TxMSE/4liTfPCRWihBKzChaX"
    "C3PzXH/VVdzxqldx0zVX008SFpeXWJ9MAMiStDEWjaveznE07THqZ0K+7rj5Ffv58V/+G+zYllMsHcVkFfr0Y3ByqSHj60ag"
    "RPPczkJvJuWP3r/ET/3iMSprOJrOcM9qSq4JgzRh2OsxMxwwHA7pZ5lPYBYT/nUniTQy6U8SQ1kUfOM3fj3//Af/Oc5aPvOZ"
    "++llvTZBgjZxwhjDsJ+xbWbAbC8F51gulJMuxfaElcWCT398nXKs3HBtn8xAVdYThR7oylHJ7a8ZkpLwsXvG9Pp0dOAAEyd8"
    "ywF45axvlg0SWCyEf/owjKj9mMN5ZoTUCIsFvGWP8LO3woGe17lnbZ+1s5soKnjNbsPTawkfXU0ZJOeGwbOJ/elY9DN106kv"
    "tnTAn/+KhQvXhy0tjb+tOk9MGlHKXLn8YsObbuzxwfsKkgHkNtS2ET/ceZ7G86KN/AkoKyV3SiWQKpSqIUOOJllBtIkQawaO"
    "G3G88UqEpdWSJIGv+7q7+Jt/9y9z113XkvQM1amclftXGK33KWQOa3q4nn8ORkxo8AnU7mfO4ZzBGIc4RYzBJSnWWYzTjkQM"
    "FGN9+kQSouzTJKGoKqqipCxLRAzXXH4l1116GV/11rfyyfvv5QMf/zhHF5foJR74UNdMksW8dx2lk6aG9ZHlxiu38+9+5q+w"
    "Y3aJfGmVpAd69Ah6+CRqUozaJlmjMTEKNEFvkPDr7zzJr/3eEjOzPe4fpTyXJ8z0EvpZj6yX0s8yelnWjFD79yxikGWjF2Gd"
    "GFI5x4EDF3HRnl186Zd8Ee/67fd4G07pRgbVtJIGW9DZwYDZfo9RnnNqdcSJPGHVpKzbgl/7nRWefiznO759G3v2pRQT5+mn"
    "0EWcHJvwbX95gLXb+cXfXKI/Q/ALbomeeQMmhbSEVAz/79PK4VKZSYRCW9VFAiyW8E2XCD90vZKpMrJB3dNpp7aQ6BWNjr92"
    "ieG/HL8wEt4vBHOdv9AAvFnVfr4COcFXDDXh2ioUBHGKnVR83RcNefLZiiNrjpmknSJKTbCabCbG/Lbd5Q5b+vO4Ct2yrA/W"
    "eMcqcdrOZ4dst1ZJoA0/bMOWfDKxTArHl37xzXzvP/tm3vRlN0My541nD5Uw2olLF9AFgy1ybFX56s2E0E2MH9qKsr4Q/1ck"
    "MSTB80QkwYkFNWhSO4KlYByusl4dQhvUKQG8XFWR5zmjomAwmOHL3/RW3nL7bXz4k3fz+x/5GCdX15lNE3qpaWLqa+8LF3jV"
    "qnLMzPT4d//py9l3sSU/dQqTOvT0Ghw85J+rDUnMEnk1BKDrzSa8893L/OrvrZLN9fnoimG5Msz2Evr9PoN+nyxtm2r1rkOm"
    "KQcXq0vaebMapJ879ByjtTWyNGN2doaV5RXSzDT8bOvT0CakVM5Pl80PBsz0MtbGE06tjTlYCJOe4ROP5Sz/51N8x1/fyTU3"
    "ZOSrLqSEeMFuvljx175uSFU6fvl3VujNCC7Mwswnyi8chBkxvH4H/Ppzym8eDy5nQYNVSwBHVvj+q+EfXK6MS5+BlyZ0qn3E"
    "21oCDA0Meob1QnnvCTAvBnzPMZjz87GRtgXAL4fKQoRnV9UHdIVxNXVha+sUu27Zscfx7V87y0+/Y42RVWYzCVKzkPCgfpQ0"
    "yR1zPbj4tn3sv+ES+nM91k6e5LnHT/Ds4yucXHOkPUGqtmISAeOEKlTC2oj1IUuF5SXLgcu280/+9Tfw9d/1VTCuOHT3wxx8"
    "cpVjR4RTiyMmmrBj7z4OXHY5F1+8n21z20GE9fEE6xxpGvaXtvbTrfO/ouE6IllH+LmPLhLEtTlxiTGoU4wYX+kniW8qOodz"
    "iqsqlldWEYQvet0befWN1/Hhuz/BH3/mARbXcxayhEFqAg/dOm/ZQvhP//4N3HCjUhx/jjRRXGHRZ44gkwpjpDEEiE3vrYPB"
    "vOEP/miVX/m9VQYLPT6xbFizMNtL6Q+GzA4GpGnSNNic08bMnGiSsVYKKPGwTdtYNSIsr6xQlYWnFxYWWFpaxojBBs/iuIqM"
    "Ay0UKJ0Xj22fGTI3yDi1ss6pkTBKU1gp+KWfP8Vf+dpZXnvXkMmaC5xaGKZYKvnOb5hhdd3xG+9baxpzvUQ4Uig/8KjjsgE8"
    "MxEy4zXAipCJ9/xQFf7V9cK3XqyMi1Yu6RfqcCzxFNow8zKbh1fg907A7x1V7h/BIIvkkF/gKoUtAP48uGmQ6zy15nWxczO+"
    "8qU2/XK+Ws1PT7j+0iF/51vm+e+/tcrSmjI74/liQchSIRs5bnzdZbz+73wN+151FUk2gZWn4PRTuMUFFh9b5IO/d4I/+Oga"
    "g6C5ErwqwgQQd2H7T0iMWF9xfPO3vIr/64e+itn1Rf74B36CP/yzg9z9+CIHl3JWS2+6Xgbrx9mZGXbu3cv1N97Il731LXzp"
    "W97Mzl27WF1do6psQ3loM7nh03tdo5sNpjnOG/TUSc3e1cw1na66YVjHEblaIRCY+CQx2KLk5PIqIgO++K7X84YbruGjDzzA"
    "hx56kpMrYwapMEi9yfnRVcu/+Ye38Ze+eg+TYydITeJR4eQKcnrkAdJq41lQV6bOKYNZw7335vzCu9ZJZjLuXhbGmjDXS8j6"
    "fYb9HmmaUFnLeDwhS1MGwz4ETW9C67/TmWyErl476KxPnDjFZDyh1++zZ+8enjp4sNFhx351Gv1+Wxh7SC/VYSRh3/Z55gY5"
    "J9cmPFQmTChYe8cqK6dLvuTLZsnHoTsZ6IhyqeB7v3WW46ccH7p3xHBWGJXKMHBhh3I/1FJr1jPjPSKGieFHboAv3a1MCt/I"
    "dWFyMxxWhpmn3kYT+OAJeOdR5U9OwmLp6BsYJjDZgoy/yE042dCUY6oJR+Sadi5NOC+fEmxR8sbdyhU7wtRR6NTXezcxUE4s"
    "F12ccvtrFyCHxWMlZQkzfcMO63jLt7+eL/ux72L+sp3YxceonvgY1ZMPUD17GHfkNLM25xXXJGxLDQ8+UZCm0lzqrY15e3SX"
    "V5R//s9ezf/x927mkV/+fX7iX7+PX/mjQzx6co1chKTXI+v3GAz6DId9er0+lVNOnlrkvkcf5T3vez9/+mcfZjDoc9ONN5Il"
    "CaPxqAEDdT42vXYpU3W4yvlK1jqcszirVM6h1uKs9cCs9c+9CsE556VqtsJaS1WVjeuZOktVFCytj3FJn5suvZi7rtjH5duH"
    "JDanqAqeW7V80at38R9/5Bbs2hrigql6UWCeOdmoHSQyTlYHrlLSRDh+3PJD/3UJp8JD64bTpWGYpfQHA4aDAVmaUtmKfXt2"
    "88//0d9nZmbIA599kOFgEMU/nTnuvXEUEygrS7+X8ZY3vo6Z2QXuu/+zPPb442RZ6o9HTcs07knabTVFdIdTRZ0y20vY1k+Z"
    "VJbDY2U9MZx+MmdbD668voctAi+iXgGRYHnNKwfc92DJiSWLScKABV1j90SgQrh0KPynm+B1C7ASlA7UKRgGhqmQpfD0SHjH"
    "M/DDjyi/9KzyyLq/Nvohyr7AUJjsnLeZURNu00bbZhXxn6cqeQuAzxGARYTUlswDX3xpQuVaXWbbMfKDAlXhmBvAzbcNuerq"
    "Pmki2NMlr/mqW3ndD/1tqtEq1aGPIMfuR1aWkEmOGZXIeo5dnFCeyrnmUqGP4bFnK7JMqIJUzYW49tTAeAw/+Lcv5huuc/zc"
    "v/kQ//OPT3FIU9KhVy04fGKyDf7DRFxlkmbM9Hv0ehlHjx3jd9/3fj529ye59sorufyyy1gfT3xDzDqstT5G3TrvgBaMxRtH"
    "NFvhKuu/b2twttjKemBWh3WWqqwCEJeUVRUe11JZi7UV4hyVLVlcGzOq4OJdu3jdVRfxhst2ccvFs/zzf3wpu7cVuEmBcZW3"
    "dDy6DEsj/144moicBoStHyD497+2wuNHHYed4dDEMJul9PoD+v0+SZKQZRmj8YgvevMb+Fvf9R3cdON1PPX0QQ4+c4hBfxA8"
    "kKNYpg0Y0F4G1jlMYviSL3oLM/MLPPjQw9x77wP0elm0NdczNfs7PE+cv5YlwkwvoaosJ3Ol6CXwXM72nnDxFSnV2I9ciAFX"
    "KnND5cZr+3zgEzlF2DWpamOLKgilCgs9+Jmb4IYhrNjWEKqXCL1McJpw9yL8pyfgxx5V3nNMWapgkAqZ8Vr1KtBElWwB8BYA"
    "XwAAVoSdScmJkeV1e4T981BGVEAcPmkE3MRiVwt2boMbr0+44TULXPod3+plZUc/gZx+GtbH6ChH1gsYlTCpkMIikwq74rjm"
    "0j6PP1fx1EllYr2yAvEXRlUI//Ttu3jTLuXf/dQhPrao5IMUq95mcGwNuQqlEyo1IWWj60EcDi1p6Pg//vRBfuvd72E4HHLX"
    "a15DnueUNWhWrV+vrf8FcLbWYqsKW1msszhbUVW+2q0qi7W++rW2oixLXwlX/nfK+ves/z1nrTdidxUro5wTk4rlcY+v+4pt"
    "3PKqknwpxwTzdfIKDi0FJxpfgYprZWfWeoev3/3IhN+9u6DsJXx2BWZ6Kf3+gMFgQGL8FJwx0Mt6PHPoOa649AAX7d/HTTfe"
    "wMfv/hRr6+skQVPdTB42Nax0LoX6uBZFyVve/CauueE67r//Ae7+5Kfo9Xs45yJuWrt5Q3QN1Gs1SD3959Q36RaGPXooJyeO"
    "ZYTiqQk7FwwXXZpS5WFa0ECVO3bvNmyfSfnTe3L6vWCkTjtBWShcOhT+5iWwbpVeCrOp0BPhuYnwW0eEn3hM+dln4N5V/+SG"
    "iX8+lniIKBg8iaHcAuAtAL4QALwgJdY5jq3DV1zmGzsaJo2al9jwwr5rZCdKdXpEduvtmKuvQQ99HFl8GtYn6NoY1nPMuELy"
    "ygPwxEIBMgFjlf0zMJspgzlDhaGywsqq8rU3pdw6dPzX9yxzNDWUiWFcwdgKhRpKNQF8JRh2tzEyVpnyG/bJwr0so6oq/vhD"
    "H+L4iRO85Q2vpypL8jzHORtAt/1YlRVVVWJLD7i2Kj3wVv5ntgpAXHkgrqqSIkjSbFX6n5clzpa4KgB3+JmqJcFR5RW7d4z5"
    "yq8uIB8htgLrW/tyfAQreWPL2WbmAc6rTY6fcvzYb6+DSfnsmqImod/rMRgOSZMk0EgSAiUNo/GYRx57nDe+/k527djBvt07"
    "+bOPfDwavtkodOxiqdf2VmXFI48+zqFnn+NP/vTPGI/GRDYdkXG+dtI14gds5Ie0gyiSeB+MhUGGUcehseV4Jdincw7sT9m1"
    "z+DKNoK+Gluuvzrl9Gn47BMVvZ5Eo/LeS+NEATtSeM1ewZLw6WX4f5+Gn3wC3nNcOVb6v9lPPB9cV7u2HjRqT3csWwC8BcAX"
    "AIBBGGjJXOp4YgUSJ7zuYj9/b6JXUQcb4nzcNypImsAb3opUJ9Hn7kfXJrA29tHl4xLyCh1XyNjCxCG5ILlixxVDgWtnhC+6"
    "Fr7sVQlvefUcb3xVn5svFj72uOV4CSfWlMMrjrUSnDHeGlE952eDL4RrcsWkiUWqgzVdFCeQGEMvy/j0/ffz4COP8KY77/SG"
    "6EWBs46yrLClr2TLqqIqCsqi8IBsLWUA2Kqq/NeVv28R7l+WFbbI/c+rClsW2NLTEWVpqcqCKvy+iDJeK/nqty5z1RUFdmzB"
    "VX6SYmKRYyNvSKStOVHdsXeVkPVT/tsfTfjMs8oxK5wshJkso9/vk2UpSZJE4U1BUjXoc2pxiRMnT3H7LTdwYP9+EMOn73+A"
    "NM02ssCdrL+WXkjSjJOnTvGJT36K8WjsK+jIDaTW7zbsskalcO0nQWt+niVQFhXlaoE4Ic2EmUGPsnIcmjhWnbD9RMEV1/UZ"
    "zhlc5U2k1YFaxyuvS/nYAyUnV7yPdZw/CPDx08rjq8I7nlN+5mm4d1WxIgxTGuP1KkrgaM+jONHFV8DVFgBvAfCFAOAhJak6"
    "eqnw0eOwJ4Pb9hvKKgRQqrSlgIoH4NwiM0PMq2+EI4/AiVOwXsAoh1GBTCoPJmMHYwcjhYnDjRU3EUYVHD4CJnfMOcfuvuPA"
    "Dtix4Hj1K1LuumWG22+c5cpL+gxTw8pIOb6mrOReYoQJ8eHBI9bSjS9ykU5Wgrm6N6hJePypp3ng4Yd4812vA1XyosCWJUUN"
    "kmXVAmwA16IqvTeEtVSVpSyLUAGHf0Xe/I4tCqrShko5AHpV+J/ZirX1igO7V/mmr8xx4xJxigmua3K6wqwGZXQUmCfq8TlL"
    "4KlDlp/+45zKJDy2aumnCf3egF4vI0mM1ymb6NQUDyb9fp8HH3mUzBje+IY7WZif573v/5MQuBlNJSqx83mXjlBI0oTBoN9U"
    "ulO/2JjfxOm1sY++BF+FNBFGqwXXXbXAX/3Oq7h4oeCRJ8YUCnP9FFtWHC9BKuWS9Yp91/UQtWhIVnaVMjOEA7sS/uie0gcJ"
    "1JFY9RIkcN8KHMmhH6pdRaIMOjoLjUZ0lpPWj8SJwZrsnAFoC4C3APicAbivJUkQ32YGPnJUWRDhtn0eeKtKvRbWR355DU8B"
    "MjNErp2Dw4dhcR1GuQfesfOUw9ihYwcj58F3ItgRUAnOwOkVR5aASYDKUY0sumpxKyXDomD/rOWWK3t8+S193naT4c4rUg5s"
    "83zw0rplcQTrlb9AUmm3wE59BhhNlhuNm5dzjjRJeObwYZ546mm+6I2vJ88L8jz3wFtUlIFyaOiIMoBvWfqflaUH1tLzvFWR"
    "UxaBfihrKsLzv0VVURYB2K0lLyY8e+Qk3/HVJVdeXFGulxjrMDiPBicLKEMdpkGc6kCtl6JlBn7mjybcf9RwolTWndDPfNOx"
    "jk5qm1yRNaaCU0uapHz20cfIi4I//OM/4elnDtHL0sZgXnW6WRZfDK0fsnMuCizVln+fasZJm4DWNFpxSpYK66sFt75iGz/0"
    "ozdyy2Wr3H7NhO1pyZ/eW5ImsH2YIZXl2VIZrldcZmDbpQkawtw8FaFcdlHK6RW47ylLv1fru9srrp94l7+GWmiMnmqqQZvd"
    "VO3S4aJ/BArCJlsAvAXAFwCAe1qShPfeiHeE+tgx5fgqvGKnYVtPsaVv/kiojsTifQD3K3piGVYKZGLRSYWZ2NAx89Wv5IpO"
    "hGoMdiJkKC4Rjp5SP02X+IGHRNrUCC3BrlVUixPc4oTZouKquYo3Xip8402Gr7oh5bUXGbb1vYb5+EhZLqSR0SURKDSG4j4T"
    "0Xfe05SnDx3i1OnT3Hnb7ayurYVKtmw530A7+H++gq0bcVVV369gMi7IJwV5XrC6PmY0mlCUFVWQqFVVSWUdRuDgkdMc2L3G"
    "936VQ0fWT7cVocE2VlismlJenTQKCKxfrA6fgv/0gYoJwrNjxyDLyLKMNMu8cbxE5IN2MkSaKTdjDJ+85z6eO3KUwaDfcW+j"
    "0Tt3VQwb6YgWlNv7tkklbWBnS0vUdqNpCqvLE26/dTv/9kdvYO7YQ+RPHMOt5Fx3ibJjIHz0YWWY+km+0aTk0Ymw53TBpbsM"
    "wx2CltrkElIp11/a4yMPlqxOfFRRHfKqtP2BOnSTOv1ap5KXRTohABonI4vBbQHwFgBfCADOXEnSWFz7l5Qlwn2L8KfPQabC"
    "FXMwl0Ea3M1cBeXEITsVyQtYLYPSwVe/MlEYKTJRXA52AuVYsAX0+8JyBcdO+4uxMT4MW+0ET3OoFf+vEtxEyVeV/HSJW63Y"
    "rY6bFxxfeYXwTVcrb9kHlwyhtMLxiWO5gEJru8cWHFx4s1WVfprx0OOPUxQlN119NWura9iqpKwsZVWS5yVlnlOVeahgK4q8"
    "YjLKGa+NKNcn6GTC0IzYNVuxbb7P/t0p+/f0WZjvg1pWVldZWx2RFyWTfMyplTHf+dYxt1xcUI58hplUoXu06ncKddOzdbpX"
    "nFWyzPBbnyr448eVVVUmzjDo9chq8G3OWmnSO7yGVxqvD392GAaDfsTfdkG7q+HtwoJEuoi20HVtbC9TYNxwwl7LnKbC6vKE"
    "W1+xwI/96PXMH3mc4tgKxgjGOcqxctNVgivg008qg0GCYDg2KnkuF27IS/ZdakgyPyoP3sRnYQ4GvZQ/+2xJlrXyRBdREjVT"
    "3X6v5nilXbCEyOu6TXDRLQB+QbetSbgXcHO0tpCIlzwp0E/h0AR+5D7hnc8Kb7sI3rBPuGIBeiJUI4ccXMftNOi69Q+UKzoB"
    "zRVyPPiW4r0hqpCJ1ofjx8RbI6bCUCCrgMLvuCfWh0Y2W2LXhg05FcoSRmOLteCcxQCvHQhvvNHwfVcLDy3Dh08oHzyufPo0"
    "nCoCd2l8WkLtM1FZS2oMv/Hu32OuP+ANt7+alfW1MEnlx4rH44IytyRVyYCCmV7FwlzF3isN+y7ps2efYdcew0B3Mz59CZN8"
    "jJgZJBlQTApOr5Y8fnCRP7n7s3z43sc4sK3gy29yVCsOkcpXnM5Bmnr7Luf1rp0ZBucwCsUI3v+wN5s/nStZ1iNNU5IkhQ6A"
    "trKvOJ+8Vjw45yjVdURmG6mDaCouBuW4whaN7YibCrpOwfYgHDS8qiSpsLw04ZXXz/MT//Y65g4/RnF8hcSAFiXOOigF5wyv"
    "v9bw258QxpUjzTJ2DDIeHRe895Bw/cMl22/r4azXrCcilGsVX3Zrxrs/lXLvMxVJJsHYqUtRNxxxJ6S0ywFHrEk39mrrtgXA"
    "5/vWdNe1ofMoEJz1za2+Efqp8sQq/H8rwq8+qVy3ANcuCFf24OJJwSvuzJAKGCmaO8gVlwtaQFV48HVBL7Zjm+HBsfAjD/ks"
    "uj2n4ZIZuGoOLpqFfTOwfSD0U4/npYVJpUyqtsvewouvxisLpxyU1uFQdhvhm/fBN+4XnllTPnxS+dAi3L+iHC2T0GCyGHza"
    "b5om/Nrv/x67duzgoj17WD69SlFY+q5gZ2+NvfuEq64acNFlA3bsGzDsV6R2DCtHcM8dxzy7zqc+W/Ev35PQzxL6gyHDwYDt"
    "8zNce+UBbrzucr7za97Ea266nsnJjzOfPEpVCFrLzoIxsuaKqGtGpeuhXmeVfiI8cKTiyUUfeloBw8RbanYsGoMZfqdejUaN"
    "qQNTp2Od6sy1wNuqtFW0hIo6VkeYgLyx8iFO5agr3hq/k0RYXsq55cYF/sOPX8v2E0+QH1/1NEJufTVrwRbem/nhgynrZcKg"
    "53cr22aG5Nbx/mV440MVb73Ykuz2B0JQKgsDKr7l9Qn3HqxIxQdrTm9lXaTvddEkpmrMCbdVMFsAvAXAF7wC1jaJ2LrQVGmb"
    "2r5AE+glsO7g7kXl7lPKwED2kPLXC+WvvRbyNUs1Bi0FLX3jyFVCVXoQ2bkgrAxS/t1HKh6eOOwEJs7L3QahQ70tg/0DuHIW"
    "rp0XrpqFi3re9UrUZ9jlVigcVKqNZhnxfsa5g8opNgwPpMCbtil3LhiWK+FQrnxmVfjESspjqwWl89v/qrL8wq/9Gv/8u/86"
    "V12xwMX7h1x+0YjLDhiGMwJlASeeo7r/OaojJyhOrSDjAi0cM6ngjgmfPdxn787tZJMCa09jreVP73uIuX6PV113FV/5htu4"
    "+DVfwyePfZwbkg8y27NUZEgmaGFDXnqLGs2EmgVJlI8+VTHSHrlYslQ6crOO6ExboK2bVS1+as1QbEip1qZi1Fa7S7v7iCtr"
    "V6scNDLyEY0qZm1ojzQRllcmvOL6ef7jj1/PztNP+MpXQHOLVs6rPEpl2IN7HnL8P++vkBQqNRiELBH2zg05tLzGrx423Ppo"
    "xZ4dmTdQV885FuvKG6+Gu642fORJR5LVCdlsWJAaskSj9mItmenSAlu3LQC+sDeNt5G1ciCKPnZIyOPyE0tJMGBHwPTgVz5R"
    "Ms4N33VzQr90jMZQFKFrL8rsrJDNGJ4u4V99pOT+08ps5s20kxCB7IA1C6dLeHgN/vC4v3iHCezuw9VD4cZ55aZ54fKespB6"
    "XrOykDtvLVg63+mua5bSQeGEUnxLIFHHFcZy9Qy8JYHHF+DpuR3Yq67ita9/La+/7WpuuWIvPeDQE08zs/JZ+kceJj++iqx4"
    "lQeV58oTk4JJ0EGCM8KuOWW+J+TWesexmqxPEtaLko888AjPHDnGV77+lVx3+fX82dGCO+Y/yK55pdIeTHwUuxo6XmKC58Rt"
    "rnz0mWDpWQq9iHqoS1KJgaV5O6M8txpMtRuZVDcr48Thxp6xhqfIha0GbJnifH1F3EKWqcF3teD6K2f5qR+/ll2Lj5MfXfZG"
    "6YX1x7NyuAr6PcMzh5V/9duOpdIrcYqgYlBV+lnK7pke944KPvBkxTde4uAi0Mo/WXW+AfvNd6R8/Kki+FWHBJJoFVLiVO+W"
    "mqgljdND1VsgvAXALw8AxzvZGohdcI4SIQmhjAYoQvJFIV6b+ov3OD59xPDN1xpu3S4szDmMVQpJOOYMHzxi+YWHlCNjD75r"
    "lQSVlW+EuKhJNEh8te2C09mhCTw1Ft570svktqfCpQPlulnhlhm4cuhjZqoARJX46blJaRnnFi2t78r2odqxi33XX8Ftd97C"
    "N9x6Ndsu3kNR9Dh5dMRnH3ian/r1P+XxJ45xz9NL/K1bT/L3X7WOK1KfP5f1INGIMPddPetgR1+YSR2LeYmJalIhJIckhmMr"
    "a7zjfR/lba86ziuvvoq7T72GLzKfojdwnpIIdo0NLxQ+ZMZwdFV4aiWhUqV0ykwWKR5UMRhMkuDUNkoEiSs77SoYGiB1uqEh"
    "0CV5pmgKWkJ12gEtpilQR5oKy6sl114x5P/7sWvZs/hUA76aB/B1DmuhlyonTlT8w/9VcWhsmO0LpVWf+1Zrmp1jYdBnrbD8"
    "7+Nwx6MVl21LkdSTCgZDMVZuv9zwqksNdz/jSFOfFRf1yn2VHp/rG5puMY0z1ZPcum0B8HkHYI1BuJsI0OhqBawIiQbTdAE1"
    "novMFdJM+Ngxx93HhQNzcNEM9BPh5NhxcNVxcqL0Exgkwti2qcr1tFrti+vi6kQFh5KEiCMSpVI4UcKzufDhZRikhn0ZXNxT"
    "rug5ru1ZdgBFCdqH+Usu4rJbr+eK19zKxTdeS7Z9gfFkjUOHFnnPR0/w4IOf5tFHD3NscYXlSUFu/fb+dOU4mScwGIL1YZ3e"
    "ntNnHmsU/V45ZS5xbO/Bc6vKbK/ezkYXt1VSUVYrx7vufphtMz1uuPQ6nlg8zs27D6GlhBnwYJBQV5QOJEt4ejlhuXSMy2A2"
    "H7yJK+cYDvrkeUFRjRkOhiTG+Mw7Fzx6VTr1nNaG7hvKO22rW2iihoxIYzCpji7lEWw8JZasOUeSwOmVnKsODPjpH76Ki1af"
    "JT+y4l9aaRttmCs9Dz/JhX/xmxWPnIaFoTf97ydhUi2Y94pAPzHsGGQ8tuZ47yHhuy+3mIvFx2+L13/3evD1t6V88umiMwjS"
    "xNtpOxnS4XebU1+ic3ATInnrtgXAF6ICNrR2fkTbszrry6ivhuttsbNeN2zE+/JmxuvgDq4qjy9HxZZALw0zBRoixptUZfFA"
    "G8aJvVm4NGkNGk0s1eDUy6CvoJVjVJQ8XcDT6/DRLOOWay7hK+66kq999TVcf9srGOzez/powuOPHuXj73mAhx8+yENPHuXw"
    "qRVKq0iWQOKpEOmn9JwgzoJTTq77lUGakSnZeNACR54lsG+gfPq0xbmUrjW5BzOLB+FRofzBZ57muv3bWcquYHHxCAv9yldq"
    "QXvqpRghqDqxHDwFE00pXUlqUowxlFXJNVdfxfd9z3dx7NhxPvTxu/nU/Z9l8dRper2Mfq+HqkVx0yxoOJ7a7d9JRPzTGuMr"
    "bZMtrqIbfW+k/xX8YM3qasHlB4b83I9ewYG1Z8mPrwW1g0Wt9wNxFaAGscoPvrPkQ88p22e814cJbmRJqO4d/rzJraOXpcym"
    "JX94KuHrjpTs35XgEpqYrCp3vO7alOv2Gx467jCm3Y3EmUtK+55uBsQxXbHFQ2wB8MvCAdd8maPtYNc+qz7cJ6RJOG2iyw3i"
    "eUp/VWNESJOowefqhIJoxFMjByulI3hv9aT1gIYvJSdFxaRwTcNwtp9xy42XcMcd1/Pmu67njluvZffCTtaXV3jwsVP8r/c+"
    "xuOP/DFPHDzC0ZPLjIoSSROSLEH6KWmo6HwScqgYUe9IJgGAS6LSnHarHS5KPy4skAn7B46iqnDaa1QEEjwQ63SJEiVNDM8s"
    "rnDfk8/ypddt59mj27hZToCk/rGtb4TWVpRYeOSkI3f+R1niA0PX10dcfuBirr/mGvbv3s0tN93Is4ee4yOfuJuPffo+Dh87"
    "TpYkES+sDbBrR8dbb3za79VJGK4O/5xqxHVAmPbNTVJhbb3kwEVDfv4nruWy8bPkR1ZJUg++lL6yd9YPmvQSww+/u+C3HlZ2"
    "zBoK141MInDYDr/bUlUkgV3DHofWC/7scMW3XG6pFoREvYG7A4ZDx9tuSrnvcMGw7/sDsCHTs8sHR23GuviIm5lbty0AvmAA"
    "DHWyQ52d1vR2gjSpjqSvxybEV8QhjcI1iETsvd0kKbR0Q1f6Y4kYjzAkYIxfAMrCMqkc4/BY88Met11/CXfdeRNvvutGXnnt"
    "ZezfNiBfHvHkU4t84J2f4b4HD/Hosyc4ubKOVYcawSQJ0vMSMW/A7r1t1bXDCi6UsnEqxMmxY1woSVPo1Vv0NjQS9VHtiOHS"
    "eW1M2+s49/rYuTravS6cVfnU0yf5skuFnD7rY2F24FMq2iAzf4y1Eh5fhrzyHhF1LNJwOODPPvYJFuZ/mTfcdQf7du/ikv37"
    "+Iav/gq+6su/hA994tP8j9/4bW9h6VwErMoUDbqh2yRTxKfS2kg2k25T30sMrKzm7N/d4xd+/BqurA4zeW6V1Ag6qTpj1a5S"
    "BgPhF95f8Iv3OLbNGgrn8/FMzT6LaUaBNfIRds7RTw3D1PCe4wlfebxiOO/fEwm5hjqyvOUq4ZeGsFZ5Git423dm+bTLPbTf"
    "i9/vrdsWAF94BNaG+3Li6QZ88RWwoA3NbCJsggzJRS3yaeH79OxUPG8fV7mgVJVjXFrG4bd2zPW57fqLufM1N/LGO67nFTde"
    "z/5tGasnxzz1xAne/xsf59MPHOTZo0usTEpyZ5HE63qTQYpRbb1+q3ocNx5RbrfOtXeEhipeBBbHsDIRdvdCZF6zXaBpoTek"
    "hHVcMuv50MoqJmm5V2+s44kcF1QIIvDYiTGHT61y2aywMkmZ71dY15WVGSAvLMdHhso6HzIqJgBxQlGU/K/f+l3e80cf5Lor"
    "L+ctd72Wm2+8nr179/L6O1/D//6ddzMej5qxWiSkTauG3bd0GgGtWKCWsHUrZaUzv9u8vsTA+qhkz64ev/gjV3GNPcLk0DKJ"
    "EbSovMQugLYtYTgU3vWRgh/7U8fcjKFyUqdi+ucVVv7G0qM+L4Vmem1bL+GhdeETh4QvvVgpBoEyQimtcMmCcselwnseU3pZ"
    "pNiIzsF6k6EN+HZ/vknRv3XbAuDzjL8iHb4S2hO/PkElbKdFIyCm7hdJpCFtpU/+sb3Ot+7Gi/iIecVrb0eFYxL+7o65jNtv"
    "vYw777iBN9xxLbdcfwU7Bz1OH8t5+JHn+N1f+QAPP36EJw+fYml9ghVIMr8dpyf0SJuYocq2lpS1M1ozT1D7Qmh3c9509Z3v"
    "vq9Xwnop7Bv4jny8T5XI5Kc+YPv6jhShco7UJCFsXDoNKhoDclgcFzx2asJNOxNGowRX5GCScJw9mBuEcVGxWvT812L8giXe"
    "htMkhrnZIXmec/c99/LJe+/nsksO8LrXvpqDzx7i9NIS/X6vBdWwnRda3qk2MZKootW4O9sxVO+Ks7zfsLI+qti1vcd//fGr"
    "uIHDjJ9aI03E6wRDw01UsVYZDgwfeqDiX/yhpddPvOdFmL1HTKxV6GBfLXtzIlROyRKvBPnAceGLlhyy348nq5GwkBq++FrD"
    "ex+1HQ8BmSoU2tfi2r8bSda2GnBbAHxhAVgjsre+qBAvrA8A0oBr6KB7s3BpuuK16UW7tQ3/q/E0g0CSGMqiYq1yFMBcP+H6"
    "Wy7lrjtv4K2vu5FbbriKPbM9lk+MefqxQ7zrlz/KfY8e4dCxRZbHORhIsgwxQjY7IFNfUboQ0aO4prp1TcHl2km/OPlXuxeZ"
    "Rp4FoBhV1ktYXrcwGxQQ0o6pSvOgQWnqhN0zCUPjKK2XP7U7CwNRJenwW2XrlMdOVSTX+g5SmSump02SpTdBh9WJXwxEfBqz"
    "BC+LeiDCuQoQZmZnUIVDR47xjne+iyRJ6GVpQz+0ioA4sVi7O5UajF1ksB444FZF0O4iUgOjccXsjOHnf/hybpTjjJ9aJU0M"
    "FFUDvmoVVyn9gfDQU5Z/8K4KmyT0xDfbTCgCjOCTqKXt4Da+bNLSWlXoNcz1DJ9ZFQ6fEi7Z6yn7Ju6oUF59ieGiecuRUSiq"
    "NaJXdOPQRS2/7Lognymuaeu2BcDn6eZCQnE7LNSCslLzcu0YqxAadbTYQgDs+kKuoTtNDZNJybJ17Nsxy19+y+287Ytfze23"
    "XsdF2/qsnJrwxENP867//mEefvwwz51cZnVSUqKYxHtGDGb7oZqliYCPAdRF/G0NMC4yB+8AbmTUrtoKoBVPQfhIdmVUOk6O"
    "gsi/TnIUD/TWepCuG2Ulhp2DhG29nNNWGdTkeGfbW0+ZeSRIRHl0ccLKKKPXEybjhBmjuMQ7etWewOsFjJ3XqIhExjGRP5kA"
    "NngK97KUft9PibkQaNkxxwnvTEMBSV39bYyUr1OgW1oiNEXFIaJMJo7hwPDz//dV3Do4zfjJJU875FUTVSI2DFqk8Nzhiu/5"
    "DcvpKmEmA6sSYuGliZJiqj5t6mFtF4FaSTObpZzIK+5ZFC6tFE09b45CaZWdM47bLjY89YhjkEVNuCbuo52Ea47tBi8Nmcbq"
    "rdsWAJ9fCjh2hCJs8+qx0vrEjCVp0lRJYeorkiFBXSV7Denx9ZIrDuzkB/7223n7X3o9Q0147MGn+MBvfJyHHn2Wg0cXWR6P"
    "PceXJiSJIeknSIgUKq1rKkd1ntdVWmF9k37RNPk0qtLaxaSmGDSSIGm99dRunI4AzhlOjms5hw1GLn4YJO0bqsqQl7YuQ5kX"
    "ZSFVjuWuoTvimPeou+V5U4FjI8epiXDlgiFfFYZJQ0aH+3t+tGlS1q5nNYcbc7MNHW0R19I+MaccA2x3UKMlgCVapKQeUQ6m"
    "N06V1XVLVTkKa9m1YPi5f305d84vMn5siSQBCuule5WizuGsD1tdX3N877ssT40MC70AvpHiQdQvWkY8KJuunbFvAAcKJQxQ"
    "0k9SjBE+egL+8ghkAa/QiXqId10Kv/1wd6hEIofjmIeplyYJr7U+uqIbBr63blsAfAF6cfW5GM2iamS0Ik1QgnQoh3iEWdQn"
    "UKgqp/OK7/nOr+Bf/L1vYv3IKr/x83/Ax+97nJNrE5wRTOI5zd5Mv0knrqwLARyhHomj46Pv04i76DTUuhXudPOlpSNc5AjW"
    "SXYIl6kV4chIofKa40phpic8syz87tPwDdcm7J8X8pWCSQWzGewdwIOjLteqgWevlSQmQHICjCrl8Lrhpl3KmnNUhR/3bnPU"
    "2pQGaGPiXdQ8bYjKeIKu2zmLKjidMl2PWdHWEawBndBoS42wPrKkmeEtr9/B7demDHXCK68ecNeOFcZPniZNDFpapNYXhjLV"
    "iOJK4e//juXjJw07BlCqYGh5rcZTVbwvb7LJmanBWlMkes8QZrKEz65YTi0LO+a8MU/t1Kalcus+YdcQlsspD2Ol46Xhoipf"
    "N7GQ2LptAfAFrIB145mmmxjBajfmpjmltbu9q9Rrf3/pp/4Bb7z5Jv7bT72HT372CdYri6RCNvRR5tY6qqqNgneROqE2Ea/V"
    "C861IwW+gm0rzRZ4pUs1RCO4saG403bqq3uda0cTenjFQVXhnDDsG06ODN/4njF3nxD+070Vf/cW4TuvduzIgJkeV24T3n8y"
    "4pnpak9rv4UaM/PK8cjJki+9PEETb1xkjEPTUCKrJ3s2SMIicO3UtAG8tfF3pgPMjrbKZQqUO9V6ZLKeGji9UvDK6xf44X+w"
    "n9fsGcHqGowLWJ8weaLwDbfSItb5yCDnGqfNfmL4vneXvOtJx565hKKe5gl9hJr/7Txd6oXcy+7CaA4J3lbUhPeucEpmEo7n"
    "wuOnlTsv8g24urIuK7h4Trh6B3z8qB+YsbWLUGieSuRO1Cw+sMF6fuu2BcAXBn67PTi6djDacLnS4QbpmEt1Q8yF9crxjv/8"
    "/Vyxcx//4J/8PCMc2SBDAn/qnI0UCn7KqaEInDahiA29EH2vfRKuoRG6SoYIfDU2iJEOIHd1ntp5MSpe5nXaJjip6PcMq4Xh"
    "635vwt0nHLsX5jhaGf7Jh8b87H0l/+rVPW7ZAx8/rgxS32DbEDMcH92Gp3Y8ctpR2oQ0E/I1JcnAuPB8RZlJIJN2GlA73r3S"
    "fQ1TKRhRlzFgTACa2rNXWkCXZpFwjd9vIrCyWnLrDTO848euZPvhg0zuXfYLo/O/kySC5t7XwVe9DrWOqhJmBoYfeX/BL33W"
    "sW/O+IGIOu0ZEyp6QRLfZOyo4sJrXpuU4BxOHQIMEkNmHL3UkIohNQZLwoOnK+4MFsv141ir9IZw827Dhw45+qk0Lm5CdwBl"
    "Sq/S4Z+3iIctAL5wtzoxIXyuSjeIsUlYIIoxD6dsNCvv1Hs2LBaWn/i+b+Gyud38wI+9A+0ZjBjyosRaF4YhtImNd41MLQLc"
    "GIBd+zPVuH9ftw/besVFtotdCqK+Lw0f7DpmMtMgJmSJ4egkwQwyRqvwV9415iNHLbsW5jFpn3kjzGaGp0Y5f+NDSo+SUoWF"
    "oV9QGg5z6hL2DU9wxnOah9eU1UKYSZVRrvQGQmLAOIdVYc4Yeilo0cX0zQBDN8teoCPCaF6vm1JEdKrsQPmU1hvH/+Tf38/2"
    "555hdHCZtGfw0cRBElLgS91aS2yhKj1d898/UfHvPuXYPWuoAudrwsBNyH3BiDSVsNQj0MY78PWyhDfeeDHbZ/oMs4SZBOZn"
    "Uob9jN/68KMcO71CL/XG/o+ugCt8OrK6SMbh4OY9YEzM87e9jPqg1qDspg6hbtIU3LptAfD5Qt8wHdV23ZsdmbQ/70BUzA9L"
    "q89MjGG5qPiy176Ct93xGn7oP78T00uw4Ed0nWum3zSMKLvIT8BNNdQIkfONRCyqbr1nsdCdyqLTlGsnZKNqVLuaX+LqT1ru"
    "r1LHIFE+fkz4G+8Wnjxd8mdHhJ0L8yRZz2+bBUhSds1767bcWobqMCbpNIHoqAia2h1R35w6Nqp4bjXj1m0J6+qth1MvccUp"
    "9NTSE4ttql/tKHNj/NSpSCEJ/Id2p2PqJCHi7U/TeBNAHcbA6dWKv/pFQ27eWTD6zIqnGvKKJt/JuShSwoe32gqGwx7vvb/g"
    "H3+gYrZvcFqrHEygsFowJuZ1aUNW1yYlb7rxEn74297AuJjQ6/eRYoQtxszuWGA0zvm537+HuX6fYSo8uw4rI1iY9VakYvxC"
    "pyVcu0PY1hcmtj0uol29+7TuWKeomK3bFgC/LHywtJ245oLUdoqBlnidqh2d0k8TvvebvoLffO8nWRqtk/VSyspiresMRjhX"
    "f7RtlaE1zRBrd7Vjfaid3pN27Bk20BDxlrzDC2vEi0bjBU3F7Jq/mYjwP55MMQq7tvVJkhQjScctzPv+wsAYrHOhoWRCRe6C"
    "7KxdHEw4vk4hFWE1dzx5ynLnHu8pUZZKlgiS+Oc8EMOOVLEqoX5OpnifaecYIsJ5Y2U8Dd+t93N7jAjvkbWWL7muh55ew1jn"
    "1Q1WgxG6pxuk1mGrHxPOEuGeg8rffX+FSYJxU9gRKN7q0bTJh63Coa7UxfcDeqnhiSOneeTwMnMDw2RxRFWWFPmE/okRjx1e"
    "QpOEykEihhMT3zTdPue9levJvqpSLpoxXDLjeHjZT+3ZiHbYDFvbc2ar8t0C4JcFeHWKXtDIHSvyUG3v3UFsI8J6aXnTLdcy"
    "Wbd8+P5HSdKESVlFoOsaFYIvnrQB2Q6Y1oMUrqUVtMPGde2q4go41i+7ziRXV3aksXftlPtVg2Vham/fnKDO+IyxuFpzIfOs"
    "jlatfS9UKWwVmkd0aJP69Zh69Fs8XfHoKX9QqgTysdJLfQ8OVYZD4aIhVIumi7dNNSxnMKxtgyg7zER8TGoaookVao+TrRxi"
    "SvbkY+R4iZRB/udCA9R5ukFtWwHb0tHP4L2PlBwvhL1D8dWomHYCrZ063ljBh12XUyUxwrMnl/n+X3gfw37GKC9DBqCfqqus"
    "pZ+llM7fd2KFYxPDjSaKeBGoVJjJHJfMwf2nYWDaac7N2Dghkr9tjcJtAfDnkp7okLzEwqX2JK1b+hVw63XXcveDBymdRU0S"
    "JLK+oul4MLiuUkBDo02nttM1GMeTdjVoxkY/qlMNKKcbTchjcZZuoD0joJZm6163HlX8xJm11sfeJwnGGHppysxwhrmZIf1e"
    "nyzNSBJDXhQ889wh8qIgEdM8l1hCVTtuGQhmOwmmZxgvWYY9pWc8T4yruGTGYDWpnw1d8zKlKymrV6YztI9qyWC7akW/2crU"
    "avrHLI9gtY8Wrl1QNEy4qWvMnFUJng/CtfNe/aC114e0tEOrxG2Bre5ZSkyDAVlqWM4LlscFxnjr00z8ziFNTTBQ8k+4VMOR"
    "kYXEU0kmOplEhANz3rFPIsVI14tz6txGOoM9W7ctAL6wcLvBfFqbufzOlrX+X1rdkK0s2/o99u3dz6cfeZosS7HOBtrBdYA2"
    "bqq5mv+NvleDuotOfkNtxKIN9VgPUXTpBzbn66bTG4iuwej3are0JsZHlCRJybKMudkZhoMBs0P/sZd5z900zRoXORcc1nbt"
    "6DEzHHLfQw9uUCnUGrCaRjWiPLPuODVJmZs3HD/qDX2qynmQscp1czYMh2hoJunURFwkD9TIOagTGyQdM6VWQdKdjasXSdRR"
    "YDh2rIKrUl/p1s41gfuVejFVQZxDrH99fQnvUzTgIJtUks3uINJJazQCbRUfWZ/4XVYS3Nwc4KyS1r7SYSDo0CotgU4bNIoY"
    "LpkHUdvtt+q0fsf7lzSTHlFzbguEtwD4Qta6HVe+jWYl0t0rdtrxglXH/u3byC2srK37ef1gjONcNBrsatmZB6tp8NWAvLH9"
    "d4KXnE4czKT1RTet9Y3pkVZ/W3fVYzMWVHAanpdzzQEwxpBlGf3+gJmB/zfo9xj0B/SznndZMwliPNdZ65erqvT0StCfSppQ"
    "lCXzs/PMDGcYjUZdeicEWLpwyRtRTowtz64It+8WDhuhrJQqTIO5SrhuTplJHJUTMo2ii5iSUMXUSkwoNDsH7Q7aSuQFEgVq"
    "1sMqlSoffNry9psd0vPhoY2Rj7rWjjNQRlr6nczxNZhYw3wAR1NLfaMquFkSJIpPijyAm+o4FjQIGBWcVzTjomZxagxLufOG"
    "PqHKbypqp1w8A31TnxfaeEa07Npm1bA0VqJbty0AfnlYh/gCjepebTg86eBxGBVgOBiwtLLOKM+99aKzHugaxzBtKInao8Ch"
    "G7bJLrY5FGE1hxv2wusOOP74ScMzq85vz2O5Wv28ojqrBnUvfbPNupGmKf1+n5nBgNmZITPDGWb6A7IspZdmAWjNVNPQ4ayj"
    "dGUDdK7xE27dfmp9rTHCaDJikk82VKX1feqL3hgYW3j4tOF1FyVoz5JXQj8TMlXyCq4aOPb0HMcLIUs1UmxIp/kY30wY6/Vm"
    "PC5wq62xTmQP15mCjFMi+onw3mNw/yMlN12XUJU2NBjDQqnt2Hft9SvW8smTSRzPGcDXRAMgUTCoBg1wUErUKpd4xXJT/cbA"
    "rvskouBLYowwdoKNFx7XStF2z8Ag8SxJO3rcgnE3EWYjdbV12wLgl6MbF+RC07bV4aSWKE5WIjE7ICZldX2EsxaCJWBdeTW6"
    "3zBKXJuh65TxdSwlMwZWc7hpv+FXv2KN3b2cb7zY8Pb3zlI603jV1jaX6pTKVh5w8IMUvV7G/Owcs8MhMzMzzM/MMDc7S7/X"
    "J018+oLfUTuqynO8Th1FWTZqCqgNzduvXchbk+DPIOIBD/HV8STPefypp8nzgixLaf0E2uaPNhe8f+6PLyc4yUgGJZMlZcZ5"
    "wJw4YXem3DxveeZEwkJEA2mcZIL3UBAxWGsZTybevLzXwwQPiTpGXiTiyGOV3tRqPJsanpjAv7+34F/3M666xFfnWi86zgUQ"
    "M1jnw1SPrCT8/hHDbFY7nYVlWqYbhNPDP+FcCGAsolN0gXpKoza3jzhwDSfieulVD0ZbfwkJIvWFxKd556EJ2uyO6j5C00ed"
    "TnzeguAtAL7A9MPmrbaNnlRxlRzP0fvtoKO0NlANtKBL+3nLCXelZY2HcF3hCOSlsjAj/NQXjdhtJ0yWhevnS+YZcaSaoZ9K"
    "04iz1tLr9dizayfzs7PMz84xHAwYDgYebNMk5Lc5rIZhEGvJK9uAKeE1xJVlo1MOfydNTDNG7KzDOktRVownOZN8wmg8ZjwZ"
    "M84LqqokSZI2YURji0dtKBKneGe0ZWWtzBjOGJaPO6q+UBr/GtNMePNux+8djxWrbRqxhIq9KH2A6HAw5PJLL2H/rt3c8+Bn"
    "GY8nJEkSDdtMRwttsMLwzTNjGCbCrx237PuM8r3a48oDBls6itKhth5rdvR9vB4/eJ/wXC7sGUT2TLL5GdV1XWv10UZ0qq2o"
    "HalgO80cHPJCU3NSgbUuOKK1FIs6YZAassTiymgXp5Edp3YDaeMd3pmm5LZuWwB8nkBYOvrfxiBbu+03me7aaetNWxYlNgKD"
    "Vt3QAq5z2vGPaRNyWi+HmmIsxfDzX55zQ3+d1VWY3yb8/D0pnz3l2LddmxRnZy0LC/PcdettzA6HpEniI41KS+Us1lpsXjWV"
    "t99lt0MXLpJhefAXJDGoGoyCtZaiLCnKgrzIWR+PWRuNmOQ5RVGQlyW2qhpzH0FIEuON51U7DnJOY3GYNC50qYFnVi3PriTs"
    "HAonLJQlVIkP8szLhLfsUhZSS2GNH4io9/OirI1GJGnKpfv386qbbuSm669n+8ICczND9u/dza/97rv9cekAr4vATTagcJ2I"
    "nCUpVeL42SOO5bzgay8x3HaJYfc8pKlBrEMqy9F1w7++T/nvBw07BoaK2lQn2ujHlXbHQIROBHG9xNSBmhpM8H0DzlunOgnG"
    "+OKaNdLV3H+0bgqeGsmMMEjFT8tJ3LjseoZsVbxbAPw55SBENp6Fwiafa7uRNAKTyQRbVRjxqRCNgY6rBys0Ui2Eqjc06Izx"
    "3JxTb/6yOBF+5EtLvvTinPWTMN+3/MFnLd/3AcNMv9/0jEwoXF5xnQec9fURpZSNj4BzNjT72tdTV7UippGT+RQNR1WVTIoW"
    "aNdHY9bGnsstypIqTPT5KCXjvXHxDTwTeQZDkMJNhzpqO4wgkXIjAU5PLI+eSnnrRQabCGUFzvlcnlGp3DDjeMV8xaeWPcC5"
    "MLJrkpQ33XkHr7zhBi7Zu49BvxeajJ5KsY2Z/NQgTcd3QaM1NVImiMGYhEGaMalKfuF4xQcWLW94Srhzt3DxnDCycN+S438d"
    "dxzME//cQvM0NmtCmFZxR8MfXRlarAeWhvN1DV3iQuVfWy67sIMy0MjQRGM1hdJDGSRR6kvt86uyMSNv2qNpC5K3APiCA28d"
    "xbAZDRHxwhtVEr5qLMoCrfyYasOZxnSDtsboIpBbCdaLjpUCZlNHKnB0Hb7rVsd3Xz1mvKjMDhI+e1j5q39YIiZjtp+1PhBq"
    "QIXhYOiBMUT1qGsvaFODZeJfX1la8mLCJM+ZFAWj8Zi19RHr4xHjyYTRZEJlq6bJVjce/eiswaSmQ910pG8SLS6dRWp6eK11"
    "bnPGb91za3lkCd50cQ8zGFNMFOugsop1wo6B8rZ9jj876dgx8I9WliV7t+/m67/iLzU7DQcsnl7mkSee5MEnn+Tgs4dI06Rp"
    "Wkqkq2o0Ea7V3sYvpdY8qyq94NrxhLU8cRreuaz0cYydMAJMYtje96PnWT0h2KE5agbcp1kwpV6RaIESDY21dqNF1/2itfxE"
    "vXG/U0hSMD3xkrlmQxd2aar0pEu8aQ2+TdpJS4q1iclb4LsFwC8DBdEZspjS/sqmvHB7L2MMRVEwzif+pA/uVTHw1r4NHnzh"
    "wLzlJ9+4xlAdP/yJAR88lqFWedOBih9+5Sr5opJlCSsjw197n7JkM/Zt64OYyNNAKauSJw4e5K7bbqPnFGtbuqG0viG2Phkz"
    "mnigXV1fZ319nUmeUwagjXltCZI0E6WD1FN53ZHeKf60s3PoVpj1TItGH2tTdefwOWaqPL5iKV1G2k8Yr5XMVR7MUgOjifJV"
    "eyz/oacUlSNJhMQYTpw4yd33fIZX3nwzB48c5sFHHuPBhx/mxOIiIkIvy1qPZzZqWzp5gI2Be6AMjMGoBlVICilkSYJVZeKU"
    "MUqaCPPGp1krnnoxre6sS1vVr1mnMgfjPoSYRl1SV6lN+ghehlbf30W7DKfQz7xdpbUgSbtCSlDN2aih1xYXTJkSnYnv3QLi"
    "LQC+gBVwm2ocPt+Uimgbb2215yN0yqpiPB57rtG5pkpRWp/f+nfXK8N33zThNTvXsSPhV9464f/89BwfON7nZ940pp9X5BZS"
    "p3z3+4V7Fg0XLQxAks6IvnNKmqQ8/vRTOFUu3ref8WTM0vIyK6trjCZjJkXht+LWNguAMSZwnAaTxhee6zR7zrAf3bgtjSq6"
    "OozTb4k3iXmKHqsGH+v8fZ9ZVdZyQ29oOF0qCyWkCmkP1gt4xZzylt0Vv3/MsGc28f4QIrzrfe/ngx/7OIunlyhtRZqmzAyH"
    "ncGXOGNqqgUXDRhqB5jboTEhTZKgGlGMOtKQ/WPoTroltRywznaLtksq0xv7ePy5tejQ4BXcZNBFzyqego+tHKyD2T6kDmwd"
    "503UZ1ChdFF+IVPy5w2NQabKj61xjC0AviDVb9ctId6e1VOk8WXSjXaJ3KSco8zH9GfmGqAjcHpEQxgqkIry2WMClyplWYET"
    "fuS2NU6VObtdwcQmzAyEH/jTiv/9OOzdPkSSrDuxFe2XjTE8+tRTPPbUkw0wCyCJCUnMgpGUTrpCNPixYTHSDWjbmbiLVQ0x"
    "t+vHpX0Ip+mUwFOV5xS/bgkRRWPl2fWUA4OUI0BRKf3AqZvE4ArlW/eXvPtoa8iTGi87O3biBFmW0cuyALwuWhCY8oCIGoHR"
    "wqja2aA3/hCJ8Y1NH9XjDYZU26m6WtEhEv2LZ9/igxZ/SyJVh9YJ3a7JJ9wsmCLm1CX8cSNKZZXdc3jvYAtJGuUWGqG0ULia"
    "M+66oEUhGa2txxbcvuib2ToELwaGu5Hd0TRrNyS8nmiK6qf6gBeTCYMkzmVrvX/rbrZVmEuV//aQ4Xv+KKNSw6CXMCqEnVqy"
    "nsPMQPgfD8KP36vsnO+RpL0gHVKIquk4XLOX+oj6Og04zTJviCN0/IRdbEU5Zcq+WUW04UIMpZeJQKZWcVhnscEzorI2VOvS"
    "pjLDhtGTWshnBFZLxyNLhiTJcAYK6zntsvI+Bqdz5cu3O25fcKyUjoR2nDtLU3+8wwh4PU7cHCvRTSp67a458TOMtumNj6+p"
    "KQYTjnXbyDTGL3S1xEumCKuNVWbkJx3l+8VeEV0Ql2bmpR7g0eh7qsqBbfgTLK6ywyJRVMqkihqPG8NQuoujtM9xaxhuC4Av"
    "LPzWmVyx+lI83SrT94u4szrHy1ehMJpM6MdNktrz19U8qobtomO+J/zKE33e9u4BDy9lzKeWUaHMp5YPPlHyt/+0ZH6mR78/"
    "8NK2jnkPU9aTBMOf2NS9HjfW7sRW7MAWOzkKm9T4baXVuJ4FW0UbdM9lZbHOYYwwHAzYsW07F+3dy0V795JlGVVlo5HgqTQO"
    "7fKjZVXx8JKlYEiSGvLKq0OsT0aicDAD/O3LKsZVbYrumteDxmnPU183U4PRQEz8510U3aRTbdimoQkGb7BvxJAYT0sY8aAs"
    "4pUpRqRje6balRk2UfcdV7toRyVQWsvKOGdcVCRiGjvLFiQlWvgcCY7LdxnI2/NWQrlrFNZzZWQjW0w2bn428bIPIoktCN6i"
    "IC4Y90uTgDydDhBvVzvVinSVEIL3ZB3lE3pYEuq0Ydc1ta4bK6HSuWxbnweW4Yt/O+en7oJvuA4ePp7y7R+wWNNjoT8II6wt"
    "r6qx01dnK1+nIruWS4xpllgSFhtiMeVtHMuzXF0xe98DEyq+Xpo1Zjz9Xp9Br0e/36Of9bxqwDmsc+zevpMnnn2G8XjsG1Nd"
    "ZGuyzxx+ykud4+CqZcQMySBjfX3MfF+CAxikCSzlwtfttvz0fMEj68J8z/jxWrr0gW5CbLZvcRxRJFM2nRtcmSJ+WxplQWeE"
    "OaxSzURe55zqlpkdTXREq8ZVU2ktV+zdzttuvYZPPXaIe548TJII/TTBOdtww/VJWFnYNoDLdyp6ynVohPqPL+ZeMmeMUMb2"
    "F3pmy3XhLAZPW7ctAD4f1INMfSZsBKX2AtuE/62700YY5znGlvREGDk31brQyGkrNE4Q9sz0WcqFv/kRw395uODxFTjpemwb"
    "9pupLdVuZkG8Rd7AC8YRQNrNTesEVTaDZH6irU4PlqDqSNOUXpbSzzL6vT79fp9+L6OX9pqGVH1MGrN4pxRl0Zjz9LKUi/bs"
    "4YlnDnash2MAqRM5HD6D7eSoZKUUkmGP09WY7aUyENBEUAeFwDaFv39pyXfdn7CQ9UIQ52aTXHF06pShkkoY++20uDpeIA3P"
    "LRIZy7f8sYQ7xOeQTOXrMZUM4lUNXfCN+V4RYVJU3HHNJXzlrVdz6yW7+Mxlu/jdzzzB0dNrDHtJpxmciOd3L9kjXDSAci2E"
    "tbrIXlMMR8cwsY6hkSk6JDZ06lImkW3E1m0LgC9wISytx69EPo0iLXSJdOixEE/v28xGhLyqsGXOIBFGhTbB8RsMd6L9nUPY"
    "NuhRpQkfX8zIjGXHMEFM0jE01yntwSZ9su6yIvFyoo37WT1u7KfVErIsYyb11exg0GfYH9Dv9ehlGVmaYoL5jAtTfbWZkA2e"
    "mBqVzo3umTZjz4jx2/skusgjcKqjhwASIyzljiOryoFswFiXmZRQJoJ1ghVIjXJqrLx9j/CreywfOq3s6AllGBDRyE93g4Uo"
    "tYmZ0k7jnll0JcKUnnljZ6wFw42GEs3YNfWAh3QGJGRaqheez7Cf8cHPPs2BHXPctH8bd117ETdfvJ333vc0f/zQs76RG0pm"
    "I0peOW45AL1SGeeQDNpJR/Wz8Bxc9ZXvoNZgP5/henjxrvvqtm5bAHzBenDRx9B8kPbUmwZfQ8tLmNBEKqyjKifMJQNOaRj5"
    "1PYilEhn2vhD1INZxrB7LsO5NKQk04wz1ffzFU+ckrExnlkDx+zqCry2mkxTBv0+w8GAmeGQYb9Pr+dpgzRJvLzY0UyR1Vaa"
    "1pWeTpGaUXGtBsqLnsMYbMsoGhGSLEWA46dOBpAzLecQgY7TegTGH5e1yvLEcsUle/uQJuTWNjywRREXvBAKx7+6uuIrPmVR"
    "EqRZ2NpZ79rYplMHSyxH0zOuyNMeDNPDOJ1VMFI4aEQHdcJAN0n42eyva9AdH19a4z+++2N8xSuv4MtvOsBCP+Ob7riO6y/e"
    "xi//6UM4a6PJeeX2ywSWK5rYlXj1sfD4mgv8bzudN024aNNu1oin38qE2wLg5y9gVV5ks1Y63GA7DipRBdn5mbSdcUIGGvX0"
    "klPyfMyOuT4HQ3QM4fFcZHDdco3+9zoNJOiMqBIBvlNYKYR+qmRGsRHXKAKVs/SylNn5BWb6A2aHQwb9Pr2epw+yNAseDWBd"
    "1SQ0O6doFZp2scm7RqbvkZLCu6BJmKBKwrCG874T1lJWFWVVcXp5maWVFUximseMnbZE29DMeuqqdMqTKxWv2z/A9DOKSUXp"
    "vMwqRTAGEpTFseN1CxXffSDnPx8csG/gm3QSg6DGbcV4q73RAnSD7Fs2+kI3nsds5LE3wmpX69t1xWCK9pB2sg3AWVLjF/Xf"
    "/fRjfPrJI3ztbVdz+2W7uWH/ThYGPU6tjciMkFfKRQvKq/Y6qid8mCi1h3Dgzsel8MSakhrBaZy40l1yzrSfeikaYP0LiN7p"
    "n3dw3RRw9cXslHQDt9upB6RbHIt0+d9mXKw+hUVYnhRcusNLpKSOYA+fx8WEaJxK3P6staipwzr9n6kCyL75koqDy4ZD69BP"
    "tLGjrKxl5/bt3HLddfSz1oLROUflHNb5bnlZda0ma5Bt/H3jyk9ATIKJvl8FiZktS/KyZJLnjPOcSV5QloX/mbNNBZ6I6VzY"
    "Llrgull8LWAeWbdMbIrp9xitjckrKI3SM+3WWgycWnf8iwMT/uiEcDDvMZuKz65jKg6vw5d3rSFrMyWNqnci1UIzTKGb5AbG"
    "HLxMdxV0E3351M/i4ZXoxHbhh6ow0+9xdHXEz3zwPt5w7cXglJNrE28nijLOHa97BexOlPGaYnrUthGogZ6BQxN4duzBuAn2"
    "mMbaxpBCOsksujmhfa6Xl54LIP95A+k/dxWwbrhszjf30EKEofWXjbMbawpBIvXAtCdEInB6XDIrlr6B0rY8cNsh14aKiM++"
    "7hRWxE+Gv19pws+/ecTXXz7miaUeX//HAw6tJqTGNR36ay+/nJnBkLzwvhTx1JyGFObaGKijy1UaGVXN5VrnKMtgzjPJmRR5"
    "A7a1A9o01dEOIkBiwiuP8upkmisJtIEJR9OJkgKLk4rlKiUdzDK2y4wtDK3QN97kxiSCOGWiwq5E+Ynrct5+r0HJOtVuNzuu"
    "YarD89ksIgjGRU6apGRp0vFvqC1DWxVE1KyV6XEe3Vgl194LRGl7YWcTu7E11AyCwS+avSSBBD782GESA/3UUFolSYReovyl"
    "G0CPxUZSweXMgaTCAytwqvCJKmX02lVCkgcm0DVdikiflzA5P9f2VgX8F7r7NhWR2LU769Q00qlytLmUJPCDqcBqWZGQM5MY"
    "lq221eOU9WCc+abdvPmOWiAR5djY8MOvHfH1B0asLcHV8yWv3p7x6FLKztRQOqXf79NLe4zzPExs0QEOF9I9jQETThHvgmYp"
    "qpIiVLOTPGc8mTDJJ+R5SVmVTUVbV4CtOY9g0mRDNdnhV6dmWzU+ttFrddJGFK3kJcdHlp29WdZU2Ge91KpKlEx81pof+4VT"
    "OXz5Avyzqx0/9riyfyDkViM7Uc6Q/NzddKtT0jTllmtv5ujJExw9eYpemrRNtAZ8u+dNXL8JOsVrNcYXYcumHV/kOIBTOj4Z"
    "7VLswh8VYNjz04zOhXNt4njNJY7btzuKe23j/6AmWnwUPnY8uO3VPK+2fQQX+SNrdzBvqpLfGkXeAuALBsJT/g91NaxTzbdo"
    "ZNUInWwyCWm1k9JhqNg56LGUhyk5afldaZO/gkdE8NA12vJz4Z5ZAifHhu+8ueCf3rjOaEWZ6cGTR5UPHJzQNwnW+aHfoiwZ"
    "Fzl7ZncyznOSxCAhmcM6i7UVRVmRl0VwPRszHk+YFDl5WVBVFmtdB5jqmKN6+qujL42GH+KD5qIx7JbKkc6Yb321x4kUkTMv"
    "o9JyaDVnx54ZntE+V7kJTk0YoPAGPibxn6dGOLHu+IHLKj67Jrz3eI8dWTt225FRRZREHOIpYiiqglfddBNvuf3VnFg6xW++"
    "7/3keR4q+akYwOkzSKLx7GhhJeagdWpx7zhjhjNDpmWLkWpCaHIEBT/4U1rHN78GslOOUQHJgGjQxicor0yETyz6lGk7pdCo"
    "JxWj2ciWnti6bQHwy3NrT/z4woy1vzLlFjY9hCENfwhjqxSl5eI+PC0ahjK0DUisAcd5KsLgvRBO5wanjrnMG4Wnxg8dvPVS"
    "x/9zZ045NiQ9ZVwZvv1PHE+vKbsXHNa1jaSHn3wSvQrSxJAXJeN8wuraOuvjsXc/q0rKsmrHdWnHbBGfeBHpodoMtcY0fqoK"
    "mtJ6KbqRrWdzqZdGpkZNolww13GqPLdWcvu+hLVkwOF8wt4hVATvW1owqVOBx+sVP3Wd5atXhScnKfMplC5GmppeiSJPaz22"
    "s+zctp1XXnsNy6tLuMqSJikFecc7WBqbRn3eXRXRIiadPsFUNd7VoLULX1igHDQqkdrDIUtgksPrLhe+9DJD/kmHZDQ2pISF"
    "qp/CRxeVJ9Z9vl0ZKx9iYw6NIon0DPXJ1u0LF4BfikrhQoNvtzqJs942a87FDTltk2cj3lgVlvOKy7c7elIPGRBFEEkADz94"
    "UDrDXM/xD19ZcmjZ8V8fyZjJhKJUDsxW/Jc7R/QL51ORs5S/8yfKR0+m7JrvdQBRRFhbX+dTD9xPYgxFVeFCRJLgp9hq6sB7"
    "3E41gzSOe++OjkkztKEbbSfZCMrxm62bZK5tSOGV9mP95fFxybhSBv0enzkON22DRL3yw2+jJTSs/HZ8vYLtifKLr5zwVz49"
    "w8gZ+kY9CNfb+zAlGMdLJXgnuxuvvophv4+tSh49+CzLq6sMe1ljaC9op612xgVl6jUXVdVI0Ppp2j1mHcGEa4qB6akVbUz0"
    "pVXzOcf3vtnSO1oxqrRxtfPvZztt+d5jkDslC0btOoWp2mwTdANds4kU5PNx//p5tzxseUG8CB64g7QSc7zttk868w1tNWyi"
    "8zQROD6q2Dlw9I0PQJz+J+FjijKxju9/xYTvv2WV/3DHmF9+S8FcpuRO+em7RlxqCtZGjpkMfvRux397HHbOZiDJBsPvcH36"
    "XDCR0ExKScNARc1lusgLosE+mWJpg3rDBnmZ00jjNUU7NLSJRgxrx4RIpxxgdEOJ1SxQIenh9KRkKXfMDgecKOChNUgRKqc4"
    "F3k2qF/QjMDiBG5MHf/9NQU9g4+xl66TXb2w1mbnlbUszMxy1YEDjPOcUVHy2MGDpCFSqXOVd6rpbvOu9Z1oKX/nHLdcfRVf"
    "/yVvZf+unZRV1eaxddQZ0xK5KDS0UaRI46S3tO74mldZ7txpmTxdkaTE0+5Y57nyY2Phj07AIBEqnXr6Gq+zepbG9Fb5+wUD"
    "wPoF+G7F/WqJOLxp3q/xhKA7htwqIvyFnYpyYlTRxzKbKAbn/0mrgjARD2xQLhpYyIWVEXzN5Tn/8w2r/OJd67x5d8VKLizM"
    "CO98TPhX98C2mQyTpG3nXbqqiZgG0E3sx9umY8uB1s24Ohm5Hgbo93oszM2xa+cOhsFft+UMtXsEdfOaRDo1l05ln3Ujexru"
    "XWC9rFjMK2ZmhwxTw0OrymJRgzCobY2HnFOs9Qva8VXl9VnJL9069kGp6rnQxr0t0jiL+Or36ksvIUtS0iTlyUPPsbSyTJqY"
    "xmmtawuhG6YbRZTppaVWltxwxRVcvn8/d7ziJs8na4eAnXpntIkIgo1eDKnApITLt1n+0RuV4mEbFavSAr96/4zffQ4OjpTM"
    "1E23TbciZ6FQNpn++0K5rj+HWJR+7kHtQsnGLmD1G20Om0pXWwmSbIDsKW+IANCZEU7nlr7N2dPrsVZAFjSdpq5ppO1IDxL4"
    "0U9nXNRXXrWrYmXJ8qo5ePU8rOeGhTnDZ47D3/yQj1jP0izKOJvmE6MhtRDTXjfGame2xv9WwJiEJMsYpim9LGPQ65GlPbIs"
    "I01TEtM6fSHCM4cPc3r5dBO4eTYutO7y65S8pDuG23Ug0Gj7nleOY+s523bOoL2M9SLnM6uGPT0lE/VV77TdZRg8OLZs+ZJ5"
    "yy++wvI375+hFKFnCByoNlI56yw7ti1w3WWXUxQFVpVHn3ySLFI/xFdz109dN2hk4wEQYwyTIufg0SPs3r6dndu2s31+vhlM"
    "aaRi8ZkUyYUlTh+RNjBLLPzbr3TsO16ydsqRDLrj1RqKgNVc+NVnlV4CpWrDnSveJ9jRHUVu3PUk3vt94YXTfz7I2v5iUBB6"
    "PgTdMmU3uXl9HFdxccOt2cpGfHFqYKWEclJw2aAiMUJPfEWSiB9PFlWSUA0OEji4nvL296f8+qPCQiYUlXB6DH1RDq/AN71f"
    "WXMZc/2en0Bjykw7irn3MfWOylZhKMIDTl3N7t21i8svPsC1l1/BDVddzU1XXcMNV17FVZdexkV79rFz+zZmhoOmIefUD284"
    "a9m5bZv/nnPdwz9lsVtnkHV21A0FoTFvERWEXZrCOsfRtQmVVSTLKIGnxsqnl7wW2OLHk52rXebCIgMkCRxehbfNV/yP20cM"
    "jGPkhJ7p7mKMlxZQWsvMYMBnH3uMk4unSJMkqt5pqSjduEEXYmVLd6kxCM8ePU5R5CSq7Nq+jcraqVir9gxzsXVmR+6mJEY5"
    "vab8ky+pePMuZf0JR9oDcd3mWWX9ov7Ow/DgOgwTwWnrN+ym9OdtUzFeLImex1nL5RfGzf4F4TP+XKogVENgQKcQOZ+V9nSD"
    "RTrbzyYrTqYnouLNtAfk0sHx3HHFbMUnTYpzDiveTEbrFxL+nFVlWyasVSnf+WHl3lMVP3SbYzjjGE/g2/9YeWwtZc98r3Uf"
    "042TTPXft86xMDfL/Mws/Swjq/+lKcYkTb/FG/T4UWRbB1qqaywoJaYHFO89EBHAEg+QiGwyWsWGYylTzR+Z2g5r0LC6AOAr"
    "kxKnSr8/YHVljWEKD6wqezO4bptgnQdjF6GqOMWFxe7IivDGBctvvnbC37p3wOPrhh2ZUrgwACIwHo/54Cc+xp4dO3nm6FHS"
    "YKfJlPo1TsnYbA81fUY4p/TSlJNLS5xcWmL3tm0c2LOHRw8+081ki3dVEonxal00fuz8xCr8ndcpf+sVltGnSpJ++E3X/p5z"
    "QoJyeiz80jN+UrKKK1w2GUPWVg9XZ9R12PnzdnVtqExV/5wC8pYM7UXdNgHfKRpMYqQwEgFzRMMFKuL4xPHKXZY+lkqUEiGV"
    "AA5R9osLlc8wMVw01+M/PCw8sFTw9isTfu0J5QMnEvbM94IvMB2Nad1AI5j5VFXFRXv2cM3ll/k4cmupbJvKoeqw1vnk5Ej+"
    "pKo4261q2626T9lN05TTq6uhSWba1N6aWNkwIRZVeTI9DdeldDSWajlFjQ/cXK+USelIsx5lSBPBKB9fgvmecGAoWFV/PA0N"
    "P11Zz/mmBk6sKDfMlfzOq5W/+0CPPzqZsqvvG3kWSJOE8XjMk6sHSdLUh2s2ei7aQYzoZGjsfdT7GG9Uy7QNv7wsOXTiOHt2"
    "7GDfzh1sn59jeXWVLEm6mXDNqHPrSW0EeimcWhW+7VbHv369ZXRPCVbR1Fe/RAGnpYNtPeEXn4JHR8pCTyg6Jv6t3rg7pLLJ"
    "oiL8OZxR+wKnIC6w5ONzsiJ2QEenc1liTi6+sIKfQbTdjH0jegLPTeCiGcv2xJLiSCV8xNMQtSIiQQNAKYkIl81l/MmJId/5"
    "ZxnvP5axd67n0xekxnwNfzv8qwHCOdI05ZJ9+8ApRVlSFGVQMGizxXURd6vqmmpPREiNITWJr5SBqrKMJzkr62scOnqUoyeP"
    "B/7ZdaRrkSNwk8I7vaxpZL3Y1GRTuTjT7lyTyrJWWqokoWf8MS9VGFnhY4vKyPoq1m5gNvwAinNKliinRzA3qfhft034/msr"
    "1kooFK9SCWPTvV6vG0mlMeWk3Uh4Wp24YRPpc7R2J8bw3LGTTPKcNDFctn9fM749vWuIByKN8a9taVX423cJP/mllslnctxY"
    "PbdfB4KEhcI5YSaBx1aFn38WZlKodNq9baPfr4bO3QZ5mm7aJnm5m2j6hYhlX1AVcKPf/3ywHJ2mFmrbyc40cau7jfW/7Uc/"
    "n//cWOj3lP2DipW1hJ74rbI2dpLanvyhsqtHRPfOpOwaGirnwUW7ATnT13lTGRvxsekaxsViqkTxoCnGDyLXHsFVVZGXJVVV"
    "UZYleVmQFwVFWVCWFdbWHsJKUnsUi3Tpg1gB0bAR0hjudHmHzULnavRswYBg2elUmZBwsBR2pzB2MDDCeqV89KTyxt2+waat"
    "wa2v6EUw6v0QUsFPii05/u3lE96wLeMHH+nx5HrCjkyxOG92FMq+5rjGc8NslEDHjcR6xLehZMLrTo1wanmFk6eXuXz/bob9"
    "ATLNckUCYhHIjFJaQ14p//Jthu+9rWR8twdfk4GG2HltXNT8+5Go8G8fhZOlMptC1dieSkMn6CYihzPRKlCrkz93Y8iqm9hS"
    "bFEQL50PkmaU4fwC7wvtgtbbZunQDa0Zz4ahgubi2SRaMjj2pAInJ74Zd/mM46mRIUGaQMVU2i6zamvIYgKA2cDEmSinzW0K"
    "xNom+woURcGppSUO7N2LtZWPAQIq5027i6KkqEryomRS5IwnOXmeU1UlNhita8ffAqhVENqdvdApLnhKgjG1lmnkhxsmD3Xa"
    "mjE2uvdd/cR47wqnFZ8aKbPGcONAKXHMinBkAh89BW/eix/lDpxw7DHq6ih248H46CnLF88ov3+H8pPPZPzKUwm5g/nU+wfb"
    "MwalaQN4Ml28SutuV7/WOGPQ2YqPP3A/Tx7ewZETJz3PHMC2GXUP6caJwNIYDsxafvyvCG+7qGD9I2O0AtNreXJT0xbqaZiF"
    "vuEXn4I/OOHY3gtTgLTHO0YxnaIf6sXcacs/Nz4Umzanz+81+EIq1i8E857PawDWKcrvRW1Nomnhl/x4Uzyvhu61BhAgigif"
    "8tNplRAikXQNEgOrpXJkLFyzzfGxUw4nhkrwjbipP15Lg9okXG9jWV+YNlS3rvUHaiVEkdogNQlPPPsMq+trDAdDyqrywwWT"
    "CXlRUtkqhHe6TvVcDwc0OtWIG667NnoGnlyngLerb40MZySmHjqle5fnaQxpvH8tCMu5X5I+vK7sSeCqHkycMiNwZAx3L8Ib"
    "dvvgSuv8sYrlqxqiHcR4mufUyDEsC37iCstX7zX8+8cyPnQiIRFhLvVVt1UiD18NTnkaOYfUfPC0/aR0IuRFfPrI6mjE6dVV"
    "n15tTGfpMXj1zKjwpkNfc73j37wJLp0UrH6s9B6/SXRow05JAi++0IN7F5WffBLms3ZMW6MRY93A+kiUXhK7uk0XxC99FC6m"
    "FvU8UI2f78279PwsOLEMUlXkRaoN9MUlmrwkYFV9CpEr4Syzo9GWubsb2xgr3jFIk02wo2ksaUjJ9dv7x1fgqy+FbYljrEop"
    "gk28CFit3yY7hERd0GlK5J5Go+E1zVaQFoinfW6ji/7QsWOImDaIMzyk1/QKoU6M3NhCPe6kTX6I5WOywfShOQZOp1zB4pwd"
    "mUrriLfbkfeidCR9tVGRX9gqhWPrE8DrWf9wVfjGbbArgYmBhQQOj30lfMcOITUeQJNN3nYXRscTgcIqx09V3DGE//2qivcu"
    "9/npJxLuPmkQhNnUKyksQerW7Aime4zR8Y1oFokcegQCv24aJYWRdoczqqDM4db9wvfd6fjL+yqqZytWTzlMFpQ3bnqd8hl5"
    "A6McHQnf/yDkqt4GtTY6ks3nY84w0Ec3q1k29qbPBTNUn3rZgfUlALJuFLPr5wMAf07pichnTF/M8ivCSDdZSDY74aBNDBbZ"
    "GODYWBGGSrGpfnR6b6ZxDBv9RHliSdhxtbJv4DiaG4oEnPVIowrOtgL5YBCJDXFIhu4QSA3Mjs4MWUfIX9e1vTRth6ijsWNt"
    "EimiKjVu1MSc5vQ0YOQVsNEBoi3Nm3jMaHs7HccUbeijxQ7a7D3/cb6fsVZUHFoeQQDOZae8cwW+aRvsTcQrGRCeXldyC2/a"
    "7X2DrWstFl0Y2hDTtUYXgeUxpBPH18xO+LLbDH+0lPKOZxM+fCplsRD6iR/lNdJy9BpeYHveyIY2gkpNRUgU+OrpJ2O8hnmt"
    "8E28m3crf+0mx9uvUeaWC9Ye8NFCSc9TKLJJSIWqH7gonPD9D8FTE2U2lcYFrqNiaLWH6GY4o9LxAtHmXJLpN+h5AViE0Uvc"
    "jOoXukdw+vkDpi+PCc/UJhhg+QW8593qLvZn5SznX1MKB5/dukINF10/UZ5b81vffX3H6UKZMQZ13kjGiqBxOdtJIfC1sIlG"
    "jZ1KpHpo88YkSK8kbkJBF3yjraROc5qd+p0uKDdIGyWGxZHsHaOeGLw3csD11amR/SRTvG98aGezjD0zfQ6vjDk1zv2IbdgB"
    "LFr4rRX4jh2+Ahw76BnhyET54Al4wy5lewqFbTPgwuBZx1hIjPcURpTFNUjXLV896/iKVxoezCt+75jwvmMZj68alkohET/M"
    "kYmSmBq7uinDEh+v2mMjOMtVThlZv5TumVG+/CrHN9wAb9pRMVwuGT1qWc3BpIQpRu1E3mtEHaSipCr8w4fhI8vKtgxy1zbO"
    "6sZb5/0U6YSmTv9z3VIi4nFe0CW83KEbXqYG2udToy49f6/pAoKnXriwVSM85JDX6zktpL75EgvVp3bOnQNiNqmQmwSNMKRh"
    "UAaJcGIC60a4bB6eWFVmjeISf6JbIiUEGiQS7UUdn1L1GHOzOKhrDp2JPFxNdIFJN3Fs072anDWWcqN1osaXVajUNfKal012"
    "cI3vxFRl3IA3Xfc5X00a9s/1mckSPvncckc8Ub8Hxyr4H0vKt+8QdqZQqI+vXyzggyeEO3YoBwaQ21ZZ4amJUJ2GLbyaFvwd"
    "cHJNkTXLdX3LDx4Qvu/yikfzlI8spXzkpPDIsnBiIqyWPl2C8HxM9HpcKJNdOB6JeFnYJXPCq/Y63nxAef3uiquGCssV6486"
    "lktIUlpXs4Zz6lqjWgeZCEbh/3gU3ntK2RHAVyK/t82oBTYZX998/x2HmL6Qnadg0IcuKGZccBz/HADwS21kxdXu+XisszXd"
    "zg2A5Yg710PZxPDQAnGkjevM6gf9hjEtIdzRjgZAlBAbvlYoB8uES3fDzBFHYRylCpUT32GuL1oRXzqH/bLPZxPvARDK8Trr"
    "LPYlbvPlonNnEzq2OwSxsfqtD/QU7kdeGBsj1KdrpdgWUzcL/AlVvmled3TcwnE04b2Y66fsnxvw1OlVjq2Nu0bwEQgfLuEX"
    "T8G374QDPW/C3jewVikfOAGvWoAbF1ov43rSq6mEJYBwqKybxqooa7mwlis9U3HLwHH77oLvPWA4heFwLjy2aji4JhzJldXS"
    "a5ML5znrnnEs9GD7UNg3FC6fh6uGFZcNlF3GwthRnlBWRn6znaSQZrUDXbsfadpfoYqvVBimPnr+Bx6DPzitHfP5jul99F5q"
    "9N5Ix3Z0IxBvAGURXkj7x4gceaG4cb6batGskp6vx/r8pSBeQCV7PimJswVzGnX3qRrLOQ2lmAC0LmzR2sp0uknftJs0hDfS"
    "NXeZ9hmwDh5dgldfC3v6cKpScoHKTNnpNkDpQAxq2orSRitkUwnTzmS5MGkmutl2sm1yNRe3ENKIuxpdqcMoGwme0Ok5aZyP"
    "241oF5WGs45NbLoTglE9HEmvJGouJsYw10+5Ytssh5fX+czhk52FhimQMMApq/ziKeHbdgo39pRR0P0K8LGTyrGJ8Lo9wmyi"
    "npII1WrNpU8RUE01XC+kFlgdO3QEqThmE7g5g1cOBJkTf7UZQU14r/CA6ocl1H+zBLvuKE7DShWoFCM+2060q8/VuCMcTSoC"
    "c6lyfCz8wMPKh1eVHSkUTqYikDYep66ULooe6sjT6kWfZlsjwYRJ5Jxmu0RVrcHdd6Zq9XzSBC/osV5m1cSfTy+IMG8psqGQ"
    "2wDoM6l7Ji/NIrDn+agUH9sjbYMrCO+1idJsgUqlHUJoJVZTvcJIzpYYePSUMrgtYf/QMVoXD76dlF5PHKsLTZ0gSEN88GS3"
    "QpUWkMNzMw3URodFZIPOlqh61k2Apys10zagkynPBjZRiEhMN3QXlw7LLF1qwkS/myYJu2cHXDQ34MTaiHuPnKBSPcOGul1k"
    "DLDmlF86BV+3TXj9UClCs6yXwDMjZeUI3L5DuHJWGxMfMxU1NT0lFlfdBh8ECv6x80mtjNBoTkOaxdGLdNvBDBOoBCOCpJ4G"
    "kY7I7QyIKVA5D9bziXLfacOPPAUPjZVdmZBrvBOZWjDrL1xUDeuG6i4qFRsizR+KGnjPrQKuT5PFmdQ9cy4g6DttuuUF8WJp"
    "iBdazb6cDblE7RqaPi1G9qjq83PZ0qBm8DholQAqnNnyR9iwBY/3cv1EeeKksoZy8QIcm4TJNvEyNF8uAc5PLGGCtWAjaWvB"
    "ysZXTUMbO9/hR7whTV3xqsIGL2DpNNrqbW0jpt7YOYPNIHx6cko3NipbWkHbbeyGjYoHpF6aMNPL2D7o0zPw8PFFDp5eOWMQ"
    "esfGINJGV6r8xpJyqBC+Zt7HsVcImYHVCv7kuPLsLLxqF+zIoHTqG5vSfTyizUhzapjuXlTwjmu1YY4jcn8zUxOT9eN2ZrK1"
    "GWaJE5Elsrlz4TkME2VSwTueE/7ncWXRwbbUp1yYkCRd706MgmXKXLlLELXFRIT103p3JdaHm3MhglVERJ0+nahdU/n8bLy9"
    "4Pu/yMr5z7sZzxQLuREeRXBG3MNK8trnI9ZFDGKSVmqGBtlSJMmJdnmuM53aTrNpfPKGz3upcGJVObjsuHwfHDwBrgdaxGGM"
    "waPBxE0hP4hRGf/HDbrpK69lTi4aofVKgW717rG1TcCoTbtbdUJnrKJtmcXTJ53yVTpVF9o1JW+eX5SinBghNQm9xJAlQmZM"
    "+NxQVpYjKyscW12nsC5ifKQDZNNdkniooB6S+NhIea4UvmG7cO0A1m0wQAIeW1MOT4Sbtgk3LMAwCR7BgRiWWI4hRPH12o5X"
    "B7SL0587afBRZRkrGBqgg6nxjq6hff2SMuN1yA+cFn7tOfjUxHtADI2Qu6A1b+gfPBDXz3HDytW+u8qUGiJMZbqIFgJBTNJU"
    "wOfavDLiHq7tmTfsXi9As+vz9Zacpd8kz1MIypkKoHgQY4NCS7pft5r1MGMV/VzqVPPQwYq/13D+4feixnjbuuncr56aleZx"
    "6scsVRJH8lWbFnLP0wCtZV11RRI/GRO+jmOIjLRDBEkweDECPaNMSmHnjOEt18PSMW8C42pOdnrbH16Y6ZDX2oBtW6VJ109A"
    "2l53N9G44+E2ZSDfVtfNRStxm8/rVX0RVCdoRG9YfFjFN9DSJKGXpgyyjGEvY6bfY6bXZ7aXMdvrMcwSesZ7DE/KiqXJhCPL"
    "azy3vMLyxBuiyzkEMMgmMwJKO8yx7ODTY78AXNETegKFU4zxTbIjY3hu7Md1d2Qwk0kzVNKetZEGVqQZ0ImPZIM09Rs23QDV"
    "6DhN0THdzqaEqlfoGWEmhedGwm88Db96FA6Fxq838g+x8huyRqQF1+nv1RH0gWbT6Um55vgZEIOE8XNJkuhifr5NpJCJ/ZmB"
    "0YNnqzxfQFWpL7wyOzdK40JL1r4gK+CXQoFsppSYTblnsXDrIjL3fDyw/4kJ7tbBqKaOZJ8aVHD1qHKH791MzqNYFfoZfOBh"
    "x7fcIVx1KYyfUawJvhDaCvQTgdRC6pRclImtgdE3uMT4qrwK3hFVQCpxftspQTXhQn1Vx8M7bdN044vNW1hKxAVKp9DVKaF+"
    "gzNiSBNDliSkIa4+Nb7CrRt5Npicl2VJXlWUlaV0ltJarHNsplCRM/CUZzhXuhuC7kQ2Br/QvWvJcc9I+KptwnWZj7MvUDIj"
    "rJbwyUV4fAWumYcr54WFzD+PSv17V0/liUp00tUDX10jdGm43y6n6yKPDw30kMS8ezjmvdSf/Mcm8IkTwp+chOOA9GCgMHF1"
    "ZFaYtgx/zmkX2HWTPXRcWshUNlzjJQJtVeGbIxtXvDMDpXHOrc32uOdsCoeXiwL4guSAL3QHbbpZFhvyxNWzauTc8gJd0mpQ"
    "dkqSilszkn0a4c3PxwOLmKZxgnGoM03nOR5RqCfUXNzfCB11U2/xtO0kO/Xb3ENLyrsfFL79jpSlpRK7qqgzoULylpSpMWSi"
    "pA4S28qQEoVUIXFQ0pp0G/Ux7db4ZF8bXLFawJVofLk17XEbqqbu3tc0I8uQmKQF2lDlmlC5WadYaymqglFVUVhHUfkUjspZ"
    "ziYDlLN8Q87COemZyiTdeL+6Tn2mUP7LCeX2ofDF88Ilmf95VXt2WPj0ovLIsnDxDFy5AHuHwiANAZfhfayryGbxVem4iTXD"
    "ZtqlyevqUaM8+HqR6CVCYpTlEh5bgkeX/XN5rBJmhzCfCRPrDYJSQwgjDebrWjeNlY0GvzE91k5QxqPGNbWmeO2dNNV/aLyZ"
    "c6t8a/5XkE+nlGvO221ULwZs6ym4Dd4RZzPi+TwE6c9/N7S62j03CVvdH5IXiPeaiPtDi3nz822d/FSUac4CIyl10Jiq8ydv"
    "LHQInKeohC2fRnlbXdMU62B2oLzrbscXv6rHFTc5Jvd4k/RUIQNWRcickopgqnbPaBLfLKpUSPFjvavamwAAMPNJREFUpglC"
    "ETSzibbbSqs+XcMGaZoLDSoXtp42Al/UV/FJIqQmDRWtIRHxW09prSArpxRVxXpZUtTVrLVUIU3jbCArm4CinmHllA1tw43f"
    "M2fZl54pb7n+3U+Plfsn8JpZePOscGnq37UyUCsjB4+vwVPryvYe7B8aLpqB3X0Ypn6HUkv5rItKO6kXYe1UlY26IiS9JuLz"
    "ApPwvqyW8My68OxIeGJNeWhNeWwCWV+4ZLt/rXnl/24WFlAr7SJvIk/qOMqiDa7WblUcGsyxQNZFDKKr33tjguxMXtAURiLu"
    "D+VFjBScs++vTol1tirgs1e4L1cXdDMtsIhYQGZM9eHlKhuJMDwbDdEAg4T6MvKdVK2dyurtnoaJMw9yUm/1w/aynnKLt4hZ"
    "IpweKT/9OwX/93f2uHJcwgOWrO+roH7pL8jEti5oBk9HFKGcSEVJxGCcT4CwDafnnbuqUCHXPrqhsCERITX+Xy8xZMbzjInx"
    "HW4btreTyjEuK0ZlxbisKKylrKyPgT8DuCYxd9Bc6Mom9PSGj5tdRWYT4Ny0KRFzrcQTipsAffjC4M18ProGn1xXbpsR7pwx"
    "XJkpQ+P5YCd+ATtVwKlceXgZZhLvNra7r+zse5piaKCfCGnSmi/pVBlf87SExXGtgqUcjk/g0AiOjpSVyo9VP5nDJBOu2Ql7"
    "+j4yaVSJf2z1IJwEw/626o3Rtu0Mu5jfjUQXGs7lOheu4bSldbKOpWcvoPkmzuloPq0+HAoae6E1wC8Ymz5fAPjlkoK9YNA8"
    "Z+Jc2SAI2wT8vcpLk2HCiVWrH0TMV6qqPWODsjNqFaQ3uM4osJMWUF3UBRc852HDr9mI5zPhgi4t9DLho09Y/sP/LvnHXydc"
    "nxmeedhxMhd6qdcMJ6WvlFLju+C5834GFUqukDklsZ7fLJ3nKasw4ZUlsJB4r4JhoswkMEwNvUQoHYwqx1rlWKv8hN5y6Vgt"
    "KkalY1I5KqeN1M1EO8/MdH2Rm2j6M2TA6ZQ7nG5W/2p3Sq+RR9UiBGm5cY2jlzahG85EW3Tio+JemXjlwyfWlU+sK5f34NUz"
    "ws0DYafAMGBPGWiKZQtL68rT68FJLYyZz6Uwl3mZW22wE4N+aWFshXUL40rDR38yjRw8VcCjhWJTeOV2eOU2TwMsV/6Z98Lj"
    "WUfj4JZou8ieDWHaphuNgZALx9hHYEnk+xB14CPVwzleoE5EEsF9cJjoicqpEaE6FxBs40dfHIZ87lnVMz+H9HMNpud7HHmT"
    "x+6cI5sOaYRb37jfmDjzl3heBUgsyzLdRNiociBUnJtVZrYedw3GMS6YZScClRMGA+F9n6lYWzf8o2/OuO4iZccDFYePQlL5"
    "yHFJhEy8reDIwkSU0vpKNkGZNX5LPJ8IcxkMM8+JGKBSYWSVtRKWCseJMRyewOLEsVQoE6u+0osUFbWio590spY37As1Kj9b"
    "0r7N/6XJfTORNGs6JziSL2jX21M1cpub0nXFraXaJ0OErsl7PFyicU7FxmZdEo2jHCyEg4XyblEu7QnX9+GaPuxJYT7xgEzi"
    "pxpL9ZXyqg0TbRMvWbTRYpQYSEVIwadHi1CpsqxwvIIncuHxCWR9eP0uuGM7LKS+Gh45nxuYhUHERFqqIdIKtkZLNT9NBLjR"
    "zkgbAA5R9CHCqAFfiSiH8Pm50b7taa+KGxj3G2fmdV/eMM4zPfbLCdryPD88SzPqhcnQOp9vIkWTRjTVysMi2uxMUjQ5Ryma"
    "SBAHIO33268RVUkSgx4ver+GyE2hGWeed8+i8RkUcr/VIeowzmHwCQxGhCSkGKT1dj/wfakoPQM9aKqkTLywvszhip3Ct35Z"
    "xh1XQ3+knD6kPHfMcXrNC+8rJZi9CAMD8wNhkAl9dRiF5RJOFMKTI3hkxU98HZvAYq6MKi+7qlydS+YPiokOaFMldRzUfPWu"
    "Z+FUu59LK0FBz8LBSmeaUM5wNcRBoZ0Gm8RGQN2Gk9KNDTrjnnM6vFm6NEkVQKq+bUtgfyYcyGBfKuwwMGuUvsDAEDhhbbb2"
    "Dt8UrfB00KL1gHvKwtEKnsmVErhsKLxtr/C6nUpfhNOFkjsPnqXzPH9ulVyFwikT670eCvUfx07JnVBEO6FSPU3V/HNCRQge"
    "DQuEq2mrmqoQQSRBTOKbcBKD7zkhsBPfQHlwb6/4ZusQEa0TtNQFlaWG+XbXqi61/r7Gh3BjEy76Xi1nV40jitrvt026DT4Q"
    "m/hCdGVxeqZT/Kx888tVAZ9XR7Tpinl6iCKunKd8gV/s3xBAU9F3VMgPnxPZH2+VRXyjDbxHQ9zIcqCmrbpsXQ4E96oKRZx0"
    "7A8xYCwM+nB4VfmPv15yYK9wxw2G11wGF18HVxSQqd9uVgWsjpWVMRwbwSdPOR5egifX4fDIp26slv6iS41v1iQCC2loDE0F"
    "Xbr4jO0YtUg7rBHzh3SZGaWlHjoj2mcA33Y73PUS3mQX3XDw04/RAHbNQxhPJrQ+xl1RsE79IY34DolsNDsDFPiF0zQqAWHN"
    "KY9MlEcm7aMOwoI6SIRMus54TiFXn9ThEIogGQSYTYXbdxjevAtu2+455NOFsmLbnYhTwVInccTHmMDzi19QIzDVqAnr6u87"
    "34ytv64bsR3NcFfgPsXgvaDLTVLRd0z/or4oDW+3Wp4Gv+lK+gJUtOft8eQc7iDnWAFHShqRzR7jnIcx6i82DF6Ima6MN6uC"
    "693Y81XA3YEMSUQQ5zQ7WfbeKUYuV+UcquCuX0M9l6rOgrW+EedhIDS6/Odp4G/TYEmZhsq3B6TGby37BnriucPMQFkotoJt"
    "A2H3LGwbwkLf/2xUwPII1gsPsuOw/c1DpWMSD1ilqzWp2l6c1BcjnZHZVlqlU3rQ9iSIh0TqCo9IytY0dOgCNo2PRgu8brpi"
    "7oB66wijWv9t3TydN/ba0LbpFzf+NmqxJeoeTD+PbhV9pq2fTIGhRjaTGvS4SZTooUEilgjs7Sl37RLeutdwUc9TQCPrK10b"
    "dihlAO7CCYVzlNZXvrnzkfK5g9z6Rmke/avpkDLslOrHqoNcK7xszTeFo8U40A212Y6YZIqGO1fuF1GnB3dnxdcbI2Woam28"
    "vp9jBezOVv024Kz+IpyuiqfB+/kqYN1Q5Z45//nF0hkXhAN+SbFEz7fjPwe7yTPZUkba+E1+X52qpKmRMjP8gq+Cz21apuGE"
    "1XPCiiK1U7YGCVZIC26cpKLkiQSfZqBB0eNc8B1Wr92tQrWSpsKg76uckxPh1LiOsGkn7FKBfirMG9gfwLRumjnBm7uHrebY"
    "+pSEeutZRmbpdfVUherMRaddrSGuz+oOt6ixBkgivlGaKyXmjWsD8nhc28VRGrQKk/pvdyrrGOQiYI4nxzoALdHYNdPm8rLB"
    "UzzWQUu3c7iR/ogc5Ux0kklENwlCqR5Q5zPhhnm4Y7ty47ywqyeUznE69yPEXoOsVNYDaE0vlE4DCBPoh/Znudafh7+jEoBX"
    "m/Oofr9tkBzGk28uDOmodHW+8bDFC7+0RTKjv5AaKa2f4rFnYfQ2VUWcCxccA+2FwLTPiQzt80IN8SIbdVHDjVgffJZGnLOK"
    "WUiL9y6W/W8TkRvDanoOHnvT3mGNjQyIa1Iq6mRjU1MT4iVNCWG4Tlr+zYZJq8pAFTrbmQqZ+Hj1pCkkxUs21GtVy6qutH3l"
    "mABG6vRkQ2pgJoNeXxoTn0JhHLrw1rWNGque86wvVBsqXkvLFzZb10ZL3ErcutvbqH5U12yNNeq8SwBxN+WVoFOWiDEtUi8O"
    "rgbWTfPvum51SN1g1PZxw5le+wDXi2Bs9YjZeNLolJqirnCNCRVD8LpIRRgksL+nXD8HN88LB4b+Na9XcHAtePnWCyaCVaGw"
    "nvutAtCWqpTOK1ZKaAA4jwHYaegNeKlaDb6Vdt83S/ve2DDSoxHlQK3zRV4M+Dbc70JWvNd6PsM9XwNuuvo9nw22zxf1w8uu"
    "gnix4H4hfYGnJ+tqIVImkg8S+5Njm/7SC+J7pG1MIbHdogkXc7tJbXSWQZjvDKiRoOH0F0OKn2yrGzaJ+IurZ/wFVjsxmNDY"
    "S4N4P5EWnFtZlTSspQKnC3/fgSi7B7B/KMynXjEwqmClhLGTptq1rtUP17REXUk1wOxaSqP+XlVvbZ02AK0SddxVm8577Sbn"
    "dDr2pq6yWx/iBlADkMaNwkjqGlXuusHvIBKuRLE8QTqjEWccVbexgdJ0/mitjTM1DIfdxkwiXDSAy4fKpUNlV6qeUlLlubFE"
    "gFgvcvWUYqhgQwVcuphCCCCsLbVQ0xAN+DqhpB3Qqd+vSmuQ93yxi3cxDddbez20Ot8Xs6lVRYaJ/clMJLfaFXFuFkP0cvsA"
    "f65lai8agF9aEnFXj9ttqEW+DS8AfPXMRpAv6PkYzwYk21L7yYlN/hCRLz/3KrhLjrdGK2HbLAYJVIRV1478hiaYs7QAKlCJ"
    "kuIlZZX4KteEKicLSoo6WSMRIVU/IVdXv407V53eUEcTBeUFKCsqHMuVR1eU7RnsGwr7h8IVczCb+e3npIKVAkZle3G3oBG2"
    "yk6bCbt6IKWqueVGZhdVXk1QpUTNIs93NscjagpZZYqL9VdvpW3AaP07cSPR0TXadBuuura6b3wupgNY2UhJiLZ+z/4tbnXI"
    "iREGRtieKhf1lYv6MJ/SePaeKKSJgzfNTkMbuqSmfeqU5SrScteLmqcZPLBWRFRDA9TSKB68BrzdtTQ0RD2NifGZg0TG6gTB"
    "8gtTO0xXvwbVP9yW2k86hzH+UJ9VgHLOO9sXAcJnNfp5SWnJL/535RzvdK6NuPMqRYMNBmPn3IjD+8eY6UZc+3hiNjbiECPi"
    "B4oM5E52ni6y3xRhO+318kJ4o25zrmkn+M8lRLz7Bp23tUjCtFQNotPSNRN/n/prDaAqpKY1Yomn9gxdhW3d/Kv5SmirpFSU"
    "hVTYP4TLF4TLZ31Kx0ziK9lxKaxVfligCgBRy5k0qDyaRk8N1rRb4Mp5iqVRPQQgr9Rnp1ltq143/Xm0bbFT9ERMnVR1RVk3"
    "DYL/ba1vbRNLtKFNGuVGpKF12rrL1Z4ITbBqiCTy74dXOwyNMmOEQdBnpyHVuqoXEa25YG0WLxfRJxKAsYoogtLVWvEQ2Blo"
    "hrJpoklzvyrwy2WIJaqiHcr0jsXWZ4MkYYU2TeX+UqreZuOhLO3olW/vG11UV9uC6AaBTeioufjrmIIIA5b6ohtwU/zyyyVB"
    "+7ynIF5sxX2ulXHT025r4+cdyAh/x6ojGRpdHCf644Wafxem415g6yFyj4qJjqZh1FpN1gBpnQdcS21207pZJUFTahpAbYG6"
    "/v0kJC/UPCSxJWbkl5sE4KgfqzZhqcOXFwvlWA6fPOU1ynuHwhUzcPUCXDajXDID85mnCAsH49JHvddd+KIKmtPafyKAQwMa"
    "oUnXcpH1tF4Lnu22vLVVdA0/GjfW6FTRdfPQaUsD+S5/q+gw0nLcdfOpaQNqOwFWRzt574vumRUDaBKULAawzrHkaFzSkuZt"
    "nx46aRUZzsXUTFStNlx77OPhS8m6OdoAtSqVk/A7Ehaz6eMcDWEoUYxQeE4m5ntf/OUqIknfuB8fGl20AXw3A6qzDWC8kAm4"
    "F2lj+Tm/ne8KeNMq+Fwr4LNJ0TpV8nkeyAi/05Guie+JJYmgx4v0hxzJ1551RPl5OQ664pZaFRFXxDVpJtqMlHay40SbIYkk"
    "VL0SPSGpM+fCfesX7BtCtGkIwaMiBmlD1xksCabjJpJd1RHmmcDOnnLJULhiG1y1IFw6q+wZKsOeQRyUJeSVB+axE3Lrm0mV"
    "0wYoawrBBvqiAWv1gwEu4pBrELFT3HOrrdUApkHlQbcBWNVTfdI2Lm1DYbQLpkSTeUZauV4RhhwmVsMARP3cgoNYnKMn2igm"
    "XFQtSDQk3yZSS2dCwEWNTEfrLxKDZ31sbMhlc/EARaAkrEoL3jDlCxw32fyQxdR+86U0XayIJAb7rr296v+y3hve6maSsnOX"
    "n73gAYwOx/wiJGgdOdpZqt+XWgG/LAA8Vf+9YACO6YYLBsBTNITUAQKKwSSDY+Pkv4uRa18QH3wWBkuas6fWfjm6p41GMfY1"
    "/6GdQM/66ySKJWrsUqY+NxvAnDa1IQB2ErvFNsbxdS5ZDfwtl+osgbKA2RR2D4T9c3DZrPfMvWRG2d2H+WAkZFzdzPMyqtIq"
    "eRWmumrNq3res+aX461zDTQ2BnGiJh8SqtJWsVFLvhoT9jpvLVAlRNN+E+d57jUL4xJGVhmVynrlJXtV5O3RVVVIo6qIU0OI"
    "ADD2wlTalJF6fCiu9pv9NnSkfDU418dCJeLPa4tRomPX/G5oCE4Zx7eWkrxYlcOmvK86fWzf0P51nJ2EJCSnXue5Of3wMkzA"
    "vVAAPlf64QsegJ+PBz5HAOZsIGwQsxkPXIOwkaZHJdNVsPoqmFWbXLdaJb8AzL0YPnhzbjhURHXeuba2ls2xUY3aToS49ghM"
    "RdtKNtzPdCwOQ1UnYHQ6kbl1Qqur4DiAshkciBIxGs45AukQg9YByjSM4c6msHMI+wawb1Y4MAN7h7CrD/M9mO/7FIpMWmDE"
    "ueAgZ7BWqaogpXLit+rhMrKI556da6ReGnG5lW1pj7oZNXF+KnAlNBbXKg+0K6Uf9V2rvJKgClV4bPbV0TNHjm4q0vDENQC2"
    "HrvSyu9C9y7eV7uGqqIZfombjzSSPhp+3al0PR2cBk8R6TQTXZ1c3OF128k2iX92HsA3fFybT+13zyf20eCDsqH6rQHYr6O6"
    "AZBrYHWoOxv4buB6X+wI8l8kAD5fjbhNvn9eqmCJGnf1c3CqaSriFqv0y3KX/PtQBQsvSR6nrUuYto06jdfq6P2WuDru9Orp"
    "ALTQehBDt+qtuc/u73o6gohHbuiOaIS2+/12qy5Tj9mYwjScdlvR1tVhKkJPlEHmLRtnM68SmO/74YT5VJkN8T89A1mYHKzp"
    "lCDgaCb4ctumeYytNyZar4T10uuaJ87rbNet/ziq/Bhw3RSrfZrrJ1gvQrX3hWuMzdvmIZEOWTvjzDUId92K3VTvvp3gm4oL"
    "0mgMfFo2F40/T/9OXek2p1Kc0bYZ+DZX6nkB36BgE9M39p/tTKv3VarGiFQNuLbg6C5I9eu/8bI34P58A/DLzQNPVcFGWrMe"
    "p5qmxrjjefL2UpP/M0zzGM6DRlk3yyFUGs1rHEsTnwMyfQY0TZ6odorz4aZCK6WJlG+9iiVohk0DznSAvAbX7sc2R7mZAgvb"
    "hzoZwzBlujFVmjSNKIhOjdYXIpGN/r5Ez0mDCsJFXX7Ey/aSkL/XfSxpZuFqhUEzhBAu307FKxEIaqtbjCVvsFEC13k7p4zY"
    "64Mf65V1WvcsbaPRRX5tbuqSU5l2kWvpBok/J3aRO1/yehxIkon94b19+5uVc8aIVI3ZTqh0Xy764Uz87+cjAKcvDTjOrgWO"
    "R5LPXbmwuZ73BUfbP99zaxK2G5WEnPk+YESqymlvb9++83gueyvM96hqiQ+qeGmd0GiUmWjV0UBEN/lcU+GZOp3qGIFK246O"
    "gDtUb9PVcvMbrm7etY0ocRrxyXRAuvN53MSSGJBbxUY3nrN9vHpwwSQt4HfEIx2Tn9hLQhtgEjRk4YUYn8gtTWuzmzBBUTq6"
    "9EAMnuGAOLrmQDEfG7+auBJ1UyPSOl3tqnQMgZpKOp6+a/6OtPxyczykNSGKq9dpqoHYmko699WXXu1O3yoRyVLcz+3t23dW"
    "TlMjUkxv/c+ofjjLfV6squGMf/NFBHE+3wjyS1VcXAgZ2rm7otV5QJuA6wsawqiHl6LxpNgTPBavSVRRbDoVd0avCDBCZVWT"
    "Pf3qZ4/l6R4n5q+cHzqiBd0OJTV1BDZKmGIgOKNPSOS/W4/dSrPUTfuS1dKtOAVOlCZsUugCspHpBGXp0B41Ry0xjx3pCSVS"
    "CLTDIhuTZzrJzrGBe41iQmfSsB1Vi9/gdmFxTJv5SCfzpjP+zMZx6PjkazXNbQW6mXmR0t0Td8JFpZsJ0ji6bUiciCvceOGQ"
    "6BySzjZ1ett5Hq9zFZHM4H5rT7/6WatqzGYm610E3HT67WzVb9xAi+/3UgB5uvp9Aa/5vN6+IHTAZ7KmnB4lPp9/L/6rTRXs"
    "TzgHyEWD6oeP59mJQuV7ggXaOTmnvQA4niZ5W/VEDMcdh8X4itfOmSYyvT5q937THHRkFjQdXkmngtaOXEU0hhGJGn1taSsS"
    "8U81CGtXSkf0sXPabwCSsEyEErKGf60HKAK/66Jqs1m8oiq1Y6Gp3UTozr40MjtvaIHYnyLmSUQ2WRZjD+PYKX5Dm7oDthID"
    "qnYXI9j86/NIM5yh4SYmE/25vf3qZ51/j10gYnUD93sBwOtsIZyfD0kY5w2Az7chz/OlY3RoiDONLZ97tlw7OXoGdzSd+umZ"
    "Xqu/qzpEjHWYff3y545NkhMlyQ+GnYo7nyC8ofaVsxH3rdcEEcCptIdJOo7l00sajZdFy0trZ2telx7dFIkWSGE6YFMbQI7T"
    "ojvx7DUGTdFscfW8YWslShzw24kcMlGpGVWYjhiAN16yTfU6VfU2p2BtyNNku0unlGv/pGwikpniYtnsjZTut0NFvyFtWKbe"
    "37PSWlwo8DUiQob9kX19+1uVq7NG1Z0N+Dbjfs9anZ4riJ4phLOTmKz6Uvna80GDvOwV8Pm0pjzbQrAZDVGrsGJgPxsNsRHL"
    "NlbBtY5fBFc6zfYN7G+dLGRtbOVfisj8ix/WOA818xS46IarXDb7ENLzpl04NqmQO1v5jY5j0+SB6vQz0FaGGnvHdSPgWjA9"
    "G5l1ppC3huWY4spD5dqB+SkArI3w64d1z9Oz1qjSbZ/vVLU69f5sklR4xhcpwqad7jOh0wWseOubFZFEVVcHxv3o7p59X+k0"
    "SURKIkp70+r3LMC3mftZ7Gr6QuiH82rmc4EsKF8UAJ+PTLczJROfCw98toSMl1Khn0szbiP++O1xIlJWTtPdvep9S6U8u1al"
    "/39759IqSVLF8ThZt2+39kzrDKgjyOBCERcOuHHn3o3fRxBXilt3rgU/gQjiY+Fidm4EB0EZFB/IiIpIq4zdcyuPi3pFRpxz"
    "4sQrH1UnYKDnVlZWVlTmL//5j/P4BgB8rp0v3MZPVuprwm9uo9ypZQGcLCZKgMGZpjF+oBrUViCoxRo0nNV5XcBDerFD/O2r"
    "dw/f/Ogj/M3DiMMZvqizGXIW37QKU7Ifcv3fnGNqoaZ3mT98dlGe4+MQn5Dh2YHaeGBvm8vTHROONhEiQAAK/KSPyzeBYPtg"
    "Mfn8mAcAODq8e7pz/3h6737y/oN7DWH4vLt0HxqcDRvbHfuj5QA7N/7gjQ+PX3864Ht7xN0A8ODDV1K/JYtvqYW2SZgZ6uC/"
    "tsldDMCTf7dNSw590GRM8MSPBCBjgv3EDK+i2rHqGuCIbrhz+PLZo/HtFyP8cY/wFgC84i5JTWDXso0NjfGkesG5fzzZ4bc/"
    "+eThewPiyz06GAD2JTvNVb9U9pvKfkBeIff2f2cHcArCNT3iOBXsA5g4DnVSxkVNnz4jXgxJqWDnjskAh6CA4dVH4+92MP70"
    "f/vh4w7gM8fvbyC2sSXwDgAAgPiz1+8/+Npr9+M7+/HQd3bw2/1lqN+oeWaBIkVGTWvthwoQVx/7YgDuZUOcXqCy4kKCCjZE"
    "ZDuEVdwA0irYeZlho8O7Jzv4z0cejT9/QHjnAeFNB/AJd1nbMRDbWCV4T3YDOPfrp7vxW288efj+/eD+e7Qczl2ktHLXB1tY"
    "9+HMMl3mGyenMcd+0Mb/zrEAtziAe9gQHmy1KtiFqcjHD/Lhr1LB55Kqh4DUAdENrzzCvzzd7X/0cg/v7RE+BQCvwznANWgn"
    "ZsPGvMNLLIQTeH//eMDvfuLJB9955RH+eTzUdnLgYB8XzEmoXx++NPCykiDU0Q8bsR+yL/xMALM2RC6AJRvivA1TG8KHeMoL"
    "DqukcTUiJCUcFPaBEd1uNxzSDPYj3v/9xd1XXqL76ojDF+DcNv1SktZgbGMu6B7V7rFl1fjOPbgffuzxw493A7w8nq9wbCOE"
    "2fBlaj5wXS849evBm6z9QNoSGCdozFX/IRfqzQDc2oYgAeypYKk4T44XfN7Hsf6MpkjP1DM+vufy/SIIH6JLYRjgUE4WnIO/"
    "v9x96f0H+MoDui8DwNPTLT6wKAzINloB91wS+XQZIuJ/78C9/aE7/PHH7ve/OLcHQDc4hyNcepxG8D2eqKMPPA2Ax0u7ovEC"
    "RV3hnRPccovv+JCOFXKy/GS2/9sNwGu3IQh1DKGXPIMKdu7Yjy78THfoNwfnMo/g4N8fuI//52H3pZej+/J+dG/BMDzzn7mC"
    "iwhqfjsbVw9a/9/eIrOXCjOOz3eD+9X94N5+5W7/i1cfub8dwejGU/b0IY59Ulf31JfNXQjcVf2ewcyUnmxZfL0lgHMtjd4A"
    "7m5DcCpYU6j9AnK+VCXlEWusiMPzXQzhc3W4Qzs3GIZLYvD/Rnj2rxfDWy9H98U9wmfRuU+jc69fFEuubWbj9sYlxv3Y0fmf"
    "4NwfdoDv3g/ulx99PP7qyYDPz2Adz4X29h58KPg6Vxj1IJWcPMOysPD6RP1uzH5YFMCkDaHpklGognt4wT6cJT+Yg/CxT+YO"
    "3SFbewfnwlbgnHMvxuHZ8xfw5oODzz6M+MbDAcrPEN2H0Lk3DTY2vOvlTwDufXDu+R3gu3cD/PXO4bvPHuOfHg/jcx8ce3Rw"
    "gDMcGtBOe58RnYZl39e3Ebp7v0r1GyhodfeLTQN4ThuCAK3LVcFTdVtpRQT+dArC7kJiUt2zTwDEHEX/DmOjw8RkJt26tuAS"
    "3IgtUrtyzr4/jJMNU2yRUWxsXzNeAQat3IOQsDR8/dcbwNflql9u8W1J+6Hk3NjNAOD2NoRiMS44HgiSjINQtWlYmndA03hi"
    "OUEjKrcKl44HSNRoiXp/A3HLms4nsNtl3mYx+pkKG+HCjXvRxTBOwJa62NkkAwa83OJT0MaHhK9kO+TANwQ5Nxuh+iWPXwIh"
    "0mq2oa/eZexaX3QpAHMQTiVlUCqYUJYurA/hM05ZIyJMUZ6o4MkXoiAcZeadCig6pOpkM9YMDURgQJz5LMP8RkiCufkz1NUR"
    "ODPbClkQScDloCspXkn1+pZDqCanqhSjzDNtrQf68T5d84H6e6h+Jdim1C97U6tMviiBf/NylDnV0cKD17UsoiukhZ9LFWs/"
    "tPKadMyIf7igXOWZnlS1NKZs5am62+lDzxBGD8JerzZEjKh8KlDulfiF8wkJcf7GpPkDpCeRByp2A1BejbZFmdpN+eT4h9EF"
    "zVoQMnhTqtd/XYSvosykxnrgvjuV1UYW8UlZMZ2eWnoU8ymuW9s1GqKNChaz4yIlCpdm3XFRHxdU7IlsE8K3oO0ISjVGWErY"
    "EsxzBS9KF8YewDZ1co8LLlWwXLYp6Awv7UKTD97w8T5qAaS0HUJ4c/CNoEqEnYWWBKGOMP00oFe/Le2HUqgvAuBaG8K3Bs7w"
    "Jbxgf/+xvwtMBbWpFaGCcOjTAt+CC4S2Fpw3rLIbhA2WBjI6h7ih+LmexyvuN2lBxNDlIMPYDaTqnT72I5vYQLUXUsCXtR7C"
    "7xb+vYf67WU/bEoBq1RwRkgaBVpfBQfHRS3IgSPUrK+aY8UbLcrlQzhTDatUsY64kkuBvQC9dhB3P77M8CVtFIS0sq9UvRPL"
    "wfdcWfgmFt1CNUtEPTj1whuhfkVfV1iQW9v516UlEeMDsxXApE4Z1EkZNtCZTO6pDRGxnd+2yGvMi35XGc4PhqBrx+l13ye+"
    "kC3oMRd0NvJ84dOZdJmvwA6m/OGk74saX1dEMPaMbsAbzCZJtl7PjILISKeNHslD8PqWgw9fnEA7YTtE4Bd938h6YBfeHJNO"
    "TMwL693nd77Iiv1dRAHPqYKpGFcpLthTy5xPDKEVwfnB4d9jxZvwhAOPJZ6nqRoOT4yw+3hSFRMqlj1pIQUMy3ZuJHwx12vO"
    "84NptUuB14ed/x5use1sD6Tgyyy6cb4vYT2IN5q05YLJzhhs1MQC0Q+rA3CVF3z5Q05YGgQ0ZRbfaiE8sSQE/zfdkA2AgigU"
    "uhDKE8sYXP00WHQBK0PSqKwtZNRxaDdE6pmwHMjXMuDL+b5E1ENe2Fki7rdV37fVesApAPf2gjNUMDD7cFo/OBfCgU1MQToJ"
    "Ybx0SccUiFMwFnzfJGDRik/0VUZKQGhqFSCTYpu0GzyI+pYDaUeUw1fyfem6Dinvm1G/Od5vKvOtp/1QDeBZbIh2KpiNimBC"
    "0yIIC+FpIoSdYyyJ4HW8FMdWq1eOuQogS2CmPDFTwxmeg3OFytclaxOQ0K0Bb6iQucW2EM5SuJmUahz6vlNVPK33UKJ+pZvb"
    "IjfZpQA8lwq+2LmiZ8xFRTjfD5Yg7HfKiCDs0xgIvgI9axKI3aE31+UCIlRxuOIMKV+X2CDjJEIlsG9Z8VYlAzB+JKbUoARd"
    "Cs5RnHDCcphsQy/oRQt2HHy5Wg9TSYtk1EZ8s8lTvzl1H3qr3+0AOFMFU1aE/zlU4XYfwrxNQUN4EvMAFJllNcyDmvGI9f4s"
    "0rytUsyXC8/JDRKvHbalcyAs+hTVgwi2yQYvp3opZXx6v1dYnYQvZS8E8BUUPKoW3pZWv6sAcKEN0U8FE1aEZzM4yQ8OPAWI"
    "HvHDWgxejQkv9Zm7hfBqOAPEniomYZxMZ5WVMrYEUg7UVwtaLyOs0Q1HVQci9VtK0M0Fr0r1MnZEwvMNvF0UXguOU5Xd11f9"
    "9rYfnOsUBxyeWE1SUYm44NO+TzG/4eSAi2N34fB/PjDhFB/s/BjfI4T91y61HNCBA/DjiicQPdeDOMYKh2oY/ef4uOjDeR/c"
    "8753nXkF3tH5NTISc458rC8qbp5ZALt5a6KwhGEKuBx0s8GbUr203+ty4UupYo3vq1l466F+EVdaDW0xFVxoRaT8YGpRzvsw"
    "4D1h/5OJtOXQW06qYUERKywHiO5BsTpNxQdTqtbc3bqnghz4Il1ZjF2Uk6CrBS+lekPLgYMv0dWChS+16Kb2fQvCztaufmcD"
    "cIkX3MqKYP3gMF04OEYNhCEKVJv6wqQlkQliH5oUjBP58JFd4RxdbYoCNAlwG2orhlNVwjaYeoJI1QTmvGEJvBrVy/m9JfCl"
    "OlloK7rVWg9rUr9NLQhtOUnihAP/ZANImIZMivLZYhDSlD1LAU52xDRF+AxeRC+lWbYjvL0751hLwh1LWp58hTDSLLAcjpUu"
    "gbIn/O1DmyL87ohI/S7sPHsnHvS887eyOLbyqJlSWZRVU1yeklO7DHgpr1dSvb7lEMxfE/gWpRsrrYc1qd+mCnhWFVxhRVCF"
    "fSQl7GIZGxRTj8v3iGp48jdgulXQCJykBwPzHvZ92ScRMgq6NZTW8F9HuGPyM9S/j5CQEKlXp2vDI4GXgicDXwKuSNSboHu4"
    "UfBNRT1I5Sa3on7XAuAqL7gGwmd/VvCLXbitaFdMUBxBXAIx9fgvRUREtRokIDMestajNPuhrQ2RnH9NRAQytYGVaje0Gjgf"
    "mLMcquHrHXsKvjnWQ2/1u2oAL62CcyFMZcrlQJhSu+H/gNCilM3WkFSx4NM6F6cyC/sR4ZwCi0G5ck5QlwVHKbKofKNSBUrg"
    "pbzchOqNLIcs+KYiHhLwVVkxHdRv63N+LQBubkVoIDzdObCvs1lxRKwwpYZlUPMg5hbFOBjTnqE6gaM0y41/tIeroWwz+0LK"
    "lqNjgbGwTRG/EJdQxmLUBL0NuYgmKtsS5Vty01mz+mUebtehgiUrgoKqZEVkKGGQPGMnWB2hWoZoP6DYhvpOQNxYHHtzohYo"
    "gYyxSJu7W20ltDp+qyqiYb0PLCzEaSwJhd3gOMshF76SMqZsCtZ6YOwIRbeL7LTjHk98uxUBuFoFl0I42N7fOIQw8UUFSyLY"
    "D2dLEDUeooU4X80m0pA7+b/G4kzR3N8HZmtEZEHXSaqXtyRkyyH6TOSLq9fCtwCU11GOshTAc1gRoh+ctiOoxAngfOHwsPlt"
    "Ev5wBFyp1Rvv97Lpx438X8NroznK8YGFRTgOuhTgQ1gq7Aa16o1tiRCsaduB+k41vq/WesCFakfseu24AsJlVkQDCENcgtJx"
    "MceU76tRw9wfOBj7JxSI4EyXsBTAkOv/XrfnW+4J1/vASkBwwM1Vu1rwUp4s5wdLlkMKvrkFecQu08o0+OKi+WsG8FxWRMoP"
    "LoWwFCFBLfhxalgHYlkV+xaFFsicbSDZF40KzST/g9VytW/ccGp+kVXEqGpPxISRiWq3ArxuEfgqLZmW1kPPpz5YEsBz+cEN"
    "IAya7VwiHpnbbrpP4OKL2bhjspUTMR/Bn20Rbi6wFy7CpbzghC0h+sOSLdECvJJ/WwXfBayHzQK4pQruAWFKPfeCsOgjuzgi"
    "IgFjEcji3CgBXQptG+kmnBofOAUYCbgcdLW2hLQI1hq+ic9qBd9iAPde89gtDeAtQJjzhcnwLgaTFLwkuyE1FXFJYH7zxOJQ"
    "ufdrOOY84eJHW+63IkChXpTT2xL54E1ZDluG7xwDZvqQblZELwjXqOG03QDS9uR7JHUszB/UWAsFxZWK3rMt1vYr3iIAISs7"
    "ToC3qhOFBN4q1dsZvluyHrYE4KQS1iYmsKUncyIkQhArgJ0CsQbG8Xt1yRU5TxeFv42NCu+3BBSppA2dF8xYFGKYGg3UHNWr"
    "AL4KvvF31ivfNQF4N9fJOKcV0QvCDFxRClcTvxfIIOZsCtmqUHP2WO0s23qw0XCuMNFBWZMhJ9kTck85zLImOPBqrIme8O1x"
    "Y5wr3n0355m5FQhrLYlADbPQZoAKjMkizU36pIHcEwlqAIO3viyHWFsbAjEHAgw8hAU4wapIxgdLxdEVqjdhObSCb2vfd85k"
    "o1kvH60/uDoIJ9RwZEtkgFu2GRLfraHv28q7vfZIiawIh4qLvM4PzoNuHkgxC9Rbg+9VA3htEC61JBS2hAjiEhhrgKwAbWlI"
    "4Ky//Qo8hM5F2ssTBnTdk7EgPtglagor7YYay+HG4LsIgBtYEfUQbqSGNeo2B8QSjDVATs2tErC24Nad7+WAljoEC+9XesI6"
    "8KZUcq3qbQ3fNVoPp7Fb4gxsoIK7QrgExAqYJxGnXYCT9tOgcpl5u/1Ub5UK4+yP/BhhjXLtB941wnepsVvqg5eCcK0lkWtL"
    "UEcaLtgpYQw5k8tf2OqwB4t4WMDSEBflGvnC3GO/FpjNVG/CcpgTvkud77slT8y5IDy3GpY+S1DF+UkPUDbpK3eorhDA+oW7"
    "BDAyYoVzOirrYLmk6r1G+C4O4DVDWAJnji2hVcXuFE9cCOMipaw5MY3BLayHXAsoa3+5XZVTnrFGLUvgzVG9twzfTQF4DRCW"
    "1HAOiBUWA6bUcWlEgXm7SzgQ7YCNOXWEUQfIfMWsDnNbNXzXMHZrOIieEKZAnPSFW4K4HsYqIGvmsai2gwF7bgXsNG2MOK9D"
    "sj1qoNsbvOT++YLqTeC7hnWO3VpO1LkhrFLDmSAWrQnFvti/pYBcaVu0BLaN+gtdtX2iVX2VXaFIXy4Fb6XqvSr4srC6ZQhr"
    "wJkL4tJ9ZgCZ/dxSQBt8l4Www7xQtCrgZqpdFXgLVe8twXd1AJ4DwkuDuAbGqflJpxsrDAWrfNabxOXdMRSwKfWIeUCuArxX"
    "Cd9VArgxhNur4UIQq2GcCWTtfNVER1gnjGLWLlaxq7TVvdbOqNt/G9W7dfiuFsBLQrg1iKthnFClPRbeaoFtow4UOdAQX89q"
    "e1/uIdeA95bhu2oAzwXhOUGcA+NSINeA13zfuZRxp64amNnqXgndBcB7E/BdPYA7QDgbxNleLPRbSEvOhS203QaQi2OF6xfw"
    "8iHfzuu9NvhuAsAloJhLDZeoVMis16tqH6+dH1i+C/YtqteCD2mWxZVRwEfeZwPwzql6twDfzQC4E4SbgrgljEsVcjcYmh/c"
    "FaStQFJYyKcZdHuB91rhuykAlwKlRg1LIC5SxYUw1t5QaqIVzI7YjpLWRFeUpjS7ViFuOvA2V71bgu/mANwRwl1AXApj7feE"
    "bM/Xwsk2Ipyb1o9IQqlEHXcG7y3Ad5MA7gzhbiCugXHJ94YuqckG8B4AbQXZLAgVQncO8N4KfDcL4JpH5jlAXA1jJZBb2AcW"
    "77swrLHGish4L1bEE2teXxC8W4XvpgG8FRA3gXEBlFvAudlvtFHIr6GsYRFYGkVRqKIsDLy3DeCZIKyaqxYwLvo+0KqlvKnh"
    "1UK1ArRZQG0DXTV4bxm+VwPgtYG4JYyr4WgWw9Zp3R1ODaFr4L1lANequIJH5WYwLj325qrVgL1KoLaEkTquuAN0a8B7bfC9"
    "SgCvGcQ5MG7yPcxSuHnLIrsYPGZFcBh4DcD9AFS4eNQNxr3BasBeP1B77LcndGvBe83wvXoALwziovkthbJB1ODdAbbF0DXw"
    "GoC7gGlOGLcAsoH6xlUxFieFLALdW4LvTQH4GmA8F5wN7NsCQwVkDboG4O2DokGiQfu0YbC04asCP2IPOFXaGe2AeYvwvWkA"
    "91JsjbO++tfvNVBfI1ibgrYXdG8ZvAbgmR6fO6Th2m9mYxbY9gCuQdcu5kVA3AnG9nsaZDuo8nWFyRmADcSdHv8XnX/77W8I"
    "qksA18BrF+FmYLwSKNs5d+WwmKvCm0HXALxpEN8gmG1sELQGXgPwTQLZ4Gxjs/WKbRiArxXGBmuDqkHXAGxjQ1A2qF8vLA22"
    "BmAbNwZkGwZcGwZgA7INGwZcA7ANA7QNA6wNA7DB2YZB1oYB2IaB2oaB1a5NGzYM6AZMGzZs2LBhw4YNGzZs2Og+/g8Hf68C"
    "B5uZ1wAAAABJRU5ErkJggg=="
)


if __name__ == "__main__":
    if "--version" in sys.argv or "--about" in sys.argv:
        print(cli_text())
        raise SystemExit
    set_app_id()
    enable_dpi_awareness()            # crisp text on screens scaled above 100%
    instance_sock, already_running = claim_instance(
        b"ping" if "--background" in sys.argv else b"show")
    if already_running:
        raise SystemExit              # the running copy was asked to open its dashboard
    migrate_old_data()
    root = tk.Tk()
    root.withdraw()                   # start without a window; the widget appears instead
    App(root, instance_sock)
    root.mainloop()
