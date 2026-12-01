"""Demand modes (HIGH / MID / LOW): graphics only; the readout, RESTART NOW, the pause menu; the red crosshair.
python tools/demand_test.py [outdir]"""
import os
import sys
import random

os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"
os.environ["SKULLS_SAVE"] = os.devnull
os.environ.pop("SKULLS_DEMAND", None)
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "game"))
import pygame  # noqa: E402
import main  # noqa: E402
import perf  # noqa: E402

out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "_demand_test")
os.makedirs(out, exist_ok=True)
fails = []


def check(ok, msg):
    print(("  ok   " if ok else "  FAIL ") + msg)
    if not ok:
        fails.append(msg)


g = main.Game(windowed=True)
main.biome_for = lambda d, s: "facility"

# ---- graphics only: every mode builds exactly the same sector, monster for monster
print("monsters per sector (depth 3, 4 seeds each)")
import world as WD  # noqa: E402
stats = {}
for mode in ("high", "mid", "low"):
    perf.local = mode
    rows = []
    for seed in range(4):
        random.seed(seed)
        WD.rnd.seed(seed)                     # the world's own stream (walking-speed jitter)
        g.new_world(3)
        rows.append(sorted((e.kind, round(e.hp, 3), round(e.aggro, 3), round(e.speed, 3)) for e in g.world.enemies))
    stats[mode] = rows
    print("    %-4s  %5.1f monsters   total health %6.0f" % (mode, sum(len(r) for r in rows) / 4,
                                                          sum(e[1] for r in rows for e in r) / 4))
check(stats["high"] == stats["mid"] == stats["low"], "HIGH, MID and LOW put the same monsters down, with the same health, speed and aggression")
check(not hasattr(perf, "sim") and not hasattr(perf, "S"), "there's no gameplay side to the demand mode any more")

# ---- GRAPHICS > RESOLUTION steps it (LEFT / RIGHT, or A to cycle) and saves
perf.local = "high"
check([k for k, _ in g.page_items("settings")][0] == "graphics", "SETTINGS opens with GRAPHICS")
g.state, g.world, g.title_page, g.menu_i = "title", None, "graphics", 0
g.inputs[0].pressed = {"nav_left"}
g.update(1 / 60)
check(perf.local == "mid" and perf.particles == perf.PRESET["mid"][0],
      "LEFT on GRAPHICS > RESOLUTION steps HIGH -> MID (and fills in MID's particles / weather / transparency)")
g.inputs[0].pressed = {"a"}
g.update(1 / 60)
check(perf.local == "high", "A on it cycles round (MID -> HIGH)")
g.inputs[0].pressed = set()

# ---- crosshair
perf.local = "high"
g.new_world(1)
g.state = "play"
inp = g.inputs[0]
inp.mouse_mode = True
pos = (g.W // 2 + 140, g.H // 2 - 60)
pygame.mouse.get_pos = lambda: pos
g._mouse_t = g.time
g.draw()
g.draw_pointer(g.screen)
px = g.screen.get_at(pos)
check(g._cursor_vis is False, "the system arrow hides while mouse-aiming in play")
red = [g.screen.get_at((pos[0] + dx, pos[1])) for dx in range(-14, 15)]
check(any(c.r > 200 and c.g < 90 and c.b < 90 for c in red), "a red crosshair sits under the mouse")
pygame.image.save(g.screen.subsurface(pygame.Rect(pos[0] - 60, pos[1] - 60, 120, 120)), os.path.join(out, "crosshair.png"))
g.time += 5.5
g.draw()
g.draw_pointer(g.screen)
red = [g.screen.get_at((pos[0] + dx, pos[1])) for dx in range(-14, 15)]
check(not any(c.r > 230 and c.g < 60 and c.b < 60 for c in red) and g._cursor_vis is False,
      "after 5 s of a still mouse the crosshair is gone")
g._mouse_t = g.time
g.state = "title"
g.world = None
g.draw()
g.draw_pointer(g.screen)
check(g._cursor_vis is True, "on menus the normal arrow is back")
g.time += 5.5
g.draw_pointer(g.screen)
check(g._cursor_vis is False, "...and it hides after 5 s still too")

# ---- cosmetics: fewer particles and gibs on lower modes
print("particles / gibs")
from world import Particle  # noqa: E402
got = {}
for mode in ("high", "mid", "low"):
    perf.local = mode
    perf.apply_preset(mode)
    g.new_world(1)
    w = g.world
    w.particles = []
    for i in range(400):
        w.add(Particle("spark", 5, 5, 1, 0, 0, 0, 5.0, (255, 255, 255)))
        if len(w.particles) >= 300:
            w.particles = w.particles[:0]
            got.setdefault(mode, [0, 0])[0] += 300
    sparks = got.get(mode, [0, 0])[0] + len(w.particles)
    w.particles = []
    for i in range(20):
        w.add(Particle("ring", 5, 5, 1, 0, 0, 0, 5.0, (255, 255, 255)))
    rings = len(w.particles)
    w.gibs = []
    for i in range(10):
        w.gibs_from("zombie", 5, 5, 1)
    got[mode] = (sparks, rings, len(w.gibs))
    print("    %-4s  %3d / 400 sparks   %2d / 20 rings   %3d gibs from 10 zombies" % ((mode,) + got[mode]))
hi_, mi_, lo_ = got["high"], got["mid"], got["low"]
check(hi_[0] == 400 and 0.35 < lo_[0] / 400 < 0.55 and lo_[0] < mi_[0] < hi_[0], "LOW's preset spawns under half the particles, MID's more")
check(lo_[1] == 20, "...but never skips rings (they show blast reach)")
check(lo_[2] <= hi_[2] * 0.5 and lo_[2] < mi_[2] < hi_[2], "fewer gibs (they follow PARTICLES): MID %d, LOW %d vs HIGH %d" % (mi_[2], lo_[2], hi_[2]))
perf.local = "high"

# ---- LOW draws with half-size sprites at 960 x 540 (a fresh process: the sprite size is fixed at startup)
import subprocess  # noqa: E402
code = ("import assets, main; g = main.Game(windowed=True); "
        "print('RES', assets.TILE_W, g.screen.get_size()[0], g.screen.get_size()[1], g.spr['zombie'].get('walk', 0).get_width())")
res = {}
for mode in ("superlight", "low", "high"):
    env = dict(os.environ, SKULLS_DEMAND=mode)
    env.pop("SKULLS_RES", None)
    o = subprocess.run([sys.executable, "-c", code], cwd=os.path.join(ROOT, "game"), env=env, capture_output=True, text=True).stdout
    line = next((ln for ln in o.splitlines() if ln.startswith("RES")), "RES 0 0 0 0")
    res[mode] = [int(v) for v in line.split()[1:]]
print("    tile / screen / zombie width:  SUPERLIGHT %s   LOW %s   HIGH %s" % (res["superlight"], res["low"], res["high"]))
check(res["superlight"][:3] == [32, 480, 270] and abs(res["superlight"][3] * 2 - res["low"][3]) <= 2,
      "SUPERLIGHT starts with 32-pixel sprites at 480 x 270 - half LOW's again, from either sprite set")
full = res["high"][0] >= 128
if full:
    check(res["low"][:3] == [res["high"][0] // 2, 960, 540] and abs(res["low"][3] * 2 - res["high"][3]) <= 2,
          "LOW starts with half-size sprites at 960 x 540 (HIGH: %d x %d)" % tuple(res["high"][1:3]))
else:
    check(res["low"][0] == res["high"][0], "a small sprite set (Pi edition) is used as it is")
perf.boot, perf.local = "high", "low"
check(perf.needs_restart(), "switching to LOW in game asks for a restart to change the sprites")
perf.boot, perf.local = "low", "superlight"
check(perf.needs_restart(), "...and so does LOW -> SUPERLIGHT")
check(perf.ORDER[0] == "superlight" and perf.PRESET["superlight"][0] < perf.PRESET["low"][0]
      and perf.PRESET["superlight"][1] < perf.PRESET["low"][1], "SUPERLIGHT's preset is the lightest: fewer effects than LOW")
perf.boot, perf.local = "high", "high"

# ---- weather thins at once
import main as M  # noqa: E402
amb = M.Ambient("snow")
drawn = {}
for mode in ("high", "low"):
    perf.local = mode
    perf.apply_preset(mode)
    calls = []
    orig = pygame.draw.circle
    pygame.draw.circle = lambda *a_, **k: calls.append(1)
    amb.update_draw(g.screen, 1 / 60, 0, 0, 0.0, g.add_glow)
    pygame.draw.circle = orig
    drawn[mode] = len(calls)
check(drawn["low"] < drawn["high"] * 0.6, "LOW's preset draws about half the snow (%d vs %d flakes)" % (drawn["low"], drawn["high"]))
perf.weather = 0.0
calls = []
orig = pygame.draw.circle
pygame.draw.circle = lambda *a_, **k: calls.append(1)
amb.update_draw(g.screen, 1 / 60, 0, 0, 0.0, g.add_glow)
pygame.draw.circle = orig
check(not calls, "WEATHER OFF draws none")
perf.local = "high"
perf.apply_preset("high")

# ---- seeing what's running: the window title, the F3 readout
perf.boot = perf.local = "high"
g.update_caption()
check("HIGH" in pygame.display.get_caption()[0], "the window title names the mode (%s)" % pygame.display.get_caption()[0])
g.state, g.world, g.title_page, g.menu_i = "title", None, "graphics", 0
g._mouse_pos = pygame.mouse.get_pos()          # (the mouse sits still, so it doesn't pick a row)
g.inputs[0].pressed = {"nav_left"}
g.update(1 / 60)
g.inputs[0].pressed = set()
check("MID" in pygame.display.get_caption()[0], "...and follows the setting at once")
g.show_perf = True
g.draw()
g.draw_perf(g.screen)
pygame.image.save(g.screen, os.path.join(out, "readout_title.png"))
g.new_world(1)
g.state = "play"
for _ in range(5):
    g.update(1 / 60)
g.draw()
g.draw_perf(g.screen)
pygame.image.save(g.screen, os.path.join(out, "readout_play.png"))
rows = [k for k, _ in g.page_items("graphics")]
check("perf" in rows and {"particles", "weather", "transp"} <= set(rows), "GRAPHICS has PARTICLES, WEATHER, TRANSPARENCY and SHOW DEMAND / FPS")

# ---- RESTART NOW appears when the sprite size would change
perf.boot, perf.local = "high", "low"
g.state, g.world, g.title_page = "title", None, "graphics"
rows = [k for k, _ in g.page_items("graphics")]
check(rows[:2] == ["demand", "restart"], "switching to LOW adds RESTART NOW TO APPLY under RESOLUTION")
g.menu_i = 1
g.draw()
pygame.image.save(g.screen, os.path.join(out, "settings_restart.png"))
check(all(r.bottom < g.H - g.sc(72) - 4 for r in g.title_menu_rects()), "...and the rows still clear the help text")
g.inputs[0].pressed = {"a"}
g.update(1 / 60)
g.inputs[0].pressed = set()
check(g.restart_req and g.quit_req, "selecting it saves and asks main to relaunch")
g.restart_req = g.quit_req = False
perf.local = "high"
launched = []
real_popen, real_quit, real_execv = subprocess.Popen, pygame.quit, os.execv
subprocess.Popen = lambda cmd, **k: launched.append(cmd)
os.execv = lambda exe, cmd: launched.append(cmd)
pygame.quit = lambda: None
main.relaunch(True)
subprocess.Popen, pygame.quit, os.execv = real_popen, real_quit, real_execv
os.environ.pop("SKULLS_RESTARTED", None)
check(launched and launched[0][0] == sys.executable and launched[0][-1] == "--windowed",
      "relaunch starts the game again with the same Python (%s)" % (launched[0][1:] if launched else None))
code = ("import assets, main; g = main.Game(windowed=True); "
        "print('BACK', g.state, g.title_page, assets.TILE_W, '|' + g.title_msg[0])")
env = dict(os.environ, SKULLS_DEMAND="low", SKULLS_RESTARTED="1")
o = subprocess.run([sys.executable, "-c", code], cwd=os.path.join(ROOT, "game"), env=env, capture_output=True, text=True).stdout
line = next((ln for ln in o.splitlines() if ln.startswith("BACK")), "")
print("    " + line)
check(line.startswith("BACK title settings") and "LOW" in line and "half-size" in line,
      "the restarted game opens on SETTINGS and says what it's running")
check("restart" not in [k for k, _ in g.page_items("settings")], "back on HIGH it's gone")

# ---- the pause screen: ESC opens the menu; SETTINGS and QUIT TO TITLE from there
print("pause menu")
g.new_world(1)
g.state = "play"
inp = g.inputs[0]


def press(*names):
    inp.pressed = set(names)
    g.time += 1 / 60
    g.update(1 / 60)
    inp.pressed = set()
    g.draw()


press("start")
check(g.state == "pause" and g.pause_page == "gear", "START opens the gear page as before")
pygame.image.save(g.screen, os.path.join(out, "pause_gear.png"))
press("menu")
check(g.pause_page == "menu", "TAB / SELECT goes to the pause menu")
pygame.image.save(g.screen, os.path.join(out, "pause_menu.png"))
keys = [k for k, _ in g.page_items("pause")]
check(keys == ["resume", "gear", "settings", "quit_title"], "RESUME / GEAR & BACKPACK / SETTINGS / QUIT TO TITLE")
press("nav_down")
press("nav_down")
press("a")
check(g.pause_page == "settings" and g.state == "pause", "SETTINGS opens over the paused game")
check("story" not in [k for k, _ in g.page_items("settings")], "...without TELL ME A NEW STORY")
g.menu_i = [k for k, _ in g.page_items("settings")].index("numbers")
was = g.damage_numbers
press("nav_right")
check(g.damage_numbers != was and g.world.show_numbers == g.damage_numbers, "a setting changed there applies to the run")
pygame.image.save(g.screen, os.path.join(out, "pause_settings.png"))
press("deploy")
check(g.pause_page == "menu" and g.menu_i == 2, "B goes back to the pause menu")
g.menu_i = 0
press("a")
check(g.state == "play", "RESUME goes back to the game")
w0 = g.world
g.open_pause("menu")
g.menu_i = 3
press("a")
check(g.state == "pause" and g.world is w0, "QUIT TO TITLE asks first")
pygame.image.save(g.screen, os.path.join(out, "pause_quit_sure.png"))
press("a")
check(g.state == "title" and g.title_page == "main" and g.world is None, "...and the second press goes to the title screen")

# ---- GRAPHICS: particles, weather and transparency on their own
import json  # noqa: E402
import assets as AS  # noqa: E402
perf.apply_preset("high")
g.state, g.world, g.title_page = "title", None, "graphics"
rows = [k for k, _ in g.page_items("graphics")]
g.menu_i = rows.index("particles")
g.inputs[0].pressed = {"nav_left"}
g.update(1 / 60)
check(perf.particles == 0.8, "LEFT on PARTICLES steps 100%% -> 80%% (%s)" % g.setting_value("particles"))
g.inputs[0].pressed = {"nav_right"}
g.update(1 / 60)
g.update(1 / 60)
check(perf.particles == 1.0, "RIGHT takes it back up, and stops at 100%%" if False else "RIGHT takes it back up, and stops at 100 percent")
g.menu_i = rows.index("weather")
for _ in range(6):
    g.inputs[0].pressed = {"nav_left"}
    g.update(1 / 60)
check(perf.weather == 0.0 and g.setting_value("weather") == "OFF", "WEATHER steps all the way down to OFF")
g.inputs[0].pressed = set()
spr_ = g.spr["wall_tech"] if "wall_tech" in g.spr else next(iter(g.spr.values()))
img = spr_.get(spr_.first_anim, 0, 0)
looks = {}
for mode in perf.TRANSP:
    perf.transp = mode
    f_ = spr_.faded(img)
    al = pygame.surfarray.array_alpha(f_)
    sm = M.smoke_surf(20, 150, (120, 120, 120))
    sa = pygame.surfarray.array_alpha(sm)
    looks[mode] = (f_.get_alpha(), set(int(v) for v in al.flatten()) <= {0, 255}, set(int(v) for v in sa.flatten()) <= {0, 255})
check(looks["transparent"][0] == 90 and not looks["transparent"][2], "TRANSPARENT: walls in front blend, smoke is soft")
check(looks["dithered"][1] and looks["dithered"][2], "DITHERED: walls in front and smoke are a pattern of fully-on / fully-off pixels")
check(looks["opaque"][1] and looks["opaque"][2], "OPAQUE: smoke is solid; walls in front keep the pattern so you can still see yourself")
perf.transp = "opaque"
probe = pygame.Surface((40, 20))
probe.fill((200, 0, 0))
g.panel(probe, pygame.Rect(0, 0, 40, 20), 125)
check(probe.get_at((10, 10))[:3] == (8, 8, 14), "OPAQUE panels are solid boxes")
perf.particles, perf.weather, perf.transp = 0.3, 0.25, "dithered"
g.save_settings()
saved = json.load(open(os.environ["SKULLS_SAVE"])) if os.environ.get("SKULLS_SAVE") not in (None, os.devnull) else None
perf.apply_preset("high")
if saved is not None:
    perf.load_detail(saved)
    check((perf.particles, perf.weather, perf.transp) == (0.3, 0.25, "dithered"), "the graphics settings are saved and read back")
else:
    perf.load_detail({"particles": 0.3, "weather": 0.25, "transp": "dithered"})
    check((perf.particles, perf.weather, perf.transp) == (0.3, 0.25, "dithered"), "the graphics settings read back from a save")
perf.apply_preset("high")
code = ("import assets, main; g = main.Game(windowed=True); print('RES', assets.TILE_W, g.screen.get_size()[0], g.screen.get_size()[1])")
env = dict(os.environ, SKULLS_DEMAND="mid")
env.pop("SKULLS_RES", None)
o = subprocess.run([sys.executable, "-c", code], cwd=os.path.join(ROOT, "game"), env=env, capture_output=True, text=True).stdout
mid = [int(v) for v in next((ln for ln in o.splitlines() if ln.startswith("RES")), "RES 0 0 0").split()[1:]]
if AS._FULL_W >= 128:
    check(mid == [96, 1440, 810], "MID is a real middle: three-quarter sprites at 1440 x 810 (%s)" % mid)

print("FAILED: %d" % len(fails) if fails else "all demand checks passed")
sys.exit(1 if fails else 0)
