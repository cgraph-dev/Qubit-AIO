"""Run as .venv/bin/python -m scripts.check_voice_settings_recovery against port 8890.

Playwright routes settings requests to the real handler with disposable YAML.
The dashboard never receives a write to the operator's settings.
"""

from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

import yaml
from playwright.sync_api import expect, sync_playwright

from voicebridge.config import Config
from voicebridge.voice_edit.routes import handle

SETTINGS = "/api/voice-edit/settings"


SWITCHES = {
    "voice-edit-brain": "brain_router",
    "voice-edit-confirm": "confirm_before_replace",
    "voice-edit-auto-send": "auto_send",
    "voice-edit-block-fullscreen": "block_fullscreen",
    "voice-edit-beep": "beep",
    "voice-edit-noise": "noise_suppression",
    "continuous-mode": "continuous_mode",
    "voice-edit-verbatim": "verbatim_transcript",
    "voice-edit-agc": "agc",
    "voice-edit-local-think": "local_think",
    "voice-edit-speak-answers": "speak_answers",
    "voice-edit-history-panel": "history_panel",
    "voice-edit-waveform-ingame": "waveform_ingame",
    "voice-edit-debug-log": "debug_log",
    "voice-edit-disable_key_repeat": "disable_key_repeat",
    "voice-edit-text_commands": "text_commands",
    "voice-edit-allow-api": "allow_api",
    "voice-edit-enabled": "enabled",
}


def check_switches(page, path):
    expected = {}
    for test_id, key in SWITCHES.items():
        control = page.get_by_test_id(test_id)
        control.wait_for(state="attached")
        control.evaluate("""element => {
            for (let node = element.parentElement; node; node = node.parentElement)
                if (node.tagName === 'DETAILS' && !node.open)
                    node.querySelector('summary').click()
        }""")
        expected[test_id] = control.get_attribute("aria-checked") == "false"
        with page.expect_response(
            lambda r: r.request.method == "PUT"
            and urlsplit(r.url).path.removeprefix("/agent") == SETTINGS
        ) as result:
            control.click()
        assert result.value.ok, key
        raw = yaml.safe_load(path.read_text())
        actual = (raw["intent"]["local_llm"]["think"] if key == "local_think"
                  else raw["voice_edit"][key])
        assert actual is expected[test_id], key
        expect(control).to_have_attribute("aria-checked", str(actual).lower())
    page.reload(wait_until="domcontentloaded")
    for test_id, value in expected.items():
        expect(page.get_by_test_id(test_id)).to_have_attribute(
            "aria-checked", str(value).lower()
        )


def exercise(browser, path, width):
    def config():
        return Config(yaml.safe_load(path.read_text()), path=path)

    def saved():
        return config().data["voice_edit"].get("prompts", {})

    path.write_text("voice_edit: {}\n")
    _, payload = handle(config(), "GET", SETTINGS)
    actions = [row["action"] for row in payload["settings"]["prompts"]]
    pending = dict.fromkeys(actions, "Fixture copy")
    path.write_text(yaml.safe_dump({"voice_edit": {"prompts": pending}}))
    page = browser.new_page(
        viewport={"width": width, "height": 870}, service_workers="block"
    )
    page.set_default_timeout(15000)
    errors = []
    page.on("pageerror", lambda _: errors.append("script error"))
    failed = False

    def intercept(route):
        nonlocal failed
        req = route.request
        endpoint = urlsplit(req.url).path
        endpoint = endpoint.removeprefix("/agent")
        if endpoint in (SETTINGS, SETTINGS + "/restore"):
            if not failed and req.method == "GET":
                failed = True
                route.fulfill(status=503, json={"error": "test outage"})
                return
            status, data = handle(
                config(),
                req.method,
                endpoint,
                req.post_data_json if req.post_data else {},
            )
            route.fulfill(status=status, json=data)
        elif req.method in ("GET", "HEAD"):
            route.continue_()
        else:
            route.abort()

    page.route("**/api/voice-edit/**", intercept)
    page.goto(
        "http://127.0.0.1:8890/voice-edit?check=13", wait_until="domcontentloaded"
    )
    page.get_by_role("button", name="Retry loading settings").press("Enter")
    page.get_by_test_id("voice-edit-enabled").wait_for()
    assert page.evaluate("document.activeElement.tagName") == "H2"
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    for action in actions:
        button = page.get_by_test_id("voice-edit-restore-" + action)
        with page.expect_response(
            lambda r: (
                urlsplit(r.url).path.removeprefix("/agent") == SETTINGS
                and r.request.method == "GET"
            )
        ):
            button.click()
        expect(page.get_by_test_id("voice-edit-page-status")).to_have_text(
            "default restored"
        )
        pending.pop(action)
        assert saved() == pending, action
    path.write_text(
        yaml.safe_dump(
            {"voice_edit": {"prompts": dict.fromkeys(actions, "Fixture copy")}}
        )
    )
    page.reload(wait_until="domcontentloaded")
    page.get_by_test_id("voice-edit-restore-all").click()
    expect(page.get_by_test_id("voice-edit-page-status")).to_have_text(
        "defaults restored"
    )
    assert not saved() and not errors
    print(
        width,
        "keyboard retry, individual restores",
        len(actions),
        "and restore all passed",
    )
    check_switches(page, path)
    assert not errors
    print(width, len(SWITCHES), "switches persisted after reload")
    page.close()


def main():
    with TemporaryDirectory() as home, sync_playwright() as pw:
        browser = pw.chromium.launch()
        for width in (390, 1440):
            exercise(browser, Path(home) / "voice.yaml", width)
        browser.close()


if __name__ == "__main__":
    main()
