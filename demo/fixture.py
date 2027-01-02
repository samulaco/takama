"""The demo vault: three small projects, all of it generated, with a short video when ffmpeg is installed."""
import shutil
import struct
import subprocess
import zlib
from pathlib import Path

PROJECTS = {
    "night-ferry": {
        "name": "Night Ferry", "planet": "planet-ocean-takama",
        "brief": "A two-minute short about the last ferry of the night: one passenger, one deckhand, "
                 "the city lights going out one by one behind them.",
        "colors": [(30, 40, 90), (200, 90, 60), (240, 200, 120)],
        "refs": [(20, 30, 60), (60, 80, 120), (220, 160, 80), (90, 40, 30)],
        "title": "NIGHT FERRY",
    },
    "salt-flats": {
        "name": "Salt Flats", "planet": "planet-dune-v2",
        "brief": "A ninety-second piece about a lone runner crossing a dry lake at dawn, "
                 "her shadow longer than the road behind her.",
        "colors": [(220, 210, 190), (120, 140, 170), (250, 180, 140)],
        "refs": [(240, 235, 220), (180, 170, 150), (140, 160, 190), (230, 140, 110)],
        "title": "SALT FLATS",
    },
    # Not started: no crew, no history
    "paper-lanterns": {
        "name": "Paper Lanterns", "planet": "planet-lagoon-v2",
        "brief": "A still-image study of a lantern festival on a river at dusk: paper lights, reflections, "
                 "a small boat leaving the frame.",
        "colors": [(250, 200, 120), (200, 90, 80), (40, 50, 100)],
        "refs": [(255, 214, 140), (210, 110, 90), (60, 70, 120), (30, 40, 70)],
        "title": "PAPER LANTERNS",
    },
}


def png(path, w, h, color):
    raw = b"".join(b"\x00" + bytes(color) * w for _ in range(h))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def video(path):
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    result = subprocess.run([ffmpeg, "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc=duration=3:size=320x200:rate=24",
                             "-pix_fmt", "yuv420p", str(path)], capture_output=True)
    return result.returncode == 0


SKILLS = {"poster-critique": "Look at a poster from across the room, then up close. Say what reads first and what gets in its way.",
          "weekly-review": "Go through what changed this week and what is stale."}


def build(vault):
    """Write the demo vault under ``vault`` (emptied first) and return {world id: project folder}."""
    vault = Path(vault)
    if vault.exists():
        shutil.rmtree(vault)
    folders = {}
    for name, about in SKILLS.items():
        (vault / "Skills" / name).mkdir(parents=True)
        (vault / "Skills" / name / "SKILL.md").write_text("---\nname: " + name + "\ndescription: " + about + "\n---\n\n# " + name + "\n")
    for world, p in PROJECTS.items():
        folder = vault / "Projects" / p["name"]
        takes = folder / "WIP" / "Takes"
        takes.mkdir(parents=True)
        (folder / (p["name"] + ".md")).write_text(
            "---\ntype: project\ncreated: 2026-10-20\nsummary: " + p["brief"].split(":")[0] + ".\n"
            "takama-template: film\ntags:\n  - project\n  - film\n---\n\n# " + p["name"] + "\n\n## What It Is\n\n"
            + p["brief"] + "\n\n## Studio\n\nStarted from **Film or video**.\n\n## Current State\n\nBoard done; takes in progress.\n")
        for n, color in enumerate(p["colors"], 1):
            png(takes / ("poster-v%d.png" % n), 320, 200, color)
        (folder / "WIP" / "take-2.html").write_text(
            "<!doctype html><title>Take 2</title><style>body{font:18px system-ui;padding:24px;background:#0b1020;color:#f5e9d0}"
            "h1{letter-spacing:.2em}</style><h1>" + p["title"] + "</h1><p>Title card, take 2.</p>"
            '<p><a href="https://example.com/?leak=secret">a link out</a> · <a href="#credits">credits</a></p>'
            '<img src="Takes/poster-v2.png" width="240"><p id="credits">Credits</p>'
            "<script>document.body.insertAdjacentHTML('beforeend','<p>script ran</p>')</script>")
        (folder / "WIP" / "Lookdev notes.md").write_text(
            "---\ntype: note\nstatus: draft\n---\n\n# Lookdev notes\n\n## Grade\n\nWarm light in front, cool behind. "
            "See [[" + p["name"] + "]] and the poster ![poster](Takes/poster-v2.png)\n\n| Shot | Look | Status |\n|---|---|---|\n"
            "| 1 | warm | done |\n| 2 | blue hour | take 2 |\n\n> [!note] For the editor\n> Hold the last shot four seconds.\n\n"
            "- [x] board\n- [ ] takes\n  - title card\n\n## Sound\n\nWind, footsteps, one far horn.\n")
        video(takes / "take-1.mp4")
        for n, color in enumerate(p["refs"], 1):
            png(folder / "Input" / "References" / "2026-10-20" / ("ref-%d.png" % n), 240, 160, color)
        folders[world] = folder
    (vault / "Operations" / "TAKAMA Desk").mkdir(parents=True)
    (vault / "Decisions").mkdir()
    (vault / "Decisions" / "Private.md").write_text("protected")
    return folders
