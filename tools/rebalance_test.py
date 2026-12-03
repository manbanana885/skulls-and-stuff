"""Loot rebalance: plain starting guns, Commons without rolls, shells / ammo as rolls, the new brands, enemy / boss
health, module scaling in step with guns, and module traits doing what they say.
python tools/rebalance_test.py [outdir]"""
import os
import sys
import math
import random
import statistics as ST

os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"
os.environ["SKULLS_SAVE"] = os.devnull
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "game"))
import pygame  # noqa: E402
import main  # noqa: E402
import weapons as WP  # noqa: E402
import support as SU  # noqa: E402
import bosses as BO  # noqa: E402
import world as WD  # noqa: E402
from world import Enemy, Proj  # noqa: E402

out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "_rebalance_test")
os.makedirs(out, exist_ok=True)
fails = []


def check(ok, msg):
    print(("  ok   " if ok else "  FAIL ") + msg)
    if not ok:
        fails.append(msg)


rng = random.Random(11)

# ---- guns
print("== guns")
start = WD.Player(0, 0, 0, "skelebot").weapons
check(all(g.brand == "Facility Issue" and not g.mods and g.ammo_type is None and g.shell is None for g in start)
      and all(abs(g.st["dmg"] - WP.ARCH[g.arch]["dmg"]) < 1e-9 for g in start),
      "starting guns are plain: %s" % ", ".join("%s (%s)" % (g.name, WP.brand_summary(g.brand)) for g in start))
kits = {c: [g.arch for g in WD.Player(0, 0, 0, c).weapons] for c in ("skelebot", "canbot", "mutant")}
check(kits == {"skelebot": ["carbine", "pistol"], "canbot": ["chem", "pistol"], "mutant": ["shotgun_2", "pistol"]}
      and all(g.rarity == 0 and not g.mods for c in kits for g in WD.Player(0, 0, 0, c).weapons),
      "each body starts with its own plain Common kit: %s" % kits)
commons = [WP.generate(1, rng, rarity=0) for _ in range(1500)]
check(not any(g.mods or g.ammo_type or g.shell for g in commons), "Commons roll no mods, no special ammo, no slug shells")
check("Facility Issue" not in {g.brand for g in commons}, "Facility Issue never drops as loot")
over = 0
for r in range(1, 5):
    for _ in range(400):
        g = WP.generate(3, rng, rarity=r)
        slots = {WP.LEGENDARY: 3}.get(r, r) + WP.BRANDS[g.brand]["extra_mods"]
        used = len(g.mods) + (1 if (g.shell or g.ammo_type) else 0)
        over += used > max(0, slots)
check(over == 0, "a shell or ammo type uses one of the tier's slots (Uncommon..Legendary, %d over)" % over)
sg = [WP.generate(3, rng, arch="shotgun", rarity=3) for _ in range(400)]
bl = [WP.generate(3, rng, arch="carbine", rarity=3) for _ in range(400)]
check(0.2 < sum(1 for g in sg if g.shell) / 400 < 0.75, "Epic shotguns roll slugs %.0f%% of the time" % (100 * sum(1 for g in sg if g.shell) / 400))
check(0.2 < sum(1 for g in bl if g.ammo_type) / 400 < 0.75, "Epic carbines roll special ammo %.0f%%" % (100 * sum(1 for g in bl if g.ammo_type) / 400))
check(all((g.ammo_type == WP.SHELLS[g.shell]["ammo"]) for g in sg if g.shell), "a slug's ammo comes with the shell")
new = ["Lazarus Field Medical", "Coldiron Cryogenics", "Hound & Hollow Ordnance", "Pale Rider Firearms", "Ninth Lantern Optics",
       "Bellmaker Foundry", "Wormcast Bio-Ordnance", "Tesla & Tomb"]
seen = {}
for _ in range(6000):
    g = WP.generate(4, rng)
    seen[g.brand] = seen.get(g.brand, 0) + 1
tot = sum(seen.values())
check(all(seen.get(b, 0) for b in new), "all 8 new brands turn up (%s)" % ", ".join("%s %d" % (b.split()[0], seen.get(b, 0)) for b in new))
gen = sum(seen.get(b, 0) for b in ("Ossuary Arms", "Marrow & Sons", "Rattlebone Surplus")) / tot
check(gen < 0.35, "the make-anything brands are %.0f%% of drops (was ~51%%)" % (100 * gen))
laz = WP.Weapon("pistol", 0, 1, 1)
while laz.brand != "Lazarus Field Medical":
    laz = WP.Weapon("pistol", 0, 1, rng.randrange(1 << 30))
check(laz.st["lifesteal"] >= 2, "Lazarus guns heal on kills (%s)" % WP.brand_summary("Lazarus Field Medical"))
check("15% SLOWER RELOAD" in WP.brand_summary("Marrow & Sons") and "30% FASTER RELOAD" in WP.brand_summary("Pale Rider Firearms"),
      "reload reads the right way round: %s / %s" % (WP.brand_summary("Marrow & Sons"), WP.brand_summary("Pale Rider Firearms")))

tw = sum(a["weight"] for a in WP.ARCH.values())
coil = sum(WP.ARCH[a]["weight"] for a in ("coil_pistol", "coil_rifle", "coil_heavy")) / tw
check(coil < 0.035, "coil guns are rare drops (%.1f%% of guns, was 8.9%%)" % (100 * coil))
storm = WP.Weapon("coil_heavy", 0, 1, 1, plain=True).dps()
check(storm < WP.Weapon("chaingun", 0, 1, 1, plain=True).dps() * 0.5, "the Storm Coil is dialled back (est. DPS %.1f, was 21)" % storm)

# ---- enemies and bosses
print("== enemies")
z = Enemy("zombie", 0, 0, depth=1)
check(abs(z.hp - WD.STATS["zombie"]["hp"] * WD.ENEMY_HP) < 1e-6 and WD.ENEMY_HP == 1.0,
      "monsters start at their base health (zombie %.1f)" % z.hp)
b = BO.Boss(next(iter(BO.BE.BOSSES)), 0, 0, 3)
check(abs(b.maxhp - BO.BOSS_HP_START * BO.BOSS_HP_GROWTH ** 2 * 0.68) < 1e-6,
      "bosses: 20%% less to start, then x%.2f a sector (%d at sector 3)" % (BO.BOSS_HP_GROWTH, b.maxhp))

# ---- module scaling and traits
print("== modules")
names = [n for n, _ in WP.RARITY]
F = {"sawbot": lambda p: p["dmg"] * p["spin"], "gunbot": lambda p: p["dmg"] * p["rate"]}
for k, f in F.items():
    base = ST.median(f(SU.Support(k, 0, 1, rng.randrange(1 << 30)).p) for _ in range(300))
    rel = {r: ST.median(f(SU.Support(k, r, 1, rng.randrange(1 << 30)).p) for _ in range(300)) / base for r in (2, 4, 8)}
    check(1.05 < rel[2] < 1.5 and 1.5 < rel[4] < 2.4 and 2.5 < rel[8] < 3.9,
          "%s scales like the guns: Rare x%.1f, Legendary x%.1f, Sacred x%.1f (guns 1.25 / 1.9 / 3.2)" % (k, rel[2], rel[4], rel[8]))
lo = SU.Support("sawbot", 0, 1, 5).p["dmg"]
hi = SU.Support("sawbot", 0, 6, 5).p["dmg"]
check(abs(hi / lo - 1.4) < 1e-6, "module level: +8%% a sector on damage, like a gun (sector 6 x%.2f)" % (hi / lo))
slots = {r: {len(SU.Support(k, r, 1, rng.randrange(1 << 30)).traits) for k in ("sawbot", "mgturret", "shield")} for r in range(9)}
check(slots[0] == {0} and slots[1] == {1} and slots[2] == {2} and slots[3] == {3} and slots[4] == {3} and slots[5] == {4},
      "trait slots by tier: %s" % {names[r][:4]: sorted(v) for r, v in slots.items()})
check(SU.traits_for("barrel") == [] and "twin_saw" in SU.traits_for("sawbot") and "twin_saw" not in SU.traits_for("gunbot"),
      "traits only go where they make sense")
m = SU.Support("sawbot", 0, 1, 9)
m2 = SU.Support("sawbot", 0, 1, 9)
m2.apply_lean(SU.TRAITS["overclocked"]["lean"])
check(abs(m2.p["spin"] / m.p["spin"] - 1.3) < 1e-6, "Overclocked spins 30% faster")

# behaviours in a live world
g = main.Game(windowed=True)
main.biome_for = lambda d, s: "facility"


def fresh():
    g.new_world(2)
    g.state = "play"
    w = g.world
    w.traps, w.enemies, w.spawners, w.bosses, w.loot, w.shootables = [], [], [], [], [], []
    L = w.level
    p = w.player
    cx, cy = L.rooms[0].center
    ftile = L.floor[L.i(cx, cy)]
    for x in range(cx - 8, cx + 9):
        for y in range(cy - 8, cy + 9):
            if 0 < x < L.W - 1 and 0 < y < L.H - 1:
                L.solid[L.i(x, y)] = 0
                L.floor[L.i(x, y)] = L.floor[L.i(x, y)] or ftile
    L.exit = (-50.0, -50.0)
    p.x, p.y = cx + 0.5, cy + 0.5
    p.invuln = 99
    p.gear = [None] * len(p.gear)
    return w, p


def ring(w, p, r, n=8):
    out = []
    for i in range(n):
        a = i * math.tau / n
        e = Enemy("zombie", p.x + math.cos(a) * r, p.y + math.sin(a) * r, awake=True, depth=1)
        e.hp = 1e6
        w.enemies.append(e)
        out.append((e, (e.x, e.y)))
    return out


def run(w, sec, pin=()):
    for _ in range(int(sec * 60)):
        for e, (x, y) in pin:
            e.x, e.y, e.vx, e.vy = x, y, 0, 0
        w.update(1 / 60, [main.Input(False)])


def saw_damage(twin):
    w, p = fresh()
    su = SU.Support("sawbot", 0, 1, 3)
    su.traits = ["twin_saw"] if twin else []
    p.give(su)
    pin = ring(w, p, su.radius(), 12)
    run(w, 2.0, pin)
    return sum(1e6 - e.hp for e, _ in pin), su, p


one, _, _ = saw_damage(False)
two, su, p = saw_damage(True)
check(two > one * 1.6, "Twin Saws: about twice the shredding (%.0f vs %.0f)" % (two, one))
check(su.x2 is not None and abs(su.x + su.x2 - 2 * p.x) < 1e-6, "...the second blade sits opposite the first")
g.cam = list(g.cam_target())
g.draw()
pygame.image.save(g.screen, os.path.join(out, "twin_saws.png"))

for triage in (False, True):
    w, p = fresh()
    su = SU.Support("medbot", 0, 1, 4)
    su.traits = ["triage"] if triage else []
    p.give(su)
    p.hp = 20
    run(w, 1.0)
    if triage:
        healed_t = p.hp - 20
    else:
        healed = p.hp - 20
check(healed_t > healed * 1.8, "Triage: heals twice as fast when low (%.1f vs %.1f in 1 s)" % (healed_t, healed))

w, p = fresh()
su = SU.Support("grenade", 0, 1, 5)
su.traits = ["cluster"]
p.give(su)
p.aim = (1.0, 0.0)
su.throw(w, p)
bomblets = 0
for _ in range(180):
    w.update(1 / 60, [main.Input(False)])
    bomblets = max(bomblets, sum(1 for b_ in w.projs if b_.effect == "bomblet"))
check(bomblets >= 5, "Cluster grenade bursts into bomblets (%d)" % bomblets)

w, p = fresh()
su = SU.Support("gunbot", 0, 1, 6)
su.traits = ["twin_link", "incendiary"]
p.give(su)
ring(w, p, 3.0, 1)
fired = []
for _ in range(120):
    n0 = len(w.projs)
    w.update(1 / 60, [main.Input(False)])
    new_ = [b_ for b_ in w.projs[n0:] if not b_.hostile and b_.owner is p]
    if new_:
        fired = new_
        break
check(len(fired) == 2 and all(b_.burn > 0 for b_ in fired), "Twin-Linked Incendiary gun drone: 2 burning bullets a shot (%d)" % len(fired))

w, p = fresh()
su = SU.Support("shield_front", 0, 1, 7)
su.traits = ["reflective"]
p.give(su)
p.aim = (1.0, 0.0)
run(w, 0.2)
ang = su.facing(p)
hb = Proj("bullet", p.x + math.cos(ang) * 4, p.y + math.sin(ang) * 4, 0.6, -math.cos(ang) * 10, -math.sin(ang) * 10, 8, hostile=True)
w.projs.append(hb)
back = []
for _ in range(60):
    w.update(1 / 60, [main.Input(False)])
    back = [b_ for b_ in w.projs if not b_.hostile and b_.owner is p and (b_.vx * math.cos(ang) + b_.vy * math.sin(ang)) > 0]
    if back:
        break
check(bool(back), "Reflective shield sends a blocked bullet back out")

w, p = fresh()
su = SU.Support("mgturret", 0, 1, 8)
su.traits = ["self_repair"]
p.give(su)
p.aim = (1.0, 0.0)
su.deploy(w, p)
tr = su.deployed
ok = tr is not None
if ok:
    tr.hp = tr.max_hp * 0.5
    run(w, 2.0)
check(ok and tr.hp > tr.max_hp * 0.54, "Self-Repair turret mends itself (%.0f%% after 2 s from 50%%)" % (100 * tr.hp / tr.max_hp if ok else 0))
# Void revolver: only the first round after each reload opens a black hole (other Void guns: every hit)
def void_range(arch, autoloader=False, infinite=False, secs=6.0, swap_at=None):
    """Hold the trigger on a line of monsters; count black holes opened, reloads finished."""
    w, p = fresh()
    wp = WP.Weapon(arch, WP.VOID, 1, 3)
    p.weapons = [wp, WP.starting("pistol")]
    p.cur = 0
    if autoloader:
        p.give(SU.Support("autoloader", 0, 1, 2))
    if infinite:
        p.buffs["infinite"] = [1.0, 999.0]
    pin = []
    for k in range(5):
        e = Enemy("zombie", p.x + 2.5 + k * 1.2, p.y, awake=True, depth=1)
        e.hp = 1e9
        w.enemies.append(e)
        pin.append((e, (e.x, e.y)))
    opened, reloads = 0, 0
    holes = []
    real_open = WD.World.open_void
    WD.World.open_void = lambda self_, b_, x_, y_: (holes.append((b_.kind, round(b_.void, 2), round(b_.dmg, 1))), real_open(self_, b_, x_, y_))
    inp = main.Input(False)
    inp.fire = True
    inp.aim = None
    p.aim = (1.0, 0.0)
    for f in range(int(secs * 60)):
        if swap_at and f in swap_at:
            p.cur = 1 - p.cur
        r0 = wp.reload_t
        for e, (x, y) in pin:
            e.x, e.y, e.vx, e.vy = x, y, 0, 0
        w.update(1 / 60, [inp])
        p.aim = (1.0, 0.0)
        if r0 > 0 and wp.reload_t <= 0:
            reloads += 1
    WD.World.open_void = real_open
    if os.environ.get("VOID_DEBUG"):
        print("    holes:", holes[:10])
    return len(holes), reloads, wp, p, w


o, r, wp, p, w = void_range("revolver", secs=10.0)
check(r >= 2 and o == r + 1, "Void revolver: one black hole per cylinder - %d holes over %d reloads (the first + one per reload)" % (o, r))
o2, r2, _, _, _ = void_range("revolver", autoloader=True, secs=10.0)
check(r2 > r and r2 <= o2 <= r2 + 1,          # (a reload can finish just as the window ends, before its shot)
      "...with an Autoloader: faster reloads, still exactly one per reload (%d holes, %d reloads)" % (o2, r2))
o3, r3, wp3, p3, _ = void_range("revolver", infinite=True)
check(r3 == 0 and o3 == 1 + int(6.0 * wp3.st["rate"] * 0.98) // wp3.st["mag"] or abs(o3 - (1 + 6.0 * wp3.st["rate"] / wp3.st["mag"])) <= 1.5,
      "...on infinite ammo: one per magazine's worth of shots (%d holes, %.0f shots/s, mag %d)" % (o3, wp3.st["rate"], wp3.st["mag"]))
# stowed with the Autoloader: the stowed reload re-arms it, and only once
w, p = fresh()
wp = WP.Weapon("revolver", WP.VOID, 1, 3)
p.weapons = [wp, WP.starting("pistol")]
al = SU.Support("autoloader", 0, 1, 2)
p.give(al)
wp.ammo, wp.void_armed = 2, False
p.cur = 1
for _ in range(int(wp.st["reload"] * al.p["stow"] * 60) + 30):
    w.update(1 / 60, [main.Input(False)])
check(wp.ammo == wp.st["mag"] and wp.void_armed, "a stowed Void revolver topped up by the Autoloader is re-armed")
wp.void_armed = False
for _ in range(120):
    w.update(1 / 60, [main.Input(False)])
check(not wp.void_armed, "...and a full stowed gun doesn't keep re-arming")
og, rg, _, _, _ = void_range("grenade", secs=3.0)
check(og > rg + 2, "a Void grenade launcher still opens one on every hit (%d holes, %d reloads)" % (og, rg))
s_ = WP.Weapon("revolver", WP.VOID, 1, 3)
check(all("reload" not in t.lower() for t in [m["desc"] for m in s_.mods]), "nothing about it on the card")

# the loot test (run_loot_test.bat): DOOM, DOOOOM? is the first gun you find, right by the start
WP.RARE_ONLY = True
g.new_world(1)
w = g.world
guns = [lt for lt in w.loot if lt.kind == "weapon"]
near = min(guns, key=lambda lt: math.hypot(lt.x - w.player.x, lt.y - w.player.y))
check(near.item.doom and near.item.name == '"%s"' % WP.DOOM_NAME, "loot test: the gun beside the start is %s" % near.item.name)
WP.RARE_ONLY = False
g.new_world(1)
check(not any(lt.item.doom for lt in g.world.loot if lt.kind == "weapon"), "...and a normal game doesn't place it")

card = SU.Support("sawbot", 3, 3, 21)
g.state = "play"
g.support_card(g.screen, card, 40, 40)
pygame.image.save(g.screen.subsurface(pygame.Rect(30, 30, int(g.sc(400)), int(g.sc(260)))), os.path.join(out, "module_card.png"))
print("    card: %s  %s" % (card.name, card.trait_lines()))

print("FAILED: %d" % len(fails) if fails else "all rebalance checks passed")
sys.exit(1 if fails else 0)
