"""On-screen prompts follow each player's device; text fits its space. python tools/ui_test.py [outdir]"""
import os
import sys
import random

os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"
os.environ["SKULLS_SAVE"] = os.devnull
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "game"))
os.chdir(ROOT)
import pygame  # noqa: E402
import main  # noqa: E402
import weapons as WP  # noqa: E402
import support as SU  # noqa: E402

out = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("TEMP", ".")
os.makedirs(out, exist_ok=True)
fails = []


def check(ok, msg):
    print(("ok   " if ok else "FAIL ") + msg)
    if not ok:
        fails.append(msg)


class FakePad:
    """A game controller whose sticks / trigger / buttons the test sets."""
    name = "Test Pad"

    def __init__(self):
        self.axes = {}
        self.buttons = set()

    def get_axis(self, a):
        return int(self.axes.get(a, 0.0) * 32767)

    def get_button(self, b):
        return b in self.buttons


g = main.Game(windowed=True)
inp = g.inputs[0]
pad = FakePad()
inp.set_device(("pad", pad))
inp.last, inp.mouse_mode = "keys", True

# ---- a drifting stick / resting trigger must not flip the prompts
pad.axes[pygame.CONTROLLER_AXIS_RIGHTX] = 0.3          # past the 0.22 dead zone, but nobody's pushing it
pad.axes[pygame.CONTROLLER_AXIS_TRIGGERRIGHT] = 0.1
flips = 0
for f in range(120):
    before = inp.last
    inp.poll((0, 0))
    flips += inp.last != before
check(inp.last == "keys" and inp.mouse_mode and flips == 0,
      "stick drift and a resting trigger leave a keyboard player's prompts (and mouse aim) alone")
pad.axes[pygame.CONTROLLER_AXIS_RIGHTX] = 0.8          # really using the stick
inp.poll((0, 0))
check(inp.last == "pad" and not inp.mouse_mode, "pushing a stick on purpose switches to pad prompts")
pad.axes.clear()
inp.poll((0, 0))
check(inp.last == "pad", "and they stay pad until something else is used")
g.note_device(pygame.event.Event(pygame.MOUSEMOTION, pos=(400, 300), rel=(30, 10), buttons=(0, 0, 0)))
check(inp.last == "keys" and inp.mouse_mode, "moving the mouse switches back to keyboard prompts")
inp.last = "pad"
g.note_device(pygame.event.Event(pygame.MOUSEMOTION, pos=(401, 300), rel=(1, 0), buttons=(0, 0, 0)))
check(inp.last == "pad", "a one-pixel mouse twitch doesn't")
g.note_device(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_e, mod=0, unicode="e", scancode=0))
check(inp.last == "keys", "a key press switches to keyboard prompts")
inp.last = "pad"
pad.buttons.add(pygame.CONTROLLER_BUTTON_A)
inp.poll((0, 0))
pad.buttons.clear()
check(inp.last == "pad", "a pad button press counts as the pad")

# ---- one pad, held SELECT: no bouncing between P1 and a P2
def frame(n=1):
    for _ in range(n):
        for i, in_ in enumerate(g.inputs):
            in_.poll((0, 0))
        for in_ in g.spare.values():
            in_.poll((0, 0))
        g.try_join()
        g.update(1 / 60)


main.biome_for = lambda d, s: "facility"
g.new_world(2)
g.state = "play"
g.devices = [("pad", pad)]
g.inputs[0].set_device(("pad", pad))
g.refresh_spares()
g.inputs[0].last = "pad"                       # P1 is playing on this pad
pad.buttons.add(pygame.CONTROLLER_BUTTON_BACK)
counts = []
for f in range(30):                            # SELECT held for half a second
    frame()
    counts.append(len(g.inputs))
pad.buttons.clear()
frame(2)
check(max(counts) == 1 and g.inputs[0].dev is not None,
      "P1 on the pad: SELECT stays P1's - no second player, the pad never leaves P1")
g.state = "play"
g.inputs[0].last = "keys"                      # P1 on keyboard + mouse, the pad lying spare
pad.buttons.add(pygame.CONTROLLER_BUTTON_BACK)
counts = []
for f in range(30):
    frame()
    counts.append(len(g.inputs))
check(counts[0] == 2 and min(counts) == 2 and g.state == "join",
      "P1 on the keyboard: SELECT on the pad brings in P2 - and holding it doesn't bounce back (%s...)" % counts[:6])
pad.buttons.clear()
frame(2)
pad.buttons.add(pygame.CONTROLLER_BUTTON_B)    # P2 backs out ...
frame(1)
backed = len(g.inputs) == 1 and g.inputs[0].dev is not None
counts = []
for f in range(30):                            # ... and keeps holding B
    frame()
    counts.append(len(g.inputs))
pad.buttons.clear()
check(backed and max(counts) == 1, "P2 backing out hands the pad back once, without re-joining while B is held")
g.inputs[1:] = []
g.state = "play"

# ---- prompts per player
main.biome_for = lambda d, s: "facility"
g.new_world(4)
g.state = "play"
w = g.world
p = w.player
doom = next(WP.Weapon("tac_nuke", WP.VOID, 5, i) for i in range(500) if WP.Weapon("tac_nuke", WP.VOID, 5, i).doom)
p.weapons[0] = doom
for k in range(5):
    p.give(SU.generate(5, random.Random(k), rarity=5))
inp.last = "keys"
check(not g.on_pad(p), "player 1 on keyboard -> keyboard prompts")
inp.last = "pad"
check(g.on_pad(p), "player 1 on a pad -> pad prompts")
for mode in ("keys", "pad"):
    inp.last = mode
    g.open_pause("gear")
    g.draw()
    pygame.image.save(g.screen, os.path.join(out, "ui_inventory_%s.png" % mode))
    g.state = "play"

# ---- text fits its space
long_line = "DOOM: opens a vast black hole (pulls 9 tiles), then a reactor-sized blast that destroys everything in it"
img = g.render_fit(g.small, long_line, (255, 255, 255), 200)
check(img.get_width() <= 200, "a long line is shrunk to its space (%d px)" % img.get_width())
short = g.render_fit(g.small, "OK", (255, 255, 255), 200)
check(short.get_size() == g.small.render("OK", True, (255, 255, 255)).get_size(), "a short one isn't stretched")
r_ = g.weapon_card(pygame.Surface((main.W, main.H)), doom, 0, 0)
check(r_.width <= min(main.sc(520), main.W - main.sc(20)), "even DOOM's card stays inside the screen (%d px)" % r_.width)

print()
print("ALL PASSED" if not fails else "%d FAILED" % len(fails))
sys.exit(1 if fails else 0)
