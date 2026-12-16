import functools
import http.server
import json
from pathlib import Path
import struct
import threading
import unittest
from urllib.parse import parse_qs, urlsplit
import zlib

from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).parent / "fixtures"
WIKIPEDIA = "https://en.wikipedia.org/w/api.php?*"
NATURAL_EARTH = "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_110m_land.geojson"


def sample_png():
    """Return a small raster for the intercepted Wikimedia image requests."""
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    header = struct.pack(">2I5B", 40, 36, 8, 2, 0, 0, 0)
    pixels = (b"\x00" + b"\x81\x43\x27" * 40) * 36
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(pixels)) + chunk(b"IEND", b"")


class StaticHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *_args):
        pass


class ArtmapBrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        handler = functools.partial(StaticHandler, directory=ROOT)
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        cls.addClassCleanup(cls.server.server_close)
        server_thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        server_thread.start()
        cls.addClassCleanup(cls.server.shutdown)
        cls.url = f"http://127.0.0.1:{cls.server.server_port}/"
        cls.playwright = sync_playwright().start()
        cls.addClassCleanup(cls.playwright.stop)
        cls.browser = cls.playwright.chromium.launch()
        cls.addClassCleanup(cls.browser.close)

    def start(self, *, mobile=False, land=True, api=True, cdn=True, metadata=True):
        options = {"viewport": {"width": 1280, "height": 850}}
        if mobile:
            options.update(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, device_scale_factor=2)
        self.context = self.browser.new_context(**options)
        self.addCleanup(self.context.close)
        self.page = self.context.new_page()
        self.page.set_default_timeout(4000)
        self.requests = []
        self.errors = []
        self.api = api
        self.cdn = cdn
        self.metadata = metadata
        self.page.on("pageerror", lambda error: self.errors.append(str(error)))
        self.page.route(NATURAL_EARTH, lambda route: self.fixture(route, "land.json") if land else route.abort())
        self.page.route(WIKIPEDIA, self.wikipedia)
        self.page.route("https://upload.wikimedia.org/test/*", self.wikimedia)
        self.page.goto(self.url)
        self.map = self.page.get_by_label("Interactive world map")
        self.pins = self.page.get_by_label("Museum pins")
        self.museum = self.page.get_by_role("region", name="Museum collection")
        self.dialog = self.page.get_by_role("dialog")
        self.addCleanup(lambda: self.assertEqual(self.errors, []))

    @staticmethod
    def fixture(route, name):
        route.fulfill(json=json.loads((FIXTURES / name).read_text()))

    def wikipedia(self, route):
        params = parse_qs(urlsplit(route.request.url).query)
        self.requests.append((route.request.url, params))
        if not self.api or (params["prop"] == ["imageinfo"] and not self.metadata):
            route.abort()
            return
        self.fixture(route, {"pageimages": "pageimages.json", "imageinfo": "imageinfo.json"}[params["prop"][0]])

    def wikimedia(self, route):
        if self.cdn:
            route.fulfill(body=sample_png(), content_type="image/png")
        else:
            route.abort()

    def open_from_pin(self, museum, work):
        self.pins.get_by_role("button", name=museum, exact=True).click()
        self.museum.get_by_role("button", name=work, exact=False).click()

    def assert_art(self, artwork, artist, year, museum, place):
        expect(self.dialog.get_by_role("heading", name=artwork, exact=True)).to_be_visible()
        for fact in ("Stored at", artist, year, museum, place):
            expect(self.dialog.get_by_text(fact, exact=True)).to_be_visible()

    def test_world_map_and_each_museum_collection(self):
        self.start()
        expect(self.pins.get_by_role("button")).to_have_count(11)
        locations = {
            "Louvre Museum": "Paris, France",
            "The National Gallery": "London, United Kingdom",
            "Rijksmuseum": "Amsterdam, Netherlands",
            "Museo del Prado": "Madrid, Spain",
            "Uffizi Gallery": "Florence, Italy",
            "Kunsthistorisches Museum": "Vienna, Austria",
            "The Metropolitan Museum of Art": "New York, United States",
            "Gemäldegalerie": "Berlin, Germany",
            "Royal Museums of Fine Arts of Belgium": "Brussels, Belgium",
            "State Hermitage Museum": "Saint Petersburg, Russia",
            "National Gallery of Victoria": "Melbourne, Australia",
        }
        for name, place in locations.items():
            with self.subTest(museum=name):
                pin = self.pins.get_by_role("button", name=name, exact=True)
                pin.click()
                expect(pin).to_have_attribute("aria-pressed", "true")
                expect(self.museum.get_by_role("heading", name=name, exact=True)).to_be_visible()
                expect(self.museum.get_by_text(place, exact=True)).to_be_visible()
                expect(self.museum.get_by_role("heading", name="Art stored here")).to_be_visible()
                self.assertGreaterEqual(self.museum.get_by_role("listitem").count(), 3)
        expect(self.map.get_by_text("Land outlines unavailable")).to_be_hidden()
        # Inspect a painted point within the saved GeoJSON polygon in North America.
        self.page.wait_for_function("""() => {
            const canvas = document.querySelector('canvas');
            return canvas.getContext('2d').getImageData(
                Math.round(canvas.width * .24), Math.round(canvas.height * .36), 1, 1
            ).data[3] === 255;
        }""")

    def test_two_shared_wikipedia_calls_match_shuffled_titles_and_credits(self):
        self.start()
        self.open_from_pin("Louvre Museum", "Mona Lisa")
        self.assert_art("Mona Lisa", "Leonardo da Vinci", "c. 1503–1519", "Louvre Museum", "Paris, France")
        image = self.dialog.get_by_role("img", name="Mona Lisa")
        expect(image).to_have_attribute("src", "https://upload.wikimedia.org/test/mona-lisa.png")
        expect(image).to_be_visible()
        self.page.wait_for_function("document.querySelector('dialog img')?.naturalWidth > 0")
        self.assertGreater(image.bounding_box()["width"], 400)
        expect(self.dialog.get_by_text("Licence: Public domain")).to_be_visible()
        expect(self.dialog.get_by_role("link", name="Image source")).to_have_attribute(
            "href", "https://commons.wikimedia.org/wiki/File:Mona_Lisa,_by_Leonardo_da_Vinci,_from_C2RMF_retouched.jpg",
        )

        self.page.keyboard.press("Escape")
        self.open_from_pin("Rijksmuseum", "The Night Watch")
        self.assert_art("The Night Watch", "Rembrandt van Rijn", "1642", "Rijksmuseum", "Amsterdam, Netherlands")
        expect(self.dialog.get_by_role("img")).to_have_attribute("src", "https://upload.wikimedia.org/test/night-watch.png")
        expect(self.dialog.get_by_text("Licence: CC0")).to_be_visible()
        expect(self.dialog.get_by_role("link", name="Image source")).to_have_attribute(
            "href", "https://commons.wikimedia.org/wiki/File:The_Night_Watch_-_HD.jpg",
        )

        self.page.get_by_role("button", name="Close artwork").click()
        self.open_from_pin("Uffizi Gallery", "The Birth of Venus")
        expect(self.dialog.get_by_role("img")).to_have_attribute("src", "https://upload.wikimedia.org/test/venus.png")
        expect(self.dialog.get_by_text("Licence: PD-Art")).to_be_visible()
        self.assertEqual(len(self.requests), 2)
        (images_url, images), (credits_url, credits) = self.requests
        self.assertIn("%7C", images_url)
        self.assertIn("%7C", credits_url)
        expected_images = {
            "action": "query", "format": "json", "formatversion": "2", "origin": "*",
            "redirects": "1", "prop": "pageimages", "piprop": "name|thumbnail", "pithumbsize": "1000", "pilimit": "50",
        }
        self.assertEqual({key: images[key][0] for key in expected_images}, expected_images)
        titles = set(images["titles"][0].split("|"))
        self.assertEqual(len(titles), 33)
        self.assertTrue({"Mona Lisa", "The Night Watch", "The Birth of Venus (Botticelli)", "Arnolfini Portrait"} <= titles)
        self.assertEqual(credits["prop"], ["imageinfo"])
        self.assertEqual(credits["iiprop"], ["url|extmetadata"])
        self.assertEqual(credits["iiextmetadatafilter"], ["LicenseShortName"])
        self.assertEqual(set(credits["titles"][0].split("|")), {
            "File:Mona_Lisa,_by_Leonardo_da_Vinci,_from_C2RMF_retouched.jpg",
            "File:The_Night_Watch_-_HD.jpg",
            "File:Sandro_Botticelli_-_La_nascita_di_Venere.jpg",
            "File:Woman_with_a_Pearl_Necklace.jpg",
            "File:Purple_noons_transparent_might.jpg",
            "File:Banquet_of_Cleopatra.jpg",
        })

    def test_corrected_catalogue_artworks_load_images_and_credits(self):
        self.start()
        works = [
            ("Gemäldegalerie", "Berlin, Germany", "Woman with a Pearl Necklace", "Johannes Vermeer",
             "c. 1662–1665", "pearl-necklace.png", "Woman_with_a_Pearl_Necklace.jpg"),
            ("National Gallery of Victoria", "Melbourne, Australia", "The Purple Noon's Transparent Might",
             "Arthur Streeton", "1896", "purple-noon.png", "Purple_noons_transparent_might.jpg"),
            ("National Gallery of Victoria", "Melbourne, Australia", "The Banquet of Cleopatra",
             "Giovanni Battista Tiepolo", "1744", "banquet-of-cleopatra.png", "Banquet_of_Cleopatra.jpg"),
        ]
        for museum, place, title, artist, year, thumbnail, source in works:
            with self.subTest(artwork=title):
                try:
                    self.open_from_pin(museum, title)
                    self.assert_art(title, artist, year, museum, place)
                    image = self.dialog.get_by_role("img", name=title, exact=True)
                    expect(image).to_have_attribute("src", f"https://upload.wikimedia.org/test/{thumbnail}")
                    expect(image).to_be_visible()
                    self.page.wait_for_function("document.querySelector('dialog img')?.naturalWidth > 0")
                    expect(self.dialog.get_by_text("Licence: Public domain")).to_be_visible()
                    expect(self.dialog.get_by_role("link", name="Image source")).to_have_attribute(
                        "href", f"https://commons.wikimedia.org/wiki/File:{source}",
                    )
                finally:
                    self.page.keyboard.press("Escape")
        expect(self.museum.get_by_text("Lost", exact=True)).to_have_count(0)

    def test_outages_and_retry_preserve_facts(self):
        self.start(land=False, api=False)
        expect(self.map.get_by_text("Land outlines unavailable")).to_be_visible()
        expect(self.page.get_by_text("Wikipedia images or credits could not be loaded.")).to_be_visible()
        self.open_from_pin("Louvre Museum", "Mona Lisa")
        self.assert_art("Mona Lisa", "Leonardo da Vinci", "c. 1503–1519", "Louvre Museum", "Paris, France")
        expect(self.dialog.get_by_text("This artwork image could not be loaded.")).to_be_visible()
        self.api = True
        self.dialog.get_by_role("button", name="Retry").click()
        expect(self.dialog.get_by_role("img", name="Mona Lisa")).to_be_visible()
        expect(self.dialog.get_by_text("Licence: Public domain")).to_be_visible()
        expect(self.page.get_by_text("Wikipedia images or credits could not be loaded.")).to_be_hidden()
        self.assertEqual([params["prop"][0] for _, params in self.requests], ["pageimages", "pageimages", "imageinfo"])
        self.page.keyboard.press("Escape")
        self.open_from_pin("Louvre Museum", "The Raft of the Medusa")
        self.assert_art("The Raft of the Medusa", "Théodore Géricault", "1818–1819", "Louvre Museum", "Paris, France")
        expect(self.dialog.get_by_text("This artwork image could not be loaded.")).to_be_visible()

    def test_failed_thumbnail_and_credits_can_be_retried(self):
        self.start(cdn=False, metadata=False)
        self.open_from_pin("Louvre Museum", "Mona Lisa")
        expect(self.dialog.get_by_text("This artwork image could not be loaded.")).to_be_visible()
        expect(self.dialog.get_by_text("Image licence and source could not be loaded.")).to_be_visible()
        self.cdn = self.metadata = True
        self.dialog.get_by_role("button", name="Retry").first.click()
        expect(self.dialog.get_by_role("link", name="Image source")).to_be_visible()
        self.page.wait_for_function("document.querySelector('dialog img')?.naturalWidth > 0")

    def test_search_finds_museums_artists_and_artworks_and_flies_to_result(self):
        self.start()
        search = self.page.get_by_role("combobox")
        search.click()
        search.press_sequentially("gemalde")
        self.page.get_by_role("option", name="Gemäldegalerie").click()
        self.page.wait_for_function("""() => {
            const scale = parseFloat(document.querySelector('#map-scale').textContent);
            return scale > 1 && scale < 4.5;
        }""")
        expect(self.museum.get_by_role("heading", name="Gemäldegalerie")).to_be_visible()
        expect(self.map.get_by_text("4.5×", exact=True)).to_be_visible()

        search.click()
        search.press_sequentially("botticelli")
        expect(self.page.get_by_role("option", name="The Birth of Venus")).to_be_visible()
        expect(self.page.get_by_role("option", name="Primavera")).to_be_visible()
        search.press("ArrowDown")
        search.press("Enter")
        self.assert_art("The Birth of Venus", "Sandro Botticelli", "c. 1484–1486", "Uffizi Gallery", "Florence, Italy")
        self.page.keyboard.press("Escape")

        search.click()
        search.press_sequentially("night watch")
        self.page.get_by_role("option", name="The Night Watch").click()
        expect(self.dialog.get_by_role("heading", name="The Night Watch")).to_be_visible()
        expect(self.map.get_by_text("4.5×", exact=True)).to_be_visible()
        selected = self.pins.get_by_role("button", name="Rijksmuseum")
        expect(selected).to_have_attribute("aria-pressed", "true")
        map_box, pin_box = self.map.bounding_box(), selected.bounding_box()
        self.assertAlmostEqual(pin_box["x"] + pin_box["width"] / 2, map_box["x"] + map_box["width"] / 2, delta=2)
        self.assertAlmostEqual(pin_box["y"] + pin_box["height"] / 2, map_box["y"] + map_box["height"] / 2, delta=2)

    def test_surprise_centers_museum_and_opens_an_artwork(self):
        self.start()
        previous = None
        for _ in range(2):
            self.page.get_by_role("button", name="Surprise me").click()
            title = self.dialog.get_by_role("heading")
            expect(title).to_be_visible()
            self.assertNotEqual(title.inner_text(), previous)
            previous = title.inner_text()
            expect(self.dialog.get_by_text("Stored at")).to_be_visible()
            expect(self.map.get_by_text("4.5×", exact=True)).to_be_visible()
            selected = self.pins.get_by_role("button", pressed=True)
            expect(selected).to_be_visible()
            name = selected.get_attribute("aria-label")
            expect(self.dialog.get_by_text(name, exact=True)).to_be_visible()
            expect(self.museum.get_by_role("button", name=previous, exact=False)).to_be_visible()
            self.page.keyboard.press("Escape")

    def test_mouse_drag_wheel_and_zoom_controls(self):
        self.start()
        self.map.scroll_into_view_if_needed()
        box = self.map.bounding_box()
        pin = self.pins.get_by_role("button", name="The Metropolitan Museum of Art")
        original = pin.bounding_box()
        x, y = box["x"] + box["width"] * .30, box["y"] + box["height"] * .68
        self.page.mouse.move(x, y)
        self.page.mouse.down()
        self.page.mouse.move(x + 70, y + 25, steps=8)
        self.page.mouse.up()
        shifted = pin.bounding_box()
        self.assertGreater(shifted["x"] - original["x"], 55)
        self.assertGreater(shifted["y"] - original["y"], 15)

        self.page.mouse.wheel(0, -250)
        expect(self.map.get_by_text("1.6×", exact=True)).to_be_visible()
        self.map.get_by_role("button", name="Zoom in").click()
        expect(self.map.get_by_text("2.6×", exact=True)).to_be_visible()
        self.map.get_by_role("button", name="Zoom out").click()
        expect(self.map.get_by_text("1.6×", exact=True)).to_be_visible()
        self.map.get_by_role("button", name="Reset map view").click()
        expect(self.map.get_by_text("1×", exact=True)).to_be_visible()

    def test_phone_touch_drag_pinching_and_artwork(self):
        self.start(mobile=True)
        box = self.map.bounding_box()
        self.assertLessEqual(box["x"] + box["width"], 390)
        pin = self.pins.get_by_role("button", name="The Metropolitan Museum of Art")
        before = pin.bounding_box()
        touch = self.context.new_cdp_session(self.page)

        def gesture(kind, points):
            touch.send("Input.dispatchTouchEvent", {
                "type": kind,
                "touchPoints": [{"id": index, "x": x, "y": y} for index, (x, y) in enumerate(points)],
            })

        x, y = box["x"] + 70, box["y"] + 220
        gesture("touchStart", [(x, y)])
        gesture("touchMove", [(x + 55, y + 20)])
        gesture("touchEnd", [])
        after = pin.bounding_box()
        self.assertGreater(after["x"] - before["x"], 25)
        self.assertGreater(after["y"] - before["y"], 10)

        x, y = box["x"] + 150, box["y"] + 260
        gesture("touchStart", [(x - 20, y), (x + 20, y)])
        gesture("touchMove", [(x - 40, y), (x + 40, y)])
        gesture("touchEnd", [])
        expect(self.map.get_by_text("2×", exact=True)).to_be_visible()

        self.map.get_by_role("button", name="Reset map view").tap()
        expect(self.map.get_by_text("1×", exact=True)).to_be_visible()
        self.pins.get_by_role("button", name="Louvre Museum").tap()
        self.museum.get_by_role("button", name="Mona Lisa").tap()
        self.assert_art("Mona Lisa", "Leonardo da Vinci", "c. 1503–1519", "Louvre Museum", "Paris, France")
        expect(self.dialog.get_by_role("img", name="Mona Lisa")).to_be_visible()
        bounds = self.dialog.bounding_box()
        self.assertLessEqual(bounds["x"] + bounds["width"], 390)
        self.assertLessEqual(bounds["y"] + bounds["height"], 844)
        self.dialog.get_by_role("button", name="Close artwork").tap()
        expect(self.dialog).to_be_hidden()
