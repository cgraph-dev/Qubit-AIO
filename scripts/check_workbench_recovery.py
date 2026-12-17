"""Read-only live regression for linked sessions. Run with the dashboard on 8890."""

from pathlib import Path
from urllib.parse import quote, urlsplit
from uuid import uuid4

import httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8890"


def check(browser, prefix, width, sid):
    page = browser.new_page(viewport={"width": width, "height": 880})
    page.set_default_timeout(10000)
    errors = []
    page.on("pageerror", lambda _: errors.append("script error"))
    path = prefix + "/session/" + quote(sid, safe="")
    query = "?check=13&check=keep#anchor"
    page.goto(BASE + path + query, wait_until="domcontentloaded")
    for reload in (False, True):
        if reload:
            page.reload(wait_until="domcontentloaded")
        page.wait_for_function(
            "() => typeof S !== 'undefined' && S._bootReady && S.messages?.length > 0"
        )
        assert page.evaluate("S.session.session_id") == sid
        assert page.locator("#msgInner").first.inner_text().strip()
        assert page.evaluate("localStorage.getItem('qubit-wb-session')") == sid
        assert urlsplit(page.url).path == path
    print(width, prefix, "restored after reload", flush=True)
    stale = prefix + "/session/missing-" + uuid4().hex
    with page.expect_response(
        lambda r: urlsplit(r.url).path == prefix + "/api/session" and r.status == 404
    ):
        page.goto(BASE + stale + query, wait_until="domcontentloaded")
    page.wait_for_function("() => !location.pathname.includes('/session/')")
    assert (
        page.url.rstrip("/") == BASE + prefix + "/" + query
        or page.url == BASE + prefix + query
    )
    assert page.evaluate("localStorage.getItem('qubit-wb-session')") == sid
    print(width, prefix, "stale link removed, prior selection intact", flush=True)
    page.route(
        "**/api/session?**",
        lambda route: route.fulfill(status=502, json={"error": "test outage"}),
    )
    page.goto(BASE + path + query, wait_until="domcontentloaded")
    page.get_by_text(
        "Failed to load session. Try refreshing or switching sessions.", exact=True
    ).first.wait_for(state="attached")
    assert urlsplit(page.url).path == path
    assert page.evaluate("localStorage.getItem('qubit-wb-session')") == sid
    page.unroute("**/api/session?**")
    page.reload(wait_until="domcontentloaded")
    page.wait_for_function(
        "() => typeof S !== 'undefined' && S._bootReady && S.messages?.length > 0"
    )
    assert page.evaluate("S.session.session_id") == sid
    assert not errors, errors
    page.close()
    print(width, prefix, "recovered after temporary failure", flush=True)


def main():
    token = (
        (Path.home() / ".config/qubit-voicebridge/webui-token.txt").read_text().strip()
    )
    with httpx.Client(
        base_url=BASE, trust_env=False, headers={"X-Api-Token": token}
    ) as client:
        rows = client.get("/wb/api/sessions").raise_for_status().json()["sessions"]
        sid = next(
            r["session_id"]
            for r in rows
            if r["message_count"] and not r["is_streaming"] and not r["archived"]
        )
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for width in (390, 1440):
            for prefix in ("/wb", "/qubit-workbench"):
                check(browser, prefix, width, sid)
        browser.close()


if __name__ == "__main__":
    main()
