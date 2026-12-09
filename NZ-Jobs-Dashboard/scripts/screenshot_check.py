#!/usr/bin/env python3
"""Headless screenshot + rendered content check (Section 6)."""
from playwright.sync_api import sync_playwright

with sync_playwright() as pw:
    browser = pw.chromium.launch(headless=True)
    page = browser.new_page(viewport={"width": 1400, "height": 1000})
    page.goto("http://localhost:8501", wait_until="networkidle", timeout=30000)
    page.wait_for_timeout(5000)
    page.screenshot(path="screenshot-home.png", full_page=True)
    body = page.inner_text("body")
    assert body and len(body) > 100, "app rendered too little"
    print("screenshot check OK; len=", len(body))
    browser.close()
