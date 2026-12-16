import base64
import json
import unittest
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import urlparse

from playwright.sync_api import expect, sync_playwright


TESTS = Path(__file__).resolve().parent
SAMPLE = json.loads((TESTS / "pokeapi_sample.json").read_text())
SPRITE = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAABgAAAAYCAYAAADgdz34AAAAJUlEQVR4nGNwyXX6T0vM"
    "MGrBqAWjFoxaMGrBqAWjFoxaMDQsAACyw2C9JT8vJgAAAABJRU5ErkJggg=="
)
POKEMON_PREFIX = "https://pokeapi.co/api/v2/pokemon/"
EMERALD_PREFIX = "https://raw.githubusercontent.com/PokeAPI/sprites/master/sprites/pokemon/versions/generation-iii/emerald/"


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *_args):
        pass


class PokedexBrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        handler = partial(QuietHandler, directory=str(TESTS.parent))
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        cls.addClassCleanup(server.server_close)
        cls.addClassCleanup(thread.join)
        cls.addClassCleanup(server.shutdown)
        cls.url = f"http://127.0.0.1:{server.server_port}/"
        driver = cls.enterClassContext(sync_playwright())
        cls.browser = driver.chromium.launch()
        cls.addClassCleanup(cls.browser.close)

    def open_page(self, *, phone=False, fail_once=(), navigate=True):
        options = {"viewport": {"width": 1280, "height": 850}}
        if phone:
            options = {"viewport": {"width": 390, "height": 844}, "has_touch": True,
                       "is_mobile": True, "device_scale_factor": 2}
        context = self.browser.new_context(**options)
        self.addCleanup(context.close)
        page = context.new_page()
        self.calls = []
        self.errors = []
        pending_failures = set(fail_once)
        page.on("pageerror", lambda error: self.errors.append(str(error)))

        def respond_to_api(route):
            url = route.request.url
            self.calls.append(url)
            key = urlparse(url).path.removeprefix("/api/v2/").strip("/")
            if key in pending_failures:
                pending_failures.remove(key)
                route.abort()
            elif key in SAMPLE:
                route.fulfill(json=SAMPLE[key])
            else:
                route.fulfill(status=404)

        def respond_to_sprite(route):
            self.calls.append(route.request.url)
            if route.request.url.startswith(EMERALD_PREFIX):
                route.fulfill(body=SPRITE, content_type="image/png")
            else:
                route.fulfill(status=404)

        page.route("https://pokeapi.co/**", respond_to_api)
        page.route("https://raw.githubusercontent.com/**", respond_to_sprite)
        if navigate:
            page.goto(self.url)
        return page

    def test_emerald_sprite_and_english_original_versions(self):
        page = self.open_page()
        expect(page.locator("html")).to_have_attribute("lang", "en")
        expect(page.get_by_role("heading", name="Bulbasaur")).to_be_visible()
        image = page.get_by_role("img", name="Bulbasaur Emerald sprite")
        expect(image).to_be_visible()
        expect(image).to_have_attribute("src", EMERALD_PREFIX + "1.png")
        self.assertGreater(image.evaluate("(image) => image.naturalWidth"), 0)
        panel = page.get_by_role("tabpanel")
        expect(panel).to_contain_text("A strange seed was planted on its back at birth. The plant grows.")
        expect(panel.get_by_role("button")).to_have_text(["Red", "Blue", "Yellow"])
        page.get_by_role("button", name="Yellow").click()
        expect(panel).to_contain_text("It can go for days without eating a single morsel.")
        page.get_by_role("button", name="Blue").click()
        expect(panel).to_contain_text("It grows by drawing energy from the seed.")
        expect(panel).not_to_contain_text("Une graine.")
        expect(panel).not_to_contain_text("A later version.")
        self.assertIn(EMERALD_PREFIX + "1.png", self.calls)
        self.assertNotIn("https://raw.githubusercontent.com/PokeAPI/sprites/master/sprites/pokemon/1.png", self.calls)
        self.assertFalse(self.errors)

    def test_generation_i_overrides_and_evolution_links(self):
        page = self.open_page()
        field = page.get_by_role("textbox", name="Find by number")
        field.press_sequentially("81")
        field.press("Enter")
        expect(page.get_by_role("heading", name="Magnemite")).to_be_visible()
        expect(page.locator("#types")).to_have_text("Electric")

        page.get_by_role("tab", name="Stats").click()
        panel = page.get_by_role("tabpanel")
        for stat, value in [("HP", 25), ("Attack", 34), ("Defense", 70), ("Speed", 45), ("Special", 95)]:
            expect(panel.locator("dl > div").filter(has_text=stat)).to_have_text(f"{stat}{value}")
        expect(panel).not_to_contain_text("Sp. Attack")

        page.get_by_role("tab", name="Stats").press("ArrowRight")
        expect(page.get_by_role("tab", name="Evolution")).to_have_attribute("aria-selected", "true")
        expect(panel.get_by_role("button")).to_have_text(["#081 Magnemite", "#082 Magneton"])
        self.assertIn("https://pokeapi.co/api/v2/evolution-chain/34/", self.calls)
        self.assertNotIn(f"{POKEMON_PREFIX}462/", self.calls)

        field.press("ControlOrMeta+a")
        field.press_sequentially("001")
        field.press("Enter")
        panel.get_by_role("button", name="#003 Venusaur").click()
        expect(page.get_by_role("heading", name="Venusaur")).to_be_visible()
        expect(panel.get_by_role("button", name="#003 Venusaur")).to_have_attribute("aria-current", "true")
        self.assertFalse(self.errors)

    def test_catalog_bounds_scroll_arrows_and_number_search(self):
        page = self.open_page(navigate=False)
        with page.expect_response(POKEMON_PREFIX + "151/"):
            page.goto(self.url)
        urls = {url for url in self.calls if url.startswith(POKEMON_PREFIX)}
        self.assertEqual(urls, {f"{POKEMON_PREFIX}{id}/" for id in range(1, 152)})

        index = page.get_by_role("list", name="Pokémon index")
        expect(index.get_by_role("button")).to_have_count(151)
        previous = page.get_by_role("button", name="Previous Pokémon")
        next_button = page.get_by_role("button", name="Next Pokémon")
        expect(previous).to_be_disabled()
        next_button.click()
        expect(page.get_by_role("heading", name="Ivysaur")).to_be_visible()
        page.keyboard.press("ArrowUp")
        expect(page.get_by_role("heading", name="Bulbasaur")).to_be_visible()

        index.hover()
        page.mouse.wheel(0, 20000)
        mew = index.get_by_role("button", name="#151 Mew")
        expect(mew).to_be_in_viewport()
        mew.click()
        expect(page.get_by_role("heading", name="Mew")).to_be_visible()
        expect(next_button).to_be_disabled()
        expect(index.locator("[aria-current=true]")).to_have_text("#151Mew")

        field = page.get_by_role("textbox", name="Find by number")
        field.click()
        field.press_sequentially("152")
        page.get_by_role("button", name="Go").click()
        expect(page.get_by_role("alert")).to_have_text("Enter a Pokédex number from 1 to 151.")
        expect(page.get_by_role("heading", name="Mew")).to_be_visible()
        self.assertNotIn(f"{POKEMON_PREFIX}152/", self.calls)
        self.assertFalse(self.errors)

    def test_phone_touch_layout_and_live_controls(self):
        page = self.open_page(phone=True)
        expect(page.get_by_role("img", name="Bulbasaur Emerald sprite")).to_be_visible()
        scanner = page.get_by_role("region", name="Pokémon scanner").bounding_box()
        notebook = page.get_by_role("region", name="Pokémon index and research").bounding_box()
        self.assertGreaterEqual(notebook["y"], scanner["y"] + scanner["height"])
        self.assertLessEqual(notebook["x"] + notebook["width"], 390)
        expect(page.locator(".hardware-controls")).to_be_visible()
        page.get_by_role("button", name="Next Pokémon").tap()
        expect(page.get_by_role("heading", name="Ivysaur")).to_be_visible()
        field = page.get_by_role("textbox", name="Find by number")
        field.tap()
        field.press_sequentially("151")
        page.get_by_role("button", name="Go").tap()
        expect(page.get_by_role("heading", name="Mew")).to_be_visible()
        page.get_by_role("tab", name="Entry").tap()
        expect(page.get_by_role("tabpanel")).to_contain_text("When viewed through a microscope")
        self.assertFalse(self.errors)

    def test_failed_request_can_be_retried_without_placeholder_data(self):
        page = self.open_page(fail_once=("pokemon/1",))
        expect(page.get_by_text("Could not reach PokéAPI.")).to_be_visible()
        expect(page.get_by_role("img")).to_have_count(0)
        page.get_by_role("button", name="Retry connection").click()
        expect(page.get_by_role("img", name="Bulbasaur Emerald sprite")).to_be_visible()
        self.assertEqual(self.calls.count(POKEMON_PREFIX + "1/"), 2)
        self.assertFalse(self.errors)

    def test_readout_identifies_pokeapi_failure_and_retries_in_place(self):
        cases = (
            ("Entry", "pokemon-species/1", "the Pokédex entry", "A strange seed"),
            ("Stats", "pokemon/1", "base stats", "Special"),
            ("Evolution", "evolution-chain/1", "evolution data", "#003 Venusaur"),
        )
        for tab, endpoint, data, recovered in cases:
            with self.subTest(tab=tab):
                page = self.open_page(fail_once=(endpoint,))
                page.get_by_role("tab", name=tab).click()
                panel = page.get_by_role("tabpanel")
                expect(panel.get_by_role("alert")).to_have_text(f"Could not load {data} from PokéAPI.")
                panel.get_by_role("button", name="Retry", exact=True).click()
                expect(panel).to_contain_text(recovered)
                expect(panel.get_by_role("alert")).to_have_count(0)
                expect(page.get_by_role("tab", name=tab)).to_have_attribute("aria-selected", "true")
                self.assertEqual(self.calls.count(f"https://pokeapi.co/api/v2/{endpoint}/"), 2)
                self.assertFalse(self.errors)


if __name__ == "__main__":
    unittest.main()
