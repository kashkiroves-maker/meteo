"""Run while app.py is running; captures the real browser interface."""
from pathlib import Path
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page(viewport={"width": 1100, "height": 950}, device_scale_factor=1)
    page.goto('http://127.0.0.1:5000')
    page.locator('#training-logs tr').first.wait_for()
    page.screenshot(path=str(Path(__file__).with_name('before.png')), full_page=True)
    page.click('#train-btn')
    page.wait_for_function("document.querySelector('#training-status').className === 'success'")
    page.wait_for_function("!document.querySelector('#train-btn').disabled")
    page.screenshot(path=str(Path(__file__).with_name('screenshot.png')), full_page=True)
    browser.close()
