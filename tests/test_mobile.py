"""Phone layout: at 375 and 414 px wide nothing scrolls sideways, nothing spills off screen, and every control is
at least 44 x 44 px. Screenshots land in test-screenshots/ (CI uploads them). Needs Playwright + Chromium; skipped
when they are not installed."""
import os
import re
import sys
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

REQUIRED = os.environ.get("QT_REQUIRE_BROWSER") == "1"  # CI sets this, so a missing browser fails instead of skipping
if REQUIRED:
    import playwright.sync_api as sync_api
else:
    sync_api = pytest.importorskip("playwright.sync_api")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import web  # noqa: E402

SHOTS = ROOT / "test-screenshots"
WIDTHS = (375, 414)
SCREENS = ("import", "practice", "library", "sessions", "settings")
GUIDE = ROOT / "field-guide.local.html"  # the friends' guide holds the host's address, so it is kept out of git

PROBE = """() => {
  const W = innerWidth, wide = [], small = [];
  const scrolls = el => { for (let p = el.parentElement; p && p !== document.body; p = p.parentElement) {
    const o = getComputedStyle(p).overflowX; if (o === 'auto' || o === 'scroll' || o === 'hidden') return true; } return false; };
  for (const el of document.querySelectorAll('body *')) {
    const r = el.getBoundingClientRect();
    if (!r.width || !r.height || el.closest('.hidden,[hidden]') || getComputedStyle(el).visibility === 'hidden') continue;
    const name = `${el.tagName.toLowerCase()}${el.id ? '#' + el.id : ''}${el.className && typeof el.className === 'string' ? '.' + el.className.trim().split(/\\s+/).join('.') : ''}`;
    if (!scrolls(el) && (r.right > W + 1 || r.left < -1)) wide.push(`${name} ${Math.round(r.left)}..${Math.round(r.right)}`);
    if (el.matches('button, a[href], select, summary, input:not([type=hidden]):not([type=file])') && (r.width < 44 || r.height < 44))
      small.push(`${name} "${(el.textContent || el.value || '').trim().slice(0, 20)}" ${Math.round(r.width)}x${Math.round(r.height)}`);
  }
  return {scrollWidth: document.documentElement.scrollWidth, width: W, wide: wide.slice(0, 20), small: [...new Set(small)]};
}"""


@pytest.fixture(scope="module")
def base():
    server = ThreadingHTTPServer(("127.0.0.1", 0), web.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


@pytest.fixture(scope="module")
def browser():
    with sync_api.sync_playwright() as p:
        try:
            b = p.chromium.launch()
        except Exception as e:  # Playwright installed but its browser was not downloaded
            if REQUIRED:
                raise
            pytest.skip(f"Chromium not available: {e}")
        yield b
        b.close()


def phone(browser, width):
    page = browser.new_page(viewport={"width": width, "height": 800}, device_scale_factor=2, is_mobile=True, has_touch=True)
    page.on("dialog", lambda d: d.dismiss())
    page.route(re.compile(r"^https?://[^/]+:(8000|8443)/"), lambda route: route.abort())  # no backend, same on every machine
    return page


def check(page, label):
    SHOTS.mkdir(exist_ok=True)
    page.screenshot(path=str(SHOTS / f"{label}.png"))
    r = page.evaluate(PROBE)
    assert r["scrollWidth"] <= r["width"], f"{label}: page scrolls sideways ({r['scrollWidth']} > {r['width']})"
    assert not r["wide"], f"{label}: off screen: {r['wide']}"
    assert not r["small"], f"{label}: tap targets under 44 px: {r['small']}"


@pytest.mark.parametrize("width", WIDTHS)
@pytest.mark.parametrize("screen", SCREENS)
def test_app_screens_fit_a_phone(base, browser, width, screen):
    page = phone(browser, width)
    page.goto(base + "/qt-stems.html")
    page.wait_for_timeout(1500)  # the app asks the (absent) backend for health and a passcode first
    page.evaluate("""(screen) => {
        document.getElementById('lock').classList.add('hidden');
        for (const s of document.querySelectorAll('.screen')) s.classList.add('hidden');
        document.getElementById(screen + 'Screen').classList.remove('hidden');
    }""", screen)
    page.wait_for_timeout(150)
    check(page, f"app-{screen}-{width}")
    page.close()


@pytest.mark.parametrize("width", WIDTHS)
def test_passcode_screen_fits_a_phone(base, browser, width):
    page = phone(browser, width)
    page.goto(base + "/qt-stems.html")
    page.evaluate("document.getElementById('lock').classList.remove('hidden')")
    check(page, f"app-lock-{width}")
    page.close()


@pytest.mark.parametrize("width", WIDTHS)
def test_status_page_fits_a_phone(base, browser, width):
    page = phone(browser, width)
    page.goto(base + "/status")
    page.wait_for_timeout(300)
    check(page, f"status-{width}")
    page.close()


@pytest.mark.skipif(not GUIDE.exists(), reason="field guide copy is local only")
@pytest.mark.parametrize("width", WIDTHS)
def test_field_guide_fits_a_phone(browser, width):
    page = phone(browser, width)
    page.goto(GUIDE.as_uri())
    page.wait_for_timeout(300)
    check(page, f"guide-{width}")
    page.close()


@pytest.mark.parametrize("width", WIDTHS)
def test_invite_and_passcode_cards_fit_a_phone(base, browser, width):
    page = phone(browser, width)
    page.goto(base + "/qt-stems.html")
    page.wait_for_timeout(800)
    page.evaluate("""() => {
        document.getElementById('lock').classList.add('hidden');
        for (const s of document.querySelectorAll('.screen')) s.classList.add('hidden');
        document.getElementById('settingsScreen').classList.remove('hidden');
        for (const id of ['inviteCard', 'inviteOut', 'inviteNote', 'passCard', 'passNote']) document.getElementById(id).classList.remove('hidden');
        document.getElementById('inviteLink').value = location.origin + '/qt-stems.html#invite=' + 'x'.repeat(32);
        const li = document.createElement('li'), span = document.createElement('span'), b = document.createElement('button');
        span.textContent = 'A friend with a long name: link open until Dec 11, 9:00 PM'; b.textContent = 'Cancel';
        li.append(span, b); document.getElementById('inviteList').append(li);
        document.getElementById('inviteCard').scrollIntoView();
    }""")
    page.wait_for_timeout(150)
    check(page, f"app-invite-cards-{width}")
    page.close()


@pytest.mark.parametrize("width", WIDTHS)
def test_invite_welcome_screen_fits_a_phone(base, browser, width):
    page = phone(browser, width)
    page.goto(base + "/qt-stems.html#invite=" + "x" * 32)  # the backend is blocked, so this also shows the error state
    page.wait_for_timeout(800)
    assert page.is_visible("#invite") and not page.is_visible("#lock")
    check(page, f"app-invite-error-{width}")
    page.evaluate("""() => { for (const id of ['invitePass', 'invitePass2', 'inviteBtn']) document.getElementById(id).classList.remove('hidden'); }""")
    check(page, f"app-invite-{width}")
    page.close()
