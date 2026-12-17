# Desktop assistants

Open **Computer → Terminal → Desktop assistants** on the dashboard. Choose DeskDive for an interactive session or Opensky for a floating command bar. You can also say “launch app deskdive” or “launch app opensky” to Voice Bridge. Confirm only on a trusted host. The window opens where Qubit runs, even if you are browsing remotely.

## Install from a checkout

Select **Set up for your OS** in Desktop assistants and confirm. This uses the operating system of the dashboard host. It checks pinned revisions, skips existing builds and installs local Whisper on Linux with systemd. Check `~/.local/share/qubit-desktop/setup.log` if setup fails. The application builds still require the tools below.

For manual setup run `python scripts/setup_desktop.py --auto` as the user running Qubit. You need Git, a Rust toolchain with Cargo, Node.js and npm, plus the native build dependencies in the corresponding OS job in `.github/workflows/desktop-upstreams.yml`. Linux builds include Wayland and need a graphical terminal. Hyprland capture needs grim and hyprctl with one active output. Grant OS screen recording, accessibility and microphone permissions only as needed.

The script installs pinned source trees in `~/.local/share/qubit-desktop` and preserves an existing `local.toml`. It stops on a different revision or tracked changes. New DeskDive profiles use Strata at `http://127.0.0.1:8090/v1`. Start Strata with the Qwen vision projector enabled first. Setup does not download the 35B weights. Existing profiles keep their provider.

## Open Qubit Office

Open **Qubit Office → Open Qubit Office** on the local dashboard. If Office is stopped, Qubit starts the sibling Qubit-Office checkout or installs a pinned copy for your user. Install Git, Node.js 22.12+ and npm first. Allow the new tab or click Open again after the status changes to Running.

## Xorg login

On Xorg the dashboard launches the original DeskDive terminal and floating control bar. Click the field, type a request and press Enter. Click Stop or press Escape twice to end capture. A Linux user service started before login now checks the user manager for the current display at launch. Close an old app before launching it again after changing desktops.

## DeskDive on Hyprland

Launch DeskDive again after closing any old session with `quit` in its terminal. The original fullscreen XWayland overlay can blur the entire desktop and lose clicks. Qubit opens a small interactive window instead. Type in the top field, then press Enter or Send. Stop or Escape closes the session. With no Python Tk support the launcher uses a terminal. The pinned DeskDive binary still handles commands, using X11 through XWayland. Native Wayland windows may be inaccessible. Overlay annotations and on-screen confirmations are unavailable in this mode. Stop if a review cannot be completed. Avoid including secrets in the window or on screen.

## Opensky voice on Linux

On Linux, close any old Opensky window, run **Set up for your OS**, then choose **Launch** next to Opensky. Look for **Voice ready** and **Strata vision ready**. Choose **Turn on microphone** to speak or **Continue without voice** to type. In **Settings → Connection**, select the custom OpenAI-compatible provider with URL `http://127.0.0.1:8090/v1`, key `local` and model `qwen4-35b-a3b-gsq-rco-iq2_s`. The local Whisper service must answer on port 8178. On Hyprland use one active output for desktop control.

Automatic Linux setup downloads the Whisper base model (about 148 MB) and starts a user service on loopback port 8178. To install only voice, use `python scripts/setup_desktop.py --opensky-voice`. Use `systemctl --user status qubit-opensky-voice` to check it or `systemctl --user stop qubit-opensky-voice` to stop it. Launching Opensky through Qubit starts the installed service again. DeskDive has separate audio settings.

## DeskDive voice on Linux

With the standard setup and Strata running, close any text-only DeskDive session. From the Qubit checkout with the Python environment active, run `python -m voicebridge.deskdive_voice --check` for diagnostics. Run `python -m voicebridge.deskdive_voice` to start the microphone and screen session. Close sensitive windows first. Click Stop or press Escape twice to finish.

This reuses the installed Whisper model on a temporary loopback port with the endpoint DeskDive expects. It keeps the configured vision provider and leaves Opensky on port 8178. The temporary server closes when DeskDive exits. The dashboard launch still uses your existing local.toml, which defaults to text only.

## Local terminal

Run these commands from the Qubit checkout with the project environment active.

```sh
python -m voicebridge.cli computer-use ops
python -m voicebridge.cli computer-use launch opensky --confirm
python -m voicebridge.cli computer-use request opensky "page down" --confirm
python -m voicebridge.cli computer-use request deskdive "Describe the foreground window" --confirm
python -m voicebridge.cli computer-use capture --region 0 0 0.5 0.5 --confirm
```

A request grants the selected program desktop control for that request. The Opensky command uses local Strata with Qwen vision when inference is needed. A shortcut may execute without inference. DeskDive reads the local profile. Keep secrets out of command arguments and close private windows first. Capture uses normalized screen coordinates and the existing Qubit snapshot policy.

Qubit checks its emergency stop before launch or request. After launch, stop the native application itself to end its access. Its configured providers may receive screen or audio data. The launcher filters inherited environment variables but does not sandbox access to files or saved credentials. Voice Bridge remains responsible for Qubit voice commands and approvals.

## Check the connection

Run `python -m voicebridge.cli computer-use assistants` from the checkout in the Qubit Python environment. It starts DeskDive in headless MCP mode, lists the advertised tools, checks the Opensky command line and locates both launchers. It never requests a screenshot or a desktop action. A missing component returns exit code 2. Passing this check does not test microphone access, inference or OS input permissions.

For a hands-on test, open a blank document with several pages. Launch Opensky and request “page down”. Check that the document scrolls once. Open DeskDive and ask it to describe the foreground window without clicking or typing. Check its description against the visible window. Use a test desktop with no confidential material.

## Fast local text from the terminal

With the dashboard on 127.0.0.1 port 8890 and one Strata model on port 8090, run
`python3 scripts/qubit_quick.py` from the checkout. Type a message and press
Enter. Use `/exit` or an empty line to quit. For one question, run
`python3 scripts/qubit_quick.py "Explain this error"`. Each invocation starts
a new saved dashboard chat. Open Qubit Chat to resume it. Quick uses recent
text only. Use Agent mode or the regular terminal for tools and files.

On Linux, if the model keeps reloading, check `journalctl -u earlyoom`
for Strata exits and the engine's `VmLck` in `/proc/PID/status`. For the
Qwen build tested here, a separate launch profile with `--ple-io mmap`
and `STRATA_PLE_AUTO_RAM=0` lets Linux reclaim model pages under pressure.
Keep the original profile for rollback. Avoid starting a second server
on the same port.
