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
check(guns[5] <= 10, "a sector hands out a handful of guns, not a pile (sector 5: %d)" % guns[5])
check(tier[3] <= WP.EPIC if hasattr(WP, "EPIC") else tier[3] <= 3, "the best gun found by sector 3 is usually Epic at most (%s)" % WP.RARITY[tier[3]][0])

# ---- late game: monsters hit harder, protection doesn't run away, bosses keep up
import support as SU  # noqa: E402
import bosses as BS  # noqa: E402
z1, z10 = W.Enemy("zombie", 1, 1, depth=1), W.Enemy("zombie", 1, 1, depth=10)
check(abs(z10.st["dmg"] / z1.st["dmg"] - 1.45) < 1e-6 and W.STATS["zombie"]["dmg"] == z1.st["dmg"],
      "monsters hit 45% harder by sector 10 (+5% a sector; the shared stats are untouched)")


def heal_of(level):
    return SU.Support("medbot", 3, level, 7).p["heal"]


def dmg_of(level):
    return SU.Support("gunbot", 3, level, 7).p["dmg"]


check(abs(heal_of(10) / heal_of(1) - 1.45) < 0.01, "a medbot heals only ~1.45x as much by sector 10 (was 2.8x) - %.2fx" % (heal_of(10) / heal_of(1)))
check(abs(dmg_of(10) / dmg_of(1) - 1.9) < 0.01, "combat modules hit ~1.9x by sector 10 like guns (was 2.8x) - %.2fx" % (dmg_of(10) / dmg_of(1)))
b3, b10 = BS.Boss("necroking", 0, 0, 3), BS.Boss("necroking", 0, 0, 10)
check(abs(b10.maxhp / b3.maxhp - 1.18 ** 7) < 1e-6 and b10.maxhp > 2800,
      "bosses grow 18%% a sector (sector 10: %.0f health, was 1720)" % b10.maxhp)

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
