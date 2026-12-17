"""Stage the pinned MIT Opensky app with Qubit Linux onboarding, leaving git clean."""
from pathlib import Path
import shutil
import sys
import tempfile

CHECK = '''
  if (action === "qubitStatus") {
    const speech = ready("whisper", fetch, AbortSignal.timeout(2000))
      .then(() => true, () => false);
    const vision = fetch("http://127.0.0.1:8090/v1/models", {
      signal: AbortSignal.timeout(2000), redirect: "error"
    }).then(r => r.ok ? r.json() : null)
      .then(j => !!j?.data?.some(m => m.architecture?.input_modalities?.includes("image")))
      .catch(() => false);
    return { speech: await speech, vision: await vision };
  }
'''
STYLE = """
#sky { filter:hue-rotate(55deg) saturate(1.25) }
#win { box-shadow:inset 0 0 0 2px #ff399d; border-radius:12px }
#move { display:flex; align-items:center; padding-left:54px; gap:14px;
  background:linear-gradient(112deg,#441045,#1a102f 74%); color:#ffda61;
  font:900 14px system-ui; letter-spacing:2px; border-bottom:2px solid #fc2997 }
#move:before { content:"⚛"; font-size:26px }
#move:after { content:""; position:absolute; bottom:-2px; left:0; width:24%; height:2px;
  background:linear-gradient(90deg,transparent,#fff,transparent); animation:ray 5s infinite }
@keyframes ray { 0% {transform:translateX(0)} 60%,100% {transform:translateX(315%)} }
#service { font:600 12px system-ui; letter-spacing:0; color:#fff }
#win .btn.pri { border-radius:5px; background:#ffdb58; color:#25112e;
  box-shadow:3px 4px #d20b78; font-weight:800 }
#win .micbig { background:#35183c; color:#fff; border:2px solid #ffbc49 }
#win .copy h1 { font-weight:850; letter-spacing:-1px }
@media(prefers-reduced-motion:reduce){ #move:after {animation:none} }
"""


def stage(source: Path):
    target = source.parent / "qubit-opensky"
    with tempfile.TemporaryDirectory(dir=source.parent) as tmp:
        base = Path(tmp) / "runtime"
        app = base / "app"
        shutil.copytree(source / "app", app)
        for name in ("package.json", "LICENSE"):
            shutil.copy2(source / name, base / name)
        for name in ("assets", "bin", "node_modules", "scripts"):
            (base / name).symlink_to(source / name, target_is_directory=True)

        def replace(file, before, after):
            path = app / file
            text = path.read_text()
            if text.count(before) != 1:
                raise ValueError(f"Unexpected Opensky setup in {file}")
            path.write_text(text.replace(before, after))

        hook = 'handle("setup", async (action, value) => {'
        replace("main.js", hook, hook + CHECK)
        replace("setup.html", "<title>Opensky</title>", "<title>Qubit Desktop</title>")
        replace("setup.html", '<div id="move"></div>',
                '<div id="move">QUBIT / DESKTOP <span id="service" role="status"></span></div>')
        with (app / "setup.css").open("a") as css:
            css.write(STYLE)
        replace("setup.js", "  mic() {", """  async mic() {
    const mine = token;
    $("service").textContent = "Checking local services…";
    const health = await sky.invoke("setup", "qubitStatus").catch(() => ({}));
    if (mine !== token) return;
    $("service").textContent = (health.speech ? "Voice ready" : "Voice offline")
      + (health.vision ? "  •  Strata vision ready" : "  •  Check Strata vision");
    if (health.vision && !prefs.customBaseUrl) prefs.customBaseUrl = "http://127.0.0.1:8090/v1";
    if (health.speech) prefs.localVoice = true;
    else prefs.localVoice = false;""")
        replace("setup.js", "&& !prefs.packagedVoice) {", "&& !prefs.packagedVoice && !prefs.localVoice) {")
        replace("setup.js", "The built-in voice isn’t in the Linux app yet. You can add it with a short guide, or type for now.",
                "Run Set up for your OS in Qubit’s Computer panel, then retry. You can also type.")
        replace("setup.js", 'link(tr("Open the guide"), () => sky.invoke("getKey", "voiceGuide"))',
                'link("Retry", () => go("mic"))')
        for line in ("Let Opensky hear you", "Set up Opensky", "Let Opensky help on screen"):
            replace("setup.js", line, line.replace("Opensky", "Qubit Desktop"))
        previous = Path(tmp) / "previous"
        if target.exists():
            target.rename(previous)
        try:
            base.rename(target)
        except OSError:
            if previous.exists():
                previous.rename(target)
            raise


if __name__ == "__main__":
    stage(Path(sys.argv[1]).resolve())
