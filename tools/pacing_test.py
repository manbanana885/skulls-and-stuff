"""Pacing: found guns mustn't outrun the monsters; bigger parties face tougher monsters. python tools/pacing_test.py [outdir]"""
import os
import sys
import random

os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"
os.environ["SKULLS_SAVE"] = os.devnull
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "game"))
os.chdir(ROOT)
import weapons as WP  # noqa: E402
import level as LV  # noqa: E402
import world as W  # noqa: E402
from biomes import biome_for  # noqa: E402

fails = []


def check(ok, msg):
    print(("ok   " if ok else "FAIL ") + msg)
    if not ok:
        fails.append(msg)


# ---- a simulated run: every gun a sector would hand out, the best one kept, against its monsters
def run(seed, depths):
    rng = random.Random(seed)
    best = WP.starting("pistol").dps()
    out = []
    for d in depths:
        L = LV.Level(d, rng.randrange(1 << 30), biome_for(d, seed))
        kills = [k for k, _, _ in L.enemies]
        drops = [0.6 if k in ("spider", "brute", "walker") else 0.0 for k in kills
                 if rng.random() < W.WEAPON_DROP.get(k, W.GUN_DROP_BASE) * W.GUN_DROP_SCALE]
        drops += [1.0] * len(L.spawners) + [0.0] * sum(1 for pk in L.pickups if pk[0] == "weapon" and rng.random() < 0.8)
        drops += [1.0] if d >= 2 else []
        guns = [WP.generate(d, random.Random(rng.random()), bonus=b) for b in drops]
        best = max([best] + [g.dps() for g in guns])
        hp = sum(W.STATS[k]["hp"] * W.ENEMY_HP * (1 + W.ENEMY_HP_GROWTH * (d - 1)) for k in kills) / max(1, len(kills))
        out.append((len(guns), hp / best, max([g.rarity for g in guns] or [0])))
    return out


RUNS, DEPTHS = 10, (1, 3, 5, 7)
rows = [run(s, DEPTHS) for s in range(RUNS)]


def med(vals):
    return sorted(vals)[len(vals) // 2]


secs = {d: med([r[i][1] for r in rows]) for i, d in enumerate(DEPTHS)}
guns = {d: med([r[i][0] for r in rows]) for i, d in enumerate(DEPTHS)}
tier = {d: med([r[i][2] for r in rows]) for i, d in enumerate(DEPTHS)}
print("  seconds for the best gun to kill an average monster: " + ", ".join("sector %d %.2f" % kv for kv in secs.items()))
print("  guns handed out: " + ", ".join("sector %d %d" % kv for kv in guns.items()))
check(secs[5] > secs[1] * 0.6, "by sector 5 monsters still take most of the time they did in sector 1 (was ~3x faster)")
check(secs[7] > secs[1] * 0.4, "and by sector 7 guns haven't run far ahead (was ~5x faster)")
check(secs[5] >= secs[1] and secs[7] >= secs[1],
      "monsters stay a little ahead of the guns: they take at least as long to kill in sectors 5 and 7 as in sector 1")
check(guns[5] <= 10, "a sector hands out a handful of guns, not a pile (sector 5: %d)" % guns[5])
check(tier[3] <= WP.EPIC if hasattr(WP, "EPIC") else tier[3] <= 3, "the best gun found by sector 3 is usually Epic at most (%s)" % WP.RARITY[tier[3]][0])

# ---- late game: monsters hit harder, protection doesn't run away, bosses keep up
import support as SU  # noqa: E402
import bosses as BS  # noqa: E402
z1, z10 = W.Enemy("zombie", 1, 1, depth=1), W.Enemy("zombie", 1, 1, depth=10)
check(abs(z10.st["dmg"] / z1.st["dmg"] - 1.54) < 1e-6 and W.STATS["zombie"]["dmg"] == z1.st["dmg"],
      "monsters hit 54% harder by sector 10 (+6% a sector; the shared stats are untouched)")


def heal_of(level):
    return SU.Support("medbot", 3, level, 7).p["heal"]


def dmg_of(level):
    return SU.Support("gunbot", 3, level, 7).p["dmg"]


check(abs(heal_of(10) / heal_of(1) - 1.45) < 0.01, "a medbot heals only ~1.45x as much by sector 10 (was 2.8x) - %.2fx" % (heal_of(10) / heal_of(1)))
check(abs(dmg_of(10) / dmg_of(1) - 1.72) < 0.01, "combat modules hit ~1.72x by sector 10 like guns (was 1.9x) - %.2fx" % (dmg_of(10) / dmg_of(1)))
b3, b10 = BS.Boss("necroking", 0, 0, 3), BS.Boss("necroking", 0, 0, 10)
check(abs(b10.maxhp / b3.maxhp - 1.2 ** 7) < 1e-6 and 2900 < b10.maxhp < 3200,
      "bosses grow 20%% a sector, from an easier start (sector 10: %.0f health)" % b10.maxhp)

# ---- tiers: a steady climb to Epic, a real jump after, nothing that carries a run on its own
import statistics as STS  # noqa: E402
trng = random.Random(5)
rel = {}
for a in WP.ARCH:
    c = STS.median(WP.Weapon(a, 0, 1, trng.randrange(1 << 30)).dps() for _ in range(150 if a in WP.VOID_ARCHS else 30))
    for r in range(11):
        if r == WP.VOID and a not in WP.VOID_ARCHS:
            continue
        n_ = 150 if a in WP.VOID_ARCHS else 30           # only three gun types can be Void: sample them harder
        rel.setdefault(r, []).append(STS.median(WP.Weapon(a, r, 1, trng.randrange(1 << 30)).dps() for _ in range(n_)) / c)
rel = {r: STS.median(v) for r, v in rel.items()}
print("  tier damage vs Common: " + ", ".join("%s x%.2f" % (WP.RARITY[r][0], rel[r]) for r in range(11)))
check(all(abs(rel[r] / WP.TIER_POWER[r] - 1) < 0.12 for r in range(11)), "every tier hits close to its TIER_POWER")
check(all(rel[r + 1] > rel[r] for r in range(4)) and rel[3] < 1.6, "Common to Epic is a steady climb (Epic x%.2f)" % rel[3])
check(rel[4] > rel[3] * 1.25 and max(rel.values()) < 3.6, "Legendary is a jump; nothing passes x3.6 (Sacred was x13)")


def tier_odds(level):
    rr = random.Random(9)
    n = 200000
    got = [0] * 11
    for _ in range(n):
        got[WP.roll_rarity(rr, level)] += 1
    return [g / n for g in got]


o10 = tier_odds(10)
check(abs(o10[WP.CHAOS] / o10[WP.DEMONIC] - 1) < 0.2 and abs(o10[WP.VOID] / o10[WP.SACRED] - 1) < 0.2,
      "Chaos is about as rare as Demonic, Void as Sacred")
check(1 / 400 < sum(o10[WP.DEMONIC:]) < 1 / 40, "an exotic tier is a rare find by sector 10 (1 in %d drops)" % round(1 / sum(o10[WP.DEMONIC:])))

# ---- gear healing is capped at 2 a second
import support as SU2  # noqa: E402
hw = W.World(2, [W.Player(0, 0, 0, "skelebot")], seed=5, biome="facility")
hp_ = hw.players[0]
hp_.hp = 10


class StillInput:
    move, aim, fire, alt = (0.0, 0.0), (1.0, 0.0), False, False
    pressed, pending = set(), set()
    keyboard = mouse_mode = False
    last = "pad"

    def __getattr__(self, name):
        return None


for _ in range(60):
    hp_.gear_heal(50)                     # far more than the cap, every frame
    hp_.update(hw, 1 / 60, StillInput())
check(abs(hp_.hp - 12) < 0.05 and W.GEAR_HEAL_CAP == 2.0, "gear heals at most 2 integrity a second (10 -> %.2f in 1 s)" % hp_.hp)

# ---- bigger parties, tougher monsters
import main  # noqa: E402
from world import World, Player  # noqa: E402
import characters as CH  # noqa: E402
w1 = World(4, [Player(0, 0, 0, "skelebot")], seed=77, biome="facility")
hp1 = [e.hp for e in w1.enemies]
w2 = World(4, [Player(0, 0, 0, "skelebot"), Player(0, 0, 1, "mutant")], seed=77, biome="facility")
hp2 = [e.hp for e in w2.enemies]
check(len(hp1) == len(hp2) and all(abs(b / a - 1.2) < 1e-6 for a, b in zip(hp1, hp2)),
      "two players: every monster has 20% more health")
w4 = World(4, [Player(0, 0, i, "skelebot") for i in range(4)], seed=77, biome="facility")
check(all(abs(b / a - 1.6) < 1e-6 for a, b in zip(hp1, [e.hp for e in w4.enemies])), "four players: 60% more")
if w2.bosses and w1.bosses:
    check(abs(w2.bosses[0].maxhp / w1.bosses[0].maxhp - 1.2) < 1e-6, "bosses too")
e = w1.enemies[0]
h0 = e.hp
w1.add_player("mutant", idx=1, limit=4)
check(abs(e.hp / h0 - 1.2) < 1e-6 and abs(W.Enemy("zombie", 1, 1, depth=4).hp / (W.STATS["zombie"]["hp"] * W.ENEMY_HP * (1 + W.ENEMY_HP_GROWTH * 3)) - 1.2) < 1e-6,
      "someone dropping in mid-sector toughens the monsters already there and the ones to come")
w1.remove_player(1)
check(abs(e.hp / h0 - 1.0) < 1e-6, "and leaving takes it back off")

print()
print("ALL PASSED" if not fails else "%d FAILED" % len(fails))
sys.exit(1 if fails else 0)
