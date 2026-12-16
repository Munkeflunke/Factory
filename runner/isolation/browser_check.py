"""Open an application in real Chromium and report what happened.

Part of the image, so a build cannot edit it. Codex may run it too:
python /browser_check.py application/<folder>
"""
import base64
import functools
import json
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PORT = 8000
URL = f"http://127.0.0.1:{PORT}/"
EMPTY_PAGE = """() => !document.body || (!document.body.innerText.trim()
    && !document.querySelector('canvas,svg,img,video,input,button'))"""
# getContext returns null for a WebGL canvas, which cannot be judged this way.
EMPTY_CANVAS = """() => {
    const all = [...document.querySelectorAll('canvas')].filter(c => c.width && c.height && c.offsetParent);
    const largest = all.sort((a, b) => b.width * b.height - a.width * a.height)[0];
    const context = largest && largest.getContext('2d');
    return !!context && !context.getImageData(0, 0, largest.width, largest.height).data.some(Boolean);
}"""


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *_):
        pass


def start(folder):
    """Serve index.html, or run app.py. Return its kind and process."""
    if (folder / "index.html").is_file():
        server = ThreadingHTTPServer(("127.0.0.1", PORT), functools.partial(Quiet, directory=str(folder)))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        return "static", None
    if (folder / "app.py").is_file():
        return "server", subprocess.Popen([sys.executable, "app.py"], cwd=folder, stdin=subprocess.DEVNULL,
                                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return "none", None


def wait(process):
    for _ in range(100):
        try:
            urllib.request.urlopen(URL, timeout=2).close()
            return True
        except urllib.error.HTTPError:
            return True
        except OSError:
            if process and process.poll() is not None:
                return False
            time.sleep(0.2)
    return False


def use(page):
    """Click and drag like a person would, so errors outside page load also appear."""
    for button in page.locator("button:visible").all()[:6]:
        try:
            button.click(timeout=1000)
        except Exception:  # Covered or removed by an earlier click.
            pass
    canvases = [c.bounding_box() for c in page.locator("canvas:visible").all()[:5]]
    box = max((b for b in canvases if b), key=lambda b: b["width"] * b["height"], default=None)
    if box:
        for row in (0.25, 0.5, 0.75):
            for column in (0.25, 0.5, 0.75):
                x, y = box["x"] + box["width"] * column, box["y"] + box["height"] * row
                page.mouse.move(x, y)
                page.mouse.down()
                page.mouse.move(x - box["width"] * 0.15, y + box["height"] * 0.1, steps=5)
                page.mouse.up()
                page.wait_for_timeout(150)
    page.wait_for_timeout(1500)


def check(folder):
    from playwright.sync_api import sync_playwright

    kind, process = start(folder)
    report = {"kind": kind, "problems": [], "failed_requests": [], "screenshots": []}
    if kind == "none":
        return report
    problems = report["problems"]

    def note(items, text):
        text = " ".join(str(text).split())[:300]
        if text not in items and len(items) < 10:
            items.append(text)

    try:
        if not wait(process):
            problems.append(f"app.py did not answer on port {PORT}")
            return report
        with sync_playwright() as p:
            browser = p.chromium.launch()
            for name, size, touch in (("desktop", (1280, 800), False), ("phone", (390, 844), True)):
                context = browser.new_context(viewport=dict(width=size[0], height=size[1]), has_touch=touch)
                page = context.new_page()
                page.on("pageerror", lambda error, name=name: note(problems, f"{name}: {error}"))
                page.on("requestfailed", lambda request: note(report["failed_requests"], request.url))
                page.on("dialog", lambda dialog: dialog.dismiss())

                def shoot(label):
                    data = page.screenshot(type="jpeg", quality=60)
                    report["screenshots"].append({"name": label, "jpeg": base64.b64encode(data).decode()})

                response = page.goto(URL, wait_until="load", timeout=20000)
                if not response or not response.ok:
                    note(problems, f"{name}: the page did not load")
                page.wait_for_timeout(1500)
                if page.evaluate(EMPTY_PAGE):
                    note(problems, f"{name}: the page is empty")
                elif page.evaluate(EMPTY_CANVAS):
                    note(problems, f"{name}: the canvas is empty")
                shoot(f"{name} after loading")
                if not touch:
                    use(page)
                    shoot(f"{name} after clicking and dragging")
                context.close()
            browser.close()
    except Exception as exc:
        note(problems, f"Browser check stopped: {type(exc).__name__}: {exc}")
    finally:
        if process:
            process.kill()
    return report


if __name__ == "__main__":
    result = check(Path(sys.argv[1]).resolve())
    if "--json" not in sys.argv:
        for number, shot in enumerate(result.pop("screenshots"), 1):
            path = Path("/tmp") / f"factory-{number}.jpg"
            path.write_bytes(base64.b64decode(shot["jpeg"]))
            print(f"Screenshot: {path} ({shot['name']})")
    print(json.dumps(result))
