"""In-game updates: fetch the latest main branch from GitHub, file by file.

The title menu's UPDATE entry. On startup a background check asks GitHub for the newest commit on main (one
small request; nothing at all with SKULLS_OFFLINE set or in a git checkout, which git keeps up to date). An
update then:
  1. reads the commit's file list (one request: every file's git blob id),
  2. works out which of the game's files differ from it (by blob id, so an unchanged file is never fetched;
     Windows line endings are allowed for),
  3. downloads just those from raw.githubusercontent.com, pinned to that commit, checks each against its blob
     id, and stages them in .update_tmp/ - nothing is touched until every file has arrived intact,
  4. moves them into place, removes files the update deleted, records what's installed in
     .update_state.json, and the game restarts on the new version.
A git checkout (the development copy) updates with git instead: if it's on main with nothing uncommitted and
main on GitHub is ahead, UPDATE runs "git pull --ff-only"; otherwise it says why it won't.
Only game/, assets/ and the start / install scripts are updated: never save.json, settings, .venv or anything
else. The Raspberry Pi edition (half-size sprites) shrinks new sprites as they arrive and takes its scripts
from pi/."""
import os
import io
import json
import shutil
import hashlib
import threading
import subprocess
import urllib.request
from concurrent.futures import ThreadPoolExecutor

REPO = "manbanana885/skulls-and-stuff"
BRANCH = "main"
API = "https://api.github.com/repos/%s" % REPO
RAW = "https://raw.githubusercontent.com/%s" % REPO
AGENT = "skulls-and-stuff-updater"
TIMEOUT = 20

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE = ".update_state.json"
STAGE = ".update_tmp"
ROOT_FILES = ("README.md", "install.bat", "install.command", "install.sh", "run_game.bat", "run_game.command",
              "run_game.sh", "run_loot_test.bat")
PI_FILES = ("install_pi.sh", "run_pi.sh", "README_PI.txt")       # pi/<name> in the repo, at the top of a Pi install
MANIFEST = "assets/sprites/manifest.json"


def blob_id(data):
    """Git's id for a file's contents."""
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def local_ids(data):
    """The ids a local copy of a file can match: as is, and with Windows line endings put back to Unix ones."""
    ids = {blob_id(data)}
    if b"\r\n" in data:
        ids.add(blob_id(data.replace(b"\r\n", b"\n")))
    return ids


def _get(url, accept=None):
    req = urllib.request.Request(url, headers={"User-Agent": AGENT, **({"Accept": accept} if accept else {})})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return r.read()


class Updater:
    """Status: off (git checkout / offline) | idle | checking | current | available | downloading | done | error."""

    def __init__(self, root=ROOT, fetch=None):
        self.root = root
        self.fetch = fetch or _get              # tests swap in a fake GitHub
        self.status = "idle"
        self.error = ""
        self.latest = None                      # {"sha", "message", "date"}
        self.plan = None                        # {"get": [(repo path, local path, blob id, size)], "drop": [local paths]}
        self.done_bytes = self.total_bytes = 0
        self.done_files = 0
        self._thread = None
        self.git = os.path.isdir(os.path.join(root, ".git"))      # the development copy: updated with git
        if os.environ.get("SKULLS_OFFLINE"):
            self.status, self.error = "off", "Updates are off (SKULLS_OFFLINE)."

    # ---- what kind of install this is
    @property
    def pi(self):
        """The Raspberry Pi edition: its scripts sit at the top level and its sprites are half size."""
        return os.path.exists(os.path.join(self.root, "install_pi.sh"))

    def half_sprites(self):
        try:
            with open(os.path.join(self.root, MANIFEST)) as fh:
                return json.load(fh).get("_meta", {}).get("tile_w", 128) < 128
        except Exception:
            return False

    def local_path(self, path):
        """Where a repo file lives in this install (None: not part of what's updated)."""
        if path.startswith(("game/", "assets/")):
            return path
        if self.pi:
            if path.startswith("pi/") and path[3:] in PI_FILES:
                return path[3:]
            return None
        return path if path in ROOT_FILES else None

    def read_state(self):
        try:
            with open(os.path.join(self.root, STATE)) as fh:
                st = json.load(fh)
            return st if isinstance(st, dict) and isinstance(st.get("files"), dict) else {"files": {}}
        except Exception:
            return {"files": {}}

    # ---- background work
    def _run(self, fn):
        if self._thread is not None and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=fn, daemon=True)
        self._thread.start()

    def check(self, wait=False):
        """Is there a newer main? (status -> current / available / error)."""
        if self.status in ("off", "checking", "downloading", "done"):
            return
        self.status = "checking"
        self._run(self._check)
        if wait:
            self._thread.join()

    def _git(self, *args, timeout=60):
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)       # no console window flashing up on Windows
        r = subprocess.run(["git", "-C", self.root] + list(args), capture_output=True, text=True, timeout=timeout,
                           creationflags=flags)
        if r.returncode:
            raise RuntimeError((r.stderr or r.stdout).strip().splitlines()[-1] if (r.stderr or r.stdout).strip() else "git failed")
        return r.stdout.strip()

    def _check_git(self):
        """The development copy: compare with main on GitHub; only a clean main that's simply behind gets pulled."""
        try:
            self._git("fetch", "-q", "origin", BRANCH)
            head = self._git("rev-parse", "HEAD")
            remote = self._git("rev-parse", "origin/" + BRANCH)
            msg = self._git("log", "-1", "--format=%s", remote)
            self.latest = {"sha": remote, "message": msg, "date": self._git("log", "-1", "--format=%cs", remote)}
            behind = int(self._git("rev-list", "--count", "HEAD..origin/" + BRANCH))
            branch = self._git("rev-parse", "--abbrev-ref", "HEAD")
            dirty = bool(self._git("status", "--porcelain", "--untracked-files=no"))
            self.plan = {"get": [], "drop": [], "sha": remote, "half": False, "git": True, "behind": behind}
            if head == remote or behind == 0:
                self.status = "current" if branch == BRANCH else "off"
                if branch != BRANCH:
                    self.error = "This development copy is on branch \"%s\": switch to main with git to update." % branch
            elif branch != BRANCH:
                self.status, self.error = "off", "This development copy is on branch \"%s\": switch to main with git to update." % branch
            elif dirty:
                self.status, self.error = "off", "This development copy has uncommitted changes: update it with git."
            elif int(self._git("rev-list", "--count", "origin/%s..HEAD" % BRANCH)):
                self.status, self.error = "off", "This development copy has commits GitHub doesn't: update it with git."
            else:
                self.status = "available"                     # simply behind: a fast-forward pull
        except Exception as ex:
            self.status, self.error = "error", "Couldn't check with git (%s)." % ex

    def _install_git(self):
        try:
            self._git("pull", "-q", "--ff-only", "origin", BRANCH, timeout=600)
            self.done_files = self.done_bytes = self.total_bytes = 1
            self.status = "done"
        except Exception as ex:
            self.status, self.error = "error", "git pull didn't work, nothing was changed (%s)." % ex

    def _check(self):
        if self.git:
            return self._check_git()
        try:
            c = json.loads(self.fetch("%s/commits/%s" % (API, BRANCH), "application/vnd.github+json"))
            msg = (c.get("commit", {}).get("message") or "").strip().splitlines()
            self.latest = {"sha": c["sha"], "message": msg[0] if msg else "",
                           "date": (c.get("commit", {}).get("committer") or {}).get("date", "")[:10]}
            self.plan = self.make_plan(self.latest["sha"])
            self.status = "available" if (self.plan["get"] or self.plan["drop"]) else "current"
        except Exception as ex:
            self.status, self.error = "error", "Couldn't reach GitHub (%s)." % (getattr(ex, "reason", None) or ex)

    def make_plan(self, sha):
        tree = json.loads(self.fetch("%s/git/trees/%s?recursive=1" % (API, sha), "application/vnd.github+json"))
        if tree.get("truncated"):
            raise RuntimeError("GitHub sent a partial file list")
        state = self.read_state()["files"]
        half = self.half_sprites()
        get, keep = [], set()
        for ent in tree.get("tree", ()):
            if ent.get("type") != "blob":
                continue
            path = ent["path"]
            lp = self.local_path(path)
            if lp is None:
                continue
            keep.add(lp)
            have = state.get(lp)
            full = os.path.join(self.root, lp)
            if have == ent["sha"] and os.path.exists(full):
                continue                                  # installed by an earlier update, unchanged since
            if have is None and os.path.exists(full) and not (half and lp.startswith("assets/sprites/")):
                with open(full, "rb") as fh:
                    if ent["sha"] in local_ids(fh.read()):
                        continue                          # came with the download / zip, already current
            get.append((path, lp, ent["sha"], ent.get("size", 0)))
        # files an earlier update installed that main no longer has (only ever inside game/ and assets/)
        drop = [lp for lp in state if lp not in keep and lp.startswith(("game/", "assets/"))
                and os.path.exists(os.path.join(self.root, lp))]
        return {"get": get, "drop": drop, "sha": sha, "half": half}

    def install(self, wait=False):
        """Download the plan's files, then put them in place (status -> done / error)."""
        if self.status != "available" or not self.plan:
            return
        self.status = "downloading"
        self.total_bytes = sum(max(1, s) for _, _, _, s in self.plan["get"])
        self.done_bytes = self.done_files = 0
        self._run(self._install_git if self.plan.get("git") else self._install)
        if wait:
            self._thread.join()

    def _install(self):
        plan = self.plan
        stage = os.path.join(self.root, STAGE)
        try:
            shutil.rmtree(stage, ignore_errors=True)
            lock = threading.Lock()

            def one(item):
                path, lp, sha, size = item
                data = self.fetch("%s/%s/%s" % (RAW, plan["sha"], path))
                if blob_id(data) != sha:
                    raise RuntimeError("%s arrived damaged" % path)
                if plan["half"] and lp.startswith("assets/sprites/"):
                    data = shrink(lp, data)
                dst = os.path.join(stage, lp)
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                with open(dst, "wb") as fh:
                    fh.write(data)
                with lock:
                    self.done_bytes += max(1, size)
                    self.done_files += 1

            with ThreadPoolExecutor(8) as ex:
                for _ in ex.map(one, plan["get"]):
                    pass
            # everything arrived intact: now (and only now) change the install
            state = self.read_state()
            for path, lp, sha, size in plan["get"]:
                dst = os.path.join(self.root, lp)
                os.makedirs(os.path.dirname(dst) or self.root, exist_ok=True)
                os.replace(os.path.join(stage, lp), dst)
                if lp.endswith(".sh"):
                    try:
                        os.chmod(dst, 0o755)
                    except OSError:
                        pass
                state["files"][lp] = sha
            for lp in plan["drop"]:
                try:
                    os.remove(os.path.join(self.root, lp))
                except OSError:
                    pass
                state["files"].pop(lp, None)
            state["commit"] = plan["sha"]
            with open(os.path.join(self.root, STATE), "w") as fh:
                json.dump(state, fh)
            shutil.rmtree(stage, ignore_errors=True)
            self.status = "done"
        except Exception as ex:
            shutil.rmtree(stage, ignore_errors=True)
            self.status, self.error = "error", "The update didn't finish, nothing was changed (%s)." % ex

    def progress(self):
        return self.done_bytes / self.total_bytes if self.total_bytes else 0.0

    def summary(self):
        """One line about what the update brings."""
        if not self.plan:
            return ""
        if self.plan.get("git"):
            b = self.plan.get("behind", 0)
            return "%d new commit%s on main: UPDATE runs git pull" % (b, "" if b == 1 else "s")
        n, d = len(self.plan["get"]), len(self.plan["drop"])
        b = sum(s for _, _, _, s in self.plan["get"])
        size = "%.1f MB" % (b / 2 ** 20) if b >= 2 ** 20 else "%d KB" % max(1, round(b / 1024))
        return "%d file%s to download (%s)%s" % (n, "" if n == 1 else "s", size, (", %d to remove" % d) if d else "")


def shrink(lp, data):
    """Raspberry Pi edition: a sprite (or the sprite manifest) at half size, like tools/make_pi_package.py makes them."""
    if lp == MANIFEST:
        man = json.loads(data)
        for name, meta in man.items():
            if name.startswith("_"):
                continue
            if "size" in meta:
                meta["size"] = [max(1, round(v * 0.5)) for v in meta["size"]]
            if "anchor" in meta:
                meta["anchor"] = [v * 0.5 for v in meta["anchor"]]
        man.setdefault("_meta", {})["tile_w"] = int(man.get("_meta", {}).get("tile_w", 128) * 0.5)
        return json.dumps(man).encode()
    if not lp.endswith(".png"):
        return data
    import pygame
    img = pygame.image.load(io.BytesIO(data), "x.png")
    if img.get_bitsize() < 24:                    # smoothscale needs 24 / 32-bit pixels
        tmp = pygame.Surface(img.get_size(), pygame.SRCALPHA, 32)
        tmp.blit(img, (0, 0))
        img = tmp
    w, h = img.get_size()
    small = pygame.transform.smoothscale(img, (max(1, round(w * 0.5)), max(1, round(h * 0.5))))
    out = io.BytesIO()
    pygame.image.save(small, out, "x.png")
    return out.getvalue()
