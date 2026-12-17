"""Focused live checks for the dashboard's built-in aliases. No writes or credentials."""

import re

from playwright.sync_api import expect, sync_playwright

BASE = "http://127.0.0.1:8890/"
QUERY = "?profile=default&check=route13"
ALIASES = {
    "model": "models",
    "providers": "models",
    "model-providers": "models",
    "models/providers": "models",
    "qubit-models": "models",
    "gateway": "system",
    "keys": "env",
}


def main():
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page()
        page.set_default_timeout(8000)
        errors = []
        page.on("pageerror", lambda _: errors.append("page error"))
        page.on(
            "console",
            lambda m: errors.append("console error") if m.type == "error" else None,
        )
        page.on(
            "response", lambda r: errors.append(r.status) if r.status >= 400 else None
        )
        page.on(
            "requestfailed",
            lambda r: (
                errors.append(r.failure) if r.failure != "net::ERR_ABORTED" else None
            ),
        )
        for width in (390, 1440):
            page.set_viewport_size({"width": width, "height": 890})
            for alias, destination in ALIASES.items():
                errors.clear()
                anchor = "#gateway" if alias == "gateway" else "#check"
                target = BASE + destination + QUERY + anchor
                page.goto("about:blank")
                page.goto(
                    BASE + alias + QUERY + "#check", wait_until="domcontentloaded"
                )
                for reload in (False, True):
                    if reload:
                        page.reload(wait_until="domcontentloaded")
                    page.wait_for_url(target)
                    page.locator("main").first.wait_for()
                    expect(page.locator("main").first).to_contain_text(
                        re.compile(r"\S")
                    )
                    assert page.evaluate(
                        "document.documentElement.scrollWidth <= innerWidth"
                    ), alias
                    assert page.url == target, alias
                page.go_back()
                assert page.url == "about:blank", alias
                assert not errors, (width, alias, errors)
                print(width, alias, "passed")
        browser.close()


if __name__ == "__main__":
    main()
