"""Playwright verification for CRM RFM, CRM segments, and pricing pages."""

from pathlib import Path
import os

from playwright.sync_api import sync_playwright


BASE_URL = os.environ.get("SKLAT_BASE_URL", "http://127.0.0.1:8000")
EMAIL = os.environ.get("SKLAT_DEMO_EMAIL", "demo@sklat.local")
PASSWORD = os.environ.get("SKLAT_DEMO_PASSWORD", "demo12345")
SCREEN_DIR = Path(__file__).resolve().parent / "screens"
VIEWPORTS = ((1280, 720), (1024, 768), (390, 844))
PAGES = (
    ("crm-rfm", "/crm/rfm/"),
    ("crm-segments", "/crm/segments/"),
    ("pricing", "/pricing/"),
    ("warehouse-form", "/warehouses/warehouses/create/"),
)


def login(page) -> None:
    page.goto(f"{BASE_URL}/login/", wait_until="networkidle")
    if "/login" not in page.url:
        return
    page.locator('input[name="username"]').fill(EMAIL)
    page.locator('input[name="password"]').fill(PASSWORD)
    page.locator('button[type="submit"], input[type="submit"]').first.click()
    page.wait_for_load_state("networkidle")


def main() -> int:
    SCREEN_DIR.mkdir(parents=True, exist_ok=True)
    failed_requests = []
    console_errors = []

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1280, "height": 720})
        page.on("console", lambda message: console_errors.append(
            f"{message.text} @ {message.location.get('url', '')}"
        ) if message.type == "error" else None)
        page.on("response", lambda response: failed_requests.append(f"{response.status} {response.url}")
                    if response.status >= 400 else None)
        login(page)

        page.goto(f"{BASE_URL}/dashboard/", wait_until="networkidle")
        accordion_button = page.locator('[data-bs-target="#collapseWms"]')
        accordion_target = page.locator("#collapseWms")
        accordion_button.click()
        page.wait_for_timeout(150)
        if accordion_button.get_attribute("aria-expanded") != "true" or "show" not in (accordion_target.get_attribute("class") or ""):
            print("FAIL sidebar accordion: WMS group did not open")
            return 1
        print("OK sidebar accordion: WMS group opened")
        page.screenshot(path=str(SCREEN_DIR / "sidebar-accordion-1280x720.png"), full_page=True)

        exit_code = 0
        for name, path in PAGES:
            for width, height in VIEWPORTS:
                page.set_viewport_size({"width": width, "height": height})
                response = page.goto(f"{BASE_URL}{path}", wait_until="networkidle")
                page.wait_for_timeout(250)
                screenshot = SCREEN_DIR / f"{name}-{width}x{height}.png"
                page.screenshot(path=str(screenshot), full_page=True)

                overflow = page.evaluate(
                    "() => document.documentElement.scrollWidth > document.documentElement.clientWidth + 1"
                )
                if response is None or response.status >= 400 or overflow:
                    exit_code = 1
                    print(
                        f"FAIL {name} {width}x{height}: "
                        f"status={response.status if response else 'none'} overflow={overflow}"
                    )
                else:
                    print(f"OK {name} {width}x{height}: {screenshot}")

        browser.close()

    if console_errors:
        exit_code = 1
        print("FAIL console errors:")
        for item in console_errors:
            print(item)
    else:
        print("OK console errors: 0")

    if failed_requests:
        exit_code = 1
        print("FAIL failed requests:")
        for item in failed_requests:
            print(item)
    else:
        print("OK failed requests: 0")

    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
