"""Check keyboard dismissal on the local dashboard without sending a message."""

from playwright.sync_api import expect, sync_playwright


def main():
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for width in (390, 1440):
            page = browser.new_page(viewport={"width": width, "height": 880})
            page.set_default_timeout(8000)
            page.goto("http://127.0.0.1:8890/qubit-chat", wait_until="domcontentloaded")
            trigger = page.get_by_role("button", name="Chat settings", exact=True)
            panel = page.locator("#qchat-settings")
            expect(trigger).to_be_visible()
            if trigger.get_attribute("aria-expanded") == "true":
                trigger.click()
            for tab_inside in (False, True):
                trigger.press("Enter")
                expect(panel).to_be_visible()
                expect(trigger).to_have_attribute("aria-expanded", "true")
                if tab_inside:
                    page.keyboard.press("Tab")
                    expect(panel.locator(":focus")).to_have_count(1)
                page.keyboard.press("Escape")
                expect(panel).to_be_hidden()
                expect(trigger).to_have_attribute("aria-expanded", "false")
                expect(trigger).to_be_focused()
            print(width, "Chat settings keyboard checks passed")
            page.close()
        browser.close()


if __name__ == "__main__":
    main()
