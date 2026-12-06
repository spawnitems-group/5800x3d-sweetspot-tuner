"""Ryzen 7 5800X3D Sweet-Spot Tuner – desktop UI (pure tkinter, zero external dependencies).
SpawnItems portfolio edition matching the RDNA 4 Sweet-Spot Tuner design system & philosophy 1:1."""
import ctypes
import json
import os
import subprocess
import sys
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
import urllib.parse
import webbrowser
from tkinter import filedialog, messagebox

import autotuner
import i18n
import preflight
import smart_engine
import stress_pack
from i18n import _

CREATE_NO_WINDOW = 0x08000000

APP_NAME = "Ryzen 7 5800X3D Sweet-Spot Tuner"
APP_VERSION = "v1.5.0"
APP_AUTHOR = "Patrik Mozejko (SpawnItems)"
APP_COPYRIGHT = "© 2026 Patrik Mozejko · MIT License"
GITLAB_REPO_URL = "https://gitlab.com/spawnitems-group/5800x3d-sweetspot-tuner"
KOFI_URL = "https://ko-fi.com/spawnitems"

# ---------------------------------------------------------------- design tokens (matching spawnitems-group.gitlab.io)
THEMES = {
    "dark": {
        "CANVAS": "#090B0E",
        "SURFACE": "#12161D",
        "RAISED": "#171C25",
        "SUNKEN": "#1E2531",
        "LINE": "#242C39",
        "LINE_STRONG": "#344052",
        "TEXT": "#EDF1F7",
        "MUTED": "#94A0B2",
        "FAINT": "#616D7F",
        "ACCENT": "#22D3EE",
        "ACCENT_HI": "#06B6D4",
        "ACCENT_INK": "#67E8F9",
        "ACCENT_SOFT": "#0F2933",
        "ACCENT_SOFT_HI": "#153846",
        "PRIMARY_FG": "#061217",
        "LED_OK": "#34D399",
        "LED_WARN": "#FBBF24",
        "LED_BAD": "#FB7185",
        "LED_OFF": "#3E4858",
        "HALO_OK": "#103229",
        "HALO_WARN": "#342912",
        "HALO_BAD": "#361822",
        "LOG_BG": "#0D1015",
        "LOG_FG": "#BCC6D4",
        "TAG_OK": "#34D399",
        "TAG_ERR": "#FB7185",
        "TAG_WARN": "#FBBF24",
        "TAG_TELE": "#67E8F9",
        "TIP_BG": "#171C25",
        "TIP_FG": "#EDF1F7",
        "TIP_BORDER": "#344052",
        "TOGGLE_THUMB": "#061217",
        "TOGGLE_THUMB_OFF": "#94A0B2",
        "LOGO_TOP": "#22D3EE",
        "LOGO_LEFT": "#273142",
        "LOGO_RIGHT": "#0E7490",
        "LOGO_CORE_TOP": "#67E8F9",
        "LOGO_CORE_LEFT": "#FB7185",
        "TITLEBAR_BGR": 0x000E0B09,
    },
    "light": {
        "CANVAS": "#F6F7F9",
        "SURFACE": "#FFFFFF",
        "RAISED": "#F2F4F8",
        "SUNKEN": "#E7ECF3",
        "LINE": "#D8DFE8",
        "LINE_STRONG": "#B8C3D2",
        "TEXT": "#10151C",
        "MUTED": "#546072",
        "FAINT": "#798596",
        "ACCENT": "#0891B2",
        "ACCENT_HI": "#0E7490",
        "ACCENT_INK": "#0E7490",
        "ACCENT_SOFT": "#E0F4F8",
        "ACCENT_SOFT_HI": "#C9EAF1",
        "PRIMARY_FG": "#FFFFFF",
        "LED_OK": "#059669",
        "LED_WARN": "#D97706",
        "LED_BAD": "#E11D48",
        "LED_OFF": "#B5BCC5",
        "HALO_OK": "#D1FAE5",
        "HALO_WARN": "#FEF3C7",
        "HALO_BAD": "#FFE4E6",
        "LOG_BG": "#ECEFF4",
        "LOG_FG": "#333E4E",
        "TAG_OK": "#059669",
        "TAG_ERR": "#BE123C",
        "TAG_WARN": "#B45309",
        "TAG_TELE": "#0E7490",
        "TIP_BG": "#171C25",
        "TIP_FG": "#EDF1F7",
        "TIP_BORDER": "#344052",
        "TOGGLE_THUMB": "#FFFFFF",
        "TOGGLE_THUMB_OFF": "#FFFFFF",
        "LOGO_TOP": "#0891B2",
        "LOGO_LEFT": "#10151C",
        "LOGO_RIGHT": "#0E7490",
        "LOGO_CORE_TOP": "#E0F4F8",
        "LOGO_CORE_LEFT": "#E11D48",
        "TITLEBAR_BGR": 0x00F9F7F6,
    },
}

CURRENT_THEME = "dark"
CANVAS = SURFACE = RAISED = SUNKEN = LINE = LINE_STRONG = TEXT = MUTED = FAINT = ""
ACCENT = ACCENT_HI = ACCENT_INK = ACCENT_SOFT = ACCENT_SOFT_HI = PRIMARY_FG = ""
LED_OK = LED_WARN = LED_BAD = LED_OFF = HALO_OK = HALO_WARN = HALO_BAD = ""
LOG_BG = LOG_FG = TAG_OK = TAG_ERR = TAG_WARN = TAG_TELE = ""
TIP_BG = TIP_FG = TIP_BORDER = TOGGLE_THUMB = TOGGLE_THUMB_OFF = ""
LOGO_TOP = LOGO_LEFT = LOGO_RIGHT = LOGO_CORE_TOP = LOGO_CORE_LEFT = ""
TITLEBAR_BGR = 0


def apply_palette(name="dark"):
    global CURRENT_THEME
    CURRENT_THEME = name if name in THEMES else "dark"
    g = globals()
    g.update(THEMES[CURRENT_THEME])
    if "Led" in g:
        Led.HALO = {LED_OK: HALO_OK, LED_WARN: HALO_WARN, LED_BAD: HALO_BAD, LED_OFF: SURFACE}


apply_palette(os.environ.get("X3D_THEME") or i18n.saved_theme())

F_TITLE = ("Bahnschrift", 19, "bold")
F_HEAD = ("Bahnschrift", 11, "bold")
F_BODY = ("Segoe UI", 10)
F_BODY_B = ("Segoe UI Semibold", 10)
F_SMALL = ("Segoe UI", 9)
F_VALUE = ("Bahnschrift", 16, "bold")
F_MONO = ("Cascadia Mono", 9)


def _goals():
    return [
        ("gamer", _("Max Gaming"), _("Sweeps 142..95 W + gaming EDC headroom for highest sustained boost (up to 4550 MHz).")),
        ("balanced", _("Balanced"), _("Recommended – best speed² per watt within 2.5 %, noticeably cooler.")),
        ("efficiency", _("Quiet & cool"), _("Lower PPT/TDC/EDC (±5 W fine knee) – much quieter & cooler, max 5 % slower.")),
    ]


def _presets():
    return [
        ("rock_solid", _("Safest"), _("Biggest safety margin (CPPC -28..-23, all 8 cores deep-proven, 2 hardening rounds).")),
        ("balanced", _("Standard"), _("Recommended – deep-proven CPPC curve (-30..-25) + A-B-A Clock-Stretching Guard.")),
        ("aggressive", _("Maximum"), _("Closest to the silicon edge (CPPC -30..-27) – for enthusiasts & benchmarks.")),
    ]


def _phases():
    return [
        ("baseline", _("Baseline")),
        ("weak_cores", _("Core quality")),
        ("undervolt", _("Per-core CO")),
        ("power", _("Power")),
        ("hardening", _("Safety test")),
        ("completed", _("Done")),
    ]


def _phase_text():
    return {
        "baseline": (_("Verifying hardware & baseline"), _("Checking SMU V/F curve response, CO control and factory baseline speed.")),
        "weak_cores": (_("Grading all 8 cores (Gold / Silver / Bronze)"), _("Reading AMD hardware CPPC preferred-core ranks + live single-core boost & SVI2 Vcore check.")),
        "undervolt": (_("Finding each core's exact edge"), _("CPPC Anchor search + A-B-A Clock-Stretching Guard + silent Prime95 / y-cruncher edge proof.")),
        "power": (_("Choosing optimal power limits"), _("2-stage PPT ±5 W knee + 6-thread gaming EDC headroom optimization.")),
        "hardening": (_("Final safety test"), _("All 8 cores: C6 transients, 16T full soak, dynamic Core-Hopping, cold boost & optional packs.")),
        "completed": (_("Done"), ""),
    }


def _tiles():
    return [
        ("tdie_c", _("Temperature")),
        ("pkg_power_w", _("Package power")),
        ("max_mhz", _("Boost clock")),
        ("active_co", _("Avg Curve Opt.")),
    ]


def _tips():
    return {
        "goal_gamer": _("Max Gaming: sweeps 142..95 W + ±5 W fine bracket + 6T gaming EDC headroom so even thermally limited chips hit peak sustained boost."),
        "goal_balanced": _("Balanced (recommended): 2-stage PPT/TDC/EDC optimization choosing the best speed² per watt within 2.5 % of max speed."),
        "goal_efficiency": _("Quiet & cool: lowers PPT/TDC/EDC with ±5 W fine tuning for dramatically lower temperatures and noise (strict 5 % knee)."),
        "preset_rock_solid": _("Safest: CPPC-shaped -28..-23 (or +3..+5 real-edge reserve), all 8 cores deep-proven with Prime95/y-cruncher and two hardening rounds."),
        "preset_balanced": _("Standard (recommended): deep-proven CPPC curve (-30..-25), A-B-A Clock-Stretching Guard and Core-Hopping C6 hardening."),
        "preset_aggressive": _("Maximum: CPPC-shaped -30..-27 right next to the measured edge. Best for enthusiasts and benchmarks."),
        "start": _("Starts automatic 5800X3D tuning: verifies SMU response, reads AMD CPPC ranks, runs A-B-A Clock-Stretching Guard, optimizes PPT/EDC and hardens all 8 cores."),
        "undo": _("Back to factory: resets all 8 Curve Optimizer offsets to 0, restores stock 142/95/140 limits and removes the Windows startup task."),
        "check": _("Tests factory settings, your tuned values or your own per-core CO values with every load pattern – without changing anything."),
        "more": _("Advanced tuning controls: CO floor, thermal limit, manual PPT/TDC/EDC, weak-core order and startup task."),
        "pack": _("Stress Pack & PawnIO: built-in C++ x3d_stress runs out of the box. Manage PawnIO (required for SMU access) plus optional Prime95 and y-cruncher."),
        "bios": _("Opens BIOS_Manuelle_Werte.txt with your exact per-core CO values and MSI / ASUS / Gigabyte / ASRock BIOS instructions."),
        "copy": _("Copies your verified 5800X3D result as formatted text (ready for Reddit, Discord or forums)."),
        "share": _("Opens a pre-filled GitLab issue with your anonymized 5800X3D silicon profile and gains."),
        "log": _("Opens the full technical log (tuner_debug.log)."),
        "copylog": _("Copies the end of the technical log to the clipboard."),
        "details": _("Shows / hides the live technical log."),
        "lang": _("Switch UI language (10 languages). The technical log always stays English."),
        "theme": _("Switch between Dark mode (default) and Light mode."),
        "updates": _("Opens the latest release page on GitLab."),
        "kofi": _("Support SpawnItems with a coffee (Ko-fi). This tool is and stays free & open source."),
        "status": _("Live PC readiness: Ryzen 7 5800X3D detection, Administrator rights, PawnIO driver & RyzenSMU module."),
        "core_matrix": _("Live 8-core silicon map: shows each core's quality tier (Gold / Silver / Bronze), ΔVID vs. best core and live Curve Optimizer offset."),
    }


def apply_titlebar_theme(win, dark=None):
    """Sync Windows 10/11 titlebar (DWM dark mode + Win11 caption color) with the active theme."""
    if os.name != "nt":
        return
    if dark is None:
        dark = CURRENT_THEME == "dark"
    try:
        win.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id()) or win.winfo_id()
        val = ctypes.c_int(1 if dark else 0)
        dwm = ctypes.windll.dwmapi.DwmSetWindowAttribute
        if dwm(hwnd, 20, ctypes.byref(val), ctypes.sizeof(val)) != 0:
            dwm(hwnd, 19, ctypes.byref(val), ctypes.sizeof(val))
        cap = ctypes.c_int(TITLEBAR_BGR)
        dwm(hwnd, 35, ctypes.byref(cap), ctypes.sizeof(cap))
    except Exception:
        pass


class AppleProgressBar(tk.Canvas):
    """Smooth, rounded Apple-style pill progress bar."""

    def __init__(self, parent, height=10, bg=None, track=None, fill=None):
        bg = SURFACE if bg is None else bg
        track = SUNKEN if track is None else track
        fill = ACCENT if fill is None else fill
        super().__init__(parent, height=height, bg=bg, highlightthickness=0)
        self.bar_h = height
        self.track_color = track
        self.fill_color = fill
        self.current = 0.0
        self.target = 0.0
        self._animating = False
        self.bind("<Configure>", lambda _e: self._draw())

    def set(self, fraction):
        self.target = max(0.0, min(1.0, float(fraction)))
        if not self._animating:
            self._animating = True
            self._animate()

    def _animate(self):
        diff = self.target - self.current
        if abs(diff) < 0.003:
            self.current = self.target
            self._draw()
            self._animating = False
            return
        self.current += diff * 0.18
        self._draw()
        self.after(16, self._animate)

    def _pill(self, x1, y1, x2, y2, color):
        r = (y2 - y1) / 2
        if x2 - x1 < y2 - y1:
            x2 = x1 + (y2 - y1)
        self.create_oval(x1, y1, x1 + 2 * r, y2, fill=color, outline=color)
        self.create_oval(x2 - 2 * r, y1, x2, y2, fill=color, outline=color)
        self.create_rectangle(x1 + r, y1, x2 - r, y2, fill=color, outline=color)

    def _draw(self):
        self.delete("all")
        w = max(self.winfo_width(), 20)
        h = self.bar_h
        self._pill(1, 1, w - 1, h - 1, self.track_color)
        if self.current > 0.005:
            fw = max(h, int((w - 2) * self.current))
            self._pill(1, 1, fw, h - 1, self.fill_color)


class Toggle(tk.Canvas):
    """Anti-aliased pill switch (34x18)."""

    def __init__(self, parent, value=False, command=None, bg=None):
        bg = SURFACE if bg is None else bg
        super().__init__(parent, width=34, height=18, bg=bg, highlightthickness=0, cursor="hand2")
        self.value, self.command, self.enabled, self._bg = bool(value), command, True, bg
        self.bind("<Button-1>", self._click)
        self._draw()

    def _draw(self):
        self.delete("all")
        track = (ACCENT if self.value else LINE_STRONG) if self.enabled else SUNKEN
        thumb = (TOGGLE_THUMB if self.value else TOGGLE_THUMB_OFF) if self.enabled else FAINT
        self.create_oval(1, 1, 17, 17, fill=track, outline=track)
        self.create_oval(16, 1, 33, 17, fill=track, outline=track)
        self.create_rectangle(9, 1, 25, 17, fill=track, outline=track)
        x = 18 if self.value else 3
        self.create_oval(x, 3, x + 12, 15, fill=thumb, outline="")

    def _click(self, _e=None):
        if not self.enabled:
            return
        self.value = not self.value
        self._draw()
        if self.command:
            self.command(self.value)

    def set_enabled(self, on):
        self.enabled = bool(on)
        self.config(cursor="hand2" if on else "arrow")
        self._draw()

    def get(self):
        return self.value


class RoundButton(tk.Canvas):
    """Flat button with rounded corners, hover state & keyboard focus ring (pure tkinter)."""
    _OWN = ("text", "command", "state", "bg", "background", "fg", "foreground", "activebackground", "activeforeground", "font")

    def __init__(self, parent, text="", command=None, bg=None, fg=None, activebackground=None, activeforeground=None,
                 font=F_BODY, radius=10, pady=9, padx=14, border=None, state="normal", fixed_width=None, **_ignored):
        bg = SURFACE if bg is None else bg
        fg = TEXT if fg is None else fg
        try:
            pbg = parent.cget("bg")
        except Exception:
            pbg = CANVAS
        self._o = {
            "text": text, "command": command, "state": state, "bg": bg, "fg": fg,
            "activebackground": activebackground or bg, "activeforeground": activeforeground or fg, "font": font,
        }
        self._r, self._pady, self._padx, self._border, self._hover = radius, pady, padx, border, False
        self._fixed = fixed_width
        f = tkfont.Font(font=font)
        super().__init__(parent, height=f.metrics("linespace") + 2 * pady,
                         width=fixed_width or (f.measure(text) + 2 * padx),
                         bg=pbg, highlightthickness=0, bd=0, cursor="hand2")
        self.bind("<Configure>", lambda _e: self._draw(), add="+")
        self.bind("<Enter>", lambda _e: self._set_hover(True), add="+")
        self.bind("<Leave>", lambda _e: self._set_hover(False), add="+")
        self.bind("<ButtonRelease-1>", self._release, add="+")
        self._focus = False
        tk.Canvas.configure(self, takefocus=1)
        self.bind("<FocusIn>", lambda _e: self._set_focus(True), add="+")
        self.bind("<FocusOut>", lambda _e: self._set_focus(False), add="+")
        for key in ("<Return>", "<space>"):
            self.bind(key, lambda _e: self._o["command"]() if self._o["command"] and self._o["state"] != "disabled" else None, add="+")

    def _set_focus(self, on):
        self._focus = on
        self._draw()

    def _set_hover(self, on):
        self._hover = on
        self._draw()

    def _release(self, e):
        if self._o["state"] == "disabled" or not self._o["command"]:
            return
        if 0 <= e.x <= self.winfo_width() and 0 <= e.y <= self.winfo_height():
            self._o["command"]()

    def _draw(self):
        self.delete("all")
        w, h = max(self.winfo_width(), 4), max(self.winfo_height(), 4)
        off = self._o["state"] == "disabled"
        fill = self._o["activebackground"] if (self._hover and not off) else self._o["bg"]
        fg = FAINT if off else (self._o["activeforeground"] if self._hover else self._o["fg"])
        r = min(self._r, h / 2, w / 2)
        x1, y1, x2, y2 = 0, 0, w - 1, h - 1
        pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2,
               x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
        self.create_polygon(pts, smooth=True, fill=fill, outline=ACCENT if self._focus else (self._border or fill),
                            width=2 if self._focus else 1)
        self.create_text(w / 2, h / 2, text=self._o["text"], fill=fg, font=self._o["font"])

    def configure(self, cnf=None, **kw):
        if cnf:
            kw.update(cnf)
        own = {}
        for k in list(kw):
            if k in self._OWN:
                v = kw.pop(k)
                own[{"background": "bg", "foreground": "fg"}.get(k, k)] = v
        if own:
            if "bg" in own and "activebackground" not in own and self._o["activebackground"] == self._o["bg"]:
                own["activebackground"] = own["bg"]
            self._o.update(own)
            if ("text" in own or "font" in own) and not self._fixed:
                f = tkfont.Font(font=self._o["font"])
                tk.Canvas.configure(self, width=f.measure(self._o["text"]) + 2 * self._padx)
            tk.Canvas.configure(self, cursor="arrow" if self._o["state"] == "disabled" else "hand2")
            self._draw()
        if kw:
            return tk.Canvas.configure(self, **kw)

    config = configure

    def cget(self, key):
        k = {"background": "bg", "foreground": "fg"}.get(key, key)
        return self._o[k] if k in self._o else tk.Canvas.cget(self, key)


class Led(tk.Canvas):
    """Status lamp with soft halo."""
    HALO = {}

    def __init__(self, parent, color=None, bg=None, size=14):
        color = LED_OFF if color is None else color
        bg = SURFACE if bg is None else bg
        super().__init__(parent, width=size, height=size, bg=bg, highlightthickness=0)
        self.size = size
        self._bg = bg
        self.set(color)

    def set(self, color):
        self.delete("all")
        s = self.size
        halo = {LED_OK: HALO_OK, LED_WARN: HALO_WARN, LED_BAD: HALO_BAD, LED_OFF: self._bg}.get(color, self._bg)
        self.create_oval(1, 1, s - 1, s - 1, fill=halo, outline="")
        self.create_oval(s * 0.22, s * 0.22, s * 0.78, s * 0.78, fill=color, outline="")


class Tooltip:
    DELAY_MS = 450

    def __init__(self, widget, text):
        self.w, self.text, self.tip, self.job = widget, text, None, None
        widget.bind("<Enter>", self._enter, add="+")
        widget.bind("<Leave>", self._leave, add="+")
        widget.bind("<ButtonPress>", self._leave, add="+")

    def _enter(self, _e=None):
        self._cancel()
        self.job = self.w.after(self.DELAY_MS, self._show)

    def _cancel(self):
        if self.job:
            try:
                self.w.after_cancel(self.job)
            except Exception:
                pass
            self.job = None

    def _show(self):
        text = self.text() if callable(self.text) else self.text
        if not text or self.tip:
            return
        x = self.w.winfo_rootx() + 12
        y = self.w.winfo_rooty() + self.w.winfo_height() + 6
        self.tip = tw = tk.Toplevel(self.w)
        tw.wm_overrideredirect(True)
        tw.attributes("-topmost", True)
        frame = tk.Frame(tw, bg=TIP_BORDER, padx=1, pady=1)
        frame.pack()
        tk.Label(frame, text=text, font=F_SMALL, fg=TIP_FG, bg=TIP_BG, justify="left", wraplength=330,
                 padx=10, pady=7).pack()
        tw.update_idletasks()
        sw, sh = tw.winfo_screenwidth(), tw.winfo_screenheight()
        w, h = tw.winfo_reqwidth(), tw.winfo_reqheight()
        if x + w > sw - 8:
            x = sw - w - 8
        if y + h > sh - 40:
            y = self.w.winfo_rooty() - h - 6
        tw.wm_geometry(f"+{max(0, x)}+{max(0, y)}")

    def _leave(self, _e=None):
        self._cancel()
        if self.tip:
            try:
                self.tip.destroy()
            except Exception:
                pass
            self.tip = None


def tip(widget, text, children=True):
    Tooltip(widget, text)
    if children:
        for c in widget.winfo_children():
            tip(c, text, children=True)
    return widget


class SpawnItemsLogo(tk.Canvas):
    """Vector isometric cube logo matching spawnitems-group.gitlab.io."""

    def __init__(self, parent, size=26, bg=None):
        bg = SURFACE if bg is None else bg
        super().__init__(parent, width=size, height=size, bg=bg, highlightthickness=0)
        s = size
        cx, cy = s * 0.5, s * 0.5
        r = s * 0.44
        dx, dy = r * 0.866, r * 0.5
        self.create_polygon(cx, cy - r, cx + dx, cy - dy, cx, cy, cx - dx, cy - dy, fill=LOGO_TOP, outline="")
        self.create_polygon(cx - dx, cy - dy, cx, cy, cx, cy + r, cx - dx, cy + dy, fill=LOGO_LEFT, outline="")
        self.create_polygon(cx + dx, cy - dy, cx + dx, cy + dy, cx, cy + r, cx, cy, fill=LOGO_RIGHT, outline="")
        ir = r * 0.34
        idx, idy = ir * 0.866, ir * 0.5
        self.create_polygon(cx, cy - ir, cx + idx, cy - idy, cx, cy, cx - idx, cy - idy, fill=LOGO_CORE_TOP, outline="")
        self.create_polygon(cx - idx, cy - idy, cx, cy, cx, cy + ir, cx - idx, cy + idy, fill=LOGO_CORE_LEFT, outline="")


def show_startup_banner(root, on_done):
    """Frameless SpawnItems startup splash banner."""
    splash = tk.Toplevel(root)
    splash.overrideredirect(True)
    splash.attributes("-topmost", True)
    splash.configure(bg=LINE_STRONG)
    w, h = 500, 214
    sw, sh = splash.winfo_screenwidth(), splash.winfo_screenheight()
    splash.geometry(f"{w}x{h}+{(sw - w) // 2}+{(sh - h) // 2}")

    inner = tk.Frame(splash, bg=SURFACE)
    inner.pack(fill="both", expand=True, padx=1, pady=1)

    top = tk.Frame(inner, bg=SURFACE)
    top.pack(fill="x", padx=22, pady=(16, 10))
    SpawnItemsLogo(top, size=24, bg=SURFACE).pack(side="left")
    tk.Label(top, text="SpawnItems", font=("Bahnschrift SemiBold Condensed", 15, "bold"),
             fg=TEXT, bg=SURFACE).pack(side="left", padx=(7, 0))
    tk.Label(top, text="  " + APP_VERSION + " · " + _("free & open source") + "  ",
             font=("Segoe UI Semibold", 8), fg=ACCENT_INK, bg=ACCENT_SOFT, pady=3).pack(side="right")

    tk.Frame(inner, bg=LINE, height=1).pack(fill="x", padx=22)

    tk.Label(inner, text=APP_NAME, font=("Bahnschrift SemiBold Condensed", 23, "bold"),
             fg=TEXT, bg=SURFACE, anchor="w").pack(fill="x", padx=22, pady=(14, 0))
    tk.Label(inner, text=_("Built exclusively for AMD Ryzen 7 5800X3D (Zen 3 · 3D V-Cache)"),
             font=("Bahnschrift SemiBold Condensed", 11), fg=ACCENT_INK, bg=SURFACE, anchor="w").pack(fill="x", padx=22, pady=(2, 0))
    tk.Label(inner, text=_("Automatic Weak-Core Profiling · Per-Core Curve Optimizer · Zero Bloatware"),
             font=("Segoe UI", 8), fg=MUTED, bg=SURFACE).pack(anchor="w", padx=22, pady=(6, 0))

    bar = AppleProgressBar(inner, height=7, bg=SURFACE)
    bar.pack(fill="x", padx=22, pady=(16, 0))
    splash.after(60, lambda: bar.set(1.0))

    foot = tk.Frame(inner, bg=SURFACE)
    foot.pack(fill="x", padx=22, pady=(12, 12))
    tk.Label(foot, text=APP_COPYRIGHT, font=("Segoe UI", 7), fg=FAINT, bg=SURFACE).pack(side="left")
    tk.Label(foot, text="spawnitems-group.gitlab.io", font=("Segoe UI", 7), fg=FAINT, bg=SURFACE).pack(side="right")

    def finish():
        try:
            splash.destroy()
        except Exception:
            pass
        on_done()

    splash.after(1700, finish)


class X3DSweetSpotApp:
    def __init__(self, root):
        self.root = root
        root.withdraw()
        root.title(f"{APP_NAME} {APP_VERSION}")
        root.geometry("1160x730")
        root.minsize(1040, 680)
        root.configure(bg=CANVAS)

        self.is_running = False
        self.tuner = None
        self.goal = "balanced"
        self.preset = "balanced"
        self.power_mode = "auto"
        self.co_floor_val = "-30"
        self.thermal_cap_val = "88"
        self.man_ppt = "120"
        self.man_tdc = "80"
        self.man_edc = "120"
        self.opt_weak_first = True
        self.opt_p95 = True
        self.opt_yc = True
        self.opt_auto = True
        self.check_mode = "stock"
        self.own_co_val = "-25"
        self.own_ppt_val = "142"
        self.own_tdc_val = "95"
        self.own_edc_val = "140"
        self.check_min_val = "5"
        self.details_open = False
        self.adv_open = False
        self.chk_open = False
        self.pack_win = None
        self.pack_busy = False
        self.cpu_info = {}
        self.pack_st = {}
        self._last_result = None
        self._idle_poll_job = None
        self._idle_poll_inflight = False
        self._core_cache = [
            {"id": c, "tier": "–", "delta_vid_mv": 0.0, "co": 0, "status": "idle"} for c in range(8)
        ]

        self.build()
        show_startup_banner(root, self._reveal_main)

    def _reveal_main(self):
        self.root.deiconify()
        apply_titlebar_theme(self.root)
        self.refresh_status()
        self.refresh_pack_status()
        self.show_last_result()
        self.root.after(600, self.show_interrupted_run)
        self._schedule_idle_poll()

    def _schedule_idle_poll(self):
        if self._idle_poll_job is not None:
            try:
                self.root.after_cancel(self._idle_poll_job)
            except Exception:
                pass
        self._idle_poll_job = self.root.after(2500, self._tick_idle_poll)

    def _tick_idle_poll(self):
        self._idle_poll_job = None
        if (
            not self.is_running
            and not self.pack_busy
            and not self._idle_poll_inflight
            and self.cpu_info.get("is_5800x3d")
            and self.cpu_info.get("pawnio_ready")
            and self.cpu_info.get("admin")
        ):
            self._idle_poll_inflight = True

            def work():
                try:
                    r = autotuner.get_shared_daemon().request("status_fast")
                    if isinstance(r, dict) and r.get("ok") and r.get("pm_ok") and not self.is_running:
                        self._ui(lambda d=r: self._apply_idle_tele(d))
                finally:
                    self._idle_poll_inflight = False

            threading.Thread(target=work, daemon=True).start()
        self._schedule_idle_poll()

    def _apply_idle_tele(self, t):
        if self.is_running:
            return
        if t.get("tdie_c"):
            self.metric["tdie_c"].set(f"{t['tdie_c']:.1f} °C")
        if t.get("pkg_power_w"):
            self.metric["pkg_power_w"].set(f"{t['pkg_power_w']:.0f} W")
        if not self._last_result:
            cores = t.get("cores") or []
            if cores:
                avg_co = sum(int(x.get("co", 0)) for x in cores) / len(cores)
                self.metric["active_co"].set(f"{avg_co:.1f}")

    def relaunch_as_admin(self):
        """1-click Windows UAC elevation so non-admin users never get stuck."""
        if os.name != "nt":
            return
        try:
            if getattr(sys, "frozen", False):
                exe = sys.executable
                params = " ".join(f'"{a}"' for a in sys.argv[1:])
            else:
                exe = sys.executable
                params = f'"{os.path.abspath(__file__)}"'
            rc = ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, params, autotuner.WORK_DIR, 1)
            if rc > 32:
                self.root.destroy()
        except Exception as e:
            messagebox.showwarning(_("Administrator required"), str(e), parent=self.root)

    # ------------------------------------------------------------------ theme & language rebuild
    def _rebuild_ui(self, new_theme=None):
        if self.is_running or self.pack_busy:
            return
        snap_log = self.log_text.get("1.0", "end-1c") if hasattr(self, "log_text") else ""
        snap_headline = self.headline.cget("text") if hasattr(self, "headline") else ""
        snap_subline = self.subline.cget("text") if hasattr(self, "subline") else ""
        snap_details = self.details_open

        for attr in ("opt_win", "chk_win", "pack_win"):
            w = getattr(self, attr, None)
            if w is not None:
                try:
                    w.destroy()
                except Exception:
                    pass
                setattr(self, attr, None)
        for child in list(self.root.winfo_children()):
            try:
                child.destroy()
            except Exception:
                pass

        self.adv_open = False
        self.chk_open = False
        if new_theme:
            apply_palette(new_theme)
        self.root.configure(bg=CANVAS)
        apply_titlebar_theme(self.root)
        self.build()

        if snap_log:
            self.log_text.config(state="normal")
            self.log_text.delete("1.0", "end")
            for line in snap_log.splitlines():
                self.write_log(line)
            self.log_text.config(state="disabled")
        if snap_details:
            self.toggle_details()
        for cs in self._core_cache:
            self._render_core_cell(cs)
        self.refresh_status()
        self.refresh_pack_status()
        if self._last_result:
            self.show_result(self._last_result, last=True)
            self.set_phase("completed")
        elif snap_headline:
            self.set_headline(snap_headline, snap_subline)

    def toggle_theme(self):
        new_theme = "light" if CURRENT_THEME == "dark" else "dark"
        i18n.save_theme(new_theme)
        self._rebuild_ui(new_theme=new_theme)

    def open_lang_popup(self):
        if self.is_running:
            return
        w = tk.Toplevel(self.root)
        w.title(_("Language"))
        w.configure(bg=SURFACE)
        w.transient(self.root)
        w.resizable(False, False)
        tk.Label(w, text=_("Language"), font=F_HEAD, fg=TEXT, bg=SURFACE, anchor="w").pack(fill="x", padx=18, pady=(14, 6))
        grid = tk.Frame(w, bg=SURFACE)
        grid.pack(padx=14, pady=(0, 14))
        for idx, (code, name) in enumerate(i18n.LANGS):
            on = code == i18n.LANG
            b = RoundButton(
                grid, text=name, command=lambda c=code, win=w: self.select_lang(c, win),
                font=F_BODY_B if on else F_BODY,
                fg=ACCENT_INK if on else TEXT,
                bg=ACCENT_SOFT if on else SUNKEN,
                activebackground=ACCENT_SOFT_HI if on else LINE_STRONG,
                activeforeground=ACCENT_INK if on else TEXT,
                border=ACCENT if on else LINE, radius=8, pady=6, padx=12, fixed_width=138,
            )
            b.grid(row=idx // 2, column=idx % 2, padx=4, pady=3)
        w.update_idletasks()
        x = self.root.winfo_rootx() + max(0, (self.root.winfo_width() - w.winfo_reqwidth()) // 2)
        y = self.root.winfo_rooty() + 60
        w.geometry(f"+{x}+{y}")
        apply_titlebar_theme(w)
        w.focus_set()

    def select_lang(self, code, win=None):
        if win:
            try:
                win.destroy()
            except Exception:
                pass
        i18n.save_lang(code)
        i18n.load(code)
        self._rebuild_ui()

    # ------------------------------------------------------------------ helpers
    def card(self, parent, title=None, hint=None, **pack):
        outer = tk.Frame(parent, bg=SURFACE, highlightbackground=LINE, highlightthickness=1)
        outer.pack(**pack)
        if title:
            tk.Label(outer, text=title, font=F_HEAD, fg=TEXT, bg=SURFACE, anchor="w").pack(fill="x", padx=16, pady=(10, 0))
        if hint:
            tk.Label(outer, text=hint, font=F_SMALL, fg=MUTED, bg=SURFACE, anchor="w").pack(fill="x", padx=16)
        return outer

    def option(self, parent, title, hint, value, command=None, indent=0):
        row = tk.Frame(parent, bg=SURFACE)
        row.pack(fill="x", padx=(16 + indent, 16), pady=3)
        t = Toggle(row, value, command)
        t.pack(side="right", padx=(10, 0))
        tk.Label(row, text=title, font=F_BODY_B, fg=TEXT, bg=SURFACE, anchor="w").pack(fill="x")
        tk.Label(row, text=hint, font=F_SMALL, fg=MUTED, bg=SURFACE, anchor="w", justify="left",
                 wraplength=300 - indent).pack(fill="x")
        tip(row, hint)
        return t

    def button(self, parent, text, cmd, primary=False, fixed_width=None):
        try:
            on_surface = str(parent.cget("bg")).upper() == SURFACE.upper()
        except Exception:
            on_surface = False
        bg = ACCENT if primary else (SUNKEN if on_surface else SURFACE)
        return RoundButton(
            parent, text=text, command=cmd,
            font=("Bahnschrift", 13, "bold") if primary else F_BODY,
            fg=PRIMARY_FG if primary else TEXT, bg=bg,
            activebackground=ACCENT_HI if primary else (LINE_STRONG if on_surface else RAISED),
            activeforeground=PRIMARY_FG if primary else TEXT,
            border=None if primary else (LINE if on_surface else LINE_STRONG),
            radius=12 if primary else 10, pady=9, fixed_width=fixed_width,
        )

    def link(self, parent, text, cmd):
        l = tk.Label(parent, text=text, font=F_SMALL, fg=ACCENT_INK, bg=parent["bg"], cursor="hand2")
        l.bind("<Button-1>", lambda _e: cmd())
        return l

    def _group(self, parent, title):
        tk.Label(parent, text=title, font=("Segoe UI Semibold", 9), fg=ACCENT_INK, bg=SURFACE, anchor="w").pack(
            fill="x", padx=16, pady=(10, 2)
        )

    # ------------------------------------------------------------------ main layout
    def build(self):
        TIPS = _tips()

        # ---------- header
        head = tk.Frame(self.root, bg=CANVAS)
        head.pack(fill="x", padx=22, pady=(14, 10))
        SpawnItemsLogo(head, size=26, bg=CANVAS).pack(side="left", padx=(0, 8))
        tk.Label(head, text=APP_NAME, font=("Bahnschrift SemiBold Condensed", 20, "bold"),
                 fg=TEXT, bg=CANVAS).pack(side="left")
        tk.Label(head, text=f" {APP_VERSION} · 5800X3D ", font=("Cascadia Mono", 8, "bold"),
                 fg=ACCENT_INK, bg=ACCENT_SOFT, pady=2, padx=4).pack(side="left", padx=(8, 0), pady=(3, 0))

        sb = tk.Frame(head, bg=CANVAS)
        sb.pack(side="right")
        self.theme_btn = tip(RoundButton(
            head, text="☀" if CURRENT_THEME == "dark" else "☾", command=self.toggle_theme,
            font=("Segoe UI", 10), fg=ACCENT_INK, bg=SURFACE, activebackground=RAISED,
            activeforeground=TEXT, border=LINE_STRONG, radius=8, pady=2, padx=9,
        ), TIPS["theme"])
        self.theme_btn.pack(side="right", padx=(0, 8))
        self.lang_btn = tip(RoundButton(
            head, text="🌐  " + i18n.name_of(i18n.LANG), command=self.open_lang_popup,
            font=F_SMALL, fg=MUTED, bg=SURFACE, activebackground=RAISED,
            activeforeground=TEXT, border=LINE_STRONG, radius=8, pady=3, padx=10,
        ), TIPS["lang"])
        self.lang_btn.pack(side="right", padx=(0, 12))

        self.status_led = Led(sb, bg=CANVAS, size=14)
        self.status_led.pack(side="left")
        self.status_lbl = tk.Label(sb, text=_("Checking your PC…"), font=F_BODY, fg=MUTED, bg=CANVAS)
        self.status_lbl.pack(side="left", padx=(5, 0))
        tip(sb, TIPS["status"])

        # ---------- two-column body
        body = tk.Frame(self.root, bg=CANVAS)
        body.pack(fill="both", expand=True, padx=22, pady=(0, 8))
        left = tk.Frame(body, bg=CANVAS, width=400)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        right = tk.Frame(body, bg=CANVAS)
        right.pack(side="left", fill="both", expand=True, padx=(16, 0))

        # ---------- Left column: Step 1 + Step 2 + Stress Pack & PawnIO + Start + Actions
        self.goal_hint = self._segment_card(left, _("1   What matters most to you?"), _goals(), self.select_goal, "goal_btns", TIPS)
        self.preset_hint = self._segment_card(left, _("2   How careful should it be?"), _presets(), self.select_preset, "preset_btns", TIPS, pady=(8, 0))

        # Compact Stress Pack & PawnIO card (mirrors AI-Test card 1:1)
        pc = self.card(left, fill="x", pady=(8, 0))
        prow = tk.Frame(pc, bg=SURFACE)
        prow.pack(fill="x", padx=16, pady=10)
        self.pack_led = Led(prow, bg=SURFACE, size=14)
        self.pack_led.pack(side="left", padx=(0, 6))
        tk.Label(prow, text=_("Stress Pack & PawnIO"), font=F_BODY_B, fg=TEXT, bg=SURFACE).pack(side="left")
        self.pack_btn = RoundButton(
            prow, text=_("Set up …"), command=self.open_pack_popup, font=F_SMALL,
            fg=ACCENT_INK, bg=ACCENT_SOFT, activebackground=ACCENT_SOFT_HI,
            activeforeground=ACCENT_INK, border=LINE_STRONG, radius=8, pady=4, padx=12,
        )
        self.pack_btn.pack(side="right")
        self.pack_text = tk.Label(prow, text="", font=F_SMALL, fg=MUTED, bg=SURFACE, anchor="w")
        self.pack_text.pack(side="left", padx=(8, 6), fill="x", expand=True)
        tip(prow, TIPS["pack"])

        # Step 3: Start button
        self.start_btn = self.button(left, _("Start"), self.start_tuning, primary=True)
        self.start_btn.pack(fill="x", pady=(10, 4), ipady=6)
        tip(self.start_btn, TIPS["start"])
        self.start_hint = tk.Label(left, text="", font=F_SMALL, fg=MUTED, bg=CANVAS, anchor="w", justify="left", wraplength=390)
        self.start_hint.pack(fill="x", pady=(0, 8))

        arow = tk.Frame(left, bg=CANVAS)
        arow.pack(fill="x")
        for i, (txt, cmd, key) in enumerate((
            (_("Back to factory"), self.reset_to_factory, "undo"),
            (_("Stability check …"), self.toggle_check, "check"),
            (_("More options …"), self.toggle_advanced, "more"),
        )):
            tip(self.button(arow, txt, cmd, fixed_width=60), TIPS[key]).grid(
                row=0, column=i, sticky="ew", padx=(0 if i == 0 else 3, 0 if i == 2 else 3)
            )
            arow.columnconfigure(i, weight=1, uniform="actions")

        # Share / export row (shown after tuning finishes)
        self.share_row = tk.Frame(left, bg=CANVAS)
        b_bios = tip(self.button(self.share_row, _("BIOS values (.txt)"), self.open_bios_file), TIPS["bios"])
        b_bios.pack(side="left", fill="x", expand=True, padx=(0, 3))
        b_copy = tip(self.button(self.share_row, _("Copy result"), self.copy_result), TIPS["copy"])
        b_copy.pack(side="left", fill="x", expand=True, padx=(3, 3))
        b_gl = tip(self.button(self.share_row, _("Share (GitLab)"), self.share_gitlab), TIPS["share"])
        b_gl.pack(side="left", fill="x", expand=True, padx=(3, 0))

        # ---------- Right column: Status card + 4 tiles + 8-Core Matrix + Result/Info + Technical Log
        st = tk.Frame(right, bg=SURFACE, highlightbackground=LINE, highlightthickness=1)
        st.pack(fill="x")
        self.headline = tk.Label(st, text=_("Ready"), font=("Bahnschrift", 17, "bold"), fg=TEXT, bg=SURFACE, anchor="w")
        self.headline.pack(fill="x", padx=18, pady=(12, 0))
        self.subline = tk.Label(st, text="", font=F_BODY, fg=MUTED, bg=SURFACE, anchor="w", justify="left", wraplength=680)
        self.subline.pack(fill="x", padx=18, pady=(2, 6))

        ph = tk.Frame(st, bg=SURFACE)
        ph.pack(fill="x", padx=6)
        self.phase_w = {}
        for i, (key, label) in enumerate(_phases()):
            f = tk.Frame(ph, bg=SURFACE)
            f.grid(row=0, column=i, sticky="ew", padx=2, pady=(4, 4))
            ph.columnconfigure(i, weight=1, uniform="p")
            pled = Led(f, bg=SURFACE, size=13)
            pled.pack(side="left", padx=(6, 4))
            plbl = tk.Label(f, text=label, font=F_SMALL, fg=FAINT, bg=SURFACE)
            plbl.pack(side="left")
            self.phase_w[key] = (pled, plbl, label)

        pb_row = tk.Frame(st, bg=SURFACE)
        pb_row.pack(fill="x", padx=16, pady=(2, 4))
        self.progress = AppleProgressBar(pb_row, height=10, bg=SURFACE)
        self.progress.pack(side="left", fill="x", expand=True)
        self.eta_lbl = tk.Label(pb_row, text="", font=F_SMALL, fg=FAINT, bg=SURFACE, anchor="e")
        self.eta_lbl.pack(side="right", padx=(6, 0))
        self.progress_pct = tk.Label(pb_row, text="0 %", font=("Segoe UI Semibold", 9), fg=MUTED, bg=SURFACE, width=5, anchor="e")
        self.progress_pct.pack(side="right", padx=(8, 0))

        self.lastline = tk.Label(st, text="", font=F_SMALL, fg=FAINT, bg=SURFACE, anchor="w")
        self.lastline.pack(fill="x", padx=18, pady=(0, 10))

        # 4 live telemetry tiles
        grid = tk.Frame(right, bg=CANVAS)
        grid.pack(fill="x", pady=(8, 0))
        self.metric_grid = grid
        self.metric = {}
        for i, (key, label) in enumerate(_tiles()):
            self.metric[key] = tk.StringVar(value="–")
            cell = tk.Frame(grid, bg=SURFACE, highlightbackground=LINE, highlightthickness=1)
            cell.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 8, 0))
            grid.columnconfigure(i, weight=1, uniform="t")
            tk.Label(cell, text=label, font=F_SMALL, fg=MUTED, bg=SURFACE, anchor="w").pack(fill="x", padx=12, pady=(8, 0))
            tk.Label(cell, textvariable=self.metric[key], font=F_VALUE, fg=TEXT, bg=SURFACE, anchor="w").pack(fill="x", padx=12, pady=(0, 8))

        # Signature 8-Core Silicon & Curve Optimizer Matrix (C0..C7)
        cmat = tk.Frame(right, bg=SURFACE, highlightbackground=LINE, highlightthickness=1)
        cmat.pack(fill="x", pady=(8, 0))
        self.core_matrix_card = cmat
        chead = tk.Frame(cmat, bg=SURFACE)
        chead.pack(fill="x", padx=14, pady=(8, 4))
        tk.Label(chead, text=_("Per-Core Silicon Quality & Curve Optimizer (C0 – C7)"),
                 font=("Segoe UI Semibold", 9), fg=TEXT, bg=SURFACE).pack(side="left")
        tk.Label(chead, text=_("Gold = top silicon · Silver = solid · Bronze = higher voltage need"),
                 font=("Segoe UI", 8), fg=FAINT, bg=SURFACE).pack(side="right")

        cgrid = tk.Frame(cmat, bg=SURFACE)
        cgrid.pack(fill="x", padx=10, pady=(0, 10))
        self.core_cells = {}
        for c in range(8):
            box = tk.Frame(cgrid, bg=RAISED, highlightbackground=LINE, highlightthickness=1)
            box.grid(row=0, column=c, sticky="nsew", padx=3)
            cgrid.columnconfigure(c, weight=1, uniform="c")
            top = tk.Frame(box, bg=RAISED)
            top.pack(fill="x", padx=6, pady=(5, 0))
            tk.Label(top, text=f"C{c}", font=("Cascadia Mono", 8, "bold"), fg=MUTED, bg=RAISED).pack(side="left")
            cled = Led(top, bg=RAISED, size=10)
            cled.pack(side="right")
            co_lbl = tk.Label(box, text="0", font=("Bahnschrift", 14, "bold"), fg=TEXT, bg=RAISED)
            co_lbl.pack(fill="x", pady=(1, 0))
            tier_lbl = tk.Label(box, text="–", font=("Segoe UI Semibold", 8), fg=FAINT, bg=RAISED)
            tier_lbl.pack(fill="x")
            vid_lbl = tk.Label(box, text="", font=("Cascadia Mono", 7), fg=FAINT, bg=RAISED)
            vid_lbl.pack(fill="x", pady=(0, 5))
            self.core_cells[c] = {"box": box, "led": cled, "co": co_lbl, "tier": tier_lbl, "vid": vid_lbl}
        tip(cmat, TIPS["core_matrix"])

        # Result / How-it-works card
        self.info_card = tk.Frame(right, bg=SURFACE, highlightbackground=LINE, highlightthickness=1)
        self.info_card.pack(fill="x", pady=(8, 0))
        self.info_title = tk.Label(self.info_card, text=_("How it works"), font=F_HEAD, fg=TEXT, bg=SURFACE, anchor="w")
        self.info_title.pack(fill="x", padx=18, pady=(10, 2))
        self.info_text = tk.Label(
            self.info_card, font=F_BODY, fg=MUTED, bg=SURFACE, anchor="w", justify="left", wraplength=680,
            text=_(
                "Every Ryzen 7 5800X3D has stronger (golden) and weaker cores. A flat all-core undervolt is limited by your "
                "weakest core.\n\nThis tuner profiles all 8 cores automatically, finds each core's exact Curve Optimizer edge "
                "using bit-exact verification (no guesswork, no bloatware), adds a safety reserve and verifies everything "
                "across boost transients, 3D V-Cache and heavy loads."
            ),
        )
        self.info_text.pack(fill="x", padx=18, pady=(0, 10))
        self.info_bios_link = self.link(self.info_card, _("Open manual BIOS values table (BIOS_Manuelle_Werte.txt) ↗"), self.open_bios_file)

        # Collapsible technical log
        dl = tk.Frame(right, bg=CANVAS)
        dl.pack(fill="x", pady=(8, 4))
        self.details_lbl = tip(self.link(dl, _("▸  Show technical details"), self.toggle_details), TIPS["details"])
        self.details_lbl.pack(side="left")
        tip(self.link(dl, _("Copy log"), self.copy_log), TIPS["copylog"]).pack(side="right")
        tip(self.link(dl, _("Open log file"), self.open_debug_log), TIPS["log"]).pack(side="right", padx=(0, 14))

        self.log_frame = tk.Frame(right, bg=LOG_BG, highlightbackground=LINE, highlightthickness=1)
        lsb = tk.Scrollbar(self.log_frame, relief="flat", bd=0, troughcolor=LOG_BG, bg=RAISED, activebackground=LINE_STRONG)
        lsb.pack(side="right", fill="y")
        self.log_text = tk.Text(
            self.log_frame, bg=LOG_BG, fg=LOG_FG, font=F_MONO, relief="flat", bd=0, wrap="word",
            padx=12, pady=10, state="disabled", yscrollcommand=lsb.set, height=8,
            insertbackground=TEXT, selectbackground=ACCENT_SOFT, selectforeground=TEXT,
        )
        self.log_text.pack(fill="both", expand=True)
        lsb.config(command=self.log_text.yview)
        for tag, color in (("ok", TAG_OK), ("err", TAG_ERR), ("warn", TAG_WARN), ("tele", TAG_TELE), ("hdr", TEXT)):
            self.log_text.tag_config(tag, foreground=color)
        self.details_open = False

        # ---------- footer
        foot = tk.Frame(self.root, bg=CANVAS)
        foot.pack(fill="x", padx=22, pady=(0, 8))
        tk.Label(foot, text="SpawnItems  ·  " + _("Built exclusively for Ryzen 7 5800X3D") + f"  ·  {APP_COPYRIGHT}",
                 font=("Segoe UI", 8), fg=FAINT, bg=CANVAS).pack(side="left")
        rel = tip(tk.Label(foot, text=_("Check for updates ↗"), font=("Segoe UI", 8), fg=ACCENT_INK, bg=CANVAS, cursor="hand2"), TIPS["updates"])
        rel.pack(side="right", padx=(10, 0))
        rel.bind("<Button-1>", lambda _e: webbrowser.open(f"{GITLAB_REPO_URL}/-/releases"))
        kofi = tip(tk.Label(foot, text=_("☕ Buy me a coffee"), font=("Segoe UI", 8, "bold"), fg=MUTED, bg=CANVAS, cursor="hand2"), TIPS["kofi"])
        kofi.pack(side="right")
        kofi.bind("<Button-1>", lambda _e: webbrowser.open(KOFI_URL))

        # Popups (opt_win & chk_win) are created on demand when clicked (avoids Windows transient-on-withdrawn-root bug)
        self.opt_win = None
        self.chk_win = None

        self.select_goal(self.goal)
        self.select_preset(self.preset)
        self.set_phase(None)
        self.set_headline(_("Ready"), _("Choose 1 and 2 on the left (the recommended choices are already set), then press Start."))

    def _segment_card(self, parent, title, items, on_select, attr, tips_dict, pady=0):
        c = self.card(parent, title, fill="x", pady=pady)
        seg = tk.Frame(c, bg=SURFACE)
        seg.pack(fill="x", padx=16, pady=(10, 4))
        btns = {}
        for key, name, _hint in items:
            b = RoundButton(seg, text=name, font=F_BODY, fg=MUTED, bg=SUNKEN, activebackground=LINE, radius=9, pady=8, padx=6)
            b.pack(side="left", fill="x", expand=True, padx=2, pady=2)
            b.bind("<Button-1>", lambda _e, k=key: on_select(k))
            tip(b, tips_dict.get(("goal_" if attr == "goal_btns" else "preset_") + key, _hint))
            btns[key] = b
        setattr(self, attr, btns)
        hint = tk.Label(c, font=F_SMALL, fg=MUTED, bg=SURFACE, anchor="w", justify="left", wraplength=360)
        hint.pack(fill="x", padx=16, pady=(0, 12))
        return hint

    # ------------------------------------------------------------------ More Options popup
    def _build_options_popup(self):
        self.opt_win = ow = tk.Toplevel(self.root)
        ow.title(_("More options"))
        ow.configure(bg=SURFACE)
        ow.transient(self.root)
        ow.resizable(False, False)
        ow.protocol("WM_DELETE_WINDOW", self.toggle_advanced)

        tk.Label(ow, text=_("More options"), font=F_HEAD, fg=TEXT, bg=SURFACE, anchor="w").pack(fill="x", padx=18, pady=(14, 0))
        tk.Label(ow, text=_("Not needed for most people – the recommended 5800X3D settings are already active."),
                 font=F_SMALL, fg=MUTED, bg=SURFACE, anchor="w").pack(fill="x", padx=18, pady=(0, 6))

        cols = tk.Frame(ow, bg=SURFACE)
        cols.pack(fill="both", expand=True, padx=2)
        c1 = tk.Frame(cols, bg=SURFACE, width=370)
        c1.pack(side="left", fill="y", anchor="n")
        tk.Frame(cols, bg=LINE, width=1).pack(side="left", fill="y", pady=10)
        c2 = tk.Frame(cols, bg=SURFACE, width=370)
        c2.pack(side="left", fill="y", anchor="n")

        self._group(c1, _("Curve Optimizer & Thermal"))
        r1 = tk.Frame(c1, bg=SURFACE)
        r1.pack(fill="x", padx=16, pady=4)
        tk.Label(r1, text=_("CO floor limit (-30 .. -10):"), font=F_SMALL, fg=MUTED, bg=SURFACE).pack(side="left")
        self.co_floor_var = tk.StringVar(value=self.co_floor_val)
        tk.Entry(r1, textvariable=self.co_floor_var, width=6, justify="center", relief="flat",
                 bg=SUNKEN, fg=TEXT, insertbackground=TEXT, highlightbackground=LINE_STRONG, highlightthickness=1).pack(side="right")

        r2 = tk.Frame(c1, bg=SURFACE)
        r2.pack(fill="x", padx=16, pady=4)
        tk.Label(r2, text=_("Thermal safety cap (°C):"), font=F_SMALL, fg=MUTED, bg=SURFACE).pack(side="left")
        self.thermal_var = tk.StringVar(value=self.thermal_cap_val)
        tk.Entry(r2, textvariable=self.thermal_var, width=6, justify="center", relief="flat",
                 bg=SUNKEN, fg=TEXT, insertbackground=TEXT, highlightbackground=LINE_STRONG, highlightthickness=1).pack(side="right")

        self.t_weak = self.option(c1, _("Test weak cores first"), _("Ranks cores by VID first and tunes the weakest cores before golden cores."), self.opt_weak_first)

        self._group(c1, _("Power limits (PPT / TDC / EDC)"))
        seg = tk.Frame(c1, bg=SURFACE)
        seg.pack(fill="x", padx=16, pady=4)
        self.pl_btns = {}
        for key, name in (("auto", _("Automatic")), ("off", _("Stock (142/95/140)")), ("manual", _("Manual"))):
            b = RoundButton(seg, text=name, font=F_SMALL, fg=MUTED, bg=SUNKEN, activebackground=LINE, radius=8, pady=5, padx=6)
            b.pack(side="left", fill="x", expand=True, padx=2)
            b.bind("<Button-1>", lambda _e, k=key: self.select_power(k))
            self.pl_btns[key] = b

        self.pl_man_row = tk.Frame(c1, bg=SURFACE)
        self.ppt_var = tk.StringVar(value=self.man_ppt)
        self.tdc_var = tk.StringVar(value=self.man_tdc)
        self.edc_var = tk.StringVar(value=self.man_edc)
        for i, (lbl, var) in enumerate((("PPT (W)", self.ppt_var), ("TDC (A)", self.tdc_var), ("EDC (A)", self.edc_var))):
            tk.Label(self.pl_man_row, text=lbl, font=F_SMALL, fg=MUTED, bg=SURFACE).grid(row=0, column=i, padx=4, sticky="w")
            tk.Entry(self.pl_man_row, textvariable=var, width=7, justify="center", relief="flat",
                     bg=SUNKEN, fg=TEXT, insertbackground=TEXT, highlightbackground=LINE_STRONG, highlightthickness=1).grid(row=1, column=i, padx=4)

        self._group(c2, _("Stress engines & Windows"))
        self.t_p95 = self.option(c2, _("Include Prime95 SSE (if installed)"), _("Runs single-core 4-21K SSE FFT during edge confirmation for maximum boost coverage."), self.opt_p95)
        self.t_yc = self.option(c2, _("Include y-cruncher (if installed)"), _("Runs Zen 3 BKT/BBP/SFTv4 bursts during edge confirmation."), self.opt_yc)
        self.t_auto = self.option(c2, _("Apply on Windows start & sleep resume"), _("Silent elevated task with 15 s crash canary and automatic per-core WHEA self-healing."), self.opt_auto)

        self.button(ow, _("Done"), self.toggle_advanced, primary=True).pack(side="bottom", fill="x", padx=18, pady=(8, 14))
        self.select_power(self.power_mode)
        ow.update_idletasks()
        x = max(20, self.root.winfo_rootx() + (self.root.winfo_width() - ow.winfo_reqwidth()) // 2)
        y = max(20, self.root.winfo_rooty() + 60)
        ow.geometry(f"+{x}+{y}")
        apply_titlebar_theme(ow)
        ow.lift()
        ow.focus_set()

    def select_power(self, key):
        self.power_mode = key
        for k, b in self.pl_btns.items():
            on = k == key
            b._border = ACCENT if on else LINE
            b.config(bg=ACCENT_SOFT if on else SUNKEN, fg=ACCENT_INK if on else MUTED,
                     font=("Segoe UI Semibold", 9) if on else F_SMALL)
        if key == "manual":
            self.pl_man_row.pack(fill="x", padx=16, pady=(4, 8))
        else:
            self.pl_man_row.pack_forget()

    def toggle_advanced(self):
        if self.is_running:
            return
        if self.adv_open and self.opt_win is not None:
            try:
                self.co_floor_val = self.co_floor_var.get()
                self.thermal_cap_val = self.thermal_var.get()
                self.man_ppt, self.man_tdc, self.man_edc = self.ppt_var.get(), self.tdc_var.get(), self.edc_var.get()
                self.opt_weak_first = self.t_weak.get()
                self.opt_p95 = self.t_p95.get()
                self.opt_yc = self.t_yc.get()
                self.opt_auto = self.t_auto.get()
                self.opt_win.destroy()
            except Exception:
                pass
            self.opt_win = None
            self.adv_open = False
        else:
            self._build_options_popup()
            self.adv_open = True

    # ------------------------------------------------------------------ Stability Check popup
    def _build_check_popup(self):
        self.chk_win = cw = tk.Toplevel(self.root)
        cw.title(_("Stability check"))
        cw.configure(bg=SURFACE)
        cw.transient(self.root)
        cw.resizable(False, False)
        cw.protocol("WM_DELETE_WINDOW", self.toggle_check)

        tk.Label(cw, text=_("Stability check"), font=F_HEAD, fg=TEXT, bg=SURFACE, anchor="w").pack(fill="x", padx=18, pady=(14, 0))
        ci = tk.Frame(cw, bg=SURFACE, width=450)
        ci.pack(fill="both", expand=True, padx=2)
        tk.Label(ci, text=_("Checks all 8 cores with every load pattern without tuning anything: factory CO 0, your saved tuned values or your own per-core CO."),
                 font=F_SMALL, fg=MUTED, bg=SURFACE, anchor="w", justify="left", wraplength=415).pack(fill="x", padx=16, pady=(2, 8))

        seg = tk.Frame(ci, bg=SURFACE)
        seg.pack(fill="x", padx=16)
        self.chk_btns = {}
        for key, name in (("stock", _("Factory")), ("tuned", _("Tuned values")), ("custom", _("Own values"))):
            b = RoundButton(seg, text=name, font=F_SMALL, fg=MUTED, bg=SUNKEN, activebackground=LINE, radius=8, pady=5, padx=8)
            b.pack(side="left", fill="x", expand=True, padx=2)
            b.bind("<Button-1>", lambda _e, k=key: self.select_check(k))
            self.chk_btns[key] = b

        self.own_frame = tk.Frame(ci, bg=SURFACE)
        tk.Label(self.own_frame, text=_("Curve Optimizer (single value e.g. -25, or 8 per-core values):"),
                 font=F_SMALL, fg=MUTED, bg=SURFACE, anchor="w").pack(fill="x")
        self.own_co_var = tk.StringVar(value=self.own_co_val)
        tk.Entry(self.own_frame, textvariable=self.own_co_var, relief="flat", bg=SUNKEN, fg=TEXT, insertbackground=TEXT,
                 highlightbackground=LINE_STRONG, highlightthickness=1).pack(fill="x", pady=(2, 6))

        lrow = tk.Frame(self.own_frame, bg=SURFACE)
        lrow.pack(fill="x")
        self.own_ppt_var = tk.StringVar(value=self.own_ppt_val)
        self.own_tdc_var = tk.StringVar(value=self.own_tdc_val)
        self.own_edc_var = tk.StringVar(value=self.own_edc_val)
        for i, (lbl, var) in enumerate((("PPT (W)", self.own_ppt_var), ("TDC (A)", self.own_tdc_var), ("EDC (A)", self.own_edc_var))):
            tk.Label(lrow, text=lbl, font=F_SMALL, fg=MUTED, bg=SURFACE).grid(row=0, column=i, sticky="w", padx=(0, 8))
            tk.Entry(lrow, textvariable=var, width=8, justify="center", relief="flat", bg=SUNKEN, fg=TEXT,
                     insertbackground=TEXT, highlightbackground=LINE_STRONG, highlightthickness=1).grid(row=1, column=i, sticky="w", padx=(0, 8))

        crow = tk.Frame(ci, bg=SURFACE)
        crow.pack(fill="x", padx=16, pady=(10, 16))
        self.chk_anchor = crow
        tk.Label(crow, text=_("Duration (min):"), font=F_SMALL, fg=MUTED, bg=SURFACE).pack(side="left")
        self.check_min_var = tk.StringVar(value=self.check_min_val)
        tk.Entry(crow, textvariable=self.check_min_var, width=5, justify="center", relief="flat", bg=SUNKEN, fg=TEXT,
                 insertbackground=TEXT, highlightbackground=LINE_STRONG, highlightthickness=1).pack(side="left", padx=6)
        self.button(crow, _("Start check"), self.start_check, primary=True).pack(side="right")
        self.select_check(self.check_mode)
        cw.update_idletasks()
        x = max(20, self.root.winfo_rootx() + (self.root.winfo_width() - cw.winfo_reqwidth()) // 2)
        y = max(20, self.root.winfo_rooty() + 80)
        cw.geometry(f"+{x}+{y}")
        apply_titlebar_theme(cw)
        cw.lift()
        cw.focus_set()

    def select_check(self, key):
        self.check_mode = key
        for k, b in self.chk_btns.items():
            on = k == key
            b._border = ACCENT if on else LINE
            b.config(bg=ACCENT_SOFT if on else SUNKEN, fg=ACCENT_INK if on else MUTED,
                     font=("Segoe UI Semibold", 9) if on else F_SMALL)
        if key == "custom":
            self.own_frame.pack(fill="x", padx=16, pady=(8, 0), before=self.chk_anchor)
        else:
            self.own_frame.pack_forget()

    def toggle_check(self):
        if self.is_running:
            return
        if self.chk_open and self.chk_win is not None:
            try:
                self.own_co_val = self.own_co_var.get()
                self.own_ppt_val = self.own_ppt_var.get()
                self.own_tdc_val = self.own_tdc_var.get()
                self.own_edc_val = self.own_edc_var.get()
                self.check_min_val = self.check_min_var.get()
                self.chk_win.destroy()
            except Exception:
                pass
            self.chk_win = None
            self.chk_open = False
        else:
            self._build_check_popup()
            self.chk_open = True

    # ------------------------------------------------------------------ Stress Pack & PawnIO popup
    def _ui(self, fn):
        try:
            self.root.after(0, fn)
        except Exception:
            pass

    def refresh_pack_status(self):
        def work():
            st = stress_pack.status(autotuner.WORK_DIR)
            self._ui(lambda: self._apply_pack_status(st))
        threading.Thread(target=work, daemon=True).start()

    def _apply_pack_status(self, st):
        self.pack_st = st
        extras = []
        if st.get("prime95_ok"):
            extras.append("Prime95")
        if st.get("ycruncher_ok"):
            extras.append("y-cruncher")
        if st.get("pawnio_ok"):
            self.pack_led.set(LED_OK)
            txt = _("Ready") + (f" (+ {', '.join(extras)})" if extras else "")
            self.pack_text.config(text=txt, fg=TEXT)
            self.pack_btn.config(text=_("Options …"))
        else:
            self.pack_led.set(LED_WARN)
            self.pack_text.config(text=_("PawnIO setup needed"), fg=MUTED)
            self.pack_btn.config(text=_("Set up …"))
        if self.pack_win is not None:
            self._fill_pack_popup()

    def open_pack_popup(self):
        if self.is_running:
            return
        if self.pack_win is not None:
            self.pack_win.lift()
            return
        self.pack_win = w = tk.Toplevel(self.root)
        w.title(_("Stress Pack & PawnIO"))
        w.configure(bg=SURFACE)
        w.transient(self.root)
        w.resizable(False, False)
        w.protocol("WM_DELETE_WINDOW", self._close_pack_popup)
        self.pack_body = tk.Frame(w, bg=SURFACE, width=470)
        self.pack_body.pack(fill="both", expand=True, padx=20, pady=16)
        self._fill_pack_popup()
        w.update_idletasks()
        x = self.root.winfo_rootx() + max(0, (self.root.winfo_width() - w.winfo_reqwidth()) // 2)
        y = self.root.winfo_rooty() + 60
        w.geometry(f"+{x}+{y}")
        apply_titlebar_theme(w)
        w.focus_set()

    def _close_pack_popup(self):
        if self.pack_busy:
            return
        if self.pack_win is not None:
            self.pack_win.destroy()
        self.pack_win = None

    def _fill_pack_popup(self, msg=None, msg_color=None):
        b = self.pack_body
        for c in b.winfo_children():
            c.destroy()
        st = self.pack_st or stress_pack.status(autotuner.WORK_DIR)
        cands = st.get("local_candidates") or {}

        tk.Label(b, text=_("Stress Pack & PawnIO"), font=F_HEAD, fg=TEXT, bg=SURFACE, anchor="w").pack(fill="x")
        tk.Label(b, text=_(
            "Built-in x3d_stress.exe (C++ bit-exact Boost-Trap, Transients, 3D V-Cache, SSE FFT, AVX2 & Resonance) is "
            "ready out of the box. Everything below downloads directly from the official sources with one click – no browser needed."
        ), font=F_SMALL, fg=MUTED, bg=SURFACE, anchor="w", justify="left", wraplength=440).pack(fill="x", pady=(4, 8))

        all_ready = st.get("pawnio_ok") and st.get("prime95_ok") and st.get("ycruncher_ok")
        if not all_ready:
            self.button(b, _("1-Click Setup All (PawnIO + Prime95 + y-cruncher)"),
                        lambda: self._run_pack_job(stress_pack.install_all_packs), primary=True).pack(fill="x", padx=16, pady=(0, 8))

        # Section 1: PawnIO
        self._group(b, _("1. PawnIO Driver & RyzenSMU Module (Required for Live SMU)"))
        p_ok = st.get("pawnio_ok")
        p_dll = bool(st.get("pawnio_dll"))
        p_mod = bool(st.get("ryzensmu_mod"))
        tk.Label(b, text=(_("Status: Ready") if p_ok else
                          (_("Driver: OK · Missing RyzenSMU.bin") if p_dll and not p_mod else _("PawnIO driver not installed yet."))),
                 font=F_SMALL, fg=TAG_OK if p_ok else TAG_WARN, bg=SURFACE, anchor="w").pack(fill="x", padx=16, pady=(0, 4))
        prow = tk.Frame(b, bg=SURFACE)
        prow.pack(fill="x", padx=16, pady=(0, 6))
        if not p_ok:
            self.button(prow, _("Download & install PawnIO"),
                        lambda: self._run_pack_job(stress_pack.install_pawnio)).pack(side="left", fill="x", expand=True, padx=(0, 4))
            self.button(prow, _("Download RyzenSMU.bin"),
                        lambda: self._run_pack_job(stress_pack.download_ryzensmu_module)).pack(side="left", fill="x", expand=True, padx=(4, 0))
        else:
            self.button(prow, _("Update RyzenSMU.bin"),
                        lambda: self._run_pack_job(stress_pack.download_ryzensmu_module)).pack(side="left", fill="x", expand=True)

        # Section 2: Prime95 (optional precision engine)
        self._group(b, _("2. Prime95 SSE Engine (Optional – Max Single-Core Boost)"))
        tk.Label(b, text=_("Status: Installed") if st.get("prime95_ok") else _("Status: Not installed (optional)"),
                 font=F_SMALL, fg=TAG_OK if st.get("prime95_ok") else MUTED, bg=SURFACE, anchor="w").pack(fill="x", padx=16, pady=(0, 4))
        r95 = tk.Frame(b, bg=SURFACE)
        r95.pack(fill="x", padx=16, pady=(0, 6))
        if not st.get("prime95_ok"):
            self.button(r95, _("Download Prime95"),
                        lambda: self._run_pack_job(stress_pack.install_prime95)).pack(side="left", fill="x", expand=True, padx=(0, 4))
            if cands.get("prime95"):
                self.button(r95, _("Import local Prime95"),
                            lambda p=cands["prime95"]: self._import_pack("prime95", p)).pack(side="left", fill="x", expand=True, padx=(0, 4))
            self.button(r95, _("Select folder …"), lambda: self._browse_pack("prime95")).pack(side="left", fill="x", expand=True)
        else:
            self.button(r95, _("Remove Prime95"), lambda: self._remove_pack("prime95")).pack(side="left", fill="x", expand=True)

        # Section 3: y-cruncher (optional precision engine)
        self._group(b, _("3. y-cruncher Engine (Optional – BKT / BBP / SFTv4)"))
        tk.Label(b, text=_("Status: Installed") if st.get("ycruncher_ok") else _("Status: Not installed (optional)"),
                 font=F_SMALL, fg=TAG_OK if st.get("ycruncher_ok") else MUTED, bg=SURFACE, anchor="w").pack(fill="x", padx=16, pady=(0, 4))
        ryc = tk.Frame(b, bg=SURFACE)
        ryc.pack(fill="x", padx=16, pady=(0, 8))
        if not st.get("ycruncher_ok"):
            self.button(ryc, _("Download y-cruncher"),
                        lambda: self._run_pack_job(stress_pack.install_ycruncher)).pack(side="left", fill="x", expand=True, padx=(0, 4))
            if cands.get("ycruncher"):
                self.button(ryc, _("Import local y-cruncher"),
                            lambda p=cands["ycruncher"]: self._import_pack("ycruncher", p)).pack(side="left", fill="x", expand=True, padx=(0, 4))
            self.button(ryc, _("Select folder …"), lambda: self._browse_pack("ycruncher")).pack(side="left", fill="x", expand=True)
        else:
            self.button(ryc, _("Remove y-cruncher"), lambda: self._remove_pack("ycruncher")).pack(side="left", fill="x", expand=True)

        self.pack_bar = AppleProgressBar(b, height=8, bg=SURFACE)
        self.pack_msg = tk.Label(b, text=msg or "", font=F_SMALL, fg=msg_color or MUTED, bg=SURFACE,
                                 anchor="w", justify="left", wraplength=440)
        if msg:
            self.pack_msg.pack(fill="x", padx=16, pady=(2, 6))

        foot = tk.Frame(b, bg=SURFACE)
        foot.pack(fill="x", padx=16, pady=(6, 0))
        self.pack_foot = foot
        self.button(foot, _("Self-test x3d_stress (5 s)"), self._selftest_stress).pack(side="left", fill="x", expand=True, padx=(0, 4))
        self.button(foot, _("Close"), self._close_pack_popup).pack(side="left", fill="x", expand=True, padx=(4, 0))

    def _run_pack_job(self, fn):
        if self.pack_busy or self.is_running:
            return
        self.pack_busy = True
        if self.pack_win:
            self.pack_msg.config(text=_("Downloading & setting up …"), fg=MUTED)
            self.pack_msg.pack(fill="x", padx=16, pady=(2, 4), before=self.pack_foot)
            self.pack_bar.pack(fill="x", padx=16, pady=(0, 8), before=self.pack_foot)
            self.pack_bar.set(0.05)

        def prog(frac, text):
            def upd():
                if self.pack_win and hasattr(self, "pack_bar"):
                    self.pack_bar.set(frac)
                    self.pack_msg.config(text=text, fg=MUTED)
            self._ui(upd)

        def work():
            ok, msg = fn(autotuner.WORK_DIR, progress=prog, log=self.append_log)
            st = stress_pack.status(autotuner.WORK_DIR)
            def done():
                self.pack_busy = False
                self._apply_pack_status(st)
                self.refresh_status()
                self.write_log(f"[PACK] {msg}")
                if self.pack_win:
                    self._fill_pack_popup(msg, TAG_OK if ok else TAG_ERR)
            self._ui(done)
        threading.Thread(target=work, daemon=True).start()

    def _import_pack(self, kind, src):
        ok, msg = stress_pack.import_folder(autotuner.WORK_DIR, kind, src)
        self.write_log(f"[PACK] {msg}")
        self.refresh_pack_status()
        if self.pack_win:
            self.root.after(150, lambda: self._fill_pack_popup(msg, TAG_OK if ok else TAG_ERR))

    def _browse_pack(self, kind):
        folder = filedialog.askdirectory(title=f"Select {kind} folder", parent=self.pack_win)
        if folder:
            self._import_pack(kind, folder)

    def _remove_pack(self, kind):
        stress_pack.remove_pack(autotuner.WORK_DIR, kind)
        self.write_log(f"[PACK] Removed {kind}.")
        self.refresh_pack_status()

    def _selftest_stress(self):
        self.pack_busy = True
        if self.pack_win:
            self._fill_pack_popup(_("Running 5 s bit-exact self-test on x3d_stress.exe …"), MUTED)
        def work():
            try:
                p = subprocess.run([autotuner.STRESS_EXE, "--mode", "full", "--core", "0", "--seconds", "5"],
                                   capture_output=True, text=True, timeout=30, creationflags=CREATE_NO_WINDOW if os.name == "nt" else 0)
                lines = [l for l in (p.stdout or "").splitlines() if l.startswith("{")]
                r = json.loads(lines[-1]) if lines else {"ok": False, "failed_stage": "no output"}
            except Exception as e:
                r = {"ok": False, "failed_stage": str(e)}
            def done():
                self.pack_busy = False
                if r.get("ok"):
                    m = _("OK – {cycles} cycles verified bit-for-bit ({gops:.2f} GOPS, 0 errors).").format(
                        cycles=r.get("cycles", 0), gops=r.get("gops", 0.0))
                    self.write_log(f"[OK] x3d_stress self-test: {m}")
                    if self.pack_win:
                        self._fill_pack_popup(m, TAG_OK)
                else:
                    m = _("Self-test failed: {why}").format(why=r.get("failed_stage", "error"))
                    self.write_log(f"[ERROR] {m}")
                    if self.pack_win:
                        self._fill_pack_popup(m, TAG_ERR)
            self.root.after(0, done)
        threading.Thread(target=work, daemon=True).start()

    # ------------------------------------------------------------------ selection & status
    def select_goal(self, key):
        if self.is_running:
            return
        self.goal = key
        for k, name, hint in _goals():
            b = self.goal_btns[k]
            on = k == key
            b._border = ACCENT if on else LINE
            b.config(bg=ACCENT_SOFT if on else SUNKEN, activebackground=ACCENT_SOFT_HI if on else LINE_STRONG,
                     fg=ACCENT_INK if on else MUTED, activeforeground=ACCENT_INK if on else TEXT,
                     font=F_BODY_B if on else F_BODY)
            if on:
                self.goal_hint.config(text=hint)
        self._update_start_hint()

    def select_preset(self, key):
        if self.is_running:
            return
        self.preset = key
        for k, name, hint in _presets():
            b = self.preset_btns[k]
            on = k == key
            b._border = ACCENT if on else LINE
            b.config(bg=ACCENT_SOFT if on else SUNKEN, activebackground=ACCENT_SOFT_HI if on else LINE_STRONG,
                     fg=ACCENT_INK if on else MUTED, activeforeground=ACCENT_INK if on else TEXT,
                     font=F_BODY_B if on else F_BODY)
            if on:
                self.preset_hint.config(text=hint)
        self._update_start_hint()

    def _update_start_hint(self):
        mins = {"rock_solid": "14–19", "balanced": "8–11", "aggressive": "5–7"}.get(self.preset, "9")
        self.start_hint.config(text=_("Estimated time: about {m} minutes. Leave the PC idle during tuning.").format(m=mins))

    def refresh_status(self):
        def work():
            info = autotuner.detect_cpu_info()
            self._ui(lambda: self._apply_status(info))
        threading.Thread(target=work, daemon=True).start()

    def _apply_status(self, info):
        self.cpu_info = info or {}
        if not info or not info.get("ok"):
            self.status_led.set(LED_BAD)
            self.status_lbl.config(text=_("Bridge missing or failed"), fg=TAG_ERR)
            return
        brand = info.get("brand") or "Unknown CPU"
        if not info.get("is_5800x3d"):
            self.status_led.set(LED_BAD)
            self.status_lbl.config(text=_("Not a 5800X3D: {cpu}").format(cpu=brand[:28]), fg=TAG_ERR)
            self.start_btn.config(state="disabled")
            self.set_headline(
                _("Unsupported CPU"),
                _("This tuner is built exclusively for AMD Ryzen 7 5800X3D.\nDetected: {cpu}").format(cpu=brand),
            )
            return
        self.start_btn.config(state="normal")
        if not info.get("admin"):
            self.status_led.set(LED_WARN)
            self.status_lbl.config(text=_("Ryzen 7 5800X3D · Run as Administrator"), fg=TAG_WARN)
            if not self.is_running:
                self.start_btn.config(text=_("Restart as Administrator"), command=self.relaunch_as_admin)
        elif not info.get("pawnio_ready"):
            self.status_led.set(LED_WARN)
            self.status_lbl.config(text=_("Ryzen 7 5800X3D · Set up PawnIO"), fg=TAG_WARN)
            if not self.is_running:
                self.start_btn.config(text=_("1-Click Setup (PawnIO)"), command=self.open_pack_popup)
        else:
            self.status_led.set(LED_OK)
            self.status_lbl.config(text=_("Ryzen 7 5800X3D · Ready"), fg=TEXT)
            if not self.is_running:
                self.start_btn.config(text=_("Start"), command=self.start_tuning)
        # Pre-display AMD hardware CPPC ranks on idle cells if no saved result is active yet
        ranks = info.get("cppc_ranks")
        if info.get("cppc_ok") and isinstance(ranks, list) and len(ranks) == 8 and not self._last_result and not self.is_running:
            for c, cr in enumerate(ranks):
                rnum = sum(1 for x in ranks if x > cr) + 1
                self._render_core_cell({"id": c, "cppc_rank": cr, "rank_num": rnum})

    def set_headline(self, title, sub=""):
        self.headline.config(text=title)
        self.subline.config(text=sub)

    def set_phase(self, active_key):
        order = [k for k, _ in _phases()]
        idx = order.index(active_key) if active_key in order else -1
        for i, key in enumerate(order):
            led, lbl, _txt = self.phase_w[key]
            if idx < 0:
                led.set(LED_OFF)
                lbl.config(fg=FAINT)
            elif i < idx or active_key == "completed":
                led.set(LED_OK)
                lbl.config(fg=TEXT)
            elif i == idx:
                led.set(ACCENT)
                lbl.config(fg=ACCENT_INK)
            else:
                led.set(LED_OFF)
                lbl.config(fg=FAINT)
        pt = _phase_text()
        if active_key in pt and active_key != "completed":
            self.set_headline(*pt[active_key])

    # ------------------------------------------------------------------ Core Matrix live updates
    def _render_core_cell(self, cs):
        c = int(cs.get("id", 0))
        if c not in self.core_cells:
            return
        self._core_cache[c].update(cs)
        cell = self.core_cells[c]
        co = int(self._core_cache[c].get("co", 0))
        tier = self._core_cache[c].get("tier", "–")
        dvid = float(self._core_cache[c].get("delta_vid_mv", 0.0))
        st = self._core_cache[c].get("status", "idle")

        cell["co"].config(text=f"{co:+d}" if co != 0 else "0", fg=ACCENT_INK if co < 0 else TEXT)
        tier_colors = {"Gold": LED_OK, "Silver": ACCENT_INK, "Bronze": "#E09F5A"}
        cell["tier"].config(text=_(tier) if tier in tier_colors else "–", fg=tier_colors.get(tier, FAINT))
        cppc = self._core_cache[c].get("cppc_rank")
        rnum = self._core_cache[c].get("rank_num")
        gops = float(self._core_cache[c].get("gops", 0.0))
        if cppc is not None and rnum is not None:
            sub_txt = f"★#{rnum}·C{cppc}" if rnum == 1 else f"#{rnum}·C{cppc}"
        elif cppc is not None:
            sub_txt = f"CPPC {cppc}"
        elif gops > 0:
            sub_txt = f"{gops:.1f} G"
        elif tier in tier_colors:
            sub_txt = f"+{dvid:.0f}"
        else:
            sub_txt = ""
        cell["vid"].config(text=sub_txt)

        led_map = {
            "idle": LED_OFF, "profiling": ACCENT, "ranked": LED_OFF, "testing": ACCENT,
            "bisect": LED_WARN, "confirm": ACCENT, "hardening": ACCENT, "done": LED_OK, "adjusted": LED_WARN,
        }
        cell["led"].set(led_map.get(st, LED_OFF))
        border_col = ACCENT if st in ("testing", "profiling", "confirm", "hardening") else (LED_WARN if st == "adjusted" else LINE)
        cell["box"].config(highlightbackground=border_col)

    def on_core_update(self, cs):
        self.root.after(0, lambda d=dict(cs): self._render_core_cell(d))

    def on_telemetry(self, t):
        def upd():
            if t.get("tdie_c"):
                self.metric["tdie_c"].set(f"{t['tdie_c']:.1f} °C")
            if t.get("pkg_power_w"):
                self.metric["pkg_power_w"].set(f"{t['pkg_power_w']:.0f} W")
            if t.get("max_mhz"):
                self.metric["max_mhz"].set(f"{t['max_mhz']:.0f} MHz")
            cores = t.get("cores") or []
            if cores:
                avg_co = sum(int(x.get("co", 0)) for x in cores) / len(cores)
                self.metric["active_co"].set(f"{avg_co:.1f}")
        self.root.after(0, upd)

    def on_progress(self, frac, stage, rem_s):
        def upd():
            self.progress.set(frac)
            self.progress_pct.config(text=f"{int(round(frac * 100))} %")
            if rem_s > 60:
                self.eta_lbl.config(text=_("~{m} min left").format(m=max(1, rem_s // 60)))
            elif rem_s > 0:
                self.eta_lbl.config(text=_("~{s} s left").format(s=rem_s))
            else:
                self.eta_lbl.config(text="")
            if stage:
                self.set_phase(stage)
        self.root.after(0, upd)

    # ------------------------------------------------------------------ logging
    def write_log(self, msg):
        tag = None
        if "[OK]" in msg or "[DONE]" in msg:
            tag = "ok"
        elif "[ERROR]" in msg or "FAIL" in msg:
            tag = "err"
        elif "[STRETCH]" in msg or "[WARN]" in msg or "[HEAL]" in msg or "[SAFE]" in msg:
            tag = "warn"
        elif "===" in msg:
            tag = "hdr"
        elif "GOPS" in msg or "ΔVID" in msg or "[Prime95" in msg or "[y-cruncher" in msg:
            tag = "tele"
        self.log_text.config(state="normal")
        self.log_text.insert("end", msg + "\n", tag)
        self.log_text.see("end")
        self.log_text.config(state="disabled")
        self.lastline.config(text=msg[:110])

    def append_log(self, msg):
        self.root.after(0, lambda m=msg: self.write_log(m))

    def toggle_details(self):
        self.details_open = not self.details_open
        if self.details_open:
            self.log_frame.pack(fill="both", expand=True, pady=(0, 4))
            self.details_lbl.config(text=_("▾  Hide technical details"))
        else:
            self.log_frame.pack_forget()
            self.details_lbl.config(text=_("▸  Show technical details"))

    # ------------------------------------------------------------------ tuning execution
    def preflight_dialog(self):
        items = preflight.scan()
        if not items:
            return True
        listing = "\n".join(f"• {e['name']}: {e['reason']}" for e in items[:10])
        ans = messagebox.askyesnocancel(
            _("Background programs found"),
            _("These programs can distort 5800X3D boost measurements or fight over SMU access:\n\n{list}\n\n"
              "Close them now? (Yes = close & start, No = start anyway, Cancel = abort)").format(list=listing),
            parent=self.root,
        )
        if ans is None:
            return False
        if ans:
            left = preflight.close(items)
            if left:
                self.write_log(f"[WARN] Still running after force-close: {', '.join(left)}")
                cont = messagebox.askyesno(
                    _("Background programs found"),
                    _("Still running (protected/service): {left}\n\nStart tuning anyway?").format(left=", ".join(left)),
                    parent=self.root,
                )
                if not cont:
                    return False
        return True

    def start_tuning(self):
        if self.is_running:
            return
        if not autotuner.is_admin():
            messagebox.showwarning(_("Administrator required"),
                                   _("Please start Ryzen 7 5800X3D Sweet-Spot Tuner as Administrator so it can talk to PawnIO and the CPU SMU."),
                                   parent=self.root)
            return
        info = autotuner.detect_cpu_info()
        self._apply_status(info)
        if not info.get("is_5800x3d"):
            messagebox.showerror(_("Unsupported CPU"),
                                 _("This tuner is built exclusively for AMD Ryzen 7 5800X3D.\nDetected: {cpu}").format(cpu=info.get("brand", "unknown")),
                                 parent=self.root)
            return
        if not info.get("pawnio_ready"):
            messagebox.showinfo(_("PawnIO required"),
                                _("PawnIO driver or RyzenSMU.bin is not set up yet.\nOpening the Stress Pack & PawnIO setup window now."),
                                parent=self.root)
            self.open_pack_popup()
            return
        if not self.preflight_dialog():
            return

        self.is_running = True
        self._last_result = None
        self.share_row.pack_forget()
        self.info_bios_link.pack_forget()
        self.start_btn.config(text=_("Stop"), command=self.stop_tuning, bg=LED_BAD, activebackground="#C22B30", fg="#FFFFFF")
        self.log_text.config(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.config(state="disabled")
        for c in range(8):
            self._render_core_cell({"id": c, "tier": "–", "delta_vid_mv": 0.0, "co": 0, "status": "idle"})

        try:
            co_floor = int(self.co_floor_val)
        except ValueError:
            co_floor = -30
        try:
            tcap = float(self.thermal_cap_val)
        except ValueError:
            tcap = 88.0
        try:
            man_lim = (int(self.man_ppt), int(self.man_tdc), int(self.man_edc))
        except ValueError:
            man_lim = smart_engine.STOCK_LIMITS

        def worker():
            res = None
            err = None
            try:
                self.tuner = autotuner.X3DAutoTuner(
                    log_callback=self.append_log,
                    telemetry_callback=self.on_telemetry,
                    core_callback=self.on_core_update,
                    progress_callback=self.on_progress,
                    preset=self.preset,
                    goal=self.goal,
                    co_floor=co_floor,
                    thermal_cap_c=tcap,
                    power_mode=self.power_mode,
                    manual_limits=man_lim,
                    autostart=self.opt_auto,
                    use_prime95=self.opt_p95,
                    use_ycruncher=self.opt_yc,
                    weak_first=self.opt_weak_first,
                )
                res = self.tuner.run_tuning()
            except Exception as e:
                err = str(e)
                try:
                    with open(autotuner.LOG_FILE, "a", encoding="utf-8") as lf:
                        lf.write(f"[ERROR] {err}\n")
                except OSError:
                    pass
                self.append_log(f"[ERROR] {err}")
                try:
                    autotuner.run_bridge(["--reset"])
                except Exception:
                    pass

            def finish():
                self.is_running = False
                self.start_btn.config(text=_("Start"), command=self.start_tuning, bg=ACCENT,
                                      activebackground=ACCENT_HI, fg=PRIMARY_FG, activeforeground=PRIMARY_FG)
                if err:
                    self.set_phase(None)
                    self.set_headline(_("Tuning stopped"), err)
                elif res and res.get("ok") and res.get("stable"):
                    self._last_result = res
                    self.show_result(res, last=False)
                elif res and res.get("aborted"):
                    self.set_phase(None)
                    self.set_headline(_("Stopped"), _("Factory settings restored (CO 0, 142 W / 95 A / 140 A)."))
                else:
                    self.set_phase(None)
                    self.set_headline(_("Not stable"), _("Restored factory values safely. Open technical details for diagnostics."))
            self.root.after(0, finish)

        threading.Thread(target=worker, daemon=True).start()

    def stop_tuning(self):
        if self.tuner:
            self.tuner.stop_event.set()
            self.write_log("[i] Stop requested – finishing current step and restoring safe state ...")

    def start_check(self):
        if self.is_running:
            return
        if not self.cpu_info.get("is_5800x3d"):
            messagebox.showerror(
                _("Unsupported CPU"),
                _("This tuner is built exclusively for AMD Ryzen 7 5800X3D.\nDetected: {cpu}").format(
                    cpu=self.cpu_info.get("brand", "unknown")
                ),
                parent=self.chk_win or self.root,
            )
            return
        if not autotuner.is_admin() or not self.cpu_info.get("pawnio_ready"):
            messagebox.showwarning(_("Not ready"), _("Run as Administrator with PawnIO set up first."), parent=self.chk_win)
            return
        mode = self.check_mode
        try:
            mins = max(1, min(240, int(self.check_min_var.get())))
        except ValueError:
            mins = 5
        custom_co = [0] * 8
        custom_lim = smart_engine.STOCK_LIMITS
        if mode == "custom":
            try:
                parts = [int(x.strip()) for x in self.own_co_var.get().replace(" ", ",").split(",") if x.strip()]
                if len(parts) == 1:
                    custom_co = [max(-30, min(0, parts[0]))] * 8
                elif len(parts) == 8:
                    custom_co = [max(-30, min(0, v)) for v in parts]
                else:
                    raise ValueError
                custom_lim = (int(self.own_ppt_var.get()), int(self.own_tdc_var.get()), int(self.own_edc_var.get()))
            except ValueError:
                messagebox.showwarning(_("Stability check"), _("Enter 1 CO value (e.g. -25) or 8 comma-separated values (-30..0)."), parent=self.chk_win)
                return

        self.toggle_check()
        self.is_running = True
        self.start_btn.config(text=_("Stop"), command=self.stop_tuning, bg=LED_BAD, activebackground="#C22B30", fg="#FFFFFF")
        self.set_headline(_("Running stability check"), _("Testing all 8 cores with every load pattern ({m} min) ...").format(m=mins))

        def worker():
            res = None
            try:
                self.tuner = autotuner.X3DAutoTuner(
                    log_callback=self.append_log, telemetry_callback=self.on_telemetry,
                    core_callback=self.on_core_update, progress_callback=self.on_progress,
                    autostart=self.opt_auto,
                )
                res = self.tuner.run_check(mode=mode, custom_co=custom_co, custom_limits=custom_lim, minutes=mins)
            except Exception as e:
                self.append_log(f"[ERROR] Stability check failed: {e}")

            def done():
                self.is_running = False
                self.start_btn.config(text=_("Start"), command=self.start_tuning, bg=ACCENT,
                                      activebackground=ACCENT_HI, fg=PRIMARY_FG, activeforeground=PRIMARY_FG)
                if res and res.get("ok"):
                    self.set_phase("completed")
                    self.set_headline(_("Stability check: STABLE"),
                                      _("Zero errors & zero WHEA events in {m} min (max {t} °C).").format(m=mins, t=res.get("max_temp", 0)))
                    if mode == "custom" and messagebox.askyesno(
                        _("Keep these values?"),
                        _("CO {co} was stable.\n\nApply now and at every Windows start?").format(co=res["co"]),
                        parent=self.root,
                    ):
                        threading.Thread(target=self.tuner.keep_checked_values, daemon=True).start()
                elif res and res.get("ok") is False:
                    self.set_phase(None)
                    self.set_headline(_("Stability check: NOT STABLE"), res.get("why", ""))
                else:
                    self.set_phase(None)
                    self.set_headline(_("Check stopped"), (res or {}).get("why", ""))
            self.root.after(0, done)

        threading.Thread(target=worker, daemon=True).start()

    # ------------------------------------------------------------------ Results, factory reset & crash notice
    def show_result(self, r, last=False):
        co = r.get("co", [0] * 8)
        lim = r.get("limits", {"ppt_w": 142, "tdc_a": 95, "edc_a": 140})
        g = r.get("gains", {})
        ranked = r.get("weak_cores") or []
        for entry in ranked:
            c = entry["id"]
            self._render_core_cell({
                "id": c, "tier": entry["tier"], "delta_vid_mv": entry["delta_vid_mv"],
                "cppc_rank": entry.get("cppc_rank"), "rank_num": entry.get("rank_num"),
                "gops": entry.get("gops", 0.0), "co": co[c], "status": "done",
            })
        avg_co = sum(co) / 8.0
        self.metric["active_co"].set(f"{avg_co:.1f}")
        if r.get("tuned"):
            self.metric["tdie_c"].set(f"{r['tuned'].get('tdie_c', 0):.1f} °C")
            self.metric["pkg_power_w"].set(f"{r['tuned'].get('pkg_power_w', 0):.0f} W")
            self.metric["max_mhz"].set(f"{r['tuned'].get('max_mhz', 0):.0f} MHz")

        self.set_phase("completed")
        self.progress.set(1.0)
        self.progress_pct.config(text="100 %")
        self.set_headline(
            _("Your 5800X3D Sweet-Spot is active") if not last else _("Last verified Sweet-Spot active"),
            _("CO: {co}  ·  PPT {ppt} W / TDC {tdc} A / EDC {edc} A").format(
                co=", ".join(str(x) for x in co), ppt=lim["ppt_w"], tdc=lim["tdc_a"], edc=lim["edc_a"]
            ),
        )
        self.info_title.config(text=_("Measured before vs. after"))
        base = r.get("baseline") or {}
        tuned = r.get("tuned") or {}
        if base.get("tdie_c") and tuned.get("tdie_c"):
            t_str = f"{base['tdie_c']:.1f} → {tuned['tdie_c']:.1f} °C ({g.get('delta_temp_c', 0.0):+.1f} °C)"
        else:
            t_str = f"{g.get('delta_temp_c', 0.0):+.1f} °C"
        if base.get("pkg_power_w") and tuned.get("pkg_power_w"):
            w_str = f"{base['pkg_power_w']:.0f} → {tuned['pkg_power_w']:.0f} W ({g.get('delta_power_w', 0.0):+.1f} W)"
        else:
            w_str = f"{g.get('delta_power_w', 0.0):+.1f} W"

        guards = r.get("stretch_guards") or []
        guard_line = ""
        if guards:
            g_items = ", ".join(
                f"C{x['core']} ({x['from_co']} → {x['to_co']}" + (f", +{x['mhz_delta']} MHz" if x.get("mhz_delta") else "") + ")"
                for x in guards
            )
            guard_line = "\n" + _("Clock-Stretching Guard saved: {items}").format(items=g_items)

        self.info_text.config(text=_(
            "Temperature: {t}  |  Power: {w}  |  Speed: {dp:+.1f} %  |  Efficiency: {de:+.1f} %\n"
            "Per-Core CO: {co}{guard}\n"
            "Values are applied automatically on Windows logon & sleep resume (with Crash Canary + WHEA Self-Healing), "
            "or copy them into your BIOS from BIOS_Manuelle_Werte.txt."
        ).format(
            t=t_str, w=w_str,
            dp=g.get("perf_pct", 0.0), de=g.get("eff_pct", 0.0),
            co=" / ".join(f"C{i}:{v}" for i, v in enumerate(co)),
            guard=guard_line,
        ))
        self.info_bios_link.pack(anchor="w", padx=18, pady=(0, 10))
        self.share_row.pack(fill="x", pady=(8, 0))

    def show_last_result(self):
        try:
            with open(autotuner.STATE_FILE, encoding="utf-8") as f:
                st = json.load(f)
            r = st.get("result_plain")
            if st.get("phase") == "completed" and isinstance(r, dict) and r.get("ok"):
                self._last_result = r
                self.show_result(r, last=True)
        except Exception:
            pass

    def show_interrupted_run(self):
        pr = smart_engine.load_profile(autotuner.WORK_DIR).get("probe")
        if not pr:
            return
        messagebox.showinfo(
            _("Last run interrupted"),
            _("The previous tuning run was interrupted during a test on Core {c} at CO {co} ({t}).\n\n"
              "Your CPU is running at factory values now. Just press Start again – the tuner automatically remembers "
              "this crash point and keeps Core {c} safely away from it.").format(
                c=pr.get("core"), co=pr.get("co"), t=pr.get("t", "?")
            ),
            parent=self.root,
        )

    def reset_to_factory(self):
        if self.is_running:
            return
        if self.cpu_info and not self.cpu_info.get("is_5800x3d"):
            messagebox.showerror(
                _("Unsupported CPU"),
                _("This tuner is built exclusively for AMD Ryzen 7 5800X3D.\nDetected: {cpu}").format(
                    cpu=self.cpu_info.get("brand", "unknown")
                ),
                parent=self.root,
            )
            return
        r = autotuner.run_bridge(["--reset"])
        autotuner.remove_autostart()
        self._last_result = None
        self.share_row.pack_forget()
        self.info_bios_link.pack_forget()
        for c in range(8):
            self._render_core_cell({"id": c, "tier": "–", "delta_vid_mv": 0.0, "co": 0, "status": "idle"})
        self.set_phase(None)
        self.progress.set(0.0)
        self.progress_pct.config(text="0 %")
        if r.get("ok"):
            self.write_log("[OK] Restored factory settings (CO 0 all cores, 142 W / 95 A / 140 A) and removed startup task.")
            self.set_headline(_("Back to factory"), _("All 8 cores set to CO 0, stock limits restored and startup task removed."))
        else:
            self.write_log(f"[WARN] Startup task removed; SMU reset note: {r.get('error', 'PawnIO not active')}")
            self.set_headline(_("Startup task removed"), _("On next reboot your CPU runs at BIOS defaults."))

    # ------------------------------------------------------------------ Export / Copy / Share
    def open_bios_file(self):
        if os.path.isfile(autotuner.BIOS_EXPORT_FILE):
            os.startfile(autotuner.BIOS_EXPORT_FILE)
        else:
            messagebox.showinfo(_("BIOS values"), _("Run tuning first to generate BIOS_Manuelle_Werte.txt."), parent=self.root)

    def open_debug_log(self):
        if os.path.isfile(autotuner.LOG_FILE):
            os.startfile(autotuner.LOG_FILE)

    def copy_log(self):
        txt = self.log_text.get("1.0", "end-1c")[-4000:]
        self.root.clipboard_clear()
        self.root.clipboard_append(txt)
        self.lastline.config(text=_("Log copied to clipboard."))

    def copy_result(self):
        r = self._last_result
        if not r:
            return
        co = r["co"]
        lim = r["limits"]
        g = r.get("gains", {})
        txt = (
            f"AMD Ryzen 7 5800X3D Sweet-Spot Tuner {APP_VERSION} ({r.get('preset')} / {r.get('goal')})\n"
            f"Per-Core CO: {', '.join(f'C{i}:{v}' for i, v in enumerate(co))}\n"
            f"Limits: PPT {lim['ppt_w']} W / TDC {lim['tdc_a']} A / EDC {lim['edc_a']} A\n"
            f"Gains: Temp {g.get('delta_temp_c', 0):+.1f} °C | Power {g.get('delta_power_w', 0):+.1f} W | "
            f"Perf {g.get('perf_pct', 0):+.1f}% | Efficiency {g.get('eff_pct', 0):+.1f}%"
        )
        self.root.clipboard_clear()
        self.root.clipboard_append(txt)
        self.lastline.config(text=_("Result copied to clipboard."))

    def share_gitlab(self):
        r = self._last_result
        if not r:
            return
        title = urllib.parse.quote(f"5800X3D Result ({r.get('preset')} / {r.get('goal')})")
        body = urllib.parse.quote(
            f"Per-Core CO: `{r['co']}`\n"
            f"Limits: `{r['limits']}`\n"
            f"Gains: `{r.get('gains')}`\n"
        )
        webbrowser.open(f"{GITLAB_REPO_URL}/-/issues/new?issue[title]={title}&issue[description]={body}")


def main():
    if os.name == "nt":
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    root = tk.Tk()
    X3DSweetSpotApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
