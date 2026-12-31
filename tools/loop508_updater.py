#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Double-click Windows updater. Flash policy stays in nexfoot_update.py, looks in updater_window.py."""
import json
import platform
import re
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from pathlib import Path

import nexfoot_paths

# Packaged data replaces the source checkout and the SDK download.
DATA = Path(getattr(sys, "_MEIPASS", nexfoot_paths.ROOT)) / "data"
nexfoot_paths.SDK = DATA / "sdk"
nexfoot_paths.BACKUPS = Path.home() / "Documents" / "Nexfoot backups"

from nexfoot_package import load_package  # noqa: E402
from nexfoot_transport import NotRestarted, open_uboot, wait_runtime  # noqa: E402
from nexfoot_update import update  # noqa: E402


CONNECT, CHECK, INSTALL, DONE = range(4)
HELP_AFTER_S = 15
PAGE = "https://github.com/Swampguitargear/NEXFOOT_Loop508/releases/latest"
DONATE = "https://paypal.me/dfesteves"
REPORT = "https://github.com/Swampguitargear/NEXFOOT_Loop508/issues/new"
CONNECT_HELP = """1.  Switch the pedal off, then connect it to this PC by USB.
2.  Hold its power button for two seconds and let go.

The pedal's screen stays dark in update mode."""
NOT_FOUND_HELP = """1.  Unplug the USB cable from the pedal, switch it off and wait 10 seconds.
     If it won't switch off, hold the power button for about 10 seconds.
2.  Plug the cable straight into the PC, not into a USB hub.
     On a desktop PC, a port on the back is best.
3.  With the pedal still off, connect it. Hold the power button for two seconds and let go.

Still nothing after 10 seconds? Try another USB port, then another cable. Some only charge.
The same steps help if Windows shows "Unknown USB Device". Nothing has been written."""
START_HELP = """The firmware is installed and verified, but the pedal has not started yet.

Press its power button briefly now, with the USB cable still connected."""
KEEP = "\n\nKeep the backup private: it holds your presets and Bluetooth keys."


def number(version):
    """loop508-0.1.47 as (0, 1, 47), or None for anything else, such as a local build."""
    found = re.fullmatch(r"loop508-(\d+)\.(\d+)\.(\d+)", version)
    return tuple(map(int, found.groups())) if found else None


def newer_version(version):
    """The page's version if it is newer than this one, else None. Never stands in the way of an update."""
    try:
        with urllib.request.urlopen(PAGE + "/download/latest.json", timeout=5) as reply:
            latest = json.loads(reply.read(10000))["version"]
        return latest if number(latest) > number(version) else None
    except Exception:  # offline, or an answer that isn't understood
        return None


def open_page(url=PAGE):
    # Through the desktop, so the browser doesn't get this program's administrator rights.
    if len(url) > 250:  # Explorer cuts addresses at 259 characters, but not those in a shortcut
        shortcut = Path(tempfile.gettempdir()) / "NEXFOOT Loop 508 report.url"
        shortcut.write_text(f"[InternetShortcut]\nURL={url}\n", encoding="ascii")
        url = shortcut
    subprocess.Popen(f'explorer.exe "{url}"')


def private(text):
    """The text without the user's folder, which usually holds their name."""
    home = str(Path.home())
    for path in (home.replace("\\", "\\\\"), home):
        text = re.sub(re.escape(path), "~", text, flags=re.IGNORECASE)
    return re.sub(r"(?i)[a-z]:[\\/]+users[\\/]+[^\\/\s'\"]+", "~", text)


def report_url(version, screen, failure=""):
    """A filled-in problem report. The user reads it on GitHub and decides whether to send it."""
    body = f"""**What happened?**


**What did you do just before?**


---
Updater: {version}
Windows: {platform.version()}
Screen: {screen}
Error: {private(failure)[:400] or "none"}

This report is public. Please don't attach your backup file: it holds your Bluetooth keys."""
    return REPORT + "?" + urllib.parse.urlencode({"title": f"Problem with {version}", "body": body},
                                                 quote_via=urllib.parse.quote)


def wait_for_pedal(ui):
    started, helped = time.monotonic(), False
    while True:
        try:
            open_uboot().close()
            return
        except RuntimeError as error:
            if "found 0" not in str(error):
                raise
        if not helped and time.monotonic() - started >= HELP_AFTER_S:
            ui.show(CONNECT, "Still looking for the pedal...", NOT_FOUND_HELP)
            helped = True
        time.sleep(1)


def install(ui, package, manifest, image, rewrite):
    """Install, then help the pedal start. Returns whether it was seen running."""
    ui.writing(True)
    try:
        update(package, manifest, image, DATA, write=True, rewrite=rewrite, progress=ui.progress)
        return True
    except NotRestarted:
        ui.show(DONE, "Almost there: start the pedal", START_HELP)
    finally:
        ui.writing(False)
    try:
        wait_runtime(timeout=60)
        return True
    except NotRestarted:
        return False


def converse(ui, package):
    manifest, image = load_package(package)
    version = manifest["version"]
    ui.set_version(version)
    ui.show(CONNECT, "Looking for a newer version...")
    newer = newer_version(version)
    if newer and ui.ask(CONNECT, f"{newer} is available", f"This updater installs {version}, which is older.\n\n"
                        "The new version comes with its own updater, which you can download from the page.",
                        "GET THE NEW VERSION", "USE THIS ONE"):
        open_page()
        ui.show(CONNECT, "Download the new updater",
                f"The page is opening in your browser:\n{PAGE}\n\nClose this window and run the new one.", ("CLOSE",))
        return
    ui.show(CONNECT, "Connect your pedal", CONNECT_HELP)
    wait_for_pedal(ui)
    ui.show(CHECK, "Found it. Checking...", "Nothing is written yet.")
    changed = update(package, manifest, image, DATA, write=False)["changedSectors"]
    backup = f"A full backup is saved first, in:\n{nexfoot_paths.BACKUPS}\n\nDon't unplug the pedal while it installs."
    if changed:
        yes = ui.ask(CHECK, "Your pedal is compatible", f"{version} is ready to install. {backup}", "INSTALL")
    else:
        yes = ui.ask(CHECK, f"{version} is already installed", f"It is complete, so you don't need to do anything.\n"
                     f"You can install it again if you like. {backup}", "INSTALL AGAIN")
    if yes is not True:
        ui.show(CHECK, "Cancelled", "Nothing was written.", ("CLOSE",))
        return
    ui.show(INSTALL, "Installing: saving a backup", "Do not unplug the pedal or close this window.")
    if install(ui, package, manifest, image, not changed):
        ui.show(DONE, "Done!", "The firmware was verified and the pedal has started. You can unplug it now." + KEEP, ("CLOSE",))
    else:
        ui.show(DONE, "Installed, but not started yet",
                "The firmware is installed and verified, but I did not see the pedal start.\n"
                "Unplug the USB cable and switch the pedal on with a short press." + KEEP, ("CLOSE",))


def work(ui, package):
    try:
        converse(ui, package)
    except Exception as error:
        ui.failure = str(error)
        ui.show(CONNECT, "Stopped", f"{error}\n\nIf the pedal does not start, close this window, enter update mode "
                "again and rerun this program.\n\nStill stuck? Press Report a problem, at the top.", ("CLOSE",))


def check(package):
    """Used by the build: is everything in the program, and undamaged?"""
    from nexfoot_package import digest
    from updater_window import logo_bits
    import tkinter
    load_package(package)
    loader = nexfoot_paths.SDK / "cpu/bd19/tools/bd19loader.bin"
    lock = json.loads((DATA / "dependencies.lock.json").read_text())
    if digest(loader.read_bytes()) != lock["sdkFiles"]["cpu/bd19/tools/bd19loader.bin"]:
        raise RuntimeError("bundled loader is damaged")
    if len(logo_bits()) != 160 or not tkinter.Tcl().eval("info patchlevel"):
        raise RuntimeError("the window cannot be drawn")


def main():
    package = Path(sys.argv[1]) if len(sys.argv) > 1 else DATA / "firmware.nexfoot"
    if "--check" in sys.argv[2:]:
        try:
            check(package)
        except Exception as error:  # a windowed program has nowhere to print this
            Path("updater-check.txt").write_text(repr(error))
            raise SystemExit(1)
        return
    from updater_window import Window
    window = Window(lambda ui: work(ui, package), donate=lambda: open_page(DONATE),
                    report=lambda *seen: open_page(report_url(*seen)))
    window.run()


if __name__ == "__main__":
    main()
