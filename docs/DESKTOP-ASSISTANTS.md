# Desktop assistants

Open **Computer → Terminal → Desktop assistants** on the dashboard. Choose DeskDive for a terminal session or Opensky for a floating command bar. You can also say “launch app deskdive” or “launch app opensky” to Voice Bridge. Confirm only on a trusted host. The window opens where Qubit runs, even if you are browsing remotely.

## Install from a checkout

Run `python scripts/setup_desktop.py` as the user running Qubit. You need Git, a Rust toolchain with Cargo, Node.js and npm, plus the native build dependencies in the corresponding OS job in `.github/workflows/desktop-upstreams.yml`. Linux builds include Wayland and need a graphical terminal. Hyprland capture needs grim and hyprctl with one active output. Grant OS screen recording, accessibility and microphone permissions only as needed.

The script installs pinned source trees in `~/.local/share/qubit-desktop` and preserves an existing `local.toml`. It stops on a different revision or tracked changes. The default DeskDive configuration disables speech and expects an existing local Ollama vision model named `qubit-brain:latest`. Edit the profile to change that model. Opensky's graphical settings are independent. The installer does not install model weights.

## Local terminal

Run these commands from the Qubit checkout with the project environment active.

```sh
python -m voicebridge.cli computer-use ops
python -m voicebridge.cli computer-use launch opensky --confirm
python -m voicebridge.cli computer-use request opensky "page down" --confirm
python -m voicebridge.cli computer-use request deskdive "Describe the foreground window" --confirm
python -m voicebridge.cli computer-use capture --region 0 0 0.5 0.5 --confirm
```

A request grants the selected program desktop control for that request. The Opensky command uses local Ollama with `qubit-brain:latest` when inference is needed. A shortcut may execute without inference. DeskDive reads the local profile. Keep secrets out of command arguments and close private windows first. Capture uses normalized screen coordinates and the existing Qubit snapshot policy.

Qubit checks its emergency stop before launch or request. After launch, stop the native application itself to end its access. Its configured providers may receive screen or audio data. The launcher filters inherited environment variables but does not sandbox access to files or saved credentials. Voice Bridge remains responsible for Qubit voice commands and approvals.

## Check the connection

Run `python -m voicebridge.cli computer-use assistants` from the checkout in the Qubit Python environment. It starts DeskDive in headless MCP mode, lists the advertised tools, checks the Opensky command line and locates both launchers. It never requests a screenshot or a desktop action. A missing component returns exit code 2. Passing this check does not test microphone access, inference or OS input permissions.

For a hands-on test, open a blank document with several pages. Launch Opensky and request “page down”. Check that the document scrolls once. Open DeskDive and ask it to describe the foreground window without clicking or typing. Check its description against the visible window. Use a test desktop with no confidential material.
