"""Props: scaled to the characters; smashed by explosions, bosses and railgun slugs like walls. python tools/props_test.py [outdir]"""
import os
import sys
import json
import math
import random

os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"
os.environ["SKULLS_SAVE"] = os.devnull
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "game"))
os.chdir(ROOT)
import pygame  # noqa: E402
import main  # noqa: E402
import world as W  # noqa: E402
import weapons as WP  # noqa: E402
from bosses import Boss  # noqa: E402

out = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("TEMP", ".")
os.makedirs(out, exist_ok=True)
fails = []


def check(ok, msg):
    print(("ok   " if ok else "FAIL ") + msg)
    if not ok:
        fails.append(msg)


# ---- scale: the props that were half a character's size
g = main.Game(windowed=True)


def bounds(name):
    sp = g.spr[name]
    return sp.get(sp.first_anim, 0, 0).get_bounding_rect()


legs, torso = bounds("player_legs"), bounds("torso_carbine")
body = legs.height + torso.height * 0.6
bag = bounds("bodybag")
check(max(bag.width, bag.height) > body * 0.7, "a body bag is now about a body long (%d px vs a character ~%d px)"
      % (max(bag.width, bag.height), body))
for name in ("chest", "spectable", "feast", "sarcophagus"):
    r = bounds(name)
    check(max(r.width, r.height) > body * 0.55, "%s is in proportion (%d px)" % (name, max(r.width, r.height)))

# ---- destruction
main.biome_for = lambda d, s: "greed"
g.new_world(4)
g.state = "play"
w = g.world
p = w.player
L = w.level
w.enemies, w.bosses = [], []


def put(name, x, y, solid=True):
    L.props[(x, y)] = name
    L.solid[L.i(x, y)] = 2 if solid else 0


def clear_box(cx, cy, r):
    for x in range(cx - r, cx + r + 1):
        for y in range(cy - r, cy + r + 1):
            if 0 < x < L.W - 1 and 0 < y < L.H - 1:
                L.solid[L.i(x, y)] = 0
                L.props.pop((x, y), None)
    for x in range(L.W):
        for y in range(L.H):
            L.refresh_edge(x, y)


cx, cy = int(p.x), int(p.y)
clear_box(cx, cy, 7)
put("chest", cx + 3, cy)
put("bodybag", cx + 3, cy + 1, solid=False)
put("crate", cx - 3, cy)
w.crates[(cx - 3, cy)] = 30
g0 = len(w.gibs)
w.explode(cx + 3.5, cy + 0.5, 1.8, 20, hurt_player=False, breach=1.6)
check((cx + 3, cy) not in L.props and L.solid[L.i(cx + 3, cy)] == 0, "an explosion smashes a chest (and the floor's open)")
check((cx + 3, cy + 1) not in L.props, "and the body bag lying next to it")
check(len(w.gibs) > g0 and any(q.sprite == "gib_plank" for q in w.gibs[g0:]) and any(q.sprite in ("gib_meat", "gib_gut") for q in w.gibs[g0:]),
      "throwing planks from the chest and gore from the bag")
check((cx - 3, cy) in w.crates, "a crate out of reach is left alone (crates keep their own damage rules)")
put("sarcophagus", cx - 3, cy + 3)
w.barrels[(cx - 2, cy + 3)] = "fire"
L.solid[L.i(cx - 2, cy + 3)] = 2
w.breach(cx - 2.5, cy + 3.5, 1.4)
check((cx - 3, cy + 3) not in L.props and (cx - 2, cy + 3) in w.barrels, "a breach smashes a sarcophagus but not the barrel beside it")

# a boss barging through
put("spectable", cx, cy - 3)
b = Boss("gorged", cx + 0.5, cy - 4.5, 4)
w.bosses = [b]
w.breach(cx + 0.5, cy - 3.5, b.r + 0.8)      # what a charging boss does at its front
check((cx, cy - 3) not in L.props, "a boss charging through smashes a table")
w.bosses = []

# a railgun slug punching through
clear_box(cx, cy, 7)
put("generator", cx + 3, cy)
put("chest", cx + 5, cy)
p.x, p.y = cx + 0.5, cy + 0.5
p.aim = (1.0, 0.0)
rail = WP.Weapon("railgun", 0, 4, 3) if "railgun" in WP.ARCH else None
if rail is not None:
    w.fire_weapon(p, rail)
    for f in range(30):
        g.update(1 / 60)
        p.hp = p.max_hp
    check((cx + 3, cy) not in L.props and (cx + 5, cy) not in L.props, "a railgun slug tunnels through a generator and a chest")
g.draw()
pygame.image.save(g.screen, os.path.join(out, "props_smashed.png"))

print()
print("ALL PASSED" if not fails else "%d FAILED" % len(fails))
sys.exit(1 if fails else 0)
