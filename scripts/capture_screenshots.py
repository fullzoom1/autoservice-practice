"""Capture UI screenshots using synthetic demo data in CI."""
import os
import time
from urllib.request import urlopen
from playwright.sync_api import sync_playwright


BASE_URL = os.environ.get("AUTOSERVICE_URL", "http://127.0.0.1:5000")


def wait_for_app():
    for _ in range(30):
        try:
            urlopen(BASE_URL, timeout=2).read()
            return
        except Exception:
            time.sleep(1)
    raise RuntimeError("Flask app did not become ready")


def main():
    os.makedirs("artifacts", exist_ok=True)
    wait_for_app()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.goto(f"{BASE_URL}/orders", wait_until="networkidle")
        page.screenshot(path="artifacts/orders.png", full_page=True)
        page.goto(f"{BASE_URL}/masters", wait_until="networkidle")
        page.screenshot(path="artifacts/masters.png", full_page=True)
        page.goto(f"{BASE_URL}/analytics", wait_until="networkidle")
        page.screenshot(path="artifacts/analytics.png", full_page=True)
        page.goto(f"{BASE_URL}/audit", wait_until="networkidle")
        page.screenshot(path="artifacts/audit.png", full_page=True)
        browser.close()


if __name__ == "__main__":
    main()
