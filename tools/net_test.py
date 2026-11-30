"""Net play test: a host and up to four guests in one process, talking over real localhost sockets.
python tools/net_test.py <outdir>"""
import os
import sys
import math
import time
import random

os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"
os.environ["SKULLS_SAVE"] = os.devnull
os.environ["SKULLS_OFFLINE"] = "1"            # no router / internet lookups from the test        # never touch the player's save.json
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "game"))
import pygame  # noqa: E402
import main  # noqa: E402
import net  # noqa: E402
import netplay as NP  # noqa: E402
import weapons as WP  # noqa: E402
from world import Enemy, Loot  # noqa: E402

out = sys.argv[1]
os.makedirs(out, exist_ok=True)
random.seed(7)
PORT = 47877
FAILED = []


def check(cond, msg):
    print(("  ok   " if cond else "  FAIL ") + msg)
    if not cond:
        FAILED.append(msg)


class Bot:
    def __init__(self):
        self.move = (0.0, 0.0)
        self.aim = None
        self.fire = False
        self.pressed = set()
        self.pending = set()
        self.device_name = None
        self.keyboard = False
        self.mouse_mode = False
        self.dev = None

    def poll(self, ps):
        pass

    def set_device(self, d):
        pass


def make_game():
    g = main.Game(windowed=True)
    b = Bot()
    g.inputs = [b]
    g.spare = {}
    return g, b


games = []


def frames(n=1, press=None):
    """Run every game one frame at a time (host first), optionally pressing a key on one bot for the first frame."""
    for f in range(n):
        if press and f == 0:
            press[0].pressed = set(press[1])
        for g_, b_ in games:
            g_.update(1 / 60)
        for g_, b_ in games:
            b_.pressed = set()
        time.sleep(0.001)


def until(cond, limit=300):
    for _ in range(limit):
        if cond():
            return True
        frames(1)
    return cond()


print("== lobby")
host, hb = make_game()
games.append((host, hb))
host.chars[0] = "skelebot"
host.net = NP.HostSession(host, PORT)
host.player_name = ""
for k, ch in [(pygame.K_n, "n")] + [(0, c) for c in "Bone Boss"] + [(pygame.K_RETURN, "")]:
    host.net.key(host, pygame.event.Event(pygame.KEYDOWN, key=k, unicode=ch))   # N, type a name, ENTER
check(host.player_name == "Bone Boss" and not host.net.editing_me, "the host types their name with N (%r)" % host.player_name)
check(host.state == "lobby" and host.net.addresses, "hosting: lobby open, address %s" % host.net.addresses)
host.draw()
pygame.image.save(host.screen, os.path.join(out, "net_host_lobby.png"))

guest, gb = make_game()
games.append((guest, gb))
guest.chars[0] = "canbot"
guest.player_name = "Ana"
guest.net = NP.JoinScreen(guest)
NAME = host.net.name
check(len(net.norm_name(NAME)) >= 6, "the host gets a random game name (%s)" % NAME)
guest.net.addr = "127.0.0.1:%d" % PORT
guest.net.name = NAME.upper().replace("-", " ")        # case, spaces and dashes don't matter
guest.net.sel = guest.net.name_row
guest.draw()
pygame.image.save(guest.screen, os.path.join(out, "net_join_screen.png"))
guest.net.connect(guest)
check(until(lambda: isinstance(guest.net, NP.GuestSession) and guest.net.slot is not None),
      "guest connects and gets a slot (%s)" % getattr(guest.net, "slot", None))
check(until(lambda: guest.net.lobby is not None and len(guest.net.lobby["players"]) == 2), "both appear in the lobby")
check(sorted(p.get("name") for p in guest.net.lobby["players"]) == ["Ana", "Bone Boss"], "with their names (%s)"
      % [p.get("name") for p in guest.net.lobby["players"]])
frames(1, (gb, {"nav_right"}))
frames(5, (gb, {"a"}))
check(until(lambda: any(gu.ready and gu.char == "mutant" for gu in host.net.guests)),
      "guest picked a body (mutant) and readied up")
guest.draw()
pygame.image.save(guest.screen, os.path.join(out, "net_guest_lobby.png"))

print("== start")
frames(1, (hb, {"start"}))
check(host.state == "play" and len(host.world.players) == 2, "host starts: 2 players in the world")
check(until(lambda: guest.state == "play" and guest.world is not None), "guest receives the world")
hw, gw = host.world, guest.world
check(gw.depth == hw.depth and gw.level.W == hw.level.W and bytes(gw.level.solid) == bytes(hw.level.solid),
      "guest's level matches the host's")
frames(10)
gw = guest.world
check(sorted(p.idx for p in gw.players) == [0, 1] and next(p for p in gw.players if p.idx == 1).char == "mutant",
      "guest sees both players, itself as the mutant")
check(guest.local_players()[0].idx == 1 and host.local_players()[0].idx == 0, "each machine knows which player is theirs")
check({p.idx: p.name for p in guest.world.players} == {0: "Bone Boss", 1: "Ana"} == {p.idx: p.name for p in host.world.players},
      "both machines show both names in the game")
check(host.pname(next(p for p in host.world.players if p.idx == 1)) == "Ana", "tags and bars use the name")

print("== guest controls drive its player on the host")
hp1 = next(p for p in host.world.players if p.idx == 1)
L = host.world.level
cx, cy = int(hp1.x), int(hp1.y)
for x in range(cx - 8, cx + 9):
    for y in range(cy - 8, cy + 9):
        if 0 < x < L.W - 1 and 0 < y < L.H - 1:
            L.solid[L.i(x, y)] = 0
            L.changed.append((x, y))
host.world.enemies = [e for e in host.world.enemies if math.hypot(e.x - hp1.x, e.y - hp1.y) > 14]
host.world.flow_tile = None
x0, y0 = hp1.x, hp1.y
gb.move = (1.0, 0.0)
frames(40)
gb.move = (0.0, 0.0)
frames(10)
hp1 = next(p for p in host.world.players if p.idx == 1)
gp1 = guest.local_players()[0]
check(math.hypot(hp1.x - x0, hp1.y - y0) > 1.0, "guest's stick moved its player on the host (%.1f tiles)" % math.hypot(hp1.x - x0, hp1.y - y0))
check(math.hypot(gp1.x - hp1.x, gp1.y - hp1.y) < 0.3, "and the guest sees itself where the host has it")
check(bytes(guest.world.level.solid) == bytes(host.world.level.solid), "cleared floor (level edits) reached the guest")

print("== prediction: the guest moves at once, even when the host is slow to answer")
hp1 = next(p for p in host.world.players if p.idx == 1)
hx0, hy0 = hp1.x, hp1.y
gx0, gy0 = guest.local_players()[0].x, guest.local_players()[0].y
gb.move = (0.0, 1.0)
for _ in range(12):                      # host frozen: only the guest runs
    guest.update(1 / 60)
gp1 = guest.local_players()[0]
moved = math.hypot(gp1.x - gx0, gp1.y - gy0)
check(moved > 0.5 and math.hypot(hp1.x - hx0, hp1.y - hy0) < 1e-6,
      "with the host frozen the guest still walks right away (%.2f tiles)" % moved)
gb.move = (0.0, 0.0)
frames(30)
hp1 = next(p for p in host.world.players if p.idx == 1)
gp1 = guest.local_players()[0]
check(math.hypot(gp1.x - hp1.x, gp1.y - hp1.y) < 0.35, "once the host catches up they agree again (off by %.2f)"
      % math.hypot(gp1.x - hp1.x, gp1.y - hp1.y))

print("== guest shoots a monster")
e = Enemy("zombie", hp1.x + 3, hp1.y, awake=True, depth=1)
e.hp = 1e6
host.world.enemies.append(e)
from assets import to_screen  # noqa: E402
ax_, ay_ = to_screen(1, 0)
bx_, by_ = to_screen(0, 0)
gb.aim = (ax_ - bx_, ay_ - by_)         # screen direction of world +x, where the monster stands
gb.fire = True
for _ in range(60):
    e.x, e.y, e.vx, e.vy = hp1.x + 3, hp1.y, 0, 0
    frames(1)
gb.fire = False
check(1e6 - e.hp > 0, "the guest's bullets hurt a monster on the host (%.0f)" % (1e6 - e.hp))
gp1 = guest.local_players()[0]
check(len(guest.world.particles) > 0 or len(guest.world.gibs) > 0, "the guest sees effects (%d particles)" % len(guest.world.particles))
check(any(math.hypot(q.x - e.x, q.y - e.y) < 0.5 for q in guest.world.enemies), "the guest sees the monster")
guest.draw()
pygame.image.save(guest.screen, os.path.join(out, "net_guest_view.png"))
host.draw()
pygame.image.save(host.screen, os.path.join(out, "net_host_view.png"))
e.hp = 0
e.alive = False

print("== guest picks up a gun")
hp1 = next(p for p in host.world.players if p.idx == 1)
gun = WP.generate(3, random.Random(5), arch="shotgun", rarity=2)
host.world.loot.append(Loot("weapon", hp1.x + 0.3, hp1.y, gun))
frames(3)
frames(4, (gb, {"interact"}))
hp1 = next(p for p in host.world.players if p.idx == 1)
check(gun in hp1.weapons, "E / A on the guest picks the gun up (on the host)")
frames(4)
check(any(w_.arch == "shotgun" for w_ in guest.local_players()[0].weapons), "and the guest's view shows it in hand")

print("== guest picks up a module")
import support as SU  # noqa: E402
hp1 = next(p for p in host.world.players if p.idx == 1)
mod = SU.generate(2, random.Random(11))
n_mods = sum(1 for g_ in hp1.gear if g_) + len(hp1.pack)
host.world.loot = [lt for lt in host.world.loot if math.hypot(lt.x - hp1.x, lt.y - hp1.y) > 3]   # not the gun just swapped
host.world.loot.append(Loot("support", hp1.x + 0.3, hp1.y, mod))
frames(3)
frames(4, (gb, {"interact"}))
frames(6)
hp1 = next(p for p in host.world.players if p.idx == 1)
check(mod in hp1.gear or mod in hp1.pack, "E / A on the guest picks the module up (on the host)")
gp1 = guest.local_players()[0]
check(sum(1 for g_ in gp1.gear if g_) + len(gp1.pack) == n_mods + 1, "and the guest's view shows it")

print("== guest menu: world keeps running, cursor moves on the host")
frames(2, (gb, {"start"}))
check(guest.state == "pause", "START opens the guest's menu")
t0 = host.world.time
cur0 = next(p for p in host.world.players if p.idx == 1).inv_cur
frames(4, (gb, {"nav_down"}))
cur1 = next(p for p in host.world.players if p.idx == 1).inv_cur
check(cur1 != cur0, "menu navigation reaches the host (%s -> %s)" % (cur0, cur1))
check(host.world.time > t0 and host.state == "play", "the host's game kept running")
guest.draw()
pygame.image.save(guest.screen, os.path.join(out, "net_guest_menu.png"))
frames(2, (gb, {"start"}))
check(guest.state == "play", "START closes it")

print("== bandwidth")
s0 = host.net.guests[0].conn.sent_bytes
t0 = time.perf_counter()
hp0 = next(p for p in host.world.players if p.idx == 0)
for k in range(8):
    host.world.enemies.append(Enemy("zombie", hp0.x + 4 + k % 3, hp0.y - 2 + k // 3, awake=True, depth=2))
hb.fire = True
hb.aim = (1.0, 0.0)
for _ in range(120):
    host.world.player.hp = host.world.player.max_hp
    for p in host.world.players:
        p.hp = p.max_hp
    frames(1)
hb.fire = False
sent = host.net.guests[0].conn.sent_bytes - s0
print("  %d bytes to the guest over 2 s of fighting (%.1f KB/s)" % (sent, sent / 2 / 1024))
check(sent / 2 < 120 * 1024, "under 120 KB/s per guest")

# a crowd: 40 more monsters right on top of the players (snapshots only carry what changed per monster)
s0 = host.net.guests[0].conn.sent_bytes
for k in range(40):
    host.world.enemies.append(Enemy("zombie", hp0.x + 3 + k % 8, hp0.y - 4 + k // 8, awake=True, depth=2))
hb.fire = True
for _ in range(120):
    for p in host.world.players:
        p.hp = p.max_hp
    frames(1)
hb.fire = False
sent = host.net.guests[0].conn.sent_bytes - s0
print("  crowd of %d monsters: %.1f KB/s" % (len(host.world.enemies), sent / 2 / 1024))
check(sent / 2 < 120 * 1024, "a big crowd stays under 120 KB/s per guest")
frames(2)
hmap = {e.__dict__.get("_nid"): e for e in host.world.enemies}
gmap = guest.net.objs
pairs = [(gmap[n], hmap[n]) for n in hmap if n in gmap]
worst = max((math.hypot(a.x - b.x, a.y - b.y) for a, b in pairs), default=99)
hpgap = max((abs(a.hp - b.hp) for a, b in pairs), default=99)
check(len(pairs) >= 20 and worst < 0.5 and hpgap < 1e-6 and all(a.kind == b.kind for a, b in pairs),
      "the guest's copy of every nearby monster matches the host (%d monsters, worst %.2f tiles apart)" % (len(pairs), worst))

print("== effects are made on the guest, not sent")
hw = host.world
hp1 = next(p for p in hw.players if p.idx == 1)
captured = []
_orig_collect = NP.HostSession.collect


def _spy(self, g_):
    captured.extend(e for e in (g_.world.net_events or ()))
    return _orig_collect(self, g_)


NP.HostSession.collect = _spy
gw = guest.world
g0, p0 = len(gw.gibs), len(gw.particles)
victim = Enemy("zombie", hp1.x + 2, hp1.y, awake=True, depth=2)
hw.enemies.append(victim)
frames(2)
victim.hit(hw, 999, 5, 0)                       # killed in view of the guest: blood, chunks, gibs
hw.explode(hp1.x + 2.5, hp1.y + 1, 1.5, 0, hurt_player=False)
frames(6)
NP.HostSession.collect = _orig_collect
fx = {e[1] for e in captured if e[0] == "fx"}
check({"hit_fx", "gibs_from", "explode_fx"} <= fx, "the host sends short effect events (%s)" % sorted(fx))
gw = guest.world
check(len(gw.gibs) > g0 and any(q.kind == "fire" for q in gw.particles),
      "and the guest makes the gibs and explosion fire itself (%d gibs, %d particles)" % (len(gw.gibs), len(gw.particles)))
check(not hw._fx_skip, "the host forgets what it held back once the frame is sent")

print("== breach seen by the guest")
hp1 = next(p for p in host.world.players if p.idx == 1)
L = host.world.level
wx, wy = int(hp1.x) + 4, int(hp1.y)
L.solid[L.i(wx, wy)] = 1
frames(4)
check(guest.world.level.solid[L.i(wx, wy)] == 1, "a new wall shows up for the guest")
host.world.breach(wx + 0.5, wy + 0.5, 2.0)
frames(4)
check(guest.world.level.solid[L.i(wx, wy)] == host.world.level.solid[L.i(wx, wy)] != 1, "and its breach too")
# a real breach in the level's walls: the guest must draw exactly the walls the host draws
GL = guest.world.level
walls = [(x, y) for y in range(2, L.H - 2) for x in range(2, L.W - 2) if L.solid[L.i(x, y)] == 1 and L.edge[L.i(x, y)]
         and abs(x - hp1.x) + abs(y - hp1.y) < 14]
bx, by = walls[0]
host.world.breach(bx + 0.5, by + 0.5, 2.5)
frames(6)
def drawn_walls(lv):
    """Wall cells that border open space - what the renderer draws - worked out afresh from the map."""
    out = set()
    for y_ in range(lv.H):
        for x_ in range(lv.W):
            if lv.solid[lv.i(x_, y_)] == 1 and any(0 <= x_ + a < lv.W and 0 <= y_ + b < lv.H and lv.solid[lv.i(x_ + a, y_ + b)] != 1
                                                   for a in (-1, 0, 1) for b in (-1, 0, 1)):
                out.add((x_, y_))
    return out


near_b = {(x_, y_) for x_ in range(bx - 5, bx + 6) for y_ in range(by - 5, by + 6)}
want = drawn_walls(GL)
have = {(x_, y_) for y_ in range(GL.H) for x_ in range(GL.W) if GL.solid[GL.i(x_, y_)] == 1 and GL.edge[GL.i(x_, y_)]}
check(bytes(GL.solid) == bytes(L.solid) and (want & near_b) == (have & near_b) and {c for c in want if c in near_b},
      "after a breach the guest draws exactly the walls the host does (exposed walls appear, gone ones vanish)")

print("== smashed props vanish for the guest too")
hw = host.world
hp1 = next(p for p in hw.players if p.idx == 1)
L = hw.level
px_, py_ = int(hp1.x) + 3, int(hp1.y)
L.props[(px_, py_)] = "chest"
L.solid[L.i(px_, py_)] = 2
frames(4)
GL = guest.world.level
seen = GL.props.get((px_, py_)) == "chest" and GL.solid[GL.i(px_, py_)] == 2
hw.breach(px_ + 0.5, py_ + 0.5, 1.2)
frames(6)
check(seen and (px_, py_) not in GL.props and GL.solid[GL.i(px_, py_)] == 0 and bytes(GL.solid) == bytes(L.solid),
      "a chest smashed on the host is gone (and walkable) on the guest's screen")

print("== a boss fight reaches the guest")
from bosses import Boss  # noqa: E402
hw = host.world
hp1 = next(p for p in hw.players if p.idx == 1)
boss = Boss("necroking", hp1.x + 5, hp1.y, 3)
boss.hp = boss.maxhp = 1e9
boss.awake = True
hw.bosses = [boss]
attacking, packed_mid_attack = 0, None
for f in range(150):                     # 2.5 s of a boss fight
    for p in hw.players:
        p.hp, p.alive = p.max_hp, True
    frames(1)
    if boss.gen is not None:             # mid-attack: its attack is a generator, which can't travel
        attacking += 1
        if packed_mid_attack is None:
            try:
                net.pack(hw.bosses, hw)
                packed_mid_attack = True
            except Exception as ex:
                packed_mid_attack = str(ex)
gb_ = guest.world.bosses[0] if guest.world.bosses else None
check(attacking and packed_mid_attack is True, "a boss mid-attack can be sent to guests (%s)" % packed_mid_attack)
check(gb_ is not None and math.hypot(gb_.x - boss.x, gb_.y - boss.y) < 0.5,
      "and the guest's boss follows the host's (%.2f tiles apart)" % (math.hypot(gb_.x - boss.x, gb_.y - boss.y) if gb_ else 99))
L = hw.level
walls = [(x, y) for y in range(2, L.H - 2) for x in range(2, L.W - 2) if L.solid[L.i(x, y)] == 1 and L.edge[L.i(x, y)]
         and abs(x - hp1.x) + abs(y - hp1.y) < 14]
hw.breach(walls[-1][0] + 0.5, walls[-1][1] + 0.5, 2.5)      # a boss smashing a wall
frames(6)
check(bytes(guest.world.level.solid) == bytes(L.solid), "and the wall it smashes is gone on the guest's screen too")
hw.bosses = []
frames(2)

print("== more guests drop in mid-game; a fifth is turned away")
extra = []
for k, ch in enumerate(("skelebot", "mutant")):
    g3, b3 = make_game()
    games.append((g3, b3))
    g3.chars[0] = ch
    g3.player_name = "Guest %d" % (k + 3)
    g3.net = NP.JoinScreen(g3)
    g3.net.addr, g3.net.name = "127.0.0.1:%d" % PORT, NAME
    g3.net.connect(g3)
    ok = until(lambda: isinstance(g3.net, NP.GuestSession) and g3.net.slot is not None)
    frames(3, (b3, {"a"}))
    ok = ok and until(lambda: g3.state == "play")
    extra.append((g3, b3))
    check(ok, "guest %d dropped into the running game" % (k + 2))
frames(10)
check(len(host.world.players) == 4 and sorted(p.idx for p in host.world.players) == [0, 1, 2, 3], "4 players on the host")
check(next(p for p in host.world.players if p.idx == 3).name == "Guest 4"
      and any("Guest 4 JOINED" in m[0] for m in guest.world.messages + host.world.messages),
      "drop-in players keep their names, and everyone sees who joined")
check(all(len(g_.world.players) == 4 for g_, _ in games), "every machine sees 4 players")
g5, b5 = make_game()
games.append((g5, b5))
g5.net = NP.JoinScreen(g5)
g5.net.addr, g5.net.name = "127.0.0.1:%d" % PORT, NAME
g5.net.connect(g5)
until(lambda: g5.net is None or (isinstance(g5.net, NP.GuestSession) and g5.net.error))
check(g5.net is None and "full" in g5.title_msg[0], "a fifth player is told the game is full (%r)" % g5.title_msg[0])
games.remove((g5, b5))
g3 = extra[0][0]
g3.draw()
pygame.image.save(g3.screen, os.path.join(out, "net_p3_view.png"))

print("== locked out without the game name")


def raw_conn():
    c = net.Connector("127.0.0.1:%d" % PORT)
    for _ in range(200):
        conn_ = c.poll()
        if conn_:
            return conn_
        frames(1)


def answer(conn_, limit=200):
    """Run frames until the host says something; returns (nonce, kick message or None)."""
    nonce_, msg_ = None, None
    for _ in range(limit):
        frames(1)
        for kind, payload in conn_.poll():
            d = net.read_json(payload)
            if kind == "n":
                nonce_ = d.get("nonce")
            elif kind == "x":
                msg_ = d.get("msg")
        if msg_ or conn_.closed:
            break
    return nonce_, msg_


gx, bx = make_game()
games.append((gx, bx))
gx.net = NP.JoinScreen(gx)
gx.net.addr, gx.net.name = "127.0.0.1:%d" % PORT, "wrong-name-99"
gx.net.connect(gx)
until(lambda: gx.net is None)
check(gx.net is None and "Wrong game name" in gx.title_msg[0], "a wrong game name is refused: %r" % gx.title_msg[0])
games.remove((gx, bx))
check(len(host.world.players) == 4, "and nobody was added")

c = raw_conn()
nonce, _ = answer(c, 20)
c.send_json("h", {"v": net.game_version(), "p": net.name_proof(NAME, "some-other-nonce")})
_, msg = answer(c)
check(msg and "Wrong" in msg, "replaying a proof made for a different challenge doesn't work")
for k in range(4):
    c = raw_conn()
    nonce, _ = answer(c, 20)
    c.send_json("h", {"v": net.game_version(), "p": net.name_proof("guess-%d" % k, nonce)})
    answer(c)
c = raw_conn()
nonce, _ = answer(c, 20)
c.send_json("h", {"v": net.game_version(), "p": net.name_proof(NAME, nonce)})
_, msg = answer(c)
check(msg and "Too many" in msg, "after 5 wrong names that address is locked out, even with the right one: %r" % msg)
host.net.fails.clear()

c = raw_conn()
answer(c, 20)
for gu in host.net.guests:
    if not gu.hello:
        gu.t0 -= 10                              # pretend it has sat there silently for 10 s
_, msg = answer(c)
check(c.closed or msg, "a connection that never gives the name is dropped (%r)" % msg)

print("== flood / garbage protection")
c = raw_conn()
nonce, _ = answer(c, 20)
c.send("i", b"{" + b" " * 20000 + b"}")
_, msg = answer(c)
check(c.closed, "an oversized message gets the connection closed (%s)" % (msg or c.error))
c = raw_conn()
nonce, _ = answer(c, 20)
for k in range(15):
    c.send("z", b"\x00\xff junk")
_, msg = answer(c)
check(msg and "garbage" in msg, "a stream of junk messages gets kicked: %r" % msg)
c = raw_conn()
nonce, _ = answer(c, 20)
for k in range(500):
    c.send_json("i", {"s": k, "m": [0, 0]})
_, msg = answer(c)
check(msg and "too much" in msg, "flooding gets kicked: %r" % msg)
check(len(host.world.players) == 4 and host.state == "play", "the game carried on through all of it")

print("== version mismatch")
bad = net.Connector("127.0.0.1:%d" % PORT)
conn = None
for _ in range(200):
    conn = bad.poll()
    if conn:
        break
    frames(1)
conn.send_json("h", {"v": "nope"})
msg = None
for _ in range(200):
    frames(1)
    for kind, payload in conn.poll():
        if kind == "x":
            msg = net.read_json(payload).get("msg")
    if msg:
        break
check(msg and "version" in msg, "a different game version is refused: %r" % msg)

print("== next sector carries everyone along")
import support as SU  # noqa: E402
kit = {}
for p_ in host.world.players:                 # everyone carries a module equipped and one in the backpack
    eq = SU.generate(2, random.Random(p_.idx * 2 + 1))
    sp = SU.generate(2, random.Random(p_.idx * 2 + 2))
    p_.give(eq)
    p_.give(sp)
    kit[p_.idx] = ([g_.kind if g_ else None for g_ in p_.gear], [g_.kind for g_ in p_.pack])
frames(10)
d0 = host.world.depth
host.world.exit_reached = True
until(lambda: host.world.depth == d0 + 1, 200)
check(until(lambda: all(g_.world is not None and g_.world.depth == d0 + 1 for g_, _ in games), 300),
      "all guests moved to sector %d" % (d0 + 1))
check(all(len(g_.world.players) == 4 for g_, _ in games), "with all 4 players")
frames(10)


def kit_of(w_):
    return {p_.idx: ([g_.kind if g_ else None for g_ in p_.gear], [g_.kind for g_ in p_.pack]) for p_ in w_.players}


check(kit_of(host.world) == kit, "every player keeps their modules on the host (%s)" % kit_of(host.world))
check(all(kit_of(g_.world) == kit for g_, _ in games), "and every guest still sees them (%s)"
      % [kit_of(g_.world) for g_, _ in games])

print("== a guest leaves; the host leaves")
g4, b4 = extra[1]
g4.leave_net()
games.remove((g4, b4))
check(until(lambda: len(host.world.players) == 3), "the host drops the player who left")
host.leave_net()
games.remove((host, hb))
check(until(lambda: guest.net is None) and guest.state == "title" and guest.title_msg[1] > 0,
      "guests go back to the title with a message: %r" % guest.title_msg[0])

print()
print("FAILED:", FAILED or "none")
sys.exit(1 if FAILED else 0)  # a failure fails the run (exit code), not just the printout
