#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The updater's window. It only shows and asks; loop508_updater.py decides what happens.

Run it with a file name ending in .ico to write the program's icon."""
import math
import queue
import re
import sys
import threading
from pathlib import Path

import nexfoot_paths

COLORS = ("#ff9100", "#4ab2ff", "#39e664", "#f7df31")  # the pedal's switches
BLACK, WHITE, GRAY, DARK = "#000000", "#ffffff", "#a0a0a0", "#333333"
FONT = "Segoe UI"
WIDTH, HEIGHT = 760, 550
STEPS = ("CONNECT", "CHECK", "INSTALL", "DONE")
BARS = 48


def logo_bits():
    """The Swamp Guitar Gear logo: rows of booleans."""
    name = "swamp_logo.h"
    paths = (Path(getattr(sys, "_MEIPASS", "")) / "data" / name,
             nexfoot_paths.ROOT / "tools" / name)
    text = next(p for p in paths if p.is_file()).read_text(encoding="utf-8")
    size = int(re.search(r"#define MV_LOGO_SIZE (\d+)", text).group(1))
    data = [int(b, 16) for b in re.findall(r"0x[0-9a-f]{2}", text[text.index("{"):])]
    return [[bool(data[(y * size + x) // 8] & (0x80 >> x % 8)) for x in range(size)] for y in range(size)]


def logo_gray(size):
    """The logo at any size, with smooth edges, one byte per pixel."""
    bits = logo_bits()
    at = [[int((i + (k + 0.5) / 3) * len(bits) / size) for k in range(3)] for i in range(size)]
    return bytes(sum(bits[y][x] for y in at[j] for x in at[i]) * 255 // 9 for j in range(size) for i in range(size))


class Window:
    def __init__(self, work, donate, report):
        import tkinter as tk
        try:  # sharp text on scaled displays
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (ImportError, AttributeError, OSError):
            pass
        self.tk, self.work = tk, work
        self.root = root = tk.Tk()
        self.k = k = max(1.0, min(root.winfo_fpixels("1i") / 96, (root.winfo_screenheight() - 90) / HEIGHT))
        self.calls, self.answer = queue.Queue(), queue.Queue()
        self.number, self.failure = "", ""
        self.busy, self.done, self.tick, self.stage = False, None, 0, 0
        root.title("NEXFOOT Loop 508 updater - Swamp Guitar Gear")
        root.configure(bg=BLACK)
        root.resizable(False, False)
        width, height = int(WIDTH * k), int(HEIGHT * k)
        root.geometry(f"{width}x{height}+{(root.winfo_screenwidth() - width) // 2}+"
                      f"{max(0, (root.winfo_screenheight() - height) // 2 - int(30 * k))}")
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.canvas = c = tk.Canvas(root, bg=BLACK, highlightthickness=0, width=width, height=height)
        c.place(x=0, y=0)
        size = int(118 * k)
        self.logo = tk.PhotoImage(data=b"P5 %d %d 255\n" % (size, size) + logo_gray(size))
        root.iconphoto(True, self.logo)
        c.create_image(int(28 * k), int(22 * k), image=self.logo, anchor="nw")
        self.text(170, 18, "SWAMP GUITAR GEAR", 11, GRAY, bold=True)
        self.text(168, 36, "NEXFOOT\nLoop 508", 27, WHITE, bold=True)
        self.version = self.text(170, 134, "", 11, COLORS[0], bold=True)
        self.donate = self.link(WIDTH - 158, "Donate with PayPal", COLORS[0], donate)
        self.report = self.link(WIDTH - 298, "Report a problem", GRAY, lambda: report(
            self.number, c.itemcget(self.title, "text"), self.failure))
        self.bars = [c.create_rectangle(0, 0, 0, 0, width=0) for _ in range(BARS)]
        self.steps = []
        for i, name in enumerate(STEPS):
            x = 28 + i * 178
            self.steps.append((c.create_rectangle(*self.at(x, 220, x + 170, 248), width=max(1, int(2 * k))),
                               c.create_text(*self.at(x + 85, 234), text=name, font=self.font(10, True))))
        self.title = self.text(28, 264, "", 18, WHITE, bold=True)
        self.body = self.text(28, 304, "", 11, "#d8d8d8")
        self.text(28, HEIGHT - 24, "Unofficial firmware, not from LIVTRA or BOSS. Use it at your own risk.", 8, GRAY)
        self.buttons = [self.button(True), self.button(False)]
        self.paint()

    def at(self, *points):
        return [int(p * self.k) for p in points]

    def font(self, size, bold=False):  # in pixels, so the layout is the same on every display
        return (FONT, -int(size * 4 / 3 * self.k), "bold" if bold else "normal")

    def text(self, x, y, text, size, ink, bold=False):
        return self.canvas.create_text(*self.at(x, y), text=text, anchor="nw", fill=ink, font=self.font(size, bold),
                                       width=int((WIDTH - 28 - x) * self.k))

    def link(self, x, text, color, command):
        """An outlined button in the header, far from INSTALL."""
        k = self.k
        edge = self.tk.Frame(self.root, bg=color)
        edge.place(x=int(x * k), y=int(132 * k), width=int(130 * k), height=int(26 * k))
        button = self.tk.Button(edge, text=text, font=self.font(9, True), fg=WHITE, bg=BLACK, activeforeground=BLACK,
                                activebackground=color, relief="flat", bd=0, cursor="hand2", command=command)
        button.pack(fill="both", expand=True, padx=max(1, int(1.5 * k)), pady=max(1, int(1.5 * k)))
        return button

    def button(self, main):
        ink, back = (BLACK, COLORS[2]) if main else (WHITE, "#2a2a2a")
        return self.tk.Button(self.root, font=self.font(12, True), fg=ink, bg=back, activeforeground=ink,
                              activebackground=back, relief="flat", bd=0, cursor="hand2")

    def paint(self):
        """The wave ripples while waiting, and fills up while installing."""
        k, c = self.k, self.canvas
        self.tick += 1
        for i, bar in enumerate(self.bars):
            high = 5 + 17 * abs(math.sin(i * 0.55) * math.cos(i * 0.21 + 1))
            if self.done is None:
                if self.stage < 3:
                    high *= 0.65 + 0.35 * math.sin(self.tick * 0.14 - i * 0.35)
                lit = True
            else:
                lit = i < self.done * BARS
            x = 28 + i * 14.8
            c.coords(bar, *[int(p * k) for p in (x, 187 - high, x + 9, 187 + high)])
            c.itemconfig(bar, fill=COLORS[i * 4 // BARS] if lit else DARK)

    # Called from the worker thread, through the queue. ------------------------------------------
    def set_version(self, version):
        self.number = version
        self.calls.put(lambda: self.canvas.itemconfig(self.version, text=f"Nexfoot firmware {version}"))

    def show(self, stage, title, body="", buttons=()):
        self.calls.put(lambda: self._show(stage, title, body, buttons))

    def ask(self, stage, title, body, yes, no="CANCEL"):
        """Wait for a press. True only for the first button."""
        self.show(stage, title, body, (yes, no))
        return self.answer.get()

    def writing(self, on):
        self.calls.put(lambda: setattr(self, "busy", on))

    def progress(self, text):
        found = re.search(r"(\d+)/(\d+)", text)
        if found:
            done, total = map(int, found.groups())
            self.calls.put(lambda: self._progress(done, total))
    # --------------------------------------------------------------------------------------------

    def _progress(self, done, total):
        self.done = done / total
        self.canvas.itemconfig(self.title, text=f"Installing: {100 * done // total}%")

    def _show(self, stage, title, body, buttons):
        self.stage, self.done = stage, None
        self.canvas.itemconfig(self.title, text=title)
        self.canvas.itemconfig(self.body, text=body)
        for i, (box, name) in enumerate(self.steps):
            on = i <= stage
            self.canvas.itemconfig(box, outline=COLORS[i] if on else DARK, fill=COLORS[i] if on else BLACK)
            self.canvas.itemconfig(name, fill=BLACK if on else "#777777")
        x = WIDTH - 28
        for button, label in zip(self.buttons, list(buttons) + [""] * (2 - len(buttons))):
            if not label:
                button.place_forget()
                continue
            wide = max(130, 40 + 11 * len(label))
            x -= wide
            main = button is self.buttons[0]
            button.config(text=label, command=self.close if label == "CLOSE" else lambda main=main: self.press(main))
            button.place(x=int(x * self.k), y=int((HEIGHT - 84) * self.k), width=int(wide * self.k),
                         height=int(42 * self.k))
            x -= 12

    def press(self, main):
        for button in self.buttons:
            button.place_forget()
        self.answer.put(main)

    def close(self):
        if self.busy:  # the pedal is half written
            self.canvas.itemconfig(self.body, text="Please wait. Closing now would leave the pedal without firmware.\n"
                                                   "Do not unplug it either.")
            return
        self.root.destroy()

    def pump(self):
        while True:
            try:
                call = self.calls.get_nowait()
            except queue.Empty:
                break
            call()
        self.paint()
        self.root.after(40, self.pump)

    def run(self):
        """Returns once the window is closed."""
        threading.Thread(target=self.work, args=(self,), daemon=True).start()
        self.pump()
        self.root.mainloop()


if __name__ == "__main__":
    from PIL import Image
    small = Image.frombytes("L", (240, 240), logo_gray(240))
    icon = Image.new("RGB", (256, 256))
    icon.paste(small, (8, 8))
    icon.save(sys.argv[1], sizes=[(256, 256), (64, 64), (48, 48), (32, 32), (16, 16)])
