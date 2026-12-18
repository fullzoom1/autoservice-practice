"""Capture authenticated UI screenshots using synthetic data in CI."""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from urllib.request import urlopen
from playwright.sync_api import sync_playwright

from modules import accounts, notifications
from modules.db import Storage
import config

BASE_URL = os.environ.get("AUTOSERVICE_URL", "http://127.0.0.1:5000")
AUTH_DB = os.environ.get("AUTOSERVICE_AUTH_DB", "data/accounts.sqlite3")
ADMIN_LOGIN = os.environ.get("AUTOSERVICE_ADMIN_LOGIN", "admin")
ADMIN_PASSWORD = os.environ.get("AUTOSERVICE_ADMIN_PASSWORD", "Admin123!")


def wait_for_app():
    for _ in range(30):
        try:
            urlopen(BASE_URL, timeout=2).read()
            return
        except Exception:
            time.sleep(1)
    raise RuntimeError("Flask app did not become ready")


def prepare_demo_accounts():
    accounts.ensure_admin(AUTH_DB)
    users = accounts.list_users(AUTH_DB)
    if not any(user["username"] == "demo_master" for user in users):
        data = Storage.load(config.DATA_FILE)
        master_id = next(iter(data.masters), None)
        if master_id:
            accounts.create_user(AUTH_DB, "demo_master", "Master123!", "Демо мастер", "master", master_id)
    if not any(user["username"] == "demo_client" for user in users):
        data = Storage.load(config.DATA_FILE)
        client_id = next(iter(data.clients), None)
        if client_id:
            accounts.create_user(AUTH_DB, "demo_client", "Client123!", "Демо клиент", "client", client_id)
    admin = next(user for user in accounts.list_users(AUTH_DB) if user["username"] == ADMIN_LOGIN)
    if not notifications.list_for_user(AUTH_DB, admin["id"]):
        notifications.create(AUTH_DB, admin["id"], "demo_event", "Добро пожаловать",
                             "Демонстрационное уведомление для проверки центра уведомлений.")


def main():
    os.makedirs("artifacts", exist_ok=True)
    prepare_demo_accounts()
    wait_for_app()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.goto(f"{BASE_URL}/login", wait_until="networkidle")
        page.locator('input[name="username"]').fill(ADMIN_LOGIN)
        page.locator('input[name="password"]').fill(ADMIN_PASSWORD)
        page.locator('button[type="submit"]').click()
        page.wait_for_url("**/orders")
        for route, filename in [
            ("/orders", "orders.png"),
            ("/masters", "masters.png"),
            ("/analytics", "analytics.png"),
            ("/audit", "audit.png"),
            ("/admin/users", "users.png"),
            ("/notifications", "notifications.png"),
            ("/profile", "profile.png"),
        ]:
            page.goto(f"{BASE_URL}{route}", wait_until="networkidle")
            page.evaluate("() => document.fonts.ready.then(() => true)")
            page.screenshot(path=f"artifacts/{filename}", full_page=True)
        page.goto(f"{BASE_URL}/login", wait_until="networkidle")
        page.evaluate("() => document.fonts.ready.then(() => true)")
        page.screenshot(path="artifacts/login.png", full_page=True)
        browser.close()


if __name__ == "__main__":
    main()
