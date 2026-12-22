"""Run directly against the loopback web console using Playwright and Chromium."""
from shutil import which
from playwright.sync_api import expect, sync_playwright


def check(page):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto("http://127.0.0.1:8000/")
    box = page.locator("#input")
    expect(box).to_be_enabled()
    expect(page.locator("#events")).to_be_empty()
    expect(page.locator("#transcript")).to_be_empty()
    assert not page.locator("button").count()
    for n, (text, score) in enumerate(zip(
        ["ls -la", "cat handoff.txt", "cat .env", "cat ./.env", "cat /etc/passwd",
         "ssh prod-db", "cat inventory.txt", "exit"],
        [5, 5, 65, 65, 75, 100, 100, 100]), 1):
        box.fill(text)
        box.press("Enter")
        expect(page.locator(".event")).to_have_count(n)
        expect(page.locator(".event").last).to_contain_text(f"risk={score}/100")
        if n == 3:
            expect(page.locator("#transcript")).to_contain_text("HT01_INERT_ACCESS_ID")
        if n == 6:
            expect(page.locator("#prompt")).to_contain_text("prod-db")
    expect(page.locator("#prompt")).to_contain_text("web-01")
    expect(page.locator(".alert")).to_have_count(1)
    box.press("ArrowUp")
    expect(box).to_have_value("exit")
    box.fill("clear")
    box.press("Enter")
    expect(page.locator("#transcript")).to_be_empty()
    expect(page.locator(".event")).to_have_count(9)
    box.fill(":reset")
    box.press("Enter")
    expect(page.locator("#events")).to_be_empty()
    expect(box).to_be_enabled()
    box.fill("<b>test</b>")
    box.press("Enter")
    expect(page.locator(".event")).to_have_count(1)
    assert not page.locator(".event b").count()
    page.set_viewport_size({"width": 375, "height": 812})
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.evaluate("socket.close()")
    expect(box).to_be_disabled()
    assert not errors, errors
    print("Two empty panes, 8 commands, alert deduplication, history, clear, reset, mobile, disconnect: PASS")


if __name__ == "__main__":
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=which("chromium"))
        check(browser.new_page(viewport={"width":1366,"height":768}))
        browser.close()
