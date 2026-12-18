"""AirCast Windows desktop and notification area controls."""

import asyncio
import ctypes
import os
import queue
import sys
import threading
import tkinter as tk
import winreg
from pathlib import Path
from tkinter import simpledialog, ttk

import pystray
from PIL import Image, ImageTk
from pystray import Menu
from pystray import MenuItem as Item

from engine import access_issue, describe, identity, outputs, pa, scan
from session import Route, Session, is_cable

BASE = Path(__file__).resolve().parent
DATA = Path(os.environ["LOCALAPPDATA"]) / "AirCast" / "Desktop"
LAST = DATA / "last.json"
LOGIN = DATA / "login.json"
KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
APP = "AirCast Desktop"
NAVY = "#132936"
PAPER = "#f8fafb"
TEAL = "#087967"
GREY = "#526776"
MINT = "#75ead2"
BLUE = "#23669c"
NOTE = "Mirror all sounds on this Windows output, including calls and alerts. Local playback continues."
CABLE = "Select this cable in Windows Volume mixer. AirCast connects on sound and releases the speaker after 18 seconds of silence."


def login_enabled():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY) as key:
            return bool(winreg.QueryValueEx(key, APP)[0])
    except OSError:
        return False


def mixer():
    os.startfile("ms-settings:apps-volume")


class Window:
    def __init__(self, root, background=False, smoke=False):
        self.root = root
        self.closing = False
        self.events = queue.Queue()
        self.session = None
        self.busy = False
        self.items = []
        self.devices = []
        self.last = Route.load(LAST)
        self.level = self.last.level if self.last else 70
        self.bars = []
        root.title("AirCast")
        root.iconbitmap(str(BASE / "aircast.ico"))
        root.resizable(False, False)
        root.configure(bg=PAPER)
        self.scale = min(root.winfo_fpixels("1i") / 96, (root.winfo_screenheight() - 90) / 714)
        s = self.s
        root.geometry(f"{s(478)}x{s(714)}")
        self.canvas = c = tk.Canvas(root, bg=PAPER, bd=0, highlightthickness=0)
        c.pack(fill="both", expand=True)
        c.create_rectangle(0, 0, s(478), s(146), fill=NAVY, outline="")
        self.art = ImageTk.PhotoImage(
            Image.open(BASE / "speaker.png").resize((s(156), s(144)), Image.Resampling.LANCZOS)
        )
        c.create_image(s(312), s(1), image=self.art, anchor="nw")
        for i, h in enumerate((7, 13, 20, 11, 6)):
            c.create_line(
                s(29 + i * 5),
                s(31 - h / 2),
                s(29 + i * 5),
                s(31 + h / 2),
                width=s(3),
                fill=MINT,
                capstyle="round",
            )
        self.label(60, 30, "AirCast", 15, "#edf6f6", True)
        self.heading = self.label(27, 76, "Find a HomePod", 29, "white", True)
        self.dot = c.create_oval(s(30), s(112), s(38), s(120), fill=MINT, outline="")
        self.status = self.label(47, 115, "Scanning…", 14, MINT, True)
        self.label(28, 173, "HomePod", 15, NAVY, True)
        self.refresh = self.button("Rescan", 371, 156, 84, 34, self.find, "link")
        self.manual = self.button("Enter IP", 282, 156, 85, 34, self.ip, "link")
        self.label(28, 262, "Windows output", 15, NAVY, True)
        self.button("Volume mixer", 333, 246, 124, 33, mixer, "link")
        sty = ttk.Style()
        sty.theme_use("clam")
        sty.configure(
            "Room.TCombobox",
            padding=s(8),
            arrowsize=s(17),
            arrowcolor=TEAL,
            bordercolor="#c4d2d7",
            lightcolor="white",
            darkcolor="white",
        )
        sty.map(
            "Room.TCombobox",
            fieldbackground=[("readonly", "white")],
            foreground=[("readonly", NAVY)],
            selectbackground=[("readonly", "white")],
            selectforeground=[("readonly", NAVY)],
            bordercolor=[("focus", TEAL)],
        )
        root.option_add("*TCombobox*Listbox.font", self.font(13))

        def choice(y):
            box = ttk.Combobox(
                root,
                state="disabled",
                style="Room.TCombobox",
                font=self.font(14),
                takefocus=True,
            )
            box.place(x=s(28), y=s(y), width=s(422), height=s(42))
            box.bind("<<ComboboxSelected>>", self.select)
            box.set("Scanning…")
            return box

        self.pod = choice(195)
        self.output = choice(284)
        self.label(28, 355, "Stream level", 15, NAVY, True)
        self.percent = self.label(450, 355, "70%", 15, TEAL, True, "e")
        self.track = tk.Canvas(
            root,
            bg=PAPER,
            bd=0,
            highlightthickness=1,
            highlightbackground=PAPER,
            highlightcolor=TEAL,
            cursor="hand2",
            takefocus=1,
        )
        self.track.place(x=s(25), y=s(372), width=s(428), height=s(28))
        for e in ("<Button-1>", "<B1-Motion>"):
            self.track.bind(
                e,
                lambda event: self.volume(round((event.x / self.scale - 13) * 100 / 402)),
            )
        for key, d in [("Left", -2), ("Right", 2), ("Down", -2), ("Up", 2)]:
            self.track.bind("<" + key + ">", lambda e, d=d: self.volume(self.level + d))
        self.volume(self.level)
        self.label(28, 425, "HomePod volume", 15, NAVY, True)
        self.speaker_text = self.label(450, 425, "During playback", 14, GREY, True, "e")
        self.speaker_track = tk.Canvas(
            root,
            bg=PAPER,
            bd=0,
            highlightthickness=1,
            highlightbackground=PAPER,
            highlightcolor=BLUE,
            takefocus=1,
        )
        self.speaker_track.place(x=s(25), y=s(442), width=s(428), height=s(28))
        self.speaker_track.bind("<Button-1>", self.press_speaker)
        self.speaker_track.bind("<B1-Motion>", self.drag_speaker)
        self.speaker_track.bind("<ButtonRelease-1>", lambda e: setattr(self, "dragging", None))
        for key, d in [("Left", -1), ("Right", 1), ("Down", -1), ("Up", 1)]:
            self.speaker_track.bind("<" + key + ">", lambda e, d=d: self.adjust_speaker(d))
        self.dragging = None
        self.last_speaker = None
        self.start = self.button("Start streaming", 28, 487, 254, 48, self.begin, "main")
        self.test = self.button(
            "Test sound", 294, 487, 156, 48, lambda: self.begin(True), "secondary"
        )
        self.msg = self.label(
            29, 553, "Scanning your local network…", 14, GREY, False, "nw", 418
        )
        for i in range(52):
            x = s(30 + 8.1 * i)
            self.bars.append(
                c.create_rectangle(x, s(635), x + s(5), s(640), fill="#dce6e9", outline="")
            )
        self.button("Hide in tray", 331, 658, 122, 36, root.withdraw, "link")
        self.login = tk.BooleanVar(value=login_enabled())
        self.signin = tk.Checkbutton(
            root,
            variable=self.login,
            text="Start cable bridge at sign-in",
            command=self.toggle,
            font=self.font(13),
            bg=PAPER,
            fg=NAVY,
            activebackground=PAPER,
            bd=0,
            anchor="w",
        )
        self.signin.place(x=s(25), y=s(658), width=s(275), height=s(36))
        self.tray = pystray.Icon(
            "AirCastDesktop",
            Image.open(BASE / "aircast.ico"),
            "AirCast",
            Menu(
                Item("Open AirCast", lambda: self.send("open"), default=True),
                Item(
                    "HomePod volume +3%",
                    lambda: self.send("adjust", 3),
                    enabled=lambda item: self.speaker_active(),
                ),
                Item(
                    "HomePod volume −3%",
                    lambda: self.send("adjust", -3),
                    enabled=lambda item: self.speaker_active(),
                ),
                Menu.SEPARATOR,
                Item("Volume mixer", mixer),
                Item("Stop streaming", lambda: self.send("stop")),
                Menu.SEPARATOR,
                Item("Quit", lambda: self.send("quit")),
            ),
        )
        self.tray.run_detached()
        self.paint_speaker()
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<Escape>", lambda e: self.stop())
        root.after(60, self.update)
        if smoke:
            self.found([], [])
            root.after(350, self.close)
            return
        saved = Route.load(LOGIN) if background else None
        if saved and is_cable(saved.output) and login_enabled():
            root.withdraw()
            self.last = saved
            self.volume(saved.level)
            self.output.set(saved.output)
            self.pod.set(saved.name)
            self.run(saved, "auto")
        else:
            self.find()

    def font(self, size, bold=False):
        return ("Segoe UI Semibold" if bold else "Segoe UI", -self.s(size))

    def s(self, n):
        return round(n * self.scale)

    def label(self, x, y, title, size, color, bold=False, anchor="w", wrap=0):
        return self.canvas.create_text(
            self.s(x),
            self.s(y),
            text=title,
            font=self.font(size, bold),
            fill=color,
            anchor=anchor,
            width=self.s(wrap),
        )

    def button(self, title, x, y, w, h, command, kind):
        bg, fg, active = {
            "main": (TEAL, "white", "#056456"),
            "secondary": ("#dfedea", "#096353", "#cbe3dd"),
            "link": (PAPER, TEAL, "#e3f0ed"),
        }[kind]
        b = tk.Button(
            self.root,
            text=title,
            font=self.font(14 if kind == "link" else 16, True),
            bg=bg,
            fg=fg,
            activebackground=active,
            activeforeground=fg,
            cursor="hand2",
            relief="flat",
            bd=0,
            disabledforeground="#97b4b1",
            highlightthickness=0,
            command=command,
        )
        b.place(x=self.s(x), y=self.s(y), width=self.s(w), height=self.s(h))
        b.bind("<Return>", lambda e: b.invoke())
        return b

    def volume(self, n):
        self.level = max(0, min(100, n))
        if self.session:
            self.session.route.level = self.level
        self.canvas.itemconfig(self.percent, text=f"{self.level}%")
        self.draw_track(self.track, self.level, TEAL)

    def speaker(self):
        session = self.session
        if session is not None and not session.stop.is_set():
            src = session.source
            if src is not None and not src.stopping.is_set() and not src.test:
                return src.speaker
        return None

    def speaker_active(self):
        control = self.speaker()
        return control is not None and control.snapshot()[0] is not None

    def adjust_speaker(self, step):
        control = self.speaker()
        if control is not None:
            current = control.snapshot()[0]
            if current is not None:
                control.request(max(0, min(100, current + step)))
                self.paint_speaker()

    def press_speaker(self, event):
        self.dragging = None
        control = self.speaker()
        if control is None:
            return
        current = control.snapshot()[0]
        if current is None:
            return
        self.speaker_track.focus_set()
        delta = event.x / self.scale - 13 - current * 4.02
        # A stray click at the end of the bar must not jump to full volume.
        if abs(delta) <= 11:
            self.dragging = (control, delta)
        else:
            self.adjust_speaker(3 if delta > 0 else -3)

    def drag_speaker(self, event):
        if self.dragging and self.dragging[0] is self.speaker():
            control, offset = self.dragging
            value = round((event.x / self.scale - 13 - offset) / 4.02)
            control.request(max(0, min(100, value)))
            self.paint_speaker()

    def paint_speaker(self):
        control = self.speaker()
        level, pending, error = control.snapshot() if control else (None, False, "")
        display = (level, pending, error)
        if display == self.last_speaker:
            return
        previous = self.last_speaker
        self.last_speaker = display
        if level is None:
            self.dragging = None
            label = error or "During playback"
        else:
            label = f"{level}%"
            if pending:
                label = "Setting  " + label
            elif error:
                label = error + "  " + label
        self.canvas.itemconfig(
            self.speaker_text, text=label, fill=BLUE if level is not None else GREY
        )
        self.speaker_track.configure(cursor="hand2" if level is not None else "arrow")
        self.draw_track(self.speaker_track, level, BLUE)
        if previous is not None and (previous[0] is None) != (level is None):
            self.tray.update_menu()

    def draw_track(self, c, level, color):
        c.delete("all")
        s = self.s
        if level is None:
            c.create_line(
                s(13), s(13), s(415), s(13), fill="#d7e3e5", width=s(6), capstyle="round"
            )
            return
        x = 13 + level * 4.02
        for end, shade in ((415, "#d7e3e5"), (x, color)):
            c.create_line(
                s(13), s(13), s(end), s(13), fill=shade, width=s(6), capstyle="round"
            )
        c.create_oval(s(x - 9), s(4), s(x + 9), s(22), fill="white", outline=color, width=s(3))

    def show(self, state, msg=NOTE, warn=False):
        color = "#ffce85" if warn else MINT
        self.tray.title = ("AirCast • " + state)[:100]
        self.canvas.itemconfig(self.dot, fill=color)
        self.canvas.itemconfig(self.status, text=state, fill=color)
        self.canvas.itemconfig(self.msg, text=msg, fill="#884414" if warn else GREY)

    def title(self, name):
        self.canvas.itemconfig(self.heading, text=name if len(name) <= 17 else name[:16] + "…")

    def send(self, *msg):
        self.events.put(msg)

    def controls(self):
        active = self.session is not None
        ready = not self.busy and self.pod.current() >= 0
        cable = is_cable(self.output.get())
        self.start.configure(
            text="Stop" if active else ("Enable bridge" if cable else "Start mirroring"),
            state="normal" if active or (ready and self.output.current() >= 0) else "disabled",
            command=self.stop if active else self.begin,
            bg="#ae443a" if active else TEAL,
            activebackground="#95372d" if active else "#056456",
        )
        self.test.configure(state="normal" if ready else "disabled")
        for widget in (self.manual, self.refresh):
            widget.configure(state="disabled" if self.busy else "normal")
        for widget, items in ((self.pod, self.devices), (self.output, self.items)):
            widget.configure(state="readonly" if items and not self.busy else "disabled")
        can_login = bool(getattr(sys, "frozen", False)) and (
            self.login.get() or (cable and (ready or (active and self.session.mode == "auto")))
        )
        self.signin.configure(state="normal" if can_login else "disabled")

    def route(self):
        device = self.devices[self.pod.current()]
        return Route(
            identity(device),
            device.name,
            str(device.address),
            self.output.get(),
            self.level,
        )

    def toggle(self):
        try:
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, KEY) as key:
                if self.login.get():
                    route = self.session.route if self.session else self.route()
                    if not is_cable(route.output):
                        raise ValueError("Choose a stereo cable first.")
                    route.save(LOGIN)
                    winreg.SetValueEx(
                        key, APP, 0, winreg.REG_SZ, f'"{sys.executable}" --background'
                    )
                    self.show(
                        "Sign-in enabled",
                        "Saved this HomePod and cable for sign-in. To change the saved pair, uncheck this option and enable it again.",
                    )
                else:
                    if login_enabled():
                        winreg.DeleteValue(key, APP)
                    LOGIN.unlink(missing_ok=True)
                    self.show(
                        "Sign-in disabled",
                        "Automatic launch is off. This does not stop a running session.",
                    )
        except (ValueError, OSError) as exc:
            self.show("Settings error", str(exc), True)
        self.login.set(login_enabled())
        self.controls()

    def ip(self):
        value = simpledialog.askstring(
            "Find a HomePod", "Local IPv4 address of the HomePod", parent=self.root
        )
        if value:
            self.find(value.strip())

    def find(self, host=None):
        if self.busy:
            return
        if self.pod.current() >= 0 and self.output.current() >= 0:
            self.last = self.route()
        self.busy = True
        self.controls()
        self.show("Scanning…", "Looking for HomePods on your local network.")

        def worker():
            try:
                try:
                    with pa.PyAudio() as audio:
                        items = outputs(audio)
                except Exception:
                    items = []
                devices = asyncio.run(scan(host))
                self.send("found", items, devices)
            except Exception as exc:
                self.send("failed", describe(exc))

        threading.Thread(target=worker, daemon=True).start()

    def found(self, items, devices):
        self.busy = False
        self.items, self.devices = items, devices
        self.output.configure(values=[o.name for o in items])
        self.pod.configure(values=[f"{d.name}   ·   {d.address}" for d in devices])
        if devices:
            idx = next(
                (
                    i
                    for i, d in enumerate(devices)
                    if self.last and identity(d) == self.last.speaker
                ),
                0,
            )
            self.pod.current(idx)
        else:
            self.pod.set("No HomePod found")
        if items:
            preferred = next((i for i, o in enumerate(items) if is_cable(o.name)), 0)
            idx = next(
                (i for i, o in enumerate(items) if self.last and o.name == self.last.output),
                preferred,
            )
            self.output.current(idx)
        else:
            self.output.set("No playback device found")
        self.select()

    def select(self, event=None):
        self.controls()
        if event:
            event.widget.selection_clear()
        if self.pod.current() < 0:
            self.title("Find a HomePod")
            self.show(
                "No speaker found",
                "Check your local network and rescan, or enter the HomePod’s local IPv4 address.",
                True,
            )
            return
        device = self.devices[self.pod.current()]
        self.title(device.name)
        issue = access_issue(device)
        if issue:
            self.show("Check Home settings", issue, True)
        elif self.output.current() < 0:
            self.show("Speaker found", "Connect a Windows playback device and rescan.", True)
        else:
            self.show("Ready", CABLE if is_cable(self.output.get()) else NOTE)

    def begin(self, test=False):
        if self.busy or self.pod.current() < 0:
            return
        route = self.route()
        if not test and self.output.current() < 0:
            return
        self.run(route, "test" if test else ("auto" if is_cable(route.output) else "mirror"))

    def run(self, route, mode):
        self.last = route
        self.title(route.name)
        self.busy = True
        self.session = Session(route, mode, lambda state, msg: self.send("status", state, msg))
        self.controls()
        self.show(
            "Starting…",
            "Preparing a three-note sound check."
            if mode == "test"
            else "Opening the selected output…",
        )

        def work():
            try:
                asyncio.run(self.session.run())
                self.send("done")
            except Exception as exc:
                self.send("failed", describe(exc))

        threading.Thread(target=work, daemon=True).start()

    def stop(self):
        if self.session:
            self.session.stop.set()
            self.start.configure(text="Stopping…", state="disabled")
            self.show("Stopping…", "Releasing the speaker.")

    def close(self):
        if not self.closing:
            self.stop()
            self.closing = True
            self.root.withdraw()
            self.root.after(5000, self.destroy)

    def destroy(self):
        self.tray.stop()
        self.root.destroy()

    def update(self):
        while not self.events.empty():
            kind, *data = self.events.get()
            if kind == "open":
                self.root.deiconify()
                self.root.lift()
            elif kind == "adjust":
                self.adjust_speaker(data[0])
            elif kind == "stop":
                self.stop()
            elif kind == "quit":
                self.close()
            elif kind == "found":
                self.found(*data)
            elif kind == "status":
                if self.session and not self.session.stop.is_set():
                    self.show(*data, warn=data[0] == "Retrying")
            elif kind in ("failed", "done"):
                old = self.session
                self.session = None
                self.busy = False
                if old and old.mode != "test":
                    try:
                        old.route.save(LAST)
                    except OSError:
                        pass
                self.controls()
                if kind == "failed":
                    self.show("Check connection", data[0], True)
                elif not self.devices and not self.closing:
                    self.find()
                elif old.mode == "test" and not old.stop.is_set():
                    self.show(
                        "Test sent",
                        "Listen for three rising notes from the selected HomePod.",
                    )
                else:
                    self.show("Stopped", CABLE if is_cable(self.output.get()) else NOTE)
        if self.closing and not self.busy:
            self.destroy()
            return
        self.paint_speaker()
        src = self.session.source if self.session else None
        count = round(min(1, src.peak**0.42) * 52) if src else 0
        for i, item in enumerate(self.bars):
            self.canvas.itemconfig(
                item, fill=(TEAL if i < 45 else "#e89740") if i < count else "#dce6e9"
            )
        self.root.after(65, self.update)


def main():
    if "--smoke-test" in sys.argv:
        root = tk.Tk()
        Window(root, smoke=True)
        root.mainloop()
        return
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    # Launching a second copy brings the running bridge's volume controls forward.
    kernel.CreateEventW.restype = ctypes.c_void_p
    event = kernel.CreateEventW(None, False, False, r"Local\AirCastDesktopOpen")
    exists = ctypes.get_last_error() == 183
    if not event:
        raise ctypes.WinError()
    handle = ctypes.c_void_p(event)
    if exists:
        if "--background" not in sys.argv:
            kernel.SetEvent(handle)
        kernel.CloseHandle(handle)
        return
    ctypes.windll.user32.SetProcessDPIAware()
    root = tk.Tk()
    window = Window(root, "--background" in sys.argv)

    def reopen():
        if kernel.WaitForSingleObject(handle, 0) == 0:
            window.send("open")
        root.after(250, reopen)

    root.after(250, reopen)
    root.mainloop()
    kernel.CloseHandle(handle)


if __name__ == "__main__":
    main()
