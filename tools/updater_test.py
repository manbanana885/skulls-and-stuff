"""The in-game updater, against a fake GitHub. python tools/updater_test.py [outdir]"""
import os
import sys
import io
import json
import shutil
import hashlib
import tempfile

os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"
os.environ["SKULLS_SAVE"] = os.devnull
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "game"))
os.chdir(ROOT)
import pygame  # noqa: E402
import updater as UPD  # noqa: E402

out = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("TEMP", ".")
os.makedirs(out, exist_ok=True)
fails = []


def check(ok, msg):
    print(("ok   " if ok else "FAIL ") + msg)
    if not ok:
        fails.append(msg)


def png(w, h, col):
    s = pygame.Surface((w, h), pygame.SRCALPHA)
    s.fill(col)
    b = io.BytesIO()
    pygame.image.save(s, b, "x.png")
    return b.getvalue()


class FakeHub:
    """A commit's files, served the way api.github.com / raw.githubusercontent.com would."""

    def __init__(self, files, sha="c0ffee" * 6 + "abcd", message="Sharper teeth\n\nlonger body"):
        self.files, self.sha, self.message = files, sha, message
        self.raw_hits = []
        self.corrupt = set()

    def __call__(self, url, accept=None):
        if url.endswith("/commits/main"):
            return json.dumps({"sha": self.sha, "commit": {"message": self.message, "committer": {"date": "2026-11-29T10:00:00Z"}}}).encode()
        if "/git/trees/" in url:
            return json.dumps({"truncated": False, "tree": [
                {"path": p, "type": "blob", "sha": UPD.blob_id(d), "size": len(d)} for p, d in self.files.items()]}).encode()
        path = url.split("/%s/" % self.sha, 1)[1]
        self.raw_hits.append(path)
        d = self.files[path]
        return d[:-1] + b"!" if path in self.corrupt else d


def install_dir(files):
    d = tempfile.mkdtemp(prefix="upd_")
    for p, data in files.items():
        full = os.path.join(d, p)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "wb") as fh:
            fh.write(data)
    return d


def read(d, p):
    with open(os.path.join(d, p), "rb") as fh:
        return fh.read()


MAN = json.dumps({"_meta": {"tile_w": 128}, "zombie": {"dirs": 1, "anims": {"idle": 1}, "size": [64, 32], "anchor": [32.0, 20.0]}}).encode()
base = {
    "game/main.py": b"print('old')\nx = 1\n",
    "game/world.py": b"W = 1\n",
    "game/gone.py": b"old module\n",
    "assets/sprites/manifest.json": MAN,
    "assets/sprites/zombie/idle_00_00.png": png(64, 32, (200, 30, 30, 255)),
    "README.md": b"# readme\n",
    "run_game.bat": b"@echo off\r\n",
    "pi/install_pi.sh": b"#!/bin/bash\necho pi\n",
    "pi/README_PI.txt": b"pi readme\n",
    "blender/build_assets.py": b"blender only\n",
    "tools/x_test.py": b"tests only\n",
}

# ---- an ordinary install (the GitHub zip): main moved on
new = dict(base)
new["game/main.py"] = b"print('new')\nx = 2\n"
new["game/extra.py"] = b"brand new module\n"
del new["game/gone.py"]
hub = FakeHub(new)
local = {p: d for p, d in base.items() if not p.startswith(("pi/", "blender/", "tools/"))}
local["game/world.py"] = b"W = 1\r\n"                      # a Windows checkout's line endings: still the same file
d = install_dir(local)
with open(os.path.join(d, "save.json"), "w") as fh:
    fh.write('{"best": 1234}')
u = UPD.Updater(d, fetch=hub)
check(u.status == "idle", "a plain (non-git) install can update")
u.check(wait=True)
got = sorted(lp for _, lp, _, _ in u.plan["get"])
check(u.status == "available" and got == ["game/extra.py", "game/main.py"],
      "only what changed is fetched (%s); Windows line endings count as unchanged" % got)
check(not any(p.startswith(("blender/", "tools/", "pi/")) for p, _, _, _ in u.plan["get"]),
      "build tools, tests and the Pi scripts aren't part of a PC install")
check(u.plan["drop"] == [], "a first update never deletes anything it didn't install")
check("2 files" in u.summary() and u.latest["message"] == "Sharper teeth", "summary: %s / \"%s\"" % (u.summary(), u.latest["message"]))
u.install(wait=True)
check(u.status == "done" and read(d, "game/main.py") == new["game/main.py"] and read(d, "game/extra.py") == new["game/extra.py"],
      "the new files are in place")
check(read(d, "save.json") == b'{"best": 1234}', "the save file is untouched")
check(not os.path.exists(os.path.join(d, UPD.STAGE)), "the staging folder is cleaned up")
st = json.load(open(os.path.join(d, UPD.STATE)))
check(st["commit"] == hub.sha and st["files"]["game/main.py"] == UPD.blob_id(new["game/main.py"]), "what's installed is recorded")

u2 = UPD.Updater(d, fetch=hub)
u2.check(wait=True)
check(u2.status == "current", "checking again: up to date")

# ---- the next version deletes a file the updater had installed
newer = dict(new)
del newer["game/extra.py"]
newer["game/world.py"] = b"W = 2\n"
hub2 = FakeHub(newer, sha="beef" * 10)
u3 = UPD.Updater(d, fetch=hub2)
u3.check(wait=True)
check(u3.plan["drop"] == ["game/extra.py"], "a file main dropped is removed (%s)" % u3.plan["drop"])
u3.install(wait=True)
check(not os.path.exists(os.path.join(d, "game/extra.py")) and read(d, "game/world.py") == b"W = 2\n"
      and os.path.exists(os.path.join(d, "game/gone.py")), "removed only what it had installed itself")

# ---- a damaged download changes nothing
newest = dict(newer)
newest["game/main.py"] = b"print('newest')\n"
newest["game/world.py"] = b"W = 3\n"
hub3 = FakeHub(newest, sha="feed" * 10)
hub3.corrupt.add("game/world.py")
u4 = UPD.Updater(d, fetch=hub3)
u4.check(wait=True)
u4.install(wait=True)
check(u4.status == "error" and "damaged" in u4.error and read(d, "game/main.py") == new["game/main.py"],
      "a damaged file stops the update before anything changes (%s)" % u4.error)
shutil.rmtree(d)

# ---- the Raspberry Pi edition
pi_local = {"game/main.py": base["game/main.py"], "install_pi.sh": b"#!/bin/bash\necho old pi\n",
            "assets/sprites/manifest.json": UPD.shrink("assets/sprites/manifest.json", MAN),
            "assets/sprites/zombie/idle_00_00.png": UPD.shrink("x.png", base["assets/sprites/zombie/idle_00_00.png"])}
pnew = dict(base)
pnew["assets/sprites/zombie/idle_00_00.png"] = png(64, 32, (30, 200, 30, 255))
pnew["pi/install_pi.sh"] = b"#!/bin/bash\necho new pi\n"
d = install_dir(pi_local)
u = UPD.Updater(d, fetch=FakeHub(pnew, sha="aaaa" * 10))
check(u.pi and u.half_sprites(), "a Pi install is recognised (top-level install_pi.sh, half-size sprites)")
u.check(wait=True)
got = sorted(lp for _, lp, _, _ in u.plan["get"])
check("install_pi.sh" in got and "README_PI.txt" in got and "run_game.bat" not in got and "README.md" not in got,
      "the Pi takes its scripts from pi/, not the PC ones (%s)" % got)
u.install(wait=True)
img = pygame.image.load(os.path.join(d, "assets/sprites/zombie/idle_00_00.png"))
man = json.load(open(os.path.join(d, "assets/sprites/manifest.json")))
check(u.status == "done" and img.get_size() == (32, 16) and img.get_at((5, 5))[1] > 150,
      "new sprites arrive half size (%s)" % (img.get_size(),))
check(man["_meta"]["tile_w"] == 64 and man["zombie"]["size"] == [32, 16] and man["zombie"]["anchor"] == [16.0, 10.0],
      "and so does the sprite manifest")
check(read(d, "install_pi.sh") == pnew["pi/install_pi.sh"], "the Pi script is updated in place")
if os.name != "nt":
    check(os.stat(os.path.join(d, "install_pi.sh")).st_mode & 0o111, "and stays runnable")
u2 = UPD.Updater(d, fetch=FakeHub(pnew, sha="aaaa" * 10))
u2.check(wait=True)
check(u2.status == "current", "the Pi is then up to date (its shrunk sprites are recorded, not re-fetched)")
shutil.rmtree(d)

# ---- a git checkout leaves it to git
d = install_dir({"game/main.py": b"x\n"})
os.makedirs(os.path.join(d, ".git"))
n_hits = len(hub.raw_hits)
u = UPD.Updater(d, fetch=hub)
u.check(wait=True)
check(u.git and len(hub.raw_hits) == n_hits and u.status in ("error", "off") and read(d, "game/main.py") == b"x\n",
      "a git checkout never downloads files itself; a broken one is left alone (%s)" % u.error)
shutil.rmtree(d)

# ---- the title menu
import main  # noqa: E402
g = main.Game(windowed=True)
g.updater = UPD.Updater(install_dir(local), fetch=FakeHub(new))
g.state, g.title_page = "title", "main"
check(any(k == "update" for k, _ in g.page_items("main")), "UPDATE is on the title menu")
g.updater.check(wait=True)
check(("update", "UPDATE AVAILABLE") in g.page_items("main"), "it says UPDATE AVAILABLE when main has moved on")
g.title_select("update")
for st in ("available", "downloading", "done", "error"):
    if st == "downloading":
        g.updater.status, g.updater.done_files, g.updater.done_bytes, g.updater.total_bytes = "downloading", 1, 40, 100
    elif st == "error":
        g.updater.status, g.updater.error = "error", "Couldn't reach GitHub (timed out)."
    elif st == "done":
        g.updater.status = "done"
    g.menu_i = 0
    g.draw()
    pygame.image.save(g.screen, os.path.join(out, "update_%s.png" % st))
check([k for k, _ in g.page_items("update")] == ["recheck", "back"], "after an error: CHECK AGAIN / BACK")
g.updater.status = "done"
check([k for k, _ in g.page_items("update")] == ["restart"], "when done: RESTART NOW")
real = main.Game.__new__(main.Game)
check(UPD.Updater(ROOT).git, "this development copy updates through git")

print()
print("ALL PASSED" if not fails else "%d FAILED" % len(fails))
sys.exit(1 if fails else 0)
