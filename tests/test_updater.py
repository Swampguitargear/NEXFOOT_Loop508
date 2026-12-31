"""Updater against a simulated pedal with USB faults. Run: python tests/test_updater.py"""
import io
import json
import random
import urllib.parse
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import loop508_updater  # noqa: E402
import nexfoot_update as nu  # noqa: E402

BOOT = (ROOT / "recovery/protected-region.bin").read_bytes()


def make_image(seed, sectors=40):
    body = random.Random(seed).randbytes(sectors * nu.SECTOR - 16)
    return BOOT + body + b"\xff" * 16


class Pedal:
    def __init__(self, fail=lambda op, n: None):
        self.flash = bytearray(make_image(1).ljust(nu.FLASH_SIZE, b"\xa5"))
        self.fail, self.count, self.touched = fail, 0, set()

    def _usb(self, op):
        self.count += 1
        self.fail(op, self.count)

    def loader_online_device(self):
        return nu.LOADER_DEVICE_TYPE, nu.FLASH_ID

    def loader_flash_read(self, at, size):
        self._usb("read")
        return bytes(self.flash[at:at + size])

    def loader_flash_erase_sector(self, at):
        self._usb("erase")
        self.touched.add(at)
        self.flash[at:at + nu.SECTOR] = b"\xff" * nu.SECTOR

    def loader_flash_write(self, at, data):
        self.touched.add(at // nu.SECTOR * nu.SECTOR)
        # Like real flash, writing only clears bits; a fault may hit mid-write.
        half = len(data) // 2
        for i, b in enumerate(data[:half]):
            self.flash[at + i] &= b
        self._usb("write")
        for i, b in enumerate(data[half:], half):
            self.flash[at + i] &= b


def flaky(rate):
    rng = random.Random(7)

    def fail(op, n):
        if rng.random() < rate:
            raise OSError(31, "A device attached to the system is not functioning.")
    return fail


@mock.patch.object(nu.time, "sleep", lambda s: None)
class UpdaterTest(unittest.TestCase):
    def run_update(self, pedal, image):
        with tempfile.TemporaryDirectory() as folder:
            return nu.program(pedal, image, Path(folder) / "b.bin", progress=lambda *_: None)

    def test_updates_through_usb_faults(self):
        for rate in (0, 0.01, 0.05):
            pedal, image = Pedal(flaky(rate)), make_image(2)
            before = bytes(pedal.flash)
            self.assertTrue(self.run_update(pedal, image)["verified"])
            self.assertEqual(pedal.flash[:len(image)], image)
            self.assertEqual(pedal.flash[:nu.BOOT_END], before[:nu.BOOT_END])
            self.assertEqual(pedal.flash[nu.CODE_END:], before[nu.CODE_END:])
            self.assertGreaterEqual(min(pedal.touched), nu.BOOT_END)
            self.assertLess(max(pedal.touched), nu.CODE_END)

    def test_reinstall_rewrites_only_the_application(self):
        pedal, image = Pedal(), make_image(2)
        self.run_update(pedal, image)
        before, pedal.touched = bytes(pedal.flash), set()
        with tempfile.TemporaryDirectory() as folder:
            nu.program(pedal, image, Path(folder) / "b.bin", progress=lambda *_: None, rewrite=True)
        self.assertEqual(pedal.touched, set(range(nu.BOOT_END, len(image), nu.SECTOR)))
        self.assertEqual(bytes(pedal.flash), before)

    def test_first_read_failing_is_retried(self):
        def fail(op, n):
            if n <= 3:
                raise OSError(31, "not functioning")
        nu.prepare_plan(Pedal(fail), make_image(2))

    def test_dead_usb_stops_before_writing(self):
        def fail(op, n):
            raise OSError(31, "not functioning")
        pedal = Pedal(fail)
        with self.assertRaises(OSError):
            self.run_update(pedal, make_image(2))
        self.assertFalse(pedal.touched)

    def test_dead_write_reports_recovery(self):
        def fail(op, n):
            if op == "write":
                raise OSError(31, "not functioning")
        with self.assertRaisesRegex(RuntimeError, "leave device in recovery"):
            self.run_update(Pedal(fail), make_image(2))

    def test_other_recovery_is_refused(self):
        pedal = Pedal()
        pedal.flash[100] ^= 1
        with self.assertRaisesRegex(RuntimeError, "incompatible"):
            self.run_update(pedal, make_image(2))
        self.assertFalse(pedal.touched)


class Screen:
    """Stands in for the window."""
    def __init__(self, press=False):
        self.press, self.shown, self.asked, self.busy, self.steps = press, [], [], [], []

    def set_version(self, version):
        self.version = version

    def show(self, stage, title, body="", buttons=()):
        self.shown.append(f"{title}\n{body}")

    def ask(self, stage, title, body, yes, no="CANCEL"):
        self.show(stage, title, body)
        self.asked.append(yes)
        return self.press

    def writing(self, on):
        self.busy.append(on)

    def progress(self, text):
        self.steps.append(text)


class Conversation(unittest.TestCase):
    def talk(self, changed, press, start=None, later=None, newer=None):
        calls, ui = [], Screen(press)

        def update(*_, write, rewrite=False, progress=None):
            calls.append((write, rewrite))
            if write:
                self.assertEqual(ui.busy, [True])  # the window can't be closed now
                progress("Verified sector 1/2 at 0x1000")
                if start:
                    raise start
            return {"changedSectors": changed}
        with mock.patch.object(loop508_updater, "load_package", lambda p: ({"version": "v9"}, b"")), \
                mock.patch.object(loop508_updater, "wait_for_pedal"), \
                mock.patch.object(loop508_updater, "newer_version", lambda v: newer), \
                mock.patch.object(loop508_updater, "open_page") as opened, \
                mock.patch.object(loop508_updater, "update", update), \
                mock.patch.object(loop508_updater, "wait_runtime", side_effect=later):
            loop508_updater.work(ui, "package")
        self.assertIn(ui.busy, ([], [True, False]))
        self.opened = opened.call_count
        return calls, ui.asked, "\n".join(ui.shown)

    def test_same_version_asks_before_reinstalling(self):
        calls, asked, said = self.talk(0, False)
        self.assertEqual(calls, [(False, False)])
        self.assertEqual(asked, ["INSTALL AGAIN"])
        self.assertIn("already installed", said)
        self.assertIn("Nothing was written", said)
        self.assertEqual(self.talk(0, True)[0], [(False, False), (True, True)])
        self.assertEqual(self.talk(5, True)[0], [(False, False), (True, False)])

    def test_newer_version_is_offered_and_not_forced(self):
        calls, asked, said = self.talk(5, True, newer="v10")
        self.assertEqual((calls, asked, self.opened), ([], ["GET THE NEW VERSION"], 1))
        self.assertIn("v10 is available", said)
        calls, asked, _ = self.talk(5, False, newer="v10")
        self.assertEqual((calls, asked, self.opened), ([(False, False)], ["GET THE NEW VERSION", "INSTALL"], 0))

    def test_nothing_is_written_without_the_button(self):
        for press in (False, None):
            calls, asked, said = self.talk(5, press)
            self.assertEqual((calls, asked), ([(False, False)], ["INSTALL"]))
            self.assertIn("Nothing was written", said)

    def test_pedal_that_does_not_restart_is_not_a_failed_install(self):
        missing = loop508_updater.NotRestarted("x")
        said = self.talk(5, True, start=missing)[2]
        self.assertIn("Press its power button", said)
        self.assertIn("Done!", said)
        said = self.talk(5, True, start=missing, later=missing)[2]
        self.assertIn("installed and verified, but I did not see", said)
        self.assertNotIn("Done!", said)

    def test_a_failure_is_explained_and_frees_the_window(self):
        said = self.talk(5, True, start=RuntimeError("could not write"))[2]
        self.assertIn("Stopped\ncould not write", said)
        self.assertNotIn("Done!", said)


class Newer(unittest.TestCase):
    def look(self, mine, reply):
        side = reply if isinstance(reply, Exception) else None
        with mock.patch.object(loop508_updater.urllib.request, "urlopen", side_effect=side,
                               return_value=None if side else io.BytesIO(reply)):
            return loop508_updater.newer_version(mine)

    def test_only_a_newer_version_counts(self):
        page = json.dumps({"version": "loop508-0.1.100"}).encode()
        self.assertEqual(self.look("loop508-0.1.47", page), "loop508-0.1.100")  # by number, not by letter
        for mine in ("loop508-0.1.100", "loop508-0.1.101", "loop508-0.2.0", "local build"):
            self.assertIsNone(self.look(mine, page))

    def test_no_internet_or_nonsense_is_ignored(self):
        for reply in (OSError("offline"), TimeoutError(), b"", b"<html>sign in</html>", b"[]", b"{}", b'{"version": 7}',
                      b'{"version": "loop508-9"}'):
            self.assertIsNone(self.look("loop508-0.1.47", reply))


class Waiting(unittest.TestCase):
    def wait(self, misses):
        clock, looks, ui = [0.0], [0], Screen()

        def look():
            looks[0] += 1
            if looks[0] <= misses:
                raise RuntimeError("expected one pedal, found 0")
            return mock.Mock()
        with mock.patch.object(loop508_updater, "open_uboot", look), \
                mock.patch.object(loop508_updater.time, "monotonic", lambda: clock[0]), \
                mock.patch.object(loop508_updater.time, "sleep", lambda s: clock.__setitem__(0, clock[0] + s)):
            loop508_updater.wait_for_pedal(ui)
        return ui.shown

    def test_help_appears_once_and_only_when_needed(self):
        self.assertEqual(self.wait(5), [])
        shown = self.wait(60)
        self.assertEqual(len(shown), 1)
        self.assertIn(loop508_updater.NOT_FOUND_HELP, shown[0])


class Started(unittest.TestCase):
    def test_looks_quietly_and_survives_a_slow_pc(self):
        import nexfoot_transport as nt
        slow = nt.subprocess.TimeoutExpired("powershell", 15)
        with mock.patch.object(nt.os, "name", "nt"), mock.patch.object(nt.subprocess, "CREATE_NO_WINDOW", 7, create=True), \
                mock.patch.object(nt.subprocess, "run", side_effect=[slow, mock.Mock(stdout="1\n")]) as run:
            nt.wait_runtime(5)
        self.assertEqual([c.kwargs["creationflags"] for c in run.call_args_list], [7, 7])


class Links(unittest.TestCase):
    def test_only_the_known_addresses_are_opened(self):
        with mock.patch.object(loop508_updater.subprocess, "Popen") as run:
            loop508_updater.open_page()
            loop508_updater.open_page(loop508_updater.DONATE)
        self.assertEqual([c.args[0] for c in run.call_args_list],
                         [f'explorer.exe "{url}"' for url in (loop508_updater.PAGE, loop508_updater.DONATE)])

    def test_long_address_goes_through_a_shortcut(self):
        url = loop508_updater.report_url("loop508-0.1.51", "Stopped", "x" * 400)
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(loop508_updater.subprocess, "Popen") as run, \
                mock.patch.object(loop508_updater.tempfile, "gettempdir", return_value=folder):
            loop508_updater.open_page(url)
            shortcut = Path(folder) / "NEXFOOT Loop 508 report.url"
            self.assertEqual(run.call_args.args[0], f'explorer.exe "{shortcut}"')
            self.assertEqual(shortcut.read_text().splitlines(), ["[InternetShortcut]", "URL=" + url])

    def test_report_is_filled_in_without_private_details(self):
        home = Path(r"C:\Users\Jane Doe")
        for path in (r"C:\Users\Jane Doe\Documents\x.flash", r"c:\users\jane doe\x", repr(r"C:\Users\Jane Doe\x"),
                     r"D:\Users\Doe\x"):
            with mock.patch.object(loop508_updater.Path, "home", return_value=home):
                url = loop508_updater.report_url("loop508-0.1.51", "Stopped", f'cannot write "{path}" & more ' + "x" * 5000)
            self.assertTrue(url.startswith(loop508_updater.REPORT + "?"))
            self.assertLess(len(url), 2000)
            self.assertRegex(url, r"^[A-Za-z0-9:/?=&%._~-]+$")  # nothing can end the quoted address early
            form = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
            self.assertEqual(form["title"], ["Problem with loop508-0.1.51"])
            self.assertNotRegex(form["body"][0].lower(), "jane|doe")
            for part in ("Screen: Stopped", "cannot write", "& more", "don't attach your backup"):
                self.assertIn(part, form["body"][0])


class Logo(unittest.TestCase):
    def test_logo_is_read_from_the_firmware_sources(self):
        import updater_window
        self.assertEqual({len(row) for row in updater_window.logo_bits()}, {160})
        self.assertEqual(len(updater_window.logo_gray(50)), 2500)


if __name__ == "__main__":
    unittest.main()
