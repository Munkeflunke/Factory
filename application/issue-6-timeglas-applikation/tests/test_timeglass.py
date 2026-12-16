import subprocess
import sys
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[1]
SERVER_URL = "http://127.0.0.1:8000/"


def wait_for_server(url: str, timeout: float = 10.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1):
                return
        except (urllib.error.URLError, TimeoutError, ConnectionRefusedError):
            time.sleep(0.1)
    raise RuntimeError(f"Timed out waiting for {url}")


def readout_to_ms(text: str) -> int:
    minutes_seconds, tenths = text.strip().split(".")
    minutes, seconds = minutes_seconds.split(":")
    return (int(minutes) * 60 + int(seconds)) * 1000 + int(tenths) * 100


class TimeglassBrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = subprocess.Popen(
            [sys.executable, "app.py"],
            cwd=ROOT,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        wait_for_server(SERVER_URL)
        cls.playwright = sync_playwright().start()
        cls.browser = cls.playwright.chromium.launch(headless=True)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()
        cls.server.terminate()
        try:
            cls.server.wait(timeout=5)
        except subprocess.TimeoutExpired:
            cls.server.kill()

    def new_page(self, mobile: bool = False):
        if mobile:
            context = self.browser.new_context(
                viewport={"width": 390, "height": 844},
                has_touch=True,
                is_mobile=True,
                device_scale_factor=2,
            )
        else:
            context = self.browser.new_context(viewport={"width": 1280, "height": 900})
        page = context.new_page()
        page.goto(SERVER_URL, wait_until="domcontentloaded")
        page.set_default_timeout(5000)
        return context, page

    def test_desktop_timer_runs_pauses_resumes_and_flips(self):
        context, page = self.new_page(mobile=False)
        try:
            duration = page.locator("#duration")
            start_pause = page.locator("#startPause")
            flip = page.locator("#flip")
            status = page.locator("#status")
            readout = page.locator("#readout")
            glass = page.locator("#glassWrap")
            top_sand = page.locator("#topSand")
            bottom_sand = page.locator("#bottomSand")
            pile_specks = page.locator("#pileSpecks circle")

            duration.fill("3")
            duration.blur()
            expect(duration).to_have_value("3")
            start_pause.click()
            expect(status).to_have_text("Running")

            glass_box = glass.bounding_box()
            readout_box = readout.bounding_box()
            self.assertIsNotNone(glass_box)
            self.assertIsNotNone(readout_box)
            self.assertGreater(readout_box["y"], glass_box["y"] + glass_box["height"])

            top_initial = top_sand.get_attribute("d")
            bottom_initial = bottom_sand.get_attribute("d")
            page.wait_for_timeout(700)
            top_running = top_sand.get_attribute("d")
            bottom_running = bottom_sand.get_attribute("d")
            self.assertNotEqual(top_initial, top_running)
            self.assertNotEqual(bottom_initial, bottom_running)

            start_pause.click()
            expect(status).to_have_text("Paused")
            paused_readout = readout.text_content()
            paused_ms = readout_to_ms(paused_readout)
            paused_top = top_sand.get_attribute("d")
            paused_bottom = bottom_sand.get_attribute("d")
            page.wait_for_timeout(700)
            self.assertEqual(paused_readout, readout.text_content())
            self.assertEqual(paused_top, top_sand.get_attribute("d"))
            self.assertEqual(paused_bottom, bottom_sand.get_attribute("d"))

            start_pause.click()
            expect(status).to_have_text("Running")
            page.wait_for_timeout(500)
            resumed_ms = readout_to_ms(readout.text_content())
            self.assertLessEqual(resumed_ms, paused_ms - 250)

            expect(status).to_have_text("Done — flip the glass", timeout=6000)
            finished_bottom = bottom_sand.get_attribute("d")
            page.wait_for_timeout(300)
            self.assertEqual(finished_bottom, bottom_sand.get_attribute("d"))
            self.assertEqual("0.00", top_sand.get_attribute("opacity"))
            self.assertGreaterEqual(pile_specks.count(), 8)

            flip.click()
            expect(status).to_have_text("Running")
            expect(readout).to_have_text("00:03.0", timeout=2000)
        finally:
            context.close()

    def test_mobile_layout_accepts_touch_input(self):
        context, page = self.new_page(mobile=True)
        try:
            duration = page.locator("#duration")
            start_pause = page.locator("#startPause")
            status = page.locator("#status")
            readout = page.locator("#readout")
            glass = page.locator("#glassWrap")

            duration.fill("2")
            duration.blur()
            start_pause.tap()
            expect(status).to_have_text("Running")

            glass_box = glass.bounding_box()
            readout_box = readout.bounding_box()
            self.assertIsNotNone(glass_box)
            self.assertIsNotNone(readout_box)
            self.assertLess(glass_box["width"], 390)
            self.assertGreater(readout_box["y"], glass_box["y"] + glass_box["height"])

            page.wait_for_timeout(400)
            self.assertNotEqual("00:02.0", readout.text_content())

            page.tap("#startPause")
            expect(status).to_have_text("Paused")
        finally:
            context.close()


if __name__ == "__main__":
    unittest.main()
