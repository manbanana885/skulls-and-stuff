"""Skulls & Stuff - isometric twin-stick shooter with procedurally generated sectors."""
import os
import sys
import math
import time
import json
import random
import pygame

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import assets as A  # noqa: E402
from assets import load_all, to_screen, dir_index, glow, shadow, vignette, ROOT  # noqa: E402
from world import World, Particle  # noqa: E402
import characters as CH  # noqa: E402
import weapons as WP  # noqa: E402
import perf  # noqa: E402
import story as STORY  # noqa: E402
import support as SU  # noqa: E402
from biomes import BIOMES, biome_for  # noqa: E402
from bosses import eel_points  # noqa: E402
import sfx  # noqa: E402
import netplay as NP  # noqa: E402
import updater as UPD  # noqa: E402

S = A.S
W, H = int(960 * S), int(540 * S)
HW, HH = A.HALF_W, A.HALF_H
SAVE = os.environ.get("SKULLS_SAVE") or os.path.join(ROOT, "save.json")   # tests point this somewhere harmless
rnd = random.Random()


def sc(v):
    r = int(v * S)
    return r if r or v <= 0 else 1          # never round a real size down to 0 (a 0-wide outline draws filled)


# ================================================================ input
def scan_devices():
    """All connected gamepads as ('pad', controller) or ('joy', joystick) tuples."""
    devs = []
    try:
        from pygame._sdl2 import controller as C
        C.init()
        for i in range(C.get_count()):
            if C.is_controller(i):
                devs.append(("pad", C.Controller(i)))
    except Exception:
        pass
    if not devs:
        for i in range(pygame.joystick.get_count()):
            devs.append(("joy", pygame.joystick.Joystick(i)))
    return devs


class Input:
    DEAD = 0.22

    def __init__(self, keyboard=True, dev=None):
        self.keyboard = keyboard
        self.pad = None
        self.joy = None
        self.set_device(dev)
        self.mouse_mode = keyboard
        self.last = "keys" if keyboard else "pad"   # the device used last on purpose: on-screen prompts follow it
        self.move = (0.0, 0.0)
        self.aim = None
        self.fire = False
        self._prev = {}
        self.pressed = set()
        self.pending = set()

    def set_device(self, dev):
        self.dev = dev
        self.pad = dev[1] if dev and dev[0] == "pad" else None
        self.joy = dev[1] if dev and dev[0] == "joy" else None

    def scan(self):
        pass

    @property
    def device_name(self):
        if self.pad:
            try:
                return self.pad.name
            except Exception:
                return "Gamepad"
        if self.joy:
            return self.joy.get_name()
        return None

    def stick(self, x, y):
        m = math.hypot(x, y)
        if m < self.DEAD:
            return 0.0, 0.0, 0.0
        s = (min(1.0, m) - self.DEAD) / (1 - self.DEAD)
        return x / m * s, y / m * s, s

    def edge(self, name, down):
        was = self._prev.get(name, False)
        self._prev[name] = down
        if down and not was:
            self.pressed.add(name)

    def poll(self, player_screen):
        self.was = self.last                  # the device in use before this frame's input (a join reads it)
        self.pressed = set(self.pending)
        self.pending.clear()
        keys = pygame.key.get_pressed() if self.keyboard else _NOKEYS
        kx = (keys[pygame.K_d] or keys[pygame.K_RIGHT]) - (keys[pygame.K_a] or keys[pygame.K_LEFT])
        ky = (keys[pygame.K_s] or keys[pygame.K_DOWN]) - (keys[pygame.K_w] or keys[pygame.K_UP])
        km = math.hypot(kx, ky)
        move = (kx / km, ky / km) if km else (0.0, 0.0)
        aim, fire = None, False
        lx = ly = rx = ry = rt = 0.0
        start = a = bx = by = lb = rb = back = False
        try:
            if self.pad:
                g = self.pad.get_axis
                lx, ly = g(pygame.CONTROLLER_AXIS_LEFTX) / 32767, g(pygame.CONTROLLER_AXIS_LEFTY) / 32767
                rx, ry = g(pygame.CONTROLLER_AXIS_RIGHTX) / 32767, g(pygame.CONTROLLER_AXIS_RIGHTY) / 32767
                rt = g(pygame.CONTROLLER_AXIS_TRIGGERRIGHT) / 32767
                start = self.pad.get_button(pygame.CONTROLLER_BUTTON_START)
                a = self.pad.get_button(pygame.CONTROLLER_BUTTON_A)
                bx = self.pad.get_button(pygame.CONTROLLER_BUTTON_X)
                by = self.pad.get_button(pygame.CONTROLLER_BUTTON_Y)
                lb = self.pad.get_button(pygame.CONTROLLER_BUTTON_LEFTSHOULDER)
                rb = self.pad.get_button(pygame.CONTROLLER_BUTTON_RIGHTSHOULDER)
                back = self.pad.get_button(pygame.CONTROLLER_BUTTON_BACK)
            elif self.joy:
                j = self.joy
                n = j.get_numaxes()
                lx, ly = j.get_axis(0), j.get_axis(1)
                if n >= 4:
                    rx, ry = j.get_axis(2), j.get_axis(3)
                if n >= 6:
                    rt = (j.get_axis(5) + 1) / 2
                nb = j.get_numbuttons()
                start = nb > 7 and j.get_button(7)
                a = nb > 0 and j.get_button(0)
                bx = nb > 2 and j.get_button(2)
                by = nb > 3 and j.get_button(3)
                lb = nb > 4 and j.get_button(4)
                rb = nb > 5 and j.get_button(5)
                back = nb > 6 and j.get_button(6)
        except Exception:
            pass
        mx, my, ms = self.stick(lx, ly)
        if ms > 0:
            move = (mx, my)
        ax, ay, am = self.stick(rx, ry)
        if am > 0:
            aim = (ax, ay)
            fire = am > 0.35
        if rt > 0.3:
            fire = True
        # the pad counts as "in use" only when it's used on purpose: a stick pushed past halfway, a trigger or a
        # button. A drifting stick or a resting trigger no longer flips the prompts (and mouse aiming) every frame.
        if (self.pad or self.joy) and (ms > 0.5 or am > 0.5 or rt > 0.5 or start or a or bx or by or lb or rb or back):
            self.last = "pad"
            self.mouse_mode = False                  # (key presses switch back in Game.run's event loop)
        if self.mouse_mode and self.keyboard:
            mpos = pygame.mouse.get_pos()
            dx, dy = mpos[0] - player_screen[0], mpos[1] - player_screen[1]
            if math.hypot(dx, dy) > 4:
                aim = (dx, dy)
            fire = pygame.mouse.get_pressed()[0] or keys[pygame.K_SPACE]
        self.move, self.aim, self.fire = move, aim, fire
        self.edge("start", bool(start) or keys[pygame.K_RETURN])
        self.edge("a", bool(a))
        self.edge("reload", bool(bx) or keys[pygame.K_r])
        self.edge("swap", bool(by) or keys[pygame.K_q])
        self.edge("dash", bool(lb) or keys[pygame.K_LSHIFT] or keys[pygame.K_RSHIFT])
        bb = False
        try:
            if self.pad:
                bb = self.pad.get_button(pygame.CONTROLLER_BUTTON_B)
            elif self.joy:
                bb = self.joy.get_numbuttons() > 1 and self.joy.get_button(1)
        except Exception:
            pass
        self.edge("deploy", bool(bb or rb) or keys[pygame.K_f])
        self.edge("interact", bool(a) or keys[pygame.K_e])
        self.edge("back", bool(back))
        self.edge("menu", bool(back) or keys[pygame.K_TAB])        # the pause screen: gear <-> menu
        up = dn = lf = rg = False
        try:
            if self.pad:
                b = self.pad.get_button
                up, dn = b(pygame.CONTROLLER_BUTTON_DPAD_UP), b(pygame.CONTROLLER_BUTTON_DPAD_DOWN)
                lf, rg = b(pygame.CONTROLLER_BUTTON_DPAD_LEFT), b(pygame.CONTROLLER_BUTTON_DPAD_RIGHT)
            elif self.joy and self.joy.get_numhats():
                hx, hy = self.joy.get_hat(0)
                up, dn, lf, rg = hy > 0, hy < 0, hx < 0, hx > 0
        except Exception:
            pass
        for k_, (d_, key_) in enumerate(((up, pygame.K_1), (rg, pygame.K_2), (dn, pygame.K_3), (lf, pygame.K_4))):
            self.edge("slot%d" % (k_ + 1), bool(d_) or keys[key_])
        up = up or ly < -0.6 or keys[pygame.K_w] or keys[pygame.K_UP]
        dn = dn or ly > 0.6 or keys[pygame.K_s] or keys[pygame.K_DOWN]
        lf = lf or lx < -0.6 or keys[pygame.K_a] or keys[pygame.K_LEFT]
        rg = rg or lx > 0.6 or keys[pygame.K_d] or keys[pygame.K_RIGHT]
        self.edge("nav_up", bool(up))
        self.edge("nav_down", bool(dn))
        self.edge("nav_left", bool(lf))
        self.edge("nav_right", bool(rg))
        self.edge("confirm", bool(a) or keys[pygame.K_e] or keys[pygame.K_SPACE])


class _NoKeys:
    def __getitem__(self, k):
        return False


_NOKEYS = _NoKeys()


WORN = {"gunarm", "leech", "core", "decoy", "mines", "aura", "battery", "autoloader", "jets", "magnet", "tether",
        "grenade", "barrel", "mgturret", "mortar"}


# ================================================================ cached floor
class FloorLayer:
    """Floor tiles pre-composited into screen-space chunks (hundreds of blits -> a dozen)."""
    CH = 512

    SHADES = (0.82, 0.9, 1.0, 1.07, 1.14)

    def __init__(self, level, spr, decals):
        self.L = level
        self.spr = spr
        self.decals = decals
        self.chunks = {}
        self.warm = False
        self.tiles = {}
        # coarse value-noise grid -> smooth light/dark patches across the floor
        rng = random.Random(level.seed ^ 0x5EED)
        self.cell = 5
        self.nw, self.nh = level.W // self.cell + 2, level.H // self.cell + 2
        self.noise = [rng.random() for _ in range(self.nw * self.nh)]

    def shade_at(self, x, y):
        fx, fy = x / self.cell, y / self.cell
        ix, iy = int(fx), int(fy)
        tx, ty = fx - ix, fy - iy
        tx, ty = tx * tx * (3 - 2 * tx), ty * ty * (3 - 2 * ty)
        n, w = self.noise, self.nw
        a = n[iy * w + ix] * (1 - tx) + n[iy * w + ix + 1] * tx
        b = n[(iy + 1) * w + ix] * (1 - tx) + n[(iy + 1) * w + ix + 1] * tx
        v = a * (1 - ty) + b * ty
        return min(len(self.SHADES) - 1, int(v * len(self.SHADES)))

    def tile(self, name, x, y):
        """Pick a variant, mirroring and shade for this cell (all cached)."""
        sp = self.spr[name]
        h = (x * 73856093) ^ (y * 19349663) ^ 0x2545F491
        h = (h ^ (h >> 13)) * 0x5bd1e995 & 0xFFFFFFFF
        nvar = sp.anims["idle"]
        v = h % nvar
        flip = bool((h >> 8) & 1)
        shade = self.shade_at(x, y)
        key = (name, v, flip, shade)
        img = self.tiles.get(key)
        if img is None:
            img = sp.get("idle", 0, v)
            if flip:
                img = pygame.transform.flip(img, True, False)
            k = self.SHADES[shade]
            if k != 1.0:
                img = img.copy()
                if k < 1:
                    c = int(255 * k)
                    img.fill((c, c, c), special_flags=pygame.BLEND_RGB_MULT)
                else:
                    c = int(255 * (k - 1))
                    img.fill((c, c, c), special_flags=pygame.BLEND_RGB_ADD)
            self.tiles[key] = img
        return img, sp

    def invalidate_cell(self, x, y):
        sx, sy = to_screen(x + 0.5, y + 0.5)
        r = HW * 1.6
        CH = self.CH
        for cx in range(int((sx - r) // CH), int((sx + r) // CH) + 1):
            for cy in range(int((sy - r) // CH), int((sy + r) // CH) + 1):
                self.chunks.pop((cx, cy), None)

    def build(self, cx, cy):
        CH = self.CH
        L = self.L
        surf = pygame.Surface((CH, CH), pygame.SRCALPHA)
        x0, y0 = cx * CH, cy * CH
        s_lo, s_hi = int(y0 / HH) - 4, int((y0 + CH) / HH) + 4
        d_lo, d_hi = int(x0 / HW) - 3, int((x0 + CH) / HW) + 3
        solid, floor, W_ = L.solid, L.floor, L.W
        for ssum in range(s_lo, s_hi + 1):
            for diff in range(d_lo, d_hi + 1):
                if (ssum - diff) % 2:
                    continue
                X, Y = (ssum - diff) // 2, (ssum + diff) // 2
                if not (0 <= X < L.W and 0 <= Y < L.H):
                    continue
                i = Y * W_ + X
                if solid[i] == 1 or not floor[i]:
                    continue
                img, sp = self.tile(floor[i], X, Y)
                surf.blit(img, ((Y - X) * HW - sp.ax - x0, (X + Y + 1) * HH - sp.ay - y0))
        dc = self.decals.chunks.get((cx, cy))
        if dc is not None:
            # blood/stains composited in, masked to where there actually is floor
            temp = dc.copy()
            mask = surf.copy()
            mask.fill((255, 255, 255, 0), special_flags=pygame.BLEND_RGBA_MAX)
            temp.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
            surf.blit(temp, (0, 0))
        self.chunks[(cx, cy)] = surf
        return surf

    def draw(self, target, ox, oy):
        CH = self.CH
        for x, y in self.L.changed:
            self.invalidate_cell(x, y)
        self.L.changed.clear()
        x_lo, x_hi = int((-ox) // CH), int((W - ox) // CH)
        y_lo, y_hi = int((-oy) // CH), int((H - oy) // CH)
        built = 0
        for cx in range(x_lo, x_hi + 1):
            for cy in range(y_lo, y_hi + 1):
                surf = self.chunks.get((cx, cy))
                if surf is None:
                    if built >= 2 and self.warm:   # spread rebuild cost over frames
                        continue
                    surf = self.build(cx, cy)
                    built += 1
                target.blit(surf, (cx * CH + ox, cy * CH + oy))
        self.warm = True
        if len(self.chunks) > 60:   # evict far-away chunks
            for key in [k for k in self.chunks if not (x_lo - 2 <= k[0] <= x_hi + 2 and y_lo - 2 <= k[1] <= y_hi + 2)]:
                del self.chunks[key]


# ================================================================ persistent gore
class DecalLayer:
    """Blood splats baked into lazily-allocated screen-space chunks: permanent and cheap to draw."""
    CH = 512

    def __init__(self):
        self.chunks = {}

    def bake(self, decals, floor_chunks=None):
        """Bake any splats the world added since last call (also straight into cached floor chunks)."""
        CH = self.CH
        for x, y, col, r, var in decals:
            img = A.splat(col, r * HW, var)
            wx, wy = to_screen(x, y)
            x0, y0 = wx - img.get_width() / 2, wy - img.get_height() / 2
            x1, y1 = x0 + img.get_width(), y0 + img.get_height()
            for cx in range(int(x0 // CH), int(x1 // CH) + 1):
                for cy in range(int(y0 // CH), int(y1 // CH) + 1):
                    surf = self.chunks.get((cx, cy))
                    if surf is None:
                        surf = self.chunks[(cx, cy)] = pygame.Surface((CH, CH), pygame.SRCALPHA)
                    surf.blit(img, (x0 - cx * CH, y0 - cy * CH))
                    if floor_chunks is not None:
                        fc = floor_chunks.get((cx, cy))
                        if fc is not None:
                            fc.blit(img, (x0 - cx * CH, y0 - cy * CH))
        decals.clear()

    def draw(self, target, ox, oy):
        CH = self.CH
        for cx in range(int((-ox) // CH), int((W - ox) // CH) + 1):
            for cy in range(int((-oy) // CH), int((H - oy) // CH) + 1):
                surf = self.chunks.get((cx, cy))
                if surf is not None:
                    target.blit(surf, (cx * CH + ox, cy * CH + oy))


# ================================================================ fx textures
def make_puffs(n=6, size=64, seed=3):
    """Soft, lumpy white blobs used (tinted, additive) for flames."""
    rng = random.Random(seed)
    out = []
    for _ in range(n):
        surf = pygame.Surface((size, size))
        surf.fill((0, 0, 0))
        for _ in range(14):
            cx = size / 2 + rng.gauss(0, size * 0.12)
            cy = size / 2 + rng.gauss(0, size * 0.12)
            r = rng.uniform(0.12, 0.3) * size
            blob = pygame.Surface((size, size))
            blob.fill((0, 0, 0))
            for k in range(6, 0, -1):
                v = int(60 * (1 - k / 7))
                pygame.draw.circle(blob, (v, v, v), (cx, cy), r * k / 6)
            surf.blit(blob, (0, 0), special_flags=pygame.BLEND_ADD)
        arr = pygame.surfarray.pixels3d(surf)
        arr[:] = (arr.astype("float32") / max(1, arr.max()) * 255).astype("uint8")
        del arr
        out.append(surf)
    return out


CHEM_RAMP = [(240, 255, 200), (215, 245, 110), (180, 225, 50), (140, 190, 30), (100, 150, 20), (70, 110, 15), (45, 70, 10), (25, 40, 6)]
CRYO_RAMP = [(240, 250, 255), (200, 235, 255), (150, 210, 255), (110, 180, 250), (80, 140, 220), (55, 100, 180), (35, 65, 120), (20, 35, 70)]
# player rounds from these tiers keep their usual shapes but take the tier's colours: (glow, edge, core)
TIER_PAL = {WP.DEMONIC: ((150, 20, 8), (210, 35, 22), (12, 4, 4)),
            WP.ELDRITCH: ((28, 115, 28), (80, 240, 80), (8, 14, 8)),
            WP.SACRED: ((100, 100, 90), (225, 225, 210), (255, 255, 255)),
            WP.VOID: ((95, 95, 110), (255, 255, 255), (0, 0, 0))}
FLAME_RAMP = [(255, 250, 215), (255, 225, 120), (255, 175, 55), (255, 120, 25), (225, 70, 12), (150, 35, 6), (80, 18, 4), (40, 10, 3)]


def make_static(w, h, frames=4, seed=9):
    rng = random.Random(seed)
    out = []
    lw, lh = w // 6, h // 6
    for _ in range(frames):
        s = pygame.Surface((lw, lh))
        arr = pygame.surfarray.pixels3d(s)
        import numpy as np
        noise = np.array([rng.randrange(256) for _ in range(lw * lh)], dtype="uint8").reshape(lw, lh)
        arr[:, :, 0] = noise
        arr[:, :, 1] = noise
        arr[:, :, 2] = noise
        del arr
        out.append(pygame.transform.scale(s, (w, h)))
    return out


class Ambient:
    """Screen-space weather: snow, ash, embers, dust."""

    def __init__(self, kind):
        self.kind = kind
        r = random.Random()
        n = {"snow": 160, "ash": 110, "embers": 70, "dust": 50, "rain": 170, "petals": 90, "spores": 70, "fumes": 45, "radglow": 70}.get(kind, 0)
        self.p = [[r.uniform(0, W), r.uniform(0, H), r.uniform(0.4, 1.0), r.uniform(0, 6.28)] for _ in range(n)]

    def update_draw(self, s, dt, cam_dx, cam_dy, t, add_glow):
        k = self.kind
        for q in self.p[:round(len(self.p) * perf.WEATHER())]:     # lower demand modes: less weather
            depth = q[2]
            if k == "snow":
                q[0] += (math.sin(t + q[3]) * 20 - 25) * S * dt * depth
                q[1] += 55 * S * dt * depth
            elif k == "ash":
                q[0] += math.sin(t * 0.7 + q[3]) * 18 * S * dt
                q[1] += 18 * S * dt * depth
            elif k == "embers" or k == "radglow" or k == "spores":
                q[0] += math.sin(t * 2 + q[3]) * 25 * S * dt
                q[1] -= (35 if k != "spores" else 14) * S * dt * depth
            elif k == "rain":
                q[0] -= 160 * S * dt * depth
                q[1] += 700 * S * dt * depth
            elif k == "petals":
                q[0] += (math.sin(t * 0.9 + q[3]) * 40 - 30) * S * dt
                q[1] += 30 * S * dt * depth
            elif k == "fumes":
                q[0] += math.sin(t * 0.2 + q[3]) * 10 * S * dt
                q[1] -= 6 * S * dt
            else:
                q[0] += math.sin(t * 0.3 + q[3]) * 6 * S * dt
                q[1] += math.cos(t * 0.2 + q[3]) * 6 * S * dt
            q[0] -= cam_dx * depth
            q[1] -= cam_dy * depth
            q[0] %= W
            q[1] %= H
            x, y = q[0], q[1]
            if k == "snow":
                pygame.draw.circle(s, (225, 235, 255), (x, y), max(1, 2.2 * S * depth))
            elif k == "ash":
                c = int(90 + 60 * depth)
                pygame.draw.rect(s, (c, c - 8, c - 12), (x, y, sc(3) * depth, sc(2) * depth))
            elif k == "embers":
                fl = 0.6 + 0.4 * math.sin(t * 8 + q[3])
                pygame.draw.circle(s, (255, int(140 * fl), 30), (x, y), max(1, 1.6 * S * depth))
                add_glow(x, y, sc(6), (int(90 * fl), int(30 * fl), 5))
            elif k in ("radglow", "spores"):
                fl = 0.6 + 0.4 * math.sin(t * 5 + q[3])
                c = (120, 255, 60) if k == "radglow" else (90, 255, 220)
                pygame.draw.circle(s, c, (x, y), max(1, 1.5 * S * depth))
                add_glow(x, y, sc(7), (int(c[0] * 0.3 * fl), int(c[1] * 0.3 * fl), int(c[2] * 0.3 * fl)))
            elif k == "rain":
                pygame.draw.line(s, (120, 130, 150), (x, y), (x + 4 * S * depth, y - 18 * S * depth), max(1, int(S)))
            elif k == "petals":
                pygame.draw.rect(s, (200, 40, 90), (x, y, sc(4) * depth, sc(2.5) * depth))
            elif k == "fumes":
                add_glow(x, y, sc(30) * depth, (30, 8, 40))
            else:
                c = int(70 * depth)
                pygame.draw.circle(s, (c, c, c + 10), (x, y), max(1, S * depth))


# ================================================================ game
_smoke_cache = {}


def smoke_surf(r, alpha, color):
    """A smoke puff: soft and blended, a dithered pattern, or (OPAQUE) a small solid puff."""
    mode = perf.transp
    ph = perf.dither_phase()
    key = (r, alpha // 8, color, mode, ph)
    s = _smoke_cache.get(key)
    if s is None:
        s = pygame.Surface((r * 2, r * 2), pygame.SRCALPHA)
        if mode == "opaque":                       # no blending at all: a solid puff, darker as it thins
            k_ = min(1.0, alpha / 150.0)
            c_ = tuple(int(v * (0.55 + 0.45 * k_)) for v in color)
            pygame.draw.circle(s, (*c_, 255), (r, r), max(1, int(r * (0.35 + 0.35 * k_))))
        else:
            for k in range(4):
                rr = int(r * (1 - k * 0.2))
                pygame.draw.circle(s, (*color, int(alpha * (0.35 + k * 0.2))), (r, r), rr)
            if perf.dithering():
                s = A.dithered(s, phase=ph)
        _smoke_cache[key] = s
    return s


def draw_crosshair(s, pos):
    """A red ring with four ticks and a dot, outlined dark so it reads on any floor."""
    x, y = pos
    r = sc(9)
    gap, tick = sc(4), sc(7)
    for col, wd in (((20, 6, 6), max(3, sc(3.5))), ((255, 45, 40), max(1, sc(1.6)))):
        pygame.draw.circle(s, col, (x, y), r, wd)
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            pygame.draw.line(s, col, (x + dx * (r - gap + tick), y + dy * (r - gap + tick)), (x + dx * (r - gap), y + dy * (r - gap)), wd)
    pygame.draw.circle(s, (20, 6, 6), (x, y), max(2, sc(2.2)))
    pygame.draw.circle(s, (255, 70, 60), (x, y), max(1, sc(1.2)))


# ================================================================ title background
class TitleScene:
    """A real generated sector behind the menus, panned like a security camera; a new biome every SHOW seconds.

    The game's own renderer draws it: for the length of a draw the scene's world, camera and floor caches stand in
    for the game's (the "player" it is centred on is a ghost that's never drawn). Generation runs on its own
    random stream, so it never disturbs the game's."""
    SHOW = 11.0
    FADE = 0.8
    SWAP = ("world", "cam", "floor_layer", "decal_layer", "ambient", "vig_biome", "_last_cam", "last_o")

    def __init__(self, game):
        self.g = game
        self.rng = random.Random()
        self.biome = None
        self.cam_no = 1
        self.last = game.time
        self.new()

    def new(self):
        from world import Player
        g, r = self.g, self.rng
        self.biome = r.choice([b for b in BIOMES if b != self.biome])
        state = random.getstate()
        play = sfx.play
        sfx.play = lambda *a, **k: None                  # building a world is silent
        try:
            random.seed(r.random())
            ghost = Player(0, 0, 0, r.choice(CH.ORDER))
            ghost.ghost = True
            w = World(r.randint(1, 9), [ghost], 0, biome=self.biome)
        finally:
            sfx.play = play
            random.setstate(state)
        L = w.level
        rooms = list(L.rooms)
        a = r.choice(rooms)
        far = [b for b in rooms if 9 <= math.dist(a.center, b.center) <= 24] or sorted(
            rooms, key=lambda b: -math.dist(a.center, b.center))[:1]
        b = r.choice(far)
        self.a = (a.center[0] + 0.5, a.center[1] + 0.5)
        self.b = (b.center[0] + 0.5, b.center[1] + 0.5)
        B = BIOMES[self.biome]
        self.title = B["title"]
        self.state = {"world": w, "cam": list(to_screen(*self.a, 0.8)), "decal_layer": DecalLayer(),
                      "ambient": Ambient(B["ambient"]), "vig_biome": g.vig.copy(), "_last_cam": None, "last_o": (0, 0)}
        self.state["vig_biome"].fill(B["tint"], special_flags=pygame.BLEND_MULT)
        self.state["floor_layer"] = FloorLayer(L, g.spr, self.state["decal_layer"])
        self.ghost = ghost
        self.t = 0.0
        self.cam_no = r.randint(2, 48)

    @property
    def world(self):
        return self.state["world"]

    def step(self):
        dt = min(0.1, max(0.0, self.g.time - self.last))
        self.last = self.g.time
        self.t += dt
        if self.t > self.SHOW:
            self.new()
        k = self.t / self.SHOW
        k = k * k * (3 - 2 * k)                           # ease in / out
        x = self.a[0] + (self.b[0] - self.a[0]) * k
        y = self.a[1] + (self.b[1] - self.a[1]) * k
        self.ghost.x, self.ghost.y = x, y
        self.state["cam"] = list(to_screen(x, y, 0.8))

    def draw(self, s):
        self.step()
        g = self.g
        missing = object()
        saved = {k: getattr(g, k, missing) for k in self.SWAP}
        for k in self.SWAP:
            setattr(g, k, self.state[k])
        if self.state["_last_cam"] is None:
            g._last_cam = tuple(g.cam)
        try:
            g.draw_world(s)
        finally:
            for k in self.SWAP:
                self.state[k] = getattr(g, k, None)
                if saved[k] is missing:
                    delattr(g, k)
                else:
                    setattr(g, k, saved[k])
        fade = min(self.t, self.SHOW - self.t) / self.FADE
        if fade < 1:
            g.overlay(s, int(255 * (1 - max(0.0, fade))))

    def draw_label(self, s):
        """CAM 17 // THE OSSUARY   REC"""
        g = self.g
        x, y = sc(16), g.H - sc(36)
        img = g.small.render("CAM %02d  //  %s" % (self.cam_no, self.title), True, (150, 200, 160))
        s.blit(img, (x, y))
        if int(g.time * 1.5) % 2 == 0:
            pygame.draw.circle(s, (255, 50, 40), (x + img.get_width() + sc(14), y + img.get_height() // 2), sc(4))
            rec = g.small.render("REC", True, (255, 90, 80))
            s.blit(rec, (x + img.get_width() + sc(22), y))


class Game:
    def __init__(self, windowed=False):
        pygame.init()
        sfx.init()
        flags = pygame.SCALED | (pygame.RESIZABLE if windowed else pygame.FULLSCREEN)
        self.screen = pygame.display.set_mode((W, H), flags)
        self.update_caption()
        self.spr = load_all()
        self._fit_cache = {}                  # render_fit: lines shrunk to the space they're drawn in
        self._light_cache = {}                # blit_light: dithered / solid versions of glows, flames, beams
        # SUPERLIGHT draws at 480 x 270: keep text big enough to read once it's stretched to the screen
        # (lines that then run long are shrunk to their boxes by render_fit)
        self.font = pygame.font.Font(None, max(sc(22), 13))
        self.mid = pygame.font.Font(None, max(sc(34), 17))
        self.big = pygame.font.Font(None, max(sc(78), 39))
        self.small = pygame.font.Font(None, max(sc(18), 11))
        self.ammo_font = pygame.font.Font(None, max(sc(50), 25))
        self._tint = {}
        self._p2 = {}
        self._pillar = {}
        self._pool = {}
        self.last_o = (0, 0)
        self.vig = vignette((W, H))
        self.vig_biome = self.vig
        self.puffs = make_puffs(6, sc(48))
        self._flame = {}
        self.static_frames = make_static(W, H)
        self.ambient = None
        self.run_seed = random.randrange(1 << 30)
        self.biome = "facility"
        self.devices = scan_devices()
        self.inputs = [Input(True, self.devices[0] if self.devices else None)]
        self.spare = {}
        self.refresh_spares()
        self.state = "title"
        self.world = None
        self.cam = [0.0, 0.0]
        self.time = 0.0
        self.banner = ("", 0.0)
        self.transition = 0.0
        self.best = 0
        self.damage_numbers = False         # option: coloured damage numbers (off by default)
        self.chars = ["skelebot", "canbot"]  # character picked by P1 / P2 on the title screen
        self.last_host = ""                 # last address typed on the join screen
        self.last_name = ""                 # ... and the game name
        self.player_name = ""               # your name in net games
        self.intro_on = True                # settings: the story screen at startup
        self.sound_vol, self.music_vol = 1.0, 1.0
        self.fullscreen = not windowed
        self.show_perf = False              # settings: the demand mode / frame rate readout (F3)
        try:
            with open(SAVE) as fh:
                data = json.load(fh)
                self.best = data.get("best", 0)
                self.damage_numbers = bool(data.get("damage_numbers", False))
                self.chars = [c if c in CH.CHARS else d for c, d in zip(data.get("chars", self.chars), self.chars)]
                self.last_host = str(data.get("last_host", ""))[:60]
                self.last_name = str(data.get("last_name", ""))[:40]
                self.player_name = str(data.get("player_name", ""))[:14]
                if data.get("demand") in perf.MODES and not os.environ.get("SKULLS_DEMAND"):
                    perf.local = data["demand"]
                    perf.apply_preset(perf.local)
                perf.load_detail(data)                  # GRAPHICS: particles / weather / transparency, if saved
                self.intro_on = bool(data.get("intro", True))
                self.sound_vol = min(1.0, max(0.0, float(data.get("sound", 1.0))))
                self.music_vol = min(1.0, max(0.0, float(data.get("music", 1.0))))
                self.show_perf = bool(data.get("perf_overlay", False))
        except Exception:
            pass
        sfx.set_levels(self.sound_vol, self.music_vol)
        self._mouse_t = -99.0               # when the mouse last moved (the pointer hides after 5 s still)
        self._cursor_vis = None
        self.minimap = None
        self._mouse_was = False
        self._mouse_pos = None
        self.net = None                     # net play: a HostSession, GuestSession or JoinScreen
        self.menu_i = 0                     # the highlighted entry on the current title page
        self.updater = UPD.Updater()         # the title menu's UPDATE: a quiet check for a newer main on GitHub
        self.updater.check()
        self.title_page = "main"            # main / local / online / settings / update
        self.title_scene = None             # the generated map drifting behind the menus
        self.story = STORY.generate()       # this launch's story (the intro screen, and the tagline on the title)
        self.intro_t = 0.0
        self.quit_req = False
        self.restart_req = False            # RESTART NOW: run() returns and __main__ relaunches the game
        self.pause_page = "gear"            # the pause screen: gear (backpack) / menu / settings
        self._quit_arm = -99.0              # QUIT TO TITLE asks twice
        self._perf = [0.0, 0.0]             # update / draw milliseconds (smoothed), for the readout
        self._clock = None
        if self.intro_on:
            self.state = "intro"
        self.splash_next, self.splash_i, self.splash_t = self.state, 0, 0.0
        self.state = "splash"                 # the warnings come first, then the story (or the title)
        self.title_msg = ("", 0.0)
        if os.environ.pop("SKULLS_RESTARTED", None):          # back from RESTART NOW: straight to the settings
            self.state, self.title_page = "title", "settings"
            self.menu_i = 0
            self.title_msg = ("Restarted: %s  -  %s at %d x %d" % (perf.MODES[perf.local]["label"], perf.sprites_label(),
                                                                 W, H), 8.0)
        self.W, self.H = W, H
        sfx.music("requiem")

    # ------------------------------------------------------------ input devices / co-op
    @property
    def input(self):
        return self.inputs[0]

    @input.setter
    def input(self, value):
        self.inputs[0] = value

    def owned(self):
        return [inp.dev for inp in self.inputs if inp.dev is not None]

    def refresh_spares(self):
        """Inputs for gamepads nobody owns yet (polled only to detect a join)."""
        owned = [id(d[1]) for d in self.owned()]
        old = getattr(self, "spare", {}) or {}
        # keep a spare pad's Input (and so its held-button state) if it already had one: re-listing it must not
        # turn a button that's still held into a fresh press
        self.spare = {id(d[1]): (old[id(d[1])] if id(d[1]) in old else Input(False, d)) for d in self.devices if id(d[1]) not in owned}

    def on_devices_changed(self):
        self.devices = scan_devices()
        ids = {id(d[1]) for d in self.devices}
        for i, inp in enumerate(self.inputs):
            if inp.dev is not None and id(inp.dev[1]) not in ids:
                inp.set_device(None)
        if self.inputs[0].dev is None and len(self.inputs) == 1 and self.devices:
            self.inputs[0].set_device(self.devices[0])
        self.refresh_spares()

    def try_join(self):
        """Second player: BACK/SELECT (or START) on a free pad. With a single pad, P1 keeps the keyboard and P2 takes the pad."""
        if len(self.inputs) >= 2 or self.state not in ("play", "title") or self.net is not None:
            return
        if self.state == "title" and self.title_page != "local":
            return
        dev = src = None
        for inp in self.spare.values():
            if "back" in inp.pressed or "start" in inp.pressed:
                dev, src = inp.dev, inp
                break
        self.join_from_p1 = False
        # P1's own pad only changes hands if P1 is playing on the keyboard and mouse: while P1 is using that pad,
        # it stays P1's (and SELECT does P1's things)
        p1 = self.inputs[0]
        if dev is None and p1.dev is not None and "back" in p1.pressed and getattr(p1, "was", getattr(p1, "last", "keys")) == "keys":
            dev, src = p1.dev, p1             # hand P1's only pad to P2
            p1.set_device(None)
            p1.mouse_mode = True
            p1.last = "keys"                  # (that SELECT press was the pad's goodbye, not P1 picking it up)
            self.join_from_p1 = True
        if dev is None:
            return
        new = Input(False, dev)
        new._prev = dict(getattr(src, "_prev", {}))   # buttons held as the pad changes hands aren't new presses for P2
        self.inputs.append(new)
        self.refresh_spares()
        sfx.play("weapon_pickup")
        if self.world and self.state == "play":
            self.state = "join"               # P2 picks a body first; the game waits

    def cancel_join(self):
        """P2 backed out of the pick screen: drop their input (and give a borrowed pad back to P1)."""
        inp = self.inputs.pop()
        if getattr(self, "join_from_p1", False) and self.inputs[0].dev is None:
            self.inputs[0].set_device(inp.dev)
            self.inputs[0].mouse_mode = False
            if hasattr(self.inputs[0], "_prev"):
                self.inputs[0]._prev.update(getattr(inp, "_prev", {}))   # the B / BACK still held isn't a fresh press for P1
        self.join_from_p1 = False
        self.refresh_spares()
        sp_ = self.spare.get(id(inp.dev[1])) if inp.dev else None
        if sp_ is not None:
            sp_._prev = dict(getattr(inp, "_prev", {}))   # nor, back on the shelf, a fresh "join" press
        self.state = "play"
        sfx.play("swap", 0.6)

    def pick_char(self, i, inp):
        """LEFT / RIGHT on input inp cycles player i's body."""
        for name, d in (("nav_left", -1), ("nav_right", 1)):
            if name in inp.pressed:
                self.chars[i] = CH.ORDER[(CH.ORDER.index(self.chars[i]) + d) % len(CH.ORDER)]
                sfx.play("swap", 0.6)
                self.save_settings()

    def any_pressed(self, name):
        return any(name in inp.pressed for inp in self.inputs)

    # ------------------------------------------------------------ flow
    def new_world(self, depth, player=None, score=0):
        if player is None:
            from world import Player
            player = [Player(0, 0, i, self.chars[min(i, 1)]) for i in range(len(self.inputs))]
        if depth == 1:
            self.run_seed = random.randrange(1 << 30)
        self.biome = biome_for(depth, self.run_seed)
        self.title_scene = None               # the menu background map isn't needed while playing
        self.world = World(depth, player, score, biome=self.biome)
        self.world.show_numbers = self.damage_numbers
        self.setup_view()

    def setup_view(self):
        """Biome look, floor / splat caches, camera, minimap and banner for the current world."""
        B = BIOMES[self.world.biome]
        depth = self.world.depth
        self.vig_biome = self.vig.copy()
        self.vig_biome.fill(B["tint"], special_flags=pygame.BLEND_MULT)
        self.ambient = Ambient(B["ambient"])
        self.decal_layer = DecalLayer()
        self.floor_layer = FloorLayer(self.world.level, self.spr, self.decal_layer)
        self.cam = list(self.cam_target())
        L = self.world.level
        self.minimap = pygame.Surface((L.W + L.H + 2, (L.W + L.H) // 2 + 2), pygame.SRCALPHA)
        self.banner = ("SECTOR %d  -  %s" % (depth, B["title"]), 3.0)
        sfx.music(B["music"], 2000)

    sc = staticmethod(sc)

    def local_players(self):
        """The players sitting at this machine (all of them, unless this is a net game)."""
        w = self.world
        if w is None:
            return []
        if self.net is None or not getattr(self.net, "local", None):
            return w.players
        return [p for p in w.players if p.idx in self.net.local] or w.players[:1]

    @staticmethod
    def pname(p):
        """A player's display name: what they typed, else P1..P4."""
        return getattr(p, "name", "") or "P%d" % (p.idx + 1)

    def leave_net(self):
        if self.net is not None:
            self.net.leave(self)
        self.net = None
        self.world = None
        self.transition = 0.0
        self.state = "title"
        self.title_page, self.menu_i = "online", 0
        sfx.stop_loops()
        sfx.music("requiem")

    def net_error(self, msg):
        self.leave_net()
        self.title_msg = (msg, 8.0)

    def save_best(self):
        if self.world and self.world.score > self.best:
            self.best = self.world.score
            self.save_settings()

    def save_settings(self):
        try:
            with open(SAVE, "w") as fh:
                json.dump({"best": self.best, "damage_numbers": self.damage_numbers, "chars": self.chars,
                           "last_host": self.last_host, "last_name": self.last_name,
                           "player_name": self.player_name, "demand": perf.local, "intro": self.intro_on,
                           "particles": perf.particles, "weather": perf.weather, "transp": perf.transp,
                           "sound": round(self.sound_vol, 2), "music": round(self.music_vol, 2),
                           "perf_overlay": self.show_perf}, fh)
        except Exception:
            pass

    def toggle_numbers(self):
        self.damage_numbers = not self.damage_numbers
        if self.world:
            self.world.show_numbers = self.damage_numbers
        self.save_settings()
        sfx.play("swap", 0.6)

    def run(self):
        clock = pygame.time.Clock()
        while True:
            dt = min(clock.tick(60) / 1000.0, 1 / 30)
            self.time += dt
            for ev in pygame.event.get():
                if ev.type == pygame.QUIT:
                    self.save_best()
                    return
                self.note_device(ev)
                if ev.type == pygame.MOUSEWHEEL and self.state == "play":
                    self.inputs[0].pending.add("swap")
                if ev.type in (pygame.JOYDEVICEADDED, pygame.JOYDEVICEREMOVED,
                               getattr(pygame, "CONTROLLERDEVICEADDED", -1), getattr(pygame, "CONTROLLERDEVICEREMOVED", -1)):
                    self.on_devices_changed()
                if ev.type == pygame.KEYDOWN:
                    if ev.key == pygame.K_F11:
                        self.toggle_fullscreen()
                    elif ev.key == pygame.K_F3:
                        self.toggle_perf()
                    elif self.net is not None and hasattr(self.net, "key") and self.net.key(self, ev):
                        pass                          # typed into a lobby / join screen box
                    elif ev.key == pygame.K_ESCAPE and self.state == "play" and self.world is not None:
                        self.open_pause("menu")       # Esc in play: the pause menu (resume / settings / quit)
                    elif ev.key == pygame.K_ESCAPE and self.state == "pause":
                        self.pause_escape()
                    elif ev.key == pygame.K_BACKSPACE and self.state == "pause" and self.pause_page != "gear":
                        self.pause_escape()
                    elif ev.key == pygame.K_ESCAPE and self.net is not None:
                        self.leave_net()
                    elif ev.key == pygame.K_ESCAPE and self.state == "intro":
                        self.end_intro()
                    elif ev.key == pygame.K_ESCAPE and self.state == "splash":
                        self.end_splash()
                    elif ev.key in (pygame.K_ESCAPE, pygame.K_BACKSPACE) and self.state == "title" and self.title_page != "main":
                        self.title_go("main")             # Esc / Backspace on a title page: back to the main menu
                    elif ev.key == pygame.K_ESCAPE:
                        if self.state == "dead":      # Esc on game over: back to the title
                            self.quit_to_title()
                        else:                         # Esc on the main menu quits
                            self.save_best()
                            return
            for i, inp in enumerate(self.inputs):
                inp.poll(self.player_on_screen(i))
            for inp in self.spare.values():
                inp.poll((0, 0))
            self.try_join()
            self._clock = clock
            t0 = time.perf_counter()
            self.update(dt)
            if self.quit_req:
                self.save_best()
                return
            t1 = time.perf_counter()
            self.draw()
            t2 = time.perf_counter()
            self._perf[0] += ((t1 - t0) * 1000 - self._perf[0]) * 0.05
            self._perf[1] += ((t2 - t1) * 1000 - self._perf[1]) * 0.05
            if self.show_perf:
                self.draw_perf(self.screen)
            self.draw_pointer(self.screen)
            pygame.display.flip()

    POINTER_IDLE = 5.0      # seconds without mouse movement before the pointer / crosshair hides

    def draw_pointer(self, s):
        """In play, mouse aiming gets a red crosshair instead of the arrow; either one hides after 5 s of a still mouse."""
        idle = self.time - self._mouse_t > self.POINTER_IDLE
        inp = self.inputs[0] if self.inputs else None
        aiming = self.state == "play" and self.world is not None and inp is not None and inp.keyboard and inp.mouse_mode
        want = not aiming and not idle
        if want != self._cursor_vis:
            pygame.mouse.set_visible(want)
            self._cursor_vis = want
        if aiming and not idle:
            draw_crosshair(s, pygame.mouse.get_pos())

    def player_on_screen(self, i=0):
        mine = self.local_players()
        if i >= len(mine):
            return (W / 2, H / 2)
        p = mine[i]
        sx, sy = to_screen(p.x, p.y, 1.1)
        return (sx - self.cam[0] + W / 2, sy - self.cam[1] + H / 2)

    def update(self, dt):
        inp = self.inputs
        self.title_msg = (self.title_msg[0], self.title_msg[1] - dt)
        if self.net is not None:
            self.net.update(self, dt)
            return
        if self.state != "play" or self.transition > 0:
            sfx.stop_loops()
        if self.state == "splash":
            self.update_splash(dt)
            return
        if self.state == "intro":
            self.update_intro(dt)
            return
        if self.state == "title":
            self.update_title(dt)
            return
        if self.state == "join":
            p2 = self.inputs[1]
            self.pick_char(1, p2)
            if "a" in p2.pressed or "start" in p2.pressed:
                self.world.add_player(self.chars[1])
                self.state = "play"
            elif "deploy" in p2.pressed or "back" in p2.pressed:
                self.cancel_join()
            return
        if self.state == "pause":
            if self.pause_input():
                return
            if self.any_pressed("start"):
                self.state = "play"
                return
            if self.any_pressed("swap"):
                self.toggle_numbers()
            for i, p in enumerate(self.world.players):
                if i < len(self.inputs):
                    self.inventory_input(p, self.inputs[i])
            return
        if self.state == "dead":
            self.world.update(dt, inp)
            self.update_camera(dt)
            if self.time > self.dead_at + 1.5 and (self.any_pressed("start") or self.any_pressed("a")):
                self.new_world(1)
                self.state = "play"
            return
        if self.any_pressed("start"):
            self.open_pause("gear")
            return
        w = self.world
        if self.transition > 0:
            self.transition -= dt
            if self.transition <= 0:
                for p in w.players:
                    p.hp = min(p.max_hp, p.hp + 25)
                self.new_world(w.depth + 1, w.players, w.score)
            return
        w.update(dt, inp)
        self.banner = (self.banner[0], self.banner[1] - dt)
        self.update_camera(dt)
        if w.exit_reached:
            self.transition = 0.9
            sfx.play("portal")
        if not any(p.alive for p in w.players):
            self.state = "dead"
            self.dead_at = self.time
            sfx.music(None, 3000)
            self.save_best()

    def cam_target(self):
        """Frame every living player; aim look-ahead only when playing solo."""
        mine = self.local_players()
        alive = [p for p in mine if p.alive] or mine[:1]
        pts = [to_screen(p.x, p.y, 0.8) for p in alive]
        tx = sum(a for a, _ in pts) / len(pts)
        ty = sum(b for _, b in pts) / len(pts)
        if len(alive) == 1:
            ax, ay = alive[0].aim
            tx += (ay - ax) * HW * 1.4
            ty += (ax + ay) * HH * 1.4
        return tx, ty

    def update_camera(self, dt):
        tx, ty = self.cam_target()
        k = min(1.0, dt * 5)
        self.cam[0] += (tx - self.cam[0]) * k
        self.cam[1] += (ty - self.cam[1]) * k

    # ------------------------------------------------------------ rendering
    def draw(self):
        s = self.screen
        perf.phase ^= 1                       # HIGH-SPEED DITHER: the other checker pattern this frame
        if self.net is not None and self.net.draw(self, s):
            return
        if self.state == "splash":
            self.draw_splash(s)
            return
        if self.state == "intro":
            self.draw_intro(s)
            return
        if self.state == "title" or self.world is None:
            self.draw_title(s)
            return
        self.draw_world(s)
        self.draw_hud(s)
        if self.state == "pause":
            if self.pause_page == "gear":
                self.draw_inventory(s)
            else:
                self.draw_pause_menu(s)
        elif self.state == "join":
            self.overlay(s, 225)
            self.center_text(s, self.big, "PLAYER 2", sc(120), self.PLAYER_COLORS[1])
            self.draw_char_row(s, [1], H / 2 + sc(40))
            self.center_text(s, self.font, "P2: LEFT / RIGHT choose a body   -   A / START join   -   B / BACK cancel",
                             H / 2 + sc(150), (255, 220, 120))
        elif self.state == "dead":
            a = min(170, int((self.time - self.dead_at) * 200))
            self.overlay(s, a)
            if self.time > self.dead_at + 0.6:
                self.center_text(s, self.big, "SYSTEMS OFFLINE", H / 2 - sc(60), (255, 70, 50))
                w = self.world
                self.center_text(s, self.mid, "Score %d   -   Sector %d   -   %d kills" % (w.score, w.depth, w.kills), H / 2, (230, 230, 230))
                self.center_text(s, self.font, "Best %d" % self.best, H / 2 + sc(34), (170, 180, 200))
                if self.net is not None and not self.net.is_host:
                    self.center_text(s, self.font, "Waiting for the host to reboot", H / 2 + sc(70), (120, 230, 255))
                elif self.time > self.dead_at + 1.5:
                    self.center_text(s, self.font, "Press START / ENTER to reboot", H / 2 + sc(70), (120, 230, 255))
        if self.transition > 0:
            self.overlay(s, int(255 * (1 - self.transition / 0.9)), (200, 240, 255))
        if self.net is not None:
            st = self.net.status_line(self)
            if st:
                img = self.small.render(st, True, (120, 200, 220))
                s.blit(img, (W - img.get_width() - sc(12), H - sc(20)))

    # ------------------------------------------------------------ pause menu: gear + backpack
    INV_COLS, INV_ROWS = 4, 4          # row 0 = your two guns, row 1 = the 4 module slots (D-pad), rows 2-3 = the 8 backpack slots

    def inv_item(self, p, col, row):
        if row == 0:
            return p.weapons[col] if col < 2 else None
        if row == 1:
            return p.gear[col]
        k = (row - 2) * self.INV_COLS + col
        return p.pack[k] if k < len(p.pack) else None

    def inventory_input(self, p, inp):
        import world as WD
        pr = inp.pressed
        c, r = p.inv_cur
        moved = False
        for name, dc, dr in (("nav_left", -1, 0), ("nav_right", 1, 0), ("nav_up", 0, -1), ("nav_down", 0, 1)):
            if name in pr:
                r = (r + dr) % self.INV_ROWS
                c = (c + dc) % (2 if r == 0 else self.INV_COLS)
                moved = True
        if r == 0:
            c = min(c, 1)
        if moved:
            p.inv_cur = (c, r)
            sfx.play("swap", 0.4)
        item = self.inv_item(p, c, r)
        if r == 0:                                   # guns: confirm takes the highlighted gun in hand
            if "confirm" in pr and c != p.cur:
                p.weapon.reload_t = 0.0
                p.cur = c
                sfx.play("swap")
            return
        if "confirm" in pr and item is not None:
            if r == 1:
                if p.unequip(c):
                    sfx.play("reload", 0.6)
                else:
                    self.world.message("Backpack full - drop something first", (255, 140, 120))
            else:
                p.equip_from_pack((r - 2) * self.INV_COLS + c, c)
                sfx.play("power", 0.6)
        if "reload" in pr and item is not None:          # X / R drops the highlighted module
            if r == 1:
                p.gear[c] = None
            else:
                p.pack.pop((r - 2) * self.INV_COLS + c)
            self.world.drop_item(p, item)
            sfx.play("weapon_pickup", 0.6)
        assert len(p.pack) <= WD.PACK_SIZE

    def draw_inventory(self, s):
        self.overlay(s, 220)
        mine = self.local_players()
        coop = len(mine) > 1
        netg = self.net is not None
        self.center_text(s, self.big, "MENU" if netg else "PAUSED", sc(40), (230, 235, 255))
        pad = self.on_pad()
        self.center_text(s, self.font, ("%s back to the game" if netg else "%s resume") % ("START" if pad else "ENTER")
                         + "   -   [%s] damage numbers: %s" % ("Y" if pad else "Q", "ON" if self.damage_numbers else "OFF"),
                         sc(78), (150, 160, 180))
        r = self.pause_menu_button()
        self.panel(s, r, 220)
        pygame.draw.rect(s, (255, 230, 120), r, max(2, sc(2)))
        lbl = self.render_fit(self.font, "MENU: SETTINGS / QUIT TO TITLE   [%s]" % ("SELECT" if pad else "ESC / TAB"),
                              (255, 230, 150), r.w - sc(16))
        s.blit(lbl, lbl.get_rect(center=r.center))
        if netg:
            self.center_text(s, self.small, "The game keeps running for everyone while you're in here", sc(96), (255, 170, 130))
        if not coop:      # grid on the left, card beside it
            box, gap, card = sc(62), sc(10), sc(370)
            gw = box * self.INV_COLS + gap * (self.INV_COLS - 1)
            x0 = int(W / 2 - (gw + sc(30) + card) / 2)
            self.draw_gear_panel(s, mine[0], x0, sc(104), box, gap, (x0 + gw + sc(30), sc(140)), card)
        else:             # one column per player, card under the grid
            box, gap, card = sc(46), sc(8), sc(370)
            x0 = W / 2 - (card * 2 + sc(80)) / 2
            for i, p in enumerate(mine):
                x = int(x0 + i * (card + sc(80)))
                gw = box * self.INV_COLS + gap * (self.INV_COLS - 1)
                self.draw_gear_panel(s, p, x + (card - gw) // 2, sc(100), box, gap, None, card)

    def inv_icon(self, img, w_, h_):
        key = ("icon", id(img), w_, h_)
        icon = self._tint.get(key)
        if icon is None:              # crop the sprite's empty margins so it fills the box
            bb = img.get_bounding_rect()
            sub = img.subsurface(bb)
            k = min(w_ * 0.85 / max(1, bb.width), h_ * 0.8 / max(1, bb.height))
            icon = self._tint[key] = pygame.transform.smoothscale(sub, (max(1, int(bb.width * k)), max(1, int(bb.height * k))))
        return icon

    def draw_gear_panel(self, s, p, x, y, box, gap, card_at, card_w):
        w = self.world
        coop = len(w.players) > 1
        col = self.PLAYER_COLORS[p.idx % 4] if coop else (150, 210, 230)
        gw = box * self.INV_COLS + gap * (self.INV_COLS - 1)
        cur = p.inv_cur
        pad_p = self.on_pad(p)
        cy = y
        for row in range(self.INV_ROWS):
            label = {0: (self.pname(p) + "  " if coop else "") + "WEAPONS", 1: "MODULES", 2: "BACKPACK"}.get(row)
            if label:
                f_ = self.mid if row < 2 else self.small
                s.blit(self.render_fit(f_, label, col if row < 2 else (140, 145, 160), gw), (x, cy))
                cy += f_.get_height() + sc(4)
            if row == 0:                            # two wide gun slots
                ww = (gw - gap) // 2
                for c in range(2):
                    rect = pygame.Rect(x + c * (ww + gap), cy, ww, box)
                    wp = p.weapons[c]
                    self.panel(s, rect, 230)
                    pygame.draw.rect(s, wp.color, rect.inflate(-sc(4), -sc(4)), max(1, sc(2)))
                    gsp = self.spr.get("gun_" + WP.sprite_arch(wp.arch))
                    if gsp:
                        if (c, 0) == cur:
                            img = gsp.get("idle", 0, self.time * 8)
                        else:                      # resting: the spin frame that shows the gun most side-on
                            bf = self._tint.get(("sideon", wp.arch))
                            if bf is None:
                                bf = self._tint[("sideon", wp.arch)] = max(range(len(gsp.frames["idle"][0])),
                                                                           key=lambda f_: gsp.get("idle", 0, f_).get_bounding_rect().width)
                            img = gsp.get("idle", 0, bf)
                        icon = self.inv_icon(img, ww, box)
                        s.blit(icon, icon.get_rect(center=rect.center))
                    if c == p.cur:
                        t_ = self.fit(self.small_text("IN HAND", (255, 220, 120), 0.8), ww - sc(10))
                        s.blit(t_, (rect.x + sc(5), rect.bottom - t_.get_height() - sc(3)))
                    if (c, 0) == cur:
                        pygame.draw.rect(s, (255, 230, 120), rect.inflate(sc(6), sc(6)), max(2, sc(3)))
                cy += box + gap + sc(6)
                continue
            for c in range(self.INV_COLS):
                bx = x + c * (box + gap)
                rect = pygame.Rect(bx, cy, box, box)
                item = self.inv_item(p, c, row)
                self.panel(s, rect, 230 if row == 1 else 190)
                if item is not None:
                    pygame.draw.rect(s, item.color, rect.inflate(-sc(4), -sc(4)), max(1, sc(2)))
                    sp = self.spr[item.sprite]
                    img = sp.get(sp.first_anim, 0, self.time * 8 if (c, row) == cur else 0)
                    icon = self.inv_icon(img, box, box)
                    s.blit(icon, icon.get_rect(center=rect.center))
                elif row == 1:
                    t = self.render_fit(self.small, "SLOT %d" % (c + 1), (90, 95, 110), box - sc(8))
                    s.blit(t, t.get_rect(center=rect.center))
                if row == 1:                       # what selects this slot: a D-pad direction, or a number key
                    on = c == p.sel
                    key_ = ("UP", "RIGHT", "DOWN", "LEFT")[c] if pad_p else str(c + 1)
                    t = self.fit(self.small_text(key_ + ("  *" if on else ""), (255, 230, 120) if on else (150, 160, 175), 0.75),
                                 box - sc(6))
                    s.blit(t, (rect.x + sc(3), rect.y + sc(2)))
                if (c, row) == cur:
                    pygame.draw.rect(s, (255, 230, 120), rect.inflate(sc(6), sc(6)), max(2, sc(3)))
            cy += box + gap
        item = self.inv_item(p, *cur)
        cx, cy = card_at if card_at else ((x + gw // 2) - card_w // 2, cy + sc(30))
        keyboard = not pad_p
        if cur[1] == 0:
            wp = item
            other = p.weapons[1 - cur[0]]
            hint = "in hand" if cur[0] == p.cur else (("[E]" if keyboard else "[A]") + " take in hand")
            if getattr(self, "_measure", None) is None:
                self._measure = pygame.Surface((sc(800), sc(700)), pygame.SRCALPHA)
            r_ = self.weapon_card(self._measure, wp, 0, 0, compare=other, alpha=245)
            cy = min(cy, H - r_.height - sc(10))
            if cx + r_.width > W - sc(10):
                cx = W - sc(10) - r_.width
            s.blit(self.render_fit(self.small, hint, (255, 220, 120), W - cx - sc(10)), (cx, cy - sc(24)))
            self.weapon_card(s, wp, cx, cy, compare=other, alpha=245)
        elif item is not None:
            act = "unequip" if cur[1] == 1 else "equip"
            keys = ("[E] %s   [R] drop" if keyboard else "[A] %s   [X] drop") % act
            s.blit(self.render_fit(self.small, keys, (255, 220, 120), card_w), (cx, cy - sc(24)))
            other = None
            if cur[1] > 1 and p.gear[cur[0]] is not None and p.gear[cur[0]].kind == item.kind:
                other = p.gear[cur[0]]
            self.support_card(s, item, cx, cy, compare=other, width=card_w, alpha=245)
        else:
            s.blit(self.small.render("empty slot" if cur[1] == 1 else "empty", True, (110, 115, 130)), (cx, cy))

    def overlay(self, s, alpha, color=(0, 0, 0)):
        """A full-screen tint (flashes, the hurt flash, fades, menu dimming): blended, or - any other
        TRANSPARENCY - the checker pattern (OPAQUE too: a solid tint would hide the game)."""
        if perf.transp == "transparent":
            o = pygame.Surface((W, H))
            o.fill(color)
            o.set_alpha(alpha)
            s.blit(o, (0, 0))
            return
        a = max(0, min(255, int(alpha))) // 16 * 16 + 8          # 16 levels: the tiles cache
        ph = perf.dither_phase()
        key = ("dtint", color, a, ph)
        tile = self._tint.get(key)
        if tile is None:
            tile = self._tint[key] = A.dithered(self._solid_tile(color, a), 255, ph)
        self.tile_over(s, tile)

    def _solid_tile(self, color, alpha):
        key = ("tile", color, alpha)
        t_ = self._tint.get(key)
        if t_ is None:
            t_ = self._tint[key] = pygame.Surface((64, 64), pygame.SRCALPHA)
            t_.fill((*color, alpha))
        return t_

    def tile_over(self, s, tile):
        """Cover the screen with a 64 x 64 tile (dithered tints: tiny to make, cheap to draw)."""
        tw, th = tile.get_size()
        s.fblits([(tile, (x, y)) for y in range(0, H, th) for x in range(0, W, tw)])

    def note_device(self, ev):
        """Keyboard / mouse used on purpose (a key, a click, a real mouse move): player 1's prompts and aim follow it."""
        if ev.type in (pygame.KEYDOWN, pygame.MOUSEBUTTONDOWN) or (ev.type == pygame.MOUSEMOTION and abs(ev.rel[0]) + abs(ev.rel[1]) > 2):
            self.inputs[0].last = "keys"
            if ev.type != pygame.KEYDOWN:
                self.inputs[0].mouse_mode = True
                self._mouse_t = self.time

    def input_of(self, p):
        """The controls at this machine that drive player p (None: someone else's machine)."""
        if self.net is not None:
            return self.inputs[0] if p in self.local_players() else None
        return self.inputs[p.idx] if 0 <= p.idx < len(self.inputs) else None

    def on_pad(self, p=None):
        """Show pad prompts (A, D-PAD, START) rather than keyboard ones (E, 1-4, ENTER)? Follows the device the
        player last used on purpose; p=None: this machine's first player (title and menus)."""
        inp = self.inputs[0] if p is None else self.input_of(p)
        return inp is not None and getattr(inp, "last", "keys") == "pad"

    def fit(self, img, max_w):
        """A rendered line, shrunk (never stretched) to fit max_w pixels."""
        w_ = img.get_width()
        if max_w <= 0 or w_ <= max_w:
            return img
        return self.scaled_now(img, max_w / w_)

    def render_fit(self, font, text, color, max_w):
        """font.render, shrunk to fit max_w (cached: the same text in the same space is scaled once)."""
        key = ("rfit", id(font), text, color, int(max_w))
        img = self._fit_cache.get(key)
        if img is None:
            if len(self._fit_cache) > 3000:
                self._fit_cache.clear()
            img = self._fit_cache[key] = self.fit(font.render(text, True, color), int(max_w))
        return img

    def blit_parts(self, s, font, parts, x, y, max_w):
        """A multi-coloured line [(text, colour), ...], shrunk as a whole to fit max_w."""
        imgs = [font.render(t, True, c) for t, c in parts]
        total = sum(i.get_width() for i in imgs)
        k = min(1.0, max_w / total) if total else 1.0
        for img in imgs:
            if k < 1.0:
                img = self.scaled_now(img, k)
            s.blit(img, (x, y))
            x += img.get_width()

    def center_text(self, s, font, text, y, color):
        img = self.render_fit(font, text, color, W - sc(30))
        sh = self.render_fit(font, text, (0, 0, 0), W - sc(30))
        r = img.get_rect(center=(W / 2, y))
        s.blit(sh, r.move(sc(2), sc(2)))
        s.blit(img, r)

    def draw_world(self, surf):
        w = self.world
        L = w.level
        mine = self.local_players()
        p = next((q for q in mine if q.alive), None) or (mine[0] if mine else w.player)
        spr = self.spr
        shx = rnd.uniform(-1, 1) * w.shake * S
        shy = rnd.uniform(-1, 1) * w.shake * S
        ox = W / 2 - self.cam[0] + shx
        oy = H / 2 - self.cam[1] + shy
        surf.fill((9, 8, 13))
        alive = [q for q in mine if q.alive] or [p]
        pcx = int(sum(q.x for q in alive) / len(alive))
        pcy = int(sum(q.y for q in alive) / len(alive))
        pscr = [(to_screen(q.x, q.y)[0] + ox, to_screen(q.x, q.y)[1] + oy, q.x + q.y) for q in alive
                if q.alive and not getattr(q, "ghost", False)]
        psx, psy = to_screen(p.x, p.y)
        psx += ox
        psy += oy
        pkey = p.x + p.y
        items = []
        n = 0
        R = 21
        m60, m24, m90 = sc(60), sc(24), sc(90)
        fade_dx, fade_up, fade_dn, fade_h = sc(52), sc(52), sc(18), sc(74)
        solid, floor, Wd = L.solid, L.floor, L.W
        for cx in range(max(0, pcx - R), min(L.W, pcx + R + 1)):
            for cy in range(max(0, pcy - R), min(L.H, pcy + R + 1)):
                sx = (cy - cx) * HW + ox
                sy = (cx + cy + 1) * HH + oy
                if sx < -m60 or sx > W + m60 or sy < -m24 or sy > H + m90:
                    continue
                i = cy * Wd + cx
                if solid[i] == 1:
                    if not L.edge[i]:
                        continue
                    sp = spr[L.wallkind[i]]
                    img = sp.get("idle", 0, ((cx * 92821) ^ (cy * 68917)) % 1009)
                    key = cx + cy + 1
                    for qx_, qy_, qk_ in pscr:
                        if key > qk_ + 0.3 and abs(sx - qx_) < fade_dx and sy - fade_up < qy_ and sy + fade_dn > qy_ - fade_h:
                            img = sp.faded(img)
                            break
                    n += 1
                    items.append((key, n, img, sx - sp.ax, sy - sp.ay))
                else:
                    prop = L.props.get((cx, cy))
                    if prop:
                        sp = spr[prop]
                        n += 1
                        items.append((cx + cy + 1, n, sp.get("idle", 0), sx - sp.ax, sy - sp.ay))

        def ground(x, y, z=0.0):
            a, b = to_screen(x, y, z)
            return a + ox, b + oy

        def on_screen(gx, gy):
            return -sc(120) < gx < W + sc(120) and -sc(60) < gy < H + sc(160)

        # floor layer: baked blood, then resting gibs / casings
        self.decal_layer.bake(w.decals, self.floor_layer.chunks)
        self.floor_layer.draw(surf, ox, oy)
        for g in w.gibs:
            if g.rest:
                gx, gy = ground(g.x, g.y)
                if on_screen(gx, gy):
                    sp = spr[g.sprite]
                    surf.blit(sp.get("spin", 0, g.frame), (gx - sp.ax, gy - sp.ay - sc(3)))
        self.last_o = (ox, oy)
        self.draw_trap_floor(surf, w, ground, on_screen)
        for wn in w.warnings:
            gx, gy = ground(wn[0], wn[1])
            if on_screen(gx, gy):
                k_ = 1 - wn[3] / wn[4]
                rx = int(wn[2] * HW * 1.414)
                rect = pygame.Rect(0, 0, rx * 2, rx)
                rect.center = (gx, gy)
                c = wn[5]
                # growing shadow of what's coming down
                shade = self._tint.get(("warnshadow", rx))
                if shade is None:
                    shade = self._tint[("warnshadow", rx)] = pygame.Surface((rx * 2, rx), pygame.SRCALPHA)
                    pygame.draw.ellipse(shade, (0, 0, 0, 255), shade.get_rect())
                sh_ = shade.copy()
                sh_.set_alpha(int(40 + 120 * k_))
                sr = rect.inflate(-rx * 2 * (1 - k_) * 0.7, -rx * (1 - k_) * 0.7)
                surf.blit(pygame.transform.scale(sh_, sr.size), sr.topleft)
                # bright outer ring + an inner ring closing in; flashes faster as impact nears
                blink = (int(self.time * (6 + 18 * k_)) % 2 == 0)
                ring_c = (255, 255, 255) if (k_ > 0.75 and blink) else c
                pygame.draw.ellipse(surf, ring_c, rect, max(2, sc(3)))
                inner = rect.inflate(-rx * 2 * (1 - k_), -rx * (1 - k_))
                if inner.width > 2:
                    pygame.draw.ellipse(surf, (min(255, c[0]), min(255, c[1]), min(255, c[2])), inner, max(1, sc(2)))
                self.add_glow(gx, gy, int(rx * 0.8), (c[0] // 6, c[1] // 6, c[2] // 6))
        for hz in w.hazards:
            gx, gy = ground(hz[0], hz[1])
            if on_screen(gx, gy):
                if hz[4] == "acidp" and len(hz) > 7 and hz[7] == "radiation":
                    self.draw_rad(gx, gy, hz)          # Irradiated spatter glows like fallout
                elif hz[4] in ("acid", "acidp"):
                    self.draw_pool(gx, gy, hz)
                elif hz[4] == "jet":
                    self.draw_jet_pool(gx, gy, hz)
                elif hz[4] == "rad":
                    self.draw_rad(gx, gy, hz)
                elif hz[4] == "gas":
                    self.draw_gas(gx, gy, hz)
                else:
                    f = min(1.0, hz[3])
                    big = 1.6 if hz[4] == "blaze" else 1.3
                    self.add_glow(gx, gy, int(hz[2] * HW * big), (int(140 * f), int(50 * f), int(8 * f)))

        n = self.trap_items(w, items, n, ground, on_screen)

        # portal
        ex, ey = L.exit
        gx, gy = ground(ex, ey)
        if on_screen(gx, gy):
            sp = spr["portal"]
            locked = bool(w.bosses)
            pimg = sp.get("idle", 0, 0 if locked else self.time * 10)
            if locked:
                pimg = self.tinted(pimg, (255, 70, 60))
            n += 1
            items.append((ex + ey, n, pimg, gx - sp.ax, gy - sp.ay))
            n += 1
            pc = (90, 20, 15) if locked else (30, 90, 120)
            items.append((ex + ey, n, None, lambda gx=gx, gy=gy, c=pc: self.add_glow(gx, gy - sc(14), sc(40), c), 0))

        for s in w.spawners:
            gx, gy = ground(s.x, s.y)
            if on_screen(gx, gy):
                sp = spr.get("st_" + getattr(s, "station", "")) or spr["spawner"]
                img = sp.get("idle", 0, s.t * 5)
                n += 1
                items.append((s.x + s.y, n, img, gx - sp.ax, gy - sp.ay))
                if s.flash > 0:
                    n += 1
                    items.append((s.x + s.y, n, sp.flash(img), gx - sp.ax, gy - sp.ay))

        for lt in w.loot:
            gx, gy = ground(lt.x, lt.y)
            if not on_screen(gx, gy):
                continue
            surf.blit(shadow(sc(10)), (gx - sc(10), gy - sc(5)))
            bob = math.sin(lt.t * 3) * sc(4) - lt.z * A.ZPIX
            key = lt.x + lt.y
            if lt.kind == "weapon":
                sp = spr["gun_" + WP.sprite_arch(lt.item.arch)]
                col, rar = lt.item.color, lt.item.rarity
                n += 1
                items.append((key, n, None, lambda gx=gx, gy=gy, c=col, r=rar: self.draw_pillar(gx, gy, c, r), 0))
                if rar == WP.VOID:
                    n += 1
                    items.append((key, n, None, lambda gx=gx, gy=gy: self.draw_void_aura(gx, gy - sc(30), sc(34)), 0))
                elif rar >= WP.DEMONIC:            # top-tier pickups glow hard
                    n += 1
                    items.append((key, n, None, lambda gx=gx, gy=gy, c=col: self.add_glow(gx, gy - sc(30), sc(70), (c[0] // 3, c[1] // 3, c[2] // 3)), 0))
                n += 1
                items.append((key, n, sp.get("idle", 0, lt.t * 8), gx - sp.ax, gy - sp.ay + bob))
            elif lt.kind == "support":
                sp = spr[lt.item.sprite]
                col, rar = lt.item.color, lt.item.rarity
                n += 1
                items.append((key, n, None, lambda gx=gx, gy=gy, c=col, r=rar: self.draw_pillar(gx, gy, c, r), 0))
                img = sp.get(sp.first_anim, int(lt.t * 2), lt.t * 8)
                n += 1
                items.append((key, n, img, gx - sp.ax, gy - sp.ay + bob - sc(26)))
            else:
                if lt.kind == "buff":                 # a screaming skull and crossbones in the power-up's colour
                    sp = spr.get("powerup_skull") or spr["power"]
                    col = lt.item.color
                    img = self.tinted(sp.get("idle", 0, lt.t * 8), col)       # 16 frames: a full turn every 2 s
                    gcol = (col[0] // 2, col[1] // 2, col[2] // 2)
                    n += 1
                    items.append((key, n, None, lambda gx=gx, gy=gy + bob, c=gcol, ph=lt.t:
                                  self.add_glow(gx, gy - sc(20), int(sc(30) + sc(6) * math.sin(ph * 4)), c), 0))
                else:                                 # health: a glowing green specimen vial with a red cross
                    sp = spr.get("health_vial") or spr["health"]
                    col = (90, 255, 110)
                    img = sp.get("idle", 0, lt.t * 8)
                    n += 1
                    items.append((key, n, None, lambda gx=gx, gy=gy + bob, ph=lt.t:
                                  self.add_glow(gx, gy - sc(20), int(sc(30) + sc(6) * math.sin(ph * 3)), (25, 95, 35)), 0))
                n += 1
                items.append((key, n, img, gx - sp.ax, gy - sp.ay + bob))
                gc = (col[0] // 3, col[1] // 3, col[2] // 3)
                n += 1
                items.append((key, n, None, lambda gx=gx, gy=gy + bob, c=gc: self.add_glow(gx, gy - sc(12), sc(24), c), 0))

        for b in w.bosses:
            gx, gy = ground(b.x, b.y)
            if not on_screen(gx, gy):
                continue
            rx = int(b.r * 50 * S)
            surf.blit(shadow(rx), (gx - rx, gy - rx // 2))
            sp = spr.get("boss_" + b.kind)
            if sp:
                img = sp.get("walk", b.dir, b.frame)
                n += 1
                items.append((b.x + b.y, n, img, gx - sp.ax, gy - sp.ay))
                if b.flash > 0 or (b.telegraph > 0 and int(self.time * 16) % 2):
                    n += 1
                    items.append((b.x + b.y, n, sp.flash(img), gx - sp.ax, gy - sp.ay))
            if b.eels:
                n += 1
                items.append((b.x + b.y + 0.4, n, None, lambda b=b, ox=ox, oy=oy: self.draw_eels(b, ox, oy), 0))
        for sm in getattr(w, "smites", []):
            gx, gy = ground(sm[0], sm[1])
            if on_screen(gx, gy):
                n += 1
                items.append((sm[0] + sm[1] + 0.35, n, None, lambda sm=sm, gx=gx, gy=gy: self.draw_smite(sm, gx, gy), 0))
        for v in getattr(w, "voids", []):
            gx, gy = ground(v["x"], v["y"])
            if on_screen(gx, gy):
                n += 1
                items.append((v["x"] + v["y"] + 0.3, n, None, lambda v=v, gx=gx, gy=gy: self.draw_void(v, gx, gy), 0))
        for e in w.enemies:
            gx, gy = ground(e.x, e.y)
            if not on_screen(gx, gy):
                continue
            bdis = (e.bdef or {}).get("disguise") if e.state == "dormant" else None
            if bdis:      # chest mimic sits there looking like loot
                dsp = spr[bdis]
                n += 1
                items.append((e.x + e.y, n, dsp.get("idle", 0, int(e.phase * 10)), gx - dsp.ax, gy - dsp.ay))
                continue
            if (e.state == "dormant" and e.kind != "mimic") or getattr(e, "submerged", False):
                continue
            if e.eels:
                n += 1
                items.append((e.x + e.y + 0.3, n, None, lambda e=e, ox=ox, oy=oy: self.draw_eels(e, ox, oy), 0))
            rx = int(e.r * 44 * S) if e.kind != "drone" else sc(12)
            surf.blit(shadow(rx), (gx - rx, gy - rx // 2))
            sp = spr[e.kind]
            img = sp.get("dormant" if e.state == "dormant" else "walk", e.dir, e.frame)
            if e.weapon is not None and e.alive:      # Pink Melter holds its actual gun model
                gsp = spr.get("gun_" + WP.sprite_arch(e.weapon.arch))
                if gsp:
                    a_ = e.dir * math.tau / 8
                    reach_, hz_ = (e.bdef or {}).get("grip", (0.35, 0.7))
                    ga, gb = to_screen(e.x + math.cos(a_) * reach_, e.y + math.sin(a_) * reach_, hz_)
                    gimg = gsp.get("idle", 0, e.dir)
                    n += 1
                    items.append((e.x + e.y + 0.02, n, gimg, ga + ox - gsp.ax, gb + oy - gsp.ay))
            if getattr(e, "frozen", 0) > 0:
                img = self.tinted(img, (150, 210, 255))
            elif getattr(e, "chill", 0) > 0.35:
                img = self.tinted(img, (190, 220, 255))
            n += 1
            items.append((e.x + e.y, n, img, gx - sp.ax, gy - sp.ay))
            if e.flash > 0:
                n += 1
                items.append((e.x + e.y, n, sp.flash(img), gx - sp.ax, gy - sp.ay))

        for pl in w.players:
            if getattr(pl, "ghost", False):          # the title camera's stand-in
                continue
            plx, ply = ground(pl.x, pl.y)
            plkey = pl.x + pl.y
            if not pl.alive:      # downed: bones to stand on, with a revive ring
                if len(w.players) > 1:
                    gsp = spr["gib_skull" if pl.char == "skelebot" else ("gib_gear" if pl.char == "canbot" else "gib_meat")]
                    n += 1
                    items.append((plkey, n, gsp.get("spin", 0, 0), plx - gsp.ax, ply - gsp.ay))
                    n += 1
                    items.append((plkey + 0.01, n, None, lambda pl=pl, x_=plx, y_=ply: self.draw_revive(pl, x_, y_), 0))
                continue
            surf.blit(shadow(sc(14)), (plx - sc(14), ply - sc(7)))
            blink = pl.invuln > 0 and int(self.time * 24) % 2 == 0
            if not blink:
                C = CH.CHARS[pl.char]
                legs, torso = spr[C["legs"]], spr[C["torso"] + WP.sprite_arch(pl.weapon.arch)]
                stride = C["stride"]
                if pl.moving:
                    limg = legs.get("walk", pl.legs_dir, pl.walk / stride * 8)
                    bob = -abs(math.sin(pl.walk / stride * math.tau)) * sc(2)
                else:
                    limg = legs.get("idle", pl.legs_dir, 0)
                    bob = 0
                timg = torso.get("idle", dir_index(pl.aim[0], pl.aim[1], 16))
                if pl.idx % 4:
                    limg, timg = self.player_colors(limg, pl.idx), self.player_colors(timg, pl.idx)
                if "chill" in pl.status:
                    timg = self.tinted(timg, (160, 210, 255))
                    limg = self.tinted(limg, (160, 210, 255))
                elif "confuse" in pl.status:
                    timg = self.tinted(timg, (255, 150, 220))
                elif "burn" in pl.status:
                    timg = self.tinted(timg, (255, 170, 110))
                    limg = self.tinted(limg, (255, 170, 110))
                elif "poison" in pl.status:
                    timg = self.tinted(timg, (175, 240, 120))
                    limg = self.tinted(limg, (175, 240, 120))
                n += 1
                items.append((plkey, n, limg, plx - legs.ax, ply - legs.ay))
                n += 1
                items.append((plkey, n, timg, plx - torso.ax, ply - torso.ay + bob))
                if pl.flash > 0:
                    n += 1
                    items.append((plkey, n, torso.flash(timg), plx - torso.ax, ply - torso.ay + bob))
                rar_ = pl.weapon.rarity
                aura = {WP.SACRED: (140, 140, 130), WP.ELDRITCH: (30, 120, 30), WP.DEMONIC: (140, 28, 14)}.get(rar_)
                if rar_ == WP.CHAOS:
                    aura = tuple(c_ // 2 for c_ in pl.weapon.color)
                if rar_ == WP.VOID:               # dark sparkles twinkling about you, half behind, half in front
                    for front in (0, 1):
                        n += 1
                        items.append((plkey + (0.03 if front else -0.05), n, None,
                                      lambda x_=plx, y_=ply, f=front, sd=pl.idx: self.draw_void_sparkles(x_, y_ - sc(40), f, sd), 0))
                elif aura:
                    pk_ = 0.75 + 0.25 * math.sin(self.time * 3)
                    n += 1
                    items.append((plkey - 0.05, n, None, lambda x_=plx, y_=ply, c=aura, k=pk_:
                                  self.add_glow(x_, y_ - sc(40), int(sc(74) * k), c), 0))
                    if rnd.random() < 0.45:
                        w.add(Particle("fire" if pl.weapon.rarity == WP.DEMONIC else "glow", pl.x + rnd.uniform(-0.3, 0.3),
                                       pl.y + rnd.uniform(-0.3, 0.3), rnd.uniform(0.3, 1.3), 0, 0, rnd.uniform(0.6, 1.4), 0.6,
                                       {WP.ELDRITCH: (90, 255, 90), WP.SACRED: (255, 255, 235),
                                        WP.CHAOS: pl.weapon.color}.get(pl.weapon.rarity, (255, 70, 30)),
                                       8 if pl.weapon.rarity == WP.DEMONIC else 2))
                if len(w.players) > 1:   # who's who
                    n += 1
                    items.append((plkey + 0.02, n, None, lambda pl=pl, x_=plx, y_=ply: self.draw_tag(pl, x_, y_), 0))
            if pl.muzzle > 0:
                ax, ay = pl.aim
                mf, mz = WP.MUZZLE[pl.weapon.arch]
                sd = WP.SHOULDER.get(pl.weapon.arch, 0.0)
                mx, my = ground(pl.x + ax * mf + ay * sd, pl.y + ay * mf - ax * sd, mz)
                mc = pl.muzzle_color
                n += 1
                items.append((plkey + 0.01, n, None, lambda mx=mx, my=my, c=mc: self.add_glow(mx, my, sc(24), c), 0))

        n = self.support_items(w, items, n, ground, on_screen)

        # flying gibs
        for g in w.gibs:
            if g.rest:
                continue
            gx, gy = ground(g.x, g.y)
            if not on_screen(gx, gy):
                continue
            surf.blit(shadow(sc(6)), (gx - sc(6), gy - sc(3)))
            sp = spr[g.sprite]
            hx, hy = ground(g.x, g.y, g.z)
            n += 1
            items.append((g.x + g.y, n, sp.get("spin", 0, g.frame), hx - sp.ax, hy - sp.ay))

        for b in w.projs:
            hx, hy = ground(b.x, b.y, b.z)
            if not on_screen(hx, hy):
                continue
            if b.kind in ("grenade", "acid"):
                gx, gy = ground(b.x, b.y)
                surf.blit(shadow(sc(6)), (gx - sc(6), gy - sc(3)))
            n += 1
            items.append((b.x + b.y, n, None, lambda b=b, ox=ox, oy=oy: self.draw_proj(b, ox, oy), 0))

        for q in w.particles:
            if q.kind == "ring":
                gx, gy = ground(q.x, q.y)
                if on_screen(gx, gy):
                    n += 1
                    items.append((q.x + q.y - 0.8, n, None, lambda gx=gx, gy=gy, q=q: self.draw_ring(gx, gy, q), 0))
                continue
            qx, qy = ground(q.x, q.y, q.z)
            if not on_screen(qx, qy):
                continue
            n += 1
            key = q.x + q.y + (0.6 if q.kind in ("smoke", "fire") else 0)
            items.append((key, n, None, lambda qx=qx, qy=qy, q=q, ox=ox, oy=oy: self.draw_particle(qx, qy, q, ox, oy), 0))

        items.sort(key=lambda t: (t[0], t[1]))
        for key, _, img, x, y in items:
            if img is None:
                x()
            else:
                surf.blit(img, (round(x), round(y)))
        for bm in w.beams:
            self.draw_beam(bm, ox, oy)
        for a_ in w.arcs:
            self.draw_arc(a_, ox, oy)
        for x_, y_, z_, txt, col, life in w.popups:
            a, b = to_screen(x_, y_, z_)
            f_ = self.small if txt in ("WEAK", "RESIST") else self.font
            img = f_.render(txt, True, col)
            img.set_alpha(int(255 * min(1.0, life / 0.4)))
            sh = f_.render(txt, True, (0, 0, 0))
            sh.set_alpha(img.get_alpha())
            surf.blit(sh, (a + ox - img.get_width() / 2 + 2, b + oy + 2))
            surf.blit(img, (a + ox - img.get_width() / 2, b + oy))

        if self.ambient:
            last = getattr(self, "_last_cam", tuple(self.cam))
            self.ambient.update_draw(surf, 1 / 60, self.cam[0] - last[0], self.cam[1] - last[1], self.time, self.add_glow)
            self._last_cam = tuple(self.cam)
        surf.blit(self.vig_biome, (0, 0), special_flags=pygame.BLEND_MULT)
        if w.static > 0.02:
            st = self.static_frames[int(self.time * 30) % len(self.static_frames)]
            a_ = int(min(1.0, w.static) * 32)
            if perf.transp == "transparent":
                st.set_alpha(a_)
                surf.blit(st, (0, 0))
            else:                                       # TV static as speckles of noise instead of a faint wash
                fi = int(self.time * 30) % len(self.static_frames)
                key = ("static", fi, a_ // 4, perf.dither_phase())
                tile = self._tint.get(key)
                if tile is None:
                    crop = pygame.Surface((64, 64), pygame.SRCALPHA)
                    crop.blit(st.subsurface((0, 0, min(64, st.get_width()), min(64, st.get_height()))), (0, 0))
                    crop.fill((255, 255, 255, a_), special_flags=pygame.BLEND_RGBA_MULT)
                    tile = self._tint[key] = A.dithered(crop, 255, perf.dither_phase())
                self.tile_over(surf, tile)
        if w.hurt_flash > 0:
            self.overlay(surf, int(w.hurt_flash * 300), (160, 0, 0))
        if getattr(w, "flash_white", 0) > 0:
            self.overlay(surf, int(min(1.0, w.flash_white * 2) * 230), (235, 255, 210))

    def add_glow(self, x, y, r, col):
        mode = perf.transp
        if mode == "opaque":
            return                                      # no see-through light at all on OPAQUE
        if perf.dithering():                            # a few sizes and colours, so the patterns cache
            r = max(2, int(r) // 2 * 2)
            col = tuple(min(255, (c // 12) * 12) for c in col)
        g = glow(r, col)
        self.blit_light(self.screen, g, (x - r, y - r), key=("g", r, col))

    def blit_light(self, s, img, pos, key=None):
        """Draw additive light (glows, beams, columns of light, flames) as GRAPHICS > TRANSPARENCY says:
        blended, a dithered pattern, or solid. key: a name for img if it's reused (so its pattern is cached)."""
        mode = perf.transp
        if mode == "transparent":
            s.blit(img, pos, special_flags=pygame.BLEND_ADD)
            return
        cache = self._light_cache
        ph = perf.dither_phase()
        ck = (key, mode, ph, img.get_size()) if key is not None else None
        out = cache.get(ck) if ck else None
        if out is None:
            out = A.light_dithered(img, ph) if perf.dithering() else A.light_solid(img)
            if ck:
                if len(cache) > 1500:
                    cache.clear()
                cache[ck] = out
        if perf.dithering():
            s.blit(out, pos, special_flags=pygame.BLEND_ADD)
        else:
            s.blit(out, pos)

    def draw_void_aura(self, x, y, r):
        """Void tier: a hole of black ringed in white."""
        r = max(4, r)
        hole = pygame.Surface((r * 2 + 6, r * 2 + 6), pygame.SRCALPHA)
        for k in range(4):                 # soft black falloff toward the rim
            pygame.draw.circle(hole, (0, 0, 0, 70 + k * 45), (r + 3, r + 3), int(r * (1 - k * 0.18)))
        pygame.draw.circle(hole, (255, 255, 255, 230), (r + 3, r + 3), r, max(1, sc(2)))
        self.screen.blit(hole, (x - r - 3, y - r - 3))

    VOID_SPARKS = 10            # dark sparkles around a player holding a Void gun

    def void_spark(self, size, alpha):
        """A four-pointed dark star with a faint grey outline (cached by size and alpha step)."""
        key = ("vspark", size, alpha)
        img = self._tint.get(key)
        if img is None:
            d = size * 2 + 4
            img = pygame.Surface((d, d), pygame.SRCALPHA)
            c = d / 2
            w_ = max(1.0, size * 0.28)
            pts = [(c, c - size), (c + w_, c - w_), (c + size, c), (c + w_, c + w_),
                   (c, c + size), (c - w_, c + w_), (c - size, c), (c - w_, c - w_)]
            pygame.draw.polygon(img, (8, 8, 12, int(235 * alpha / 4)), pts)
            pygame.draw.polygon(img, (150, 150, 160, int(150 * alpha / 4)), pts, 1)
            self._tint[key] = img
        return img

    def draw_void_sparkles(self, x, y, front, seed=0):
        """Void tier, worn: dark sparkles that wink in and out around the body (no particles, so free on the net)."""
        t = self.time
        rx, ry = sc(30), sc(42)
        for i in range(front, self.VOID_SPARKS, 2):
            h = ((i * 2654435761 + seed * 40503) % 1000) / 1000.0
            period = 0.9 + 0.6 * h
            u = t / period + h
            cyc, k = int(u), u - int(u)
            r_ = random.Random(i * 7919 + cyc * 104729 + seed)
            a = r_.random() * math.tau
            d = 0.35 + 0.65 * math.sqrt(r_.random())
            px = x + math.cos(a) * rx * d
            py = y + math.sin(a) * ry * d - k * sc(10)          # drifts up a little while it shines
            life = math.sin(math.pi * k)
            size = max(2, int(round(sc(3) + sc(4) * life * (0.6 + 0.4 * r_.random()))))
            alpha = max(1, int(round(life * 4)))
            img = self.void_spark(size, alpha)
            self.screen.blit(img, (px - img.get_width() / 2, py - img.get_height() / 2))

    def draw_smite(self, sm, gx, gy):
        """Smiting: a column of light or hellfire dropping onto the target, or a forked bolt out of the sky."""
        s = self.screen
        x_, y_, kind, life, mx, seed = sm
        t = 1 - life / mx                       # 0 -> 1 over its life
        k = min(1.0, t / 0.12) * (1 - max(0.0, (t - 0.35) / 0.65))     # slams in, then fades
        top = gy - sc(320)
        if kind == "lightning":
            rng = random.Random(seed * 1000 + int(t * 14))
            pts, x0 = [], gx + rng.uniform(-sc(40), sc(40))
            for j in range(10):
                u = j / 9
                jit = 0 if j in (0, 9) else rng.uniform(-sc(16), sc(16))
                pts.append((x0 + (gx - x0) * u + jit, top + (gy - top) * u))
            pygame.draw.lines(s, (int(120 * k), int(140 * k), int(255 * k)), False, pts, max(2, int(sc(7) * k)))
            pygame.draw.lines(s, (255, 255, 255), False, pts, max(1, int(sc(2.5) * k)))
            self.add_glow(gx, gy, int(sc(60) * k) + 2, (int(90 * k), int(100 * k), int(150 * k)))
            return
        hell = kind == "hellfire"
        wdt = max(2, int(sc(26) * (0.5 + 0.5 * k)))
        h = gy - top
        outer = (int(160 * k), int(50 * k), int(10 * k)) if hell else (int(120 * k), int(120 * k), int(105 * k))
        inner = (int(255 * k), int(170 * k), int(60 * k)) if hell else (int(255 * k), int(255 * k), int(240 * k))
        col_s = pygame.Surface((wdt * 2, h))
        col_s.fill(outer)
        self.blit_light(s, col_s, (gx - wdt, top))
        core = pygame.Surface((max(1, wdt // 2), h))
        core.fill(inner)
        self.blit_light(s, core, (gx - wdt // 4, top))
        if hell:                                # flames boil up the column
            for j in range(6):
                fy = gy - ((t * 2.5 + j / 6) % 1.0) * h
                sz = max(4, int(sc(34) * k))
                img = self.flame_puff((int(seed * 10) + j) % len(self.puffs), min(len(FLAME_RAMP) - 1, 1 + j // 2), sz)
                self.blit_light(s, img, (gx - sz / 2, fy - sz / 2), key=("i", id(img)))
        er = pygame.Rect(0, 0, int(wdt * 3.2), int(wdt * 1.4))
        er.center = (gx, gy)
        pygame.draw.ellipse(s, inner, er, max(1, sc(2)))
        self.add_glow(gx, gy, int(sc(70) * k) + 2, outer)

    def draw_void(self, v, gx, gy):
        """A Void black hole: a growing black sphere, white rim, crowned in fractal white fire - then it snaps shut."""
        s = self.screen
        t, g, c = v["t"], v["grow"], v["collapse"]
        if t < g:
            size = 0.18 + 0.55 * (t / g) ** 0.7
        else:
            q = min(1.0, (t - g) / c)
            size = 0.73 * (1 - q) ** 2 + 0.03
        R = max(3, int(size * sc(44) * v.get("scale", 1.0)))
        cx, cy = gx, gy - sc(30) * v.get("scale", 1.0) ** 0.5
        rng = random.Random(int(self.time * 24) * 7919 + int(v["seed"] * 1e6))

        def branch(x, y, a, ln, depth):
            ex, ey = x + math.cos(a) * ln, y + math.sin(a) * ln * 0.8
            shade = 255 - (3 - depth) * 40
            pygame.draw.line(s, (shade, shade, shade), (int(x), int(y)), (int(ex), int(ey)), max(1, depth))
            if depth > 1:
                for sgn in (-1, 1):
                    branch(ex, ey, a + sgn * rng.uniform(0.35, 0.8), ln * rng.uniform(0.5, 0.7), depth - 1)
        n = 16
        for i in range(n):                  # fractal white fire licking off the rim
            a = i / n * math.tau + rng.uniform(-0.15, 0.15)
            x0, y0 = cx + math.cos(a) * R, cy + math.sin(a) * R * 0.8
            branch(x0, y0, a + rng.uniform(-0.35, 0.35), R * rng.uniform(0.35, 0.75), 3)
        halo = pygame.Surface((R * 4, R * 4), pygame.SRCALPHA)
        pygame.draw.circle(halo, (0, 0, 0, 90), (R * 2, R * 2), int(R * 1.6))
        s.blit(halo, (cx - R * 2, cy - R * 2))
        pygame.draw.circle(s, (0, 0, 0), (cx, cy), R)
        pygame.draw.circle(s, (255, 255, 255), (cx, cy), R, max(1, sc(2)))
        self.add_glow(cx, cy, R * 2, (40, 40, 50))

    def tinted(self, img, col):
        key = (id(img), col)
        t = self._tint.get(key)
        if t is None:
            t = img.copy()
            t.fill((80, 80, 80, 0), special_flags=pygame.BLEND_RGBA_ADD)
            t.fill((*col, 255), special_flags=pygame.BLEND_RGBA_MULT)
            self._tint[key] = t
        return t

    def draw_pillar(self, gx, gy, col, rarity):
        key = (col, rarity)
        img = self._pillar.get(key)
        if img is None:
            h = sc(60 + 30 * min(rarity, 6))
            wdt = sc(14)
            img = pygame.Surface((wdt, h))
            for yy in range(h):
                k = (yy / h) ** 1.8 * min(1.0, 0.35 + 0.12 * rarity)
                for xx in range(wdt):
                    e = 1 - abs(xx - wdt / 2) / (wdt / 2)
                    img.set_at((xx, yy), (int(col[0] * k * e), int(col[1] * k * e), int(col[2] * k * e)))
            self._pillar[key] = img
        pulse = 0.85 + 0.15 * math.sin(self.time * 4)
        self.blit_light(self.screen, img, (gx - img.get_width() / 2, gy - img.get_height() + sc(4)), key=("i", id(img)))
        self.add_glow(gx, gy, int(sc(22) * pulse), (col[0] // 4, col[1] // 4, col[2] // 4))

    def draw_jet_pool(self, gx, gy, hz):
        col = {"napalm": (255, 110, 30), "cryo": (160, 220, 255), "rad": (170, 255, 60)}[hz[7]]
        k = min(1.0, hz[3] / hz[6] * 2)
        rx = max(2, int(hz[2] * HW * 1.3))
        a = int(14 * k)
        key = ("jetpool", hz[7], rx, a)
        img = self._pool.get(key)
        if img is None:
            img = pygame.Surface((rx * 2, rx), pygame.SRCALPHA)
            pygame.draw.ellipse(img, (*[v // 2 for v in col], 12 * a), img.get_rect())
            pygame.draw.ellipse(img, (*col, 10 * a), img.get_rect().inflate(-rx * 0.6, -rx * 0.3))
            self._pool[key] = img
        self.screen.blit(img, (gx - rx, gy - rx // 2))
        self.add_glow(gx, gy, int(rx * 0.9), tuple(int(v * 0.25 * k) for v in col))

    def draw_pool(self, gx, gy, hz):
        a = int(min(1.0, hz[3]) * 8)
        rx = int(hz[2] * HW)
        key = (rx, a)
        img = self._pool.get(key)
        if img is None:
            img = pygame.Surface((rx * 2, rx), pygame.SRCALPHA)
            pygame.draw.ellipse(img, (60, 190, 30, 18 * a), img.get_rect())
            pygame.draw.ellipse(img, (140, 255, 80, 14 * a), img.get_rect().inflate(-rx * 0.5, -rx * 0.25))
            self._pool[key] = img
        self.screen.blit(img, (gx - rx, gy - rx // 2))
        self.add_glow(gx, gy, int(rx * 0.8), (20, 60, 10))

    def flame_puff(self, shape, step, size, ramp=None):
        ramp = ramp or FLAME_RAMP
        size = max(4, (size // 4) * 4)
        key = (shape, step, size, id(ramp))
        img = self._flame.get(key)
        if img is None:
            img = pygame.transform.smoothscale(self.puffs[shape], (size, size))
            c = ramp[step]
            img.fill(c, special_flags=pygame.BLEND_MULT)
            self._flame[key] = img
        return img

    def draw_rad(self, gx, gy, hz):
        f = min(1.0, hz[3] / 2.0)
        pulse = 0.8 + 0.2 * math.sin(self.time * 4 + hz[0])
        rx = int(hz[2] * HW)
        key = ("rad", rx, int(f * 6))
        img = self._pool.get(key)
        if img is None:
            img = pygame.Surface((rx * 2, rx), pygame.SRCALPHA)
            a = int(14 * int(f * 6))
            pygame.draw.ellipse(img, (90, 200, 40, a), img.get_rect())
            pygame.draw.ellipse(img, (170, 255, 90, a // 2 + 10), img.get_rect(), max(2, sc(3)))
            self._pool[key] = img
        self.screen.blit(img, (gx - rx, gy - rx // 2))
        self.add_glow(gx, gy, int(rx * 0.9), (int(30 * f * pulse), int(70 * f * pulse), int(10 * f * pulse)))

    def draw_gas(self, gx, gy, hz):
        f = min(1.0, hz[3] / hz[6] * 1.5)
        r = max(3, int(hz[2] * HW * 1.1))
        for k in range(3):
            a = self.time * 0.6 + k * 2.1 + hz[0]
            ox_, oy_ = math.cos(a) * r * 0.3, math.sin(a) * r * 0.15
            img = smoke_surf(r, int(120 * f), (150, 185, 40))
            self.screen.blit(img, (gx + ox_ - r, gy + oy_ - r * 0.8))
        self.add_glow(gx, gy, r, (int(25 * f), int(35 * f), 0))

    # ------------------------------------------------------------ environmental traps
    def draw_trap_floor(self, surf, w, ground, on_screen):
        """Flat trap parts: liquid pools, saw tracks, vent grates, tentacle holes, laser beams."""
        t = self.time
        for tr in w.traps:
            m = tr.mech
            if m == "pool":
                col, hi = tr.col, tr.hi
                dark = tuple(c // 2 for c in col)
                for (cx, cy) in tr.cells:
                    p0 = ground(cx, cy)
                    if not on_screen(*p0):
                        continue
                    pts = [p0, ground(cx + 1, cy), ground(cx + 1, cy + 1), ground(cx, cy + 1)]
                    pygame.draw.polygon(surf, col, pts)
                    h = ((cx * 7919) ^ (cy * 104729)) % 97 / 97.0
                    k = 0.3 + 0.25 * math.sin(t * (1.5 + h) + h * 9)
                    mid = tuple(int(a + (b - a) * k) for a, b in zip(col, hi))
                    inset = [ground(cx + 0.5 + (px - 0.5) * 0.7, cy + 0.5 + (py - 0.5) * 0.7) for px, py in ((0, 0), (1, 0), (1, 1), (0, 1))]
                    pygame.draw.polygon(surf, mid, inset)
                    for e in range(4):        # pool rim against dry floor
                        nx, ny = ((cx, cy - 1), (cx + 1, cy), (cx, cy + 1), (cx - 1, cy))[e]
                        if (nx, ny) not in tr.cells:
                            pygame.draw.line(surf, dark, pts[e], pts[(e + 1) % 4], max(2, sc(3)))
                    ph = (t * 0.7 + h * 5) % 1.0
                    if ph < 0.35:
                        bx, by = ground(cx + 0.2 + h * 0.6, cy + 0.7 - h * 0.4)
                        pygame.draw.circle(surf, hi, (bx, by), max(1, int(sc(5) * ph / 0.35)), max(1, sc(1)))
                    if tr.style == "lava" and (cx + cy) % 2 == 0:
                        gx, gy = ground(cx + 0.5, cy + 0.5)
                        self.add_glow(gx, gy, sc(40), (70, 25, 4))
            elif m == "saw":
                a_, b_ = ground(*tr.a), ground(*tr.b)
                if on_screen(*a_) or on_screen(*b_):
                    pygame.draw.line(surf, (12, 10, 12), a_, b_, max(3, sc(8)))
                    pygame.draw.line(surf, (70, 64, 58), a_, b_, max(1, sc(2)))
            elif m == "vent":
                gx, gy = ground(tr.x, tr.y)
                if on_screen(gx, gy):
                    sp = self.spr[tr.sprite]
                    img = sp.get("idle", 0)
                    if tr.style == "geyser":
                        img = self.tinted(img, (160, 150, 100))
                    surf.blit(img, (gx - sp.ax, gy - sp.ay))
                    st = tr.state()
                    if tr.style == "fire" and st != "idle":
                        self.add_glow(gx, gy, sc(70 if st == "blast" else 30), (140, 55, 10) if st == "blast" else (60, 22, 4))
            elif m == "tentacle":
                gx, gy = ground(tr.x, tr.y)
                if on_screen(gx, gy):
                    sp = self.spr["trap_hole"]
                    img = sp.get("idle", 0)
                    if tr.hole_tint:
                        img = self.tinted(img, tr.hole_tint)
                    surf.blit(img, (gx - sp.ax, gy - sp.ay))
                    if tr.state == "windup" and tr.target is not None and int(t * 12) % 2:   # telegraph the slam lane
                        ex, ey = tr.reach()
                        pygame.draw.line(surf, (200, 40, 40), (gx, gy), ground(ex, ey), max(1, sc(3)))
            elif m == "laser":
                st = tr.state()
                (ax, ay), (bx, by) = tr.a, tr.b
                a_, b_ = ground(ax, ay, 0.5), ground(bx, by, 0.5)
                if not (on_screen(*a_) or on_screen(*b_)):
                    continue
                for (px, py) in ((ax, ay), (bx, by)):
                    pygame.draw.line(surf, (30, 30, 36), ground(px, py, 0.15), ground(px, py, 0.75), max(3, sc(9)))
                    pygame.draw.circle(surf, (255, 60, 50) if st != "off" else (90, 20, 20), ground(px, py, 0.5), max(2, sc(4)))
                if st == "on":
                    for wd, c in ((sc(9), (90, 10, 10)), (sc(5), (220, 30, 30)), (sc(2), (255, 200, 190))):
                        pygame.draw.line(surf, c, a_, b_, max(1, wd))
                    for k in range(3):
                        u = (k + 0.5) / 3
                        self.add_glow(a_[0] + (b_[0] - a_[0]) * u, a_[1] + (b_[1] - a_[1]) * u, sc(30), (70, 8, 8))
                elif st == "warn" and int(t * 16) % 2:
                    pygame.draw.line(surf, (160, 30, 30), a_, b_, 1)

    def trap_items(self, w, items, n, ground, on_screen):
        """Upright trap parts go into the depth-sorted draw list."""
        import traps as TR
        spr = self.spr
        t = self.time
        for tr in w.traps:
            m = tr.mech
            if m in ("pool", "vent", "laser", "wind"):
                continue
            if m == "strike":
                n += 1
                items.append((1e9, n, None, lambda tr=tr: self.draw_strikes(tr, ground), 0))
                continue
            gx, gy = ground(tr.x, tr.y)
            if not on_screen(gx, gy):
                continue
            key = tr.x + tr.y
            img = None
            sp = spr[tr.sprite] if tr.sprite and m != "tentacle" else None
            if m == "spikes":
                img = sp.get("rise", 0, tr.frame(t))
            elif m == "saw":
                img = sp.get("spin", tr.axis, t * 24)
            elif m in ("reactor", "tesla", "thorns"):
                img = sp.get("idle", 0)
                if m == "reactor" and tr.fuse >= 0 and int(t * 10) % 2:
                    img = self.tinted(img, (255, 120, 100))
                if m == "thorns" and int(tr.x * 13 + tr.y * 7) % 2:
                    img = self.flipped(img)
            elif m == "turret":
                img = sp.get("rise", dir_index(tr.aim[0], tr.aim[1], 16), tr.frame())
            elif m == "maw":
                img = sp.get("bite", 0, tr.frame())
            elif m == "hands":
                img = sp.get("grab", 0, tr.frame())
            elif m == "pendulum":
                img = sp.get("swing", tr.axis, tr.frame())
            if img is not None:
                tint = TR.TINT.get(tr.style)
                if tint and m in ("spikes", "saw", "turret", "pendulum"):
                    img = self.tinted(img, tint)
                n += 1
                items.append((key, n, img, gx - sp.ax, gy - sp.ay))
                if tr.flash > 0:
                    n += 1
                    items.append((key, n, sp.flash(img), gx - sp.ax, gy - sp.ay))
            if m == "tentacle":
                n += 1
                items.append((key + 0.05, n, None, lambda tr=tr: self.draw_tentacle(tr, ground), 0))
            elif m == "tesla":
                n += 1
                items.append((key + 0.05, n, None, lambda tr=tr, ch=tr.charge(): self.draw_tesla(tr, ch, ground), 0))
            elif m == "reactor":
                col = (60, 110, 10) if tr.style == "chem" else (20, 110, 40)
                if tr.fuse >= 0:
                    col = (160, 40, 20) if int(t * 10) % 2 else (90, 120, 20)
                n += 1
                items.append((key + 0.05, n, None, lambda g=ground(tr.x, tr.y, 0.5), c=col: self.add_glow(g[0], g[1], sc(46), c), 0))
        return n

    def flipped(self, img):
        key = ("flip", id(img))
        out = self._tint.get(key)
        if out is None:
            out = self._tint[key] = pygame.transform.flip(img, True, False)
        return out

    def draw_tentacle(self, tr, ground):
        pts = tr.points(self.time)
        if not pts:
            return
        s = self.screen
        n = len(pts)
        flash = tr.flash > 0
        for i, (x, y, z) in enumerate(pts):
            u = i / (n - 1)
            r = max(2, int(sc(13) * (1 - u * 0.75) * (0.6 + 0.4 * tr.k)))
            c = (255, 255, 255) if flash else tuple(int(a + (b - a) * u) for a, b in zip(tr.col, tr.tip))
            gx, gy = ground(x, y, z)
            pygame.draw.circle(s, (20, 10, 12), (gx, gy), r + max(1, sc(2)))
            pygame.draw.circle(s, c, (gx, gy), r)
            pygame.draw.circle(s, tuple(min(255, int(v * 1.25)) for v in c), (gx - r // 3, gy - r // 3), max(1, r // 3))
            if i % 2 and r > sc(4):
                pygame.draw.circle(s, (240, 200, 190), (gx + r // 2, gy + r // 3), max(1, r // 4))

    def draw_tesla(self, tr, ch, ground):
        gx, gy = ground(tr.x, tr.y, 1.05)
        if ch > 0:
            self.add_glow(gx, gy, int(sc(20) + sc(50) * ch), (int(60 * ch), int(90 * ch), int(140 * ch)))
        for (x2, y2, life) in tr.arcs:
            ex, ey = ground(x2, y2, 0.6)
            for wd, c in ((sc(5), (60, 90, 200)), (sc(2), (220, 235, 255))):
                pts = [(gx, gy)]
                for k in range(1, 8):
                    u = k / 8
                    pts.append((gx + (ex - gx) * u + rnd.uniform(-1, 1) * sc(14), gy + (ey - gy) * u + rnd.uniform(-1, 1) * sc(14)))
                pts.append((ex, ey))
                pygame.draw.lines(self.screen, c, False, pts, max(1, wd))
            self.add_glow(ex, ey, sc(30), (40, 60, 120))

    def draw_strikes(self, tr, ground):
        s = self.screen
        for (x, y, h) in tr.falling():
            gx, gy = ground(x, y, h * 9)
            if tr.style == "icicle":
                pts = [(gx, gy + sc(26)), (gx - sc(7), gy - sc(14)), (gx, gy - sc(22)), (gx + sc(7), gy - sc(14))]
                pygame.draw.polygon(s, (205, 235, 255), pts)
                pygame.draw.polygon(s, (90, 130, 170), pts, max(1, sc(2)))
            elif tr.style == "meteor":
                self.add_glow(gx, gy, sc(40), (160, 70, 15))
                pygame.draw.circle(s, (255, 190, 80), (gx, gy), sc(9))
                pygame.draw.line(s, (255, 120, 40), (gx, gy), (gx + sc(30), gy - sc(60)), max(2, sc(6)))
        for (x, y, life) in tr.bolts:
            gx, gy = ground(x, y)
            pts = [(gx + rnd.uniform(-1, 1) * sc(30), gy - sc(900))]
            for k in range(1, 10):
                pts.append((gx + rnd.uniform(-1, 1) * sc(26) * (1 - k / 10), gy - sc(900) * (1 - k / 10)))
            pts.append((gx, gy))
            for wd, c in ((sc(10), (80, 70, 160)), (sc(4), (230, 225, 255))):
                pygame.draw.lines(s, c, False, pts, max(1, wd))
            self.add_glow(gx, gy, sc(90), (90, 80, 140))

    PLAYER_COLORS = ((255, 90, 70), (70, 230, 230), (255, 210, 70), (180, 120, 255))
    PALETTE = {1: (0.15, 0.85, 0.95), 2: (0.95, 0.8, 0.15), 3: (0.6, 0.35, 1.0)}    # red armour -> teal / gold / violet

    def player_colors(self, img, idx):
        """Players 2-4: the red armour (and red glows) palette-swapped to their colour."""
        key = (id(img), idx)
        kr, kg, kb = self.PALETTE[idx % 4]
        out = self._p2.get(key)
        if out is None:
            import numpy as np
            out = img.copy()
            rgb = pygame.surfarray.pixels3d(out)
            r = rgb[:, :, 0].astype(np.int32)
            g = rgb[:, :, 1].astype(np.int32)
            b = rgb[:, :, 2].astype(np.int32)
            m = (r > g * 1.5) & (r > b * 1.5) & (r > 50)
            rgb[:, :, 0][m] = np.minimum(255, r[m] * kr).astype(np.uint8)
            rgb[:, :, 1][m] = np.minimum(255, r[m] * kg).astype(np.uint8)
            rgb[:, :, 2][m] = np.minimum(255, r[m] * kb).astype(np.uint8)
            del rgb
            self._p2[key] = out
        return out

    def draw_tag(self, pl, x, y):
        c = self.PLAYER_COLORS[pl.idx % 4]
        tip = (x, y - sc(84))
        pygame.draw.polygon(self.screen, c, [(tip[0] - sc(7), tip[1] - sc(10)), (tip[0] + sc(7), tip[1] - sc(10)), tip])
        lbl = self.small.render(self.pname(pl), True, c)
        self.screen.blit(lbl, (x - lbl.get_width() / 2, tip[1] - sc(28)))

    def draw_revive(self, pl, x, y):
        """A downed player: a beam of light in their colour, a big pulsing ring to stand in, a steady label."""
        s = self.screen
        c = self.PLAYER_COLORS[pl.idx % 4]
        pulse = 0.5 + 0.5 * math.sin(self.time * 5)
        # the beam: seen from across the room
        h_ = sc(300)
        bw = int(sc(12) + sc(6) * pulse)
        beam = pygame.Surface((bw * 2, h_))
        beam.fill((c[0] // 4, c[1] // 4, c[2] // 4))
        self.blit_light(s, beam, (x - bw, y - h_))
        core = pygame.Surface((max(2, bw // 2), h_))
        core.fill((c[0] // 2, c[1] // 2, c[2] // 2))
        self.blit_light(s, core, (x - bw // 4, y - h_))
        self.add_glow(x, y, int(sc(70) + sc(20) * pulse), (c[0] // 3, c[1] // 3, c[2] // 3))
        # the ring to stand in (and how far a revive has got)
        r = int(sc(40) + sc(6) * pulse)
        rect = pygame.Rect(0, 0, r * 2, r)
        rect.center = (x, y)
        pygame.draw.ellipse(s, c, rect, max(2, sc(4)))
        inner = rect.inflate(-sc(18), -sc(9))
        pygame.draw.ellipse(s, (c[0] // 2, c[1] // 2, c[2] // 2), inner, max(1, sc(2)))
        if pl.revive_t > 0:
            pygame.draw.arc(s, (255, 255, 255), rect.inflate(sc(10), sc(6)), 0, math.tau * min(1.0, pl.revive_t / 2.5), max(3, sc(6)))
        lbl = self.small.render("%s DOWN  -  stand here to revive" % self.pname(pl), True, c)
        box_ = lbl.get_rect(center=(x, y - sc(70)))
        self.panel(s, box_.inflate(sc(12), sc(6)), 190)
        s.blit(lbl, box_)

    def draw_down_arrows(self, s):
        """Downed teammates off the screen: an arrow at the edge pointing to them, with how far."""
        w = self.world
        mine = [p for p in self.local_players() if p.alive]
        if not mine or len(w.players) < 2:
            return
        ox, oy = self.last_o
        m = sc(46)
        cx, cy = W / 2, H / 2
        for pl in w.players:
            if pl.alive:
                continue
            a_, b_ = to_screen(pl.x, pl.y)
            sx, sy = a_ + ox, b_ + oy
            if m < sx < W - m and m < sy < H - m:
                continue                                  # on screen: the beam does the job
            dx, dy = sx - cx, sy - cy
            k = min((W / 2 - m) / abs(dx) if dx else 1e9, (H / 2 - m) / abs(dy) if dy else 1e9)
            ex, ey = cx + dx * k, cy + dy * k
            ang = math.atan2(dy, dx)
            c = self.PLAYER_COLORS[pl.idx % 4]
            pulse = 0.75 + 0.25 * math.sin(self.time * 6)
            L_ = sc(38) * pulse
            tip = (ex + math.cos(ang) * L_, ey + math.sin(ang) * L_)
            pts = [tip, (ex + math.cos(ang + 2.5) * L_ * 0.8, ey + math.sin(ang + 2.5) * L_ * 0.8),
                   (ex + math.cos(ang - 2.5) * L_ * 0.8, ey + math.sin(ang - 2.5) * L_ * 0.8)]
            self.add_glow(ex, ey, sc(40), (c[0] // 3, c[1] // 3, c[2] // 3))
            pygame.draw.polygon(s, (0, 0, 0), [(px_ + sc(2), py_ + sc(2)) for px_, py_ in pts])
            pygame.draw.polygon(s, c, pts)
            dist = min(math.hypot(pl.x - p.x, pl.y - p.y) for p in mine)
            lbl = self.small.render("%s DOWN  %dm" % (self.pname(pl), round(dist)), True, c)
            lx = min(max(sc(6), ex - math.cos(ang) * sc(70) - lbl.get_width() / 2), W - lbl.get_width() - sc(6))
            ly = min(max(sc(6), ey - math.sin(ang) * sc(50) - lbl.get_height() / 2), H - lbl.get_height() - sc(6))
            self.panel(s, pygame.Rect(lx - sc(4), ly - sc(2), lbl.get_width() + sc(8), lbl.get_height() + sc(4)), 180)
            s.blit(lbl, (lx, ly))

    def draw_eels(self, e, ox, oy):
        """Snake/eel arms: chains of glowing segments with a darker core, thinning to the tip."""
        c = e.eel_color
        dark = (c[0] // 4, c[1] // 4, c[2] // 4)
        for k in range(e.eels):
            pts, s_ = eel_points(e, k, self.world.time)
            prev = None
            n = len(pts)
            for i, (x, y, z) in enumerate(pts):
                a, b = to_screen(x, y, z)
                sx_, sy_ = a + ox, b + oy
                rad = max(2, int(sc(9) * (1 - i / n) + sc(3)))
                if prev:
                    pygame.draw.line(self.screen, dark, prev, (sx_, sy_), rad * 2)
                prev = (sx_, sy_)
            for i, (x, y, z) in enumerate(pts):
                a, b = to_screen(x, y, z)
                rad = max(2, int(sc(9) * (1 - i / n) + sc(3)))
                self.add_glow(a + ox, b + oy, rad + sc(4), (c[0] // 3, c[1] // 3, c[2] // 3))
                pygame.draw.circle(self.screen, c if i % 2 else dark, (a + ox, b + oy), max(1, rad // 2))
            a, b = to_screen(*pts[-1])
            self.add_glow(a + ox, b + oy, sc(14) + int(s_ * sc(10)), (c[0] // 2, c[1] // 2, c[2] // 2))

    def draw_beam(self, bm, ox, oy):
        x1, y1, x2, y2, z, life, mx, col, wf = bm
        k = max(0.0, life / mx)
        a, b = to_screen(x1, y1, z)
        c, d = to_screen(x2, y2, z)
        p1, p2 = (a + ox, b + oy), (c + ox, d + oy)
        s = self.screen
        pygame.draw.line(s, (int(col[0] * k * 0.6), int(col[1] * k * 0.6), int(col[2] * k * 0.6)), p1, p2, max(1, int(sc(8) * wf * k)))
        pygame.draw.line(s, (255, 255, 255), p1, p2, max(1, int(sc(2.5) * wf * k)))
        self.add_glow(p2[0], p2[1], sc(16), (col[0] // 3, col[1] // 3, col[2] // 3))
        self.add_glow(p1[0], p1[1], sc(12), (col[0] // 3, col[1] // 3, col[2] // 3))

    def draw_proj(self, b, ox, oy):
        s = self.screen
        c = b.color
        k = b.kind
        a, bb = to_screen(b.x, b.y, b.z)
        hx, hy = a + ox, bb + oy
        if not b.hostile and b.tier in TIER_PAL:
            glow_, edge_, core_ = TIER_PAL[b.tier]
            if k in ("bullet", "pellet", "slug", "bolt"):
                self.draw_tier_streak(b, hx, hy, ox, oy, glow_, edge_, core_)
                return
            self.add_glow(hx, hy, sc(18), glow_)        # rockets, grenades, plasma...: their own shape, the tier's colour
            c = edge_
        if k in ("bullet", "pellet", "slug", "bolt"):
            if b.hostile:
                self.add_glow(hx, hy, sc(16), (c[0] // 2, c[1] // 2, c[2] // 2))
                pygame.draw.circle(s, (255, 200, 160), (hx, hy), sc(3.5))
                return
            tl = {"bullet": 0.025, "pellet": 0.02, "slug": 0.045, "bolt": 0.035}[k]
            if b.effect == "dumdum":          # a fat, glowing lump of lead with a short smoky tail
                ta, tb = to_screen(b.x - b.vx * 0.035, b.y - b.vy * 0.035, b.z)
                self.add_glow(hx, hy, sc(20), (c[0] // 2, c[1] // 3, c[2] // 4))
                pygame.draw.line(s, (120, 90, 60), (ta + ox, tb + oy), (hx, hy), sc(6))
                pygame.draw.circle(s, c, (hx, hy), sc(5))
                pygame.draw.circle(s, (255, 250, 230), (hx, hy), sc(2.5))
                return
            if b.effect == "sabot":           # a long, thin, white-hot needle
                ta, tb = to_screen(b.x - b.vx * 0.03, b.y - b.vy * 0.03, b.z)
                self.add_glow(hx, hy, sc(10), (70, 80, 95))
                pygame.draw.line(s, (150, 175, 210), (ta + ox, tb + oy), (hx, hy), sc(3))
                pygame.draw.line(s, (255, 255, 255), (ta + ox, tb + oy), (hx, hy), max(1, sc(1.2)))
                return
            ta, tb = to_screen(b.x - b.vx * tl, b.y - b.vy * tl, b.z)
            tx, ty = ta + ox, tb + oy
            wdt = {"slug": sc(4.5), "pellet": sc(2.5), "bolt": sc(3.5)}.get(k, sc(3))
            self.add_glow(hx, hy, sc(12 if k != "pellet" else 8), (c[0] // 3, c[1] // 3, c[2] // 3))
            pygame.draw.line(s, c, (tx, ty), (hx, hy), wdt)
            pygame.draw.line(s, (255, 255, 255), ((tx + hx) / 2, (ty + hy) / 2), (hx, hy), max(1, wdt // 3))
        elif k == "rail":
            ta, tb = to_screen(b.x - b.vx * 0.03, b.y - b.vy * 0.03, b.z)
            tx, ty = ta + ox, tb + oy
            self.add_glow(hx, hy, sc(34), (c[0] // 2, c[1] // 2, c[2] // 2))
            pygame.draw.line(s, c, (tx, ty), (hx, hy), sc(7))
            pygame.draw.line(s, (255, 255, 255), (tx, ty), (hx, hy), sc(3))
        elif k == "plasma":
            self.add_glow(hx, hy, sc(28), (c[0] // 2, c[1] // 2, c[2] // 2))
            pygame.draw.circle(s, c, (hx, hy), sc(6))
            pygame.draw.circle(s, (255, 255, 255), (hx, hy), sc(3))
        elif k == "flame":
            t = min(0.999, b.age / 0.65)
            step = int(t * (len(FLAME_RAMP) - 1))
            size = max(4, int(b.r * HW * 2.4))
            shape = id(b) % len(self.puffs)
            img = self.flame_puff(shape, step, size)
            self.blit_light(s, img, (hx - size / 2, hy - size / 2), key=("i", id(img)))
            # trailing puff fills the gap to the previous flame so the stream reads as one roaring jet
            ta, tb = to_screen(b.x - b.vx * 0.022, b.y - b.vy * 0.022, b.z)
            img2 = self.flame_puff((shape + 2) % len(self.puffs), min(len(FLAME_RAMP) - 1, step + 1), max(4, int(size * 0.85)))
            self.blit_light(s, img2, (ta + ox - size * 0.42, tb + oy - size * 0.42), key=("i", id(img2)))
            if t < 0.5:
                core = self.flame_puff((shape + 1) % len(self.puffs), 0, max(3, size // 2))
                self.blit_light(s, core, (hx - size / 4, hy - size / 4), key=("i", id(core)))
            ga, gb = to_screen(b.x, b.y, 0)
            gl = int(70 * (1 - t))
            self.add_glow(ga + ox, gb + oy, max(3, size // 2), (gl, gl // 3, 0))
        elif k in ("chem", "cryo"):
            ramp = CHEM_RAMP if k == "chem" else CRYO_RAMP
            t = min(0.999, b.age / 0.65)
            step = int(t * (len(ramp) - 1))
            size = max(4, int(b.r * HW * 2.2))
            shape = id(b) % len(self.puffs)
            p1 = self.flame_puff(shape, step, size, ramp)
            self.blit_light(s, p1, (hx - size / 2, hy - size / 2), key=("i", id(p1)))
            ta, tb = to_screen(b.x - b.vx * 0.022, b.y - b.vy * 0.022, b.z)
            p2 = self.flame_puff((shape + 2) % len(self.puffs), min(7, step + 1), int(size * 0.85), ramp)
            self.blit_light(s, p2, (ta + ox - size * 0.42, tb + oy - size * 0.42), key=("i", id(p2)))
        elif k == "nuke":
            ta, tb = to_screen(b.x - b.vx * 0.04, b.y - b.vy * 0.04, b.z)
            tx, ty = ta + ox, tb + oy
            pygame.draw.line(s, (60, 70, 55), (tx, ty), (hx, hy), sc(7))
            pygame.draw.line(s, (230, 200, 40), (tx, ty), ((tx + hx) / 2, (ty + hy) / 2), sc(7))
            pygame.draw.circle(s, (170, 255, 70), (hx, hy), sc(5))
            self.add_glow(hx, hy, sc(22), (60, 110, 20))
            self.add_glow(tx, ty, sc(18), (110, 80, 20))
        elif k == "chain":
            o = b.owner
            if o is not None and o.alive:
                oa, ob = to_screen(o.x, o.y, o.hz)
                pygame.draw.line(s, (90, 85, 80), (oa + ox, ob + oy), (hx, hy), max(2, sc(3)))
                pygame.draw.line(s, (170, 165, 155), (oa + ox, ob + oy), (hx, hy), max(1, sc(1)))
            pygame.draw.circle(s, (200, 195, 185), (hx, hy), sc(5))
            pygame.draw.circle(s, (60, 55, 50), (hx, hy), sc(5), max(1, sc(2)))
        elif k in ("saw", "cleaver"):
            rx, ry = sc(11), sc(5.5)
            rect = pygame.Rect(0, 0, rx * 2, ry * 2)
            rect.center = (hx, hy)
            pygame.draw.ellipse(s, (20, 20, 24), rect.inflate(sc(3), sc(2)))
            pygame.draw.ellipse(s, (190, 195, 205) if k == "saw" else (170, 60, 55), rect)
            for i in range(10):
                a = b.spin + i * math.tau / 10
                x1, y1 = hx + math.cos(a) * rx, hy + math.sin(a) * ry
                x2, y2 = hx + math.cos(a + 0.25) * (rx + sc(4)), hy + math.sin(a + 0.25) * (ry + sc(2))
                pygame.draw.line(s, (235, 235, 245), (x1, y1), (x2, y2), max(1, sc(2)))
            pygame.draw.ellipse(s, (60, 62, 70), rect.inflate(-rx, -ry))
            self.add_glow(hx, hy, sc(10), (40, 40, 45))
        elif k == "fireball":
            img = self.flame_puff(int(b.age * 20) % len(self.puffs), 1, sc(34))
            self.blit_light(s, img, (hx - sc(17), hy - sc(17)), key=("i", id(img)))
            self.add_glow(hx, hy, sc(30), (140, 50, 8))
            pygame.draw.circle(s, (255, 240, 200), (hx, hy), sc(4))
        elif k == "orb":
            # bullet-hell readability: dark rim, saturated body, hot white core
            rad = max(3, int(b.r * HW * 0.62))
            self.add_glow(hx, hy, rad * 2 + sc(4), (c[0] // 2, c[1] // 2, c[2] // 2))
            pygame.draw.circle(s, (15, 10, 12), (hx, hy), rad + max(1, sc(1.5)))
            pygame.draw.circle(s, c, (hx, hy), rad)
            pygame.draw.circle(s, (255, 255, 255), (hx, hy), max(1, rad // 2))
        elif k == "mortar":
            pygame.draw.circle(s, (60, 55, 50), (hx, hy), sc(6))
            self.add_glow(hx, hy, sc(16), (c[0] // 2, c[1] // 3, c[2] // 3))
        elif k == "grenade" and b.effect == "cluster":
            pygame.draw.circle(s, (20, 22, 18), (hx, hy), sc(8.5))
            pygame.draw.circle(s, (70, 78, 50), (hx, hy), sc(7.5))
            pygame.draw.line(s, (230, 170, 40), (hx - sc(7), hy), (hx + sc(7), hy), max(2, sc(3)))
            if int(b.age * 8) % 2 == 0:
                pygame.draw.circle(s, (255, 90, 40), (hx, hy - sc(4)), sc(2.5))
                self.add_glow(hx, hy, sc(16), (110, 40, 10))
        elif k == "grenade" and b.effect == "bomblet":
            pygame.draw.circle(s, (40, 40, 36), (hx, hy), sc(3.2))
            if int(b.age * 14) % 2 == 0:
                pygame.draw.circle(s, (255, 150, 50), (hx, hy), sc(1.6))
        elif k == "grenade":
            pygame.draw.circle(s, (45, 50, 40), (hx, hy), sc(4.5))
            if int(b.age * 8) % 2 == 0:
                pygame.draw.circle(s, (255, 60, 40), (hx, hy - sc(2)), sc(1.8))
                self.add_glow(hx, hy, sc(10), (90, 20, 10))
        elif k == "missile":
            ta, tb = to_screen(b.x - b.vx * 0.025, b.y - b.vy * 0.025, b.z)
            tx, ty = ta + ox, tb + oy
            pygame.draw.line(s, (60, 62, 60), (tx, ty), (hx, hy), max(2, sc(3.5)))
            pygame.draw.circle(s, c, (hx, hy), max(1, sc(2)))
            self.add_glow(tx, ty, sc(12), (c[0] // 2, c[1] // 3, c[2] // 4))
        elif k == "wave":
            self.draw_wave(b, ox, oy)
        elif k == "jet":
            ta, tb = to_screen(b.x - b.vx * 0.035, b.y - b.vy * 0.035, b.z)
            tx, ty = ta + ox, tb + oy
            pygame.draw.line(s, tuple(v // 2 for v in c), (tx, ty), (hx, hy), max(2, sc(6)))
            pygame.draw.line(s, c, (tx, ty), (hx, hy), max(2, sc(4)))
            pygame.draw.line(s, (255, 255, 255), ((tx + hx) / 2, (ty + hy) / 2), (hx, hy), max(1, sc(1.5)))
            self.add_glow(hx, hy, sc(10), (c[0] // 3, c[1] // 3, c[2] // 3))
        elif k == "rocket":
            ta, tb = to_screen(b.x - b.vx * 0.03, b.y - b.vy * 0.03, b.z)
            tx, ty = ta + ox, tb + oy
            pygame.draw.line(s, (70, 72, 70), (tx, ty), (hx, hy), sc(5))
            pygame.draw.circle(s, c, (hx, hy), sc(2.5))
            self.add_glow(tx, ty, sc(18), (c[0] // 2, c[1] // 3, c[2] // 4))
        elif k == "acid":
            self.add_glow(hx, hy, sc(16), (40, 110, 20))
            pygame.draw.circle(s, (130, 255, 70), (hx, hy), sc(5))
            pygame.draw.circle(s, (220, 255, 180), (hx - sc(1.5), hy - sc(1.5)), sc(1.8))

    def draw_tier_streak(self, b, hx, hy, ox, oy, glow_, edge_, core_):
        """A top-tier bullet: the ordinary tracer streak, lettered in its tier's colours (an edge round a core)."""
        s = self.screen
        k = b.kind
        tl = {"bullet": 0.025, "pellet": 0.02, "slug": 0.045, "bolt": 0.035}[k]
        wdt = {"slug": sc(4.5), "pellet": sc(2.5), "bolt": sc(3.5)}.get(k, sc(3))
        if b.effect == "sabot":
            tl, wdt = 0.03, max(1, sc(1.5))
        elif b.effect == "dumdum":
            tl, wdt = 0.02, sc(5)
        ta, tb = to_screen(b.x - b.vx * tl, b.y - b.vy * tl, b.z)
        tx, ty = ta + ox, tb + oy
        self.add_glow(hx, hy, sc(14 if k != "pellet" else 9), glow_)
        pygame.draw.line(s, edge_, (tx, ty), (hx, hy), wdt + max(2, sc(2)))
        pygame.draw.line(s, core_, (tx, ty), (hx, hy), max(1, wdt - max(1, sc(1))))

    def draw_wave(self, b, ox, oy):
        """Microwave ring: an arc of the circle around the muzzle; segments behind walls are shadowed out."""
        s = self.screen
        c = b.color
        rad = math.hypot(b.x - b.ox, b.y - b.oy)
        base = math.atan2(b.vy, b.vx)
        k = max(0.0, min(1.0, b.life / 0.35))
        n, m = len(b.reach), 15
        runs, cur = [], []
        for j in range(m):
            u = j / (m - 1)
            f = u * (n - 1)
            i0 = int(f)
            i1 = min(n - 1, i0 + 1)
            reach = b.reach[i0] + (b.reach[i1] - b.reach[i0]) * (f - i0)
            a = base - b.cone + 2 * b.cone * u
            if rad <= reach:
                p_ = to_screen(b.ox + math.cos(a) * rad, b.oy + math.sin(a) * rad, b.z * 0.8)
                cur.append((p_[0] + ox, p_[1] + oy))
            elif cur:
                runs.append(cur)
                cur = []
        if cur:
            runs.append(cur)
        dim = (int(c[0] * 0.55 * k), int(c[1] * 0.55 * k), int(c[2] * 0.55 * k))
        hot = tuple(min(255, int((v * 0.5 + 128) * k)) for v in c)
        for run in runs:
            if len(run) < 2:
                continue
            pygame.draw.lines(s, dim, False, run, max(2, int(sc(9) * k)))
            pygame.draw.lines(s, hot, False, run, max(1, int(sc(3) * k)))
            mid = run[len(run) // 2]
            self.add_glow(mid[0], mid[1], int(sc(18) + rad * sc(6)), (c[0] // 5, c[1] // 6, c[2] // 5))

    def draw_arc(self, a_, ox, oy):
        """Coil lightning: a jagged bolt re-randomised every frame through all its bounce / chain points."""
        pts, life, mx, c, wf = a_
        k = max(0.0, life / mx)
        scr = []
        for (x, y, z) in pts:
            p_ = to_screen(x, y, z)
            scr.append((p_[0] + ox, p_[1] + oy))
        path = [scr[0]]
        for (x1, y1), (x2, y2) in zip(scr, scr[1:]):
            L_ = math.hypot(x2 - x1, y2 - y1)
            m = max(2, int(L_ / sc(16)))
            nx_, ny_ = (-(y2 - y1) / (L_ or 1), (x2 - x1) / (L_ or 1))
            for j in range(1, m):
                u = j / m
                jit = rnd.uniform(-1, 1) * sc(9) * math.sin(u * math.pi) ** 0.5
                path.append((x1 + (x2 - x1) * u + nx_ * jit, y1 + (y2 - y1) * u + ny_ * jit))
            path.append((x2, y2))
        s = self.screen
        if len(path) >= 2:
            pygame.draw.lines(s, (int(c[0] * 0.5 * k), int(c[1] * 0.5 * k), int(c[2] * 0.6 * k)), False, path, max(2, int(sc(7) * wf * k)))
            pygame.draw.lines(s, (230, 235, 255), False, path, max(1, int(sc(2.2) * wf * k)))
        for p_ in scr[1:]:
            self.add_glow(p_[0], p_[1], sc(26), (c[0] // 3, c[1] // 3, c[2] // 3))
        self.add_glow(scr[0][0], scr[0][1], sc(20), (c[0] // 3, c[1] // 3, c[2] // 3))

    # ------------------------------------------------------------ support gadgets
    def small_text(self, text, col, k):
        """Small text shrunk by k, cached by what it says (scaled() keys on the surface, which a fresh render isn't)."""
        key = ("stext", text, col, round(k, 2))
        out = self._tint.get(key)
        if out is None:
            out = self._tint[key] = self.scaled_now(self.small.render(text, True, col), k)
        return out

    @staticmethod
    def scaled_now(img, k):
        w_, h_ = img.get_size()
        return pygame.transform.smoothscale(img, (max(1, int(w_ * k)), max(1, int(h_ * k))))

    def scaled(self, img, k):
        """img shrunk by k, cached - only for long-lived surfaces (sprite frames): the key is the surface's id."""
        if abs(k - 1.0) < 0.03:
            return img
        key = ("scale", id(img), round(k, 2))
        out = self._tint.get(key)
        if out is None:
            w_, h_ = img.get_size()
            out = self._tint[key] = pygame.transform.smoothscale(img, (max(1, int(w_ * k)), max(1, int(h_ * k))))
        return out

    def support_items(self, w, items, n, ground, on_screen):
        """Every equipped module: its body (sprite at its own hover point) plus whatever it projects into the world."""
        spr = self.spr
        t = self.time
        for tr in w.turrets:                    # deployed turrets
            gx, gy = ground(tr.x, tr.y)
            if on_screen(gx, gy):
                sp = spr["dep_" + tr.kind]
                img = sp.get("idle", dir_index(tr.aim[0], tr.aim[1], 16))
                n += 1
                items.append((tr.x + tr.y - 0.3, n, None, lambda gx=gx, gy=gy: self.screen.blit(shadow(sc(14)), (gx - sc(14), gy - sc(7))), 0))
                n += 1
                items.append((tr.x + tr.y, n, img, gx - sp.ax, gy - sp.ay))
                if tr.flash > 0:
                    n += 1
                    items.append((tr.x + tr.y, n, sp.flash(img), gx - sp.ax, gy - sp.ay))
                if tr.muzzle > 0:
                    mx_, my_ = ground(tr.x + tr.aim[0] * 0.55, tr.y + tr.aim[1] * 0.55, 0.55 if tr.kind == "mgturret" else 0.8)
                    n += 1
                    items.append((tr.x + tr.y + 0.01, n, None, lambda mx_=mx_, my_=my_: self.add_glow(mx_, my_, sc(20), (140, 90, 30)), 0))
                if tr.hp < tr.max_hp:
                    n += 1
                    items.append((tr.x + tr.y + 0.02, n, None, lambda tr=tr, gx=gx, gy=gy: self.draw_turret_bar(tr, gx, gy), 0))
        for d in w.decoys:                      # decoy holograms
            gx, gy = ground(d.x, d.y)
            if on_screen(gx, gy):
                n += 1
                items.append((d.x + d.y, n, None, lambda d=d, gx=gx, gy=gy: self.draw_decoy(d, gx, gy), 0))
        for pl, su in [(pl, g) for pl in w.players for g in pl.equipped()]:
            if not pl.alive:
                continue
            pkey = pl.x + pl.y
            kind = su.kind
            if kind in SU.SHIELDS:
                n += 1
                items.append((pkey - 0.02, n, None, lambda su=su, pl=pl: self.draw_shield(su, pl, ground, False), 0))
                n += 1
                items.append((pkey + 0.35, n, None, lambda su=su, pl=pl: self.draw_shield(su, pl, ground, True), 0))
                continue
            # things a module puts in the world
            if kind == "mines":
                for mn in su.mines:
                    gx, gy = ground(mn[0], mn[1])
                    if on_screen(gx, gy):
                        n += 1
                        items.append((mn[0] + mn[1] - 0.2, n, None, lambda gx=gx, gy=gy, mn=mn: self.draw_mine(gx, gy, mn), 0))
            elif kind == "aura":
                n += 1
                items.append((pkey - 0.4, n, None, lambda su=su, pl=pl: self.draw_aura(su, pl, ground), 0))
            elif kind == "leech":
                for e, grow in su.latched:
                    n += 1
                    items.append((max(pkey, e.x + e.y) + 0.05, n, None, lambda su=su, e=e, gr=grow: self.draw_tongue(su, e, gr, ground), 0))
            elif kind == "tether" and su.beam:
                n += 1
                items.append((pkey + 0.05, n, None, lambda su=su, pl=pl: self.draw_tether(su, pl, ground), 0))
            elif kind == "magnet" and su.beam:
                n += 1
                items.append((pkey + 0.05, n, None, lambda su=su: self.draw_magnet_pull(su, ground), 0))
            if kind == "gunarm":                 # grows out of the backpack; drawn in front of / behind the body
                front = (su.tx + su.ty) > pkey
                n += 1
                items.append((pkey + (0.03 if front else -0.03), n, None, lambda su=su, pl=pl: self.draw_gun_arm(su, pl, ground), 0))
                continue
            # the module body
            if kind in ("mgturret", "mortar") and su.deployed is not None:
                continue
            if kind == "skull" and su.state == "reform":
                continue
            if kind == "tether" and su.beam and not su.beam[4]:
                bx_, by_ = su.sat
                bz = 1.0
            else:
                bx_, by_, bz = su.x, su.y, su.z
            gx, gy = ground(bx_, by_)
            if not on_screen(gx, gy):
                continue
            sp = spr[su.sprite]
            k = su.size * (1.2 if kind == "sawbot" else 1.0) * (0.75 if kind in WORN else 1.0)
            if kind == "sawbot":
                img = sp.get("spin", 0, t * 30)
            elif kind == "medbot":
                img = sp.get("hover", dir_index(su.aim[0], su.aim[1], 8), t * 8)
            elif kind == "gunbot":
                img = sp.get("hover", dir_index(su.aim[0], su.aim[1], 16), t * 8)
            elif kind == "skull":
                img = sp.get("hover", dir_index(su.aim[0], su.aim[1], 8), t * 8)
            else:
                img = sp.get(sp.first_anim, 0, t * 8)
            if kind in ("core", "aura", "grenade") and su.elem:
                img = self.tinted(img, su.tint)
            if kind == "core" and su.cd > 0:
                img = sp.faded(img, 150)
            img = self.scaled(img, k)
            hx, hy = ground(bx_, by_, bz)
            rx = int(sc(9) * k)
            key = bx_ + by_
            n += 1
            items.append((key - 0.3, n, None, lambda gx=gx, gy=gy, rx=rx: self.screen.blit(shadow(rx), (gx - rx, gy - rx // 2)), 0))
            n += 1
            items.append((key, n, img, hx - sp.ax * k, hy - sp.ay * k))
            if kind == "sawbot" and getattr(su, "x2", None) is not None:     # Twin Saws: the second blade
                hx2, hy2 = ground(su.x2, su.y2, bz)
                n += 1
                items.append((su.x2 + su.y2, n, img, hx2 - sp.ax * k, hy2 - sp.ay * k))
            if su.flash > 0:
                n += 1
                items.append((key, n, sp.flash(img), hx - sp.ax * k, hy - sp.ay * k))
            fill = min(1.0, su.charge / max(1, su.p.get("capacity", 1)))
            glow_c = {"medbot": (20, 70, 35), "sawbot": (60, 45, 15), "skull": (20, 70, 100), "tether": (10, 80, 70),
                      "battery": (int(40 * fill) + 10, int(70 * fill) + 10, 15),
                      "core": tuple(c // 4 for c in su.tint), "aura": tuple(c // 4 for c in su.tint)}.get(kind)
            if glow_c:
                n += 1
                items.append((key + 0.01, n, None, lambda hx=hx, hy=hy, c=glow_c: self.add_glow(hx, hy, sc(18), c), 0))
            if kind == "medbot" and su.healing:
                px_, py_ = ground(pl.x, pl.y, 0.95)
                n += 1
                items.append((max(key, pkey) + 0.02, n, None, lambda a=(hx, hy), b=(px_, py_): self.draw_heal_beam(a, b), 0))
            elif kind == "gunbot" and su.muzzle > 0:
                mx_, my_ = ground(su.x + su.aim[0] * 0.3, su.y + su.aim[1] * 0.3, su.z - 0.1)
                n += 1
                items.append((key + 0.01, n, None, lambda mx_=mx_, my_=my_: self.add_glow(mx_, my_, sc(16), (120, 70, 40)), 0))
            elif kind == "jets" and su.trail_t > 0:
                n += 1
                items.append((key + 0.01, n, None, lambda hx=hx, hy=hy: self.add_glow(hx, hy + sc(14), sc(30), (120, 60, 10)), 0))
        return n

    def draw_turret_bar(self, tr, gx, gy):
        bw = sc(40)
        k = max(0.0, tr.hp / max(1, tr.max_hp))
        y = gy - sc(70)
        pygame.draw.rect(self.screen, (20, 20, 24), (gx - bw // 2 - 1, y - 1, bw + 2, sc(5) + 2))
        col = (120, 220, 90) if k > 0.5 else ((240, 200, 60) if k > 0.25 else (255, 70, 50))
        pygame.draw.rect(self.screen, col, (gx - bw // 2, y, int(bw * k), sc(5)))

    def draw_gun_arm(self, su, pl, ground):
        """Pipe arm bolted to the backpack: mount -> raised elbow -> wrist, holding the stowed gun's floor sprite."""
        s = self.screen
        wp = pl.weapons[1 - pl.cur]
        bob = -abs(math.sin(pl.walk / 1.1 * math.tau)) * sc(2) if pl.moving else 0
        bx, by = ground(su.x, su.y, su.z)
        by += bob
        ex_ = su.x + (su.tx - su.x) * 0.45
        ey_ = su.y + (su.ty - su.y) * 0.45
        mx_, my_ = ground(ex_, ey_, su.z + 0.22)
        my_ += bob
        wx, wy = ground(su.tx, su.ty, su.z - 0.05)
        pts = [(bx, by), (mx_, my_), (wx, wy)]
        for wd, c in ((sc(5.5), (16, 16, 20)), (sc(3.5), (92, 94, 104)), (sc(1.2), (180, 182, 190))):
            pygame.draw.lines(s, c, False, pts, max(1, int(wd)))
        for (px_, py_), r_, c in (((bx, by), sc(3.5), (60, 62, 70)), ((mx_, my_), sc(2.8), (220, 160, 40)), ((wx, wy), sc(2.2), (150, 152, 160))):
            pygame.draw.circle(s, (12, 12, 14), (int(px_), int(py_)), int(r_) + 1)
            pygame.draw.circle(s, c, (int(px_), int(py_)), int(r_))
        gsp = self.spr.get("gun_" + WP.sprite_arch(wp.arch))
        if gsp:
            a = math.atan2(su.aim[1], su.aim[0])
            img = self.scaled(gsp.get("idle", 0, int(round(a / (math.tau / 8))) % 8), 0.8)
            ga, gb = ground(su.tx, su.ty, su.z - 0.35)
            s.blit(img, (ga - gsp.ax * 0.8, gb - gsp.ay * 0.8 + bob))
        if su.muzzle > 0:
            mf = WP.MUZZLE[wp.arch][0] * 0.5
            gx_, gy_ = ground(su.tx + su.aim[0] * mf, su.ty + su.aim[1] * mf, su.z - 0.05)
            self.add_glow(gx_, gy_, sc(22), wp.st["color"])

    def draw_tongue(self, su, e, grow, ground):
        s = self.screen
        a = ground(su.x, su.y, su.z - 0.1)
        b = ground(e.x, e.y, (getattr(e, "st", None) or {}).get("hz", 0.8) * 0.6)
        tip = (a[0] + (b[0] - a[0]) * grow, a[1] + (b[1] - a[1]) * grow)
        mid = ((a[0] + tip[0]) / 2, (a[1] + tip[1]) / 2 + sc(18) * grow)
        pts = [a]
        for i in range(1, 9):
            u = i / 8
            pts.append(((1 - u) ** 2 * a[0] + 2 * u * (1 - u) * mid[0] + u * u * tip[0],
                        (1 - u) ** 2 * a[1] + 2 * u * (1 - u) * mid[1] + u * u * tip[1] + math.sin(self.time * 9 + u * 6) * sc(2)))
        pygame.draw.lines(s, (60, 10, 14), False, pts, max(2, sc(6)))
        pygame.draw.lines(s, (170, 50, 60), False, pts, max(1, sc(3)))
        if grow >= 1:
            for j in range(3):                   # gulps travelling back up the tongue
                u = 1 - ((self.time * 1.6 + j / 3) % 1.0)
                q = pts[min(8, int(u * 8))]
                pygame.draw.circle(s, (170, 220, 60), (int(q[0]), int(q[1])), max(2, sc(4)))

    def draw_decoy(self, d, gx, gy):
        if d.t < 1.0 and int(self.time * 20) % 2:
            return
        legs, torso = self.spr["player_legs"], self.spr["torso_" + WP.sprite_arch(d.pl.weapon.arch)]
        limg = self.tinted(legs.get("idle", 1, 0), (90, 230, 255))
        timg = self.tinted(torso.get("idle", dir_index(d.aim[0], d.aim[1], 16)), (90, 230, 255))
        jit = (int(self.time * 30) % 3 - 1) if int(self.time * 7) % 5 == 0 else 0
        for img, sp in ((limg, legs), (timg, torso)):
            ghost = img.copy()
            ghost.set_alpha(150 if d.flash <= 0 else 230)
            self.screen.blit(ghost, (gx - sp.ax + jit * sc(2), gy - sp.ay))
        self.add_glow(gx, gy - sc(30), sc(34), (15, 60, 75))

    def draw_mine(self, gx, gy, mn):
        s = self.screen
        r = sc(7)
        rect = pygame.Rect(0, 0, r * 2, r)
        rect.center = (gx, gy)
        pygame.draw.ellipse(s, (30, 30, 34), rect.inflate(sc(3), sc(2)))
        pygame.draw.ellipse(s, (95, 95, 100), rect)
        on = mn[2] <= 0 and int(self.time * 4 + mn[0] * 3) % 2 == 0
        pygame.draw.circle(s, (255, 60, 40) if on else (90, 20, 15), (gx, gy - sc(1)), max(1, sc(2)))
        if on:
            self.add_glow(gx, gy, sc(10), (90, 15, 10))

    def draw_aura(self, su, pl, ground):
        c = su.tint
        R = su.p["radius"]
        pulse = 0.75 + 0.25 * math.sin(self.time * 4)
        cx, cy = ground(pl.x, pl.y)
        rx = int(R * HW * 1.414)
        for k, (f, a) in enumerate(((1.0, 0.9), (0.66, 0.5))):
            rect = pygame.Rect(0, 0, int(rx * 2 * f), int(rx * f))
            rect.center = (cx, cy)
            col = tuple(int(v * a * pulse) for v in c)
            pygame.draw.ellipse(self.screen, col, rect, max(1, sc(3 - k)))
        self.add_glow(cx, cy, int(rx * 0.9), tuple(int(v * 0.12 * pulse) for v in c))

    def draw_tether(self, su, pl, ground):
        x1, y1, x2, y2, coop = su.beam
        a = ground(x1, y1, 0.9)
        b = ground(x2, y2, 0.9 if coop else 1.0)
        s = self.screen
        ph = 0.6 + 0.4 * math.sin(self.time * 12)
        pts = [a]
        for i in range(1, 8):
            u = i / 8
            pts.append((a[0] + (b[0] - a[0]) * u + math.sin(self.time * 20 + i * 2) * sc(3),
                        a[1] + (b[1] - a[1]) * u + math.cos(self.time * 17 + i * 3) * sc(3)))
        pts.append(b)
        pygame.draw.lines(s, (10, int(90 * ph), 80), False, pts, max(2, sc(7)))
        pygame.draw.lines(s, (180, 255, 235), False, pts, max(1, sc(2)))
        self.add_glow(b[0], b[1], sc(20), (10, 70, 60))

    def draw_magnet_pull(self, su, ground):
        a = ground(su.x, su.y, su.z - 0.1)
        for (x, y) in su.beam:
            b = ground(x, y, 0.3)
            if int(self.time * 15 + x) % 2:
                pygame.draw.line(self.screen, (200, 90, 90), a, b, 1)
            self.add_glow(b[0], b[1], sc(10), (60, 15, 15))

    def draw_heal_beam(self, a, b):
        s = self.screen
        ph = 0.5 + 0.5 * math.sin(self.time * 9)
        pygame.draw.line(s, (30, int(110 + 60 * ph), 55), a, b, max(2, sc(4)))
        pygame.draw.line(s, (190, 255, 210), a, b, max(1, sc(1.5)))
        self.add_glow(b[0], b[1], int(sc(14) + sc(8) * ph), (20, 80, 35))

    def draw_shield(self, su, pl, ground, front):
        """Partial energy ring orbiting the player; drawn in two halves so it wraps around the body in depth."""
        r = su.radius()
        half = su.p["arc"] / 2
        m = 16
        down = su.down > 0
        if down and int(self.time * 12) % 3:
            return
        frac = max(0.0, su.charge / max(1, su.p["capacity"]))
        if su.flash > 0:
            col = (235, 250, 255)
        elif down:
            col = (70, 60, 90)
        else:
            full = (110, 200, 255) if su.kind == "shield" else SU.KINDS[su.kind]["color"]
            col = tuple(int(a + (b - a) * frac) for a, b in zip((255, 110, 110), full))
        lo, hi = [], []
        for j in range(m + 1):
            a = su.ang - half + 2 * half * j / m
            x, y = pl.x + math.cos(a) * r, pl.y + math.sin(a) * r
            in_front = (x + y) > (pl.x + pl.y)
            lo.append((ground(x, y, 0.3), in_front))
            hi.append((ground(x, y, 1.25), in_front))
        s = self.screen
        segs = [j for j in range(m) if lo[j][1] == front or lo[j + 1][1] == front]
        if not segs:
            return
        xs = [p_[0][0] for p_ in lo + hi]
        ys = [p_[0][1] for p_ in lo + hi]
        x0, y0 = int(min(xs)) - 2, int(min(ys)) - 2
        box_ = pygame.Surface((int(max(xs)) - x0 + 4, int(max(ys)) - y0 + 4))
        fill = (col[0] // 7, col[1] // 6, col[2] // 5)
        for j in segs:
            quad = [(lo[j][0][0] - x0, lo[j][0][1] - y0), (lo[j + 1][0][0] - x0, lo[j + 1][0][1] - y0),
                    (hi[j + 1][0][0] - x0, hi[j + 1][0][1] - y0), (hi[j][0][0] - x0, hi[j][0][1] - y0)]
            pygame.draw.polygon(box_, fill, quad)
        self.blit_light(s, box_, (x0, y0))
        wd = max(1, sc(3))
        for j in segs:
            pygame.draw.line(s, col, hi[j][0], hi[j + 1][0], wd)
            pygame.draw.line(s, tuple(c_ // 2 for c_ in col), lo[j][0], lo[j + 1][0], max(1, sc(2)))
            if j % 3 == 0:
                pygame.draw.line(s, tuple(c_ // 3 for c_ in col), lo[j][0], hi[j][0], 1)
        for j in (0, m):        # emitter nodes at the tips
            if lo[j][1] == front:
                e1, e2 = lo[j][0], hi[j][0]
                pygame.draw.line(s, (40, 44, 52), e1, e2, max(2, sc(5)))
                pygame.draw.circle(s, col, (int(e2[0]), int(e2[1])), max(2, sc(4)))
                self.add_glow(e2[0], e2[1], sc(16), (col[0] // 4, col[1] // 4, col[2] // 4))
        mid = hi[segs[len(segs) // 2]][0]
        self.add_glow(mid[0], mid[1] + sc(14), sc(34), (col[0] // 8, col[1] // 7, col[2] // 6))

    def support_card(self, s, su, x, y, compare=None, title=None, width=None, alpha=170):
        lines = [(self.mid, su.name, su.color),
                 (self.small, "%s %s  -  LVL %d" % (su.rarity_name, su.label, su.level), (170, 175, 190)),
                 (self.small, "MODULE: " + su.blurb(), (150, 220, 160))]
        if su.maker:
            M_ = SU.MAKERS[su.maker]
            lines.append((self.small, [(su.maker.upper(), M_["color"]), ("  -  " + M_["blurb"], (150, 150, 165))], None))
            summ = SU.maker_summary(su.lean, su.kind)
            if summ:
                lines.append((self.small, summ, tuple(int(c_ * 0.8 + 40) for c_ in M_["color"])))
        for tn, td in su.trait_lines():
            lines.append((self.small, "+ %s: %s" % (tn, td), (150, 220, 160)))
        dt_ = su.dtype()
        if dt_:
            import damage as DM
            lines.append((self.small, [("DAMAGE: ", (130, 135, 150)), (dt_.upper(), DM.COLOR.get(dt_, (220, 220, 220)))], None))
        stats = su.card_lines()
        rows = (len(stats) + 2) // 3
        h = sc(12) + sum(f.get_height() + sc(2) for f, _, _ in lines) + sc(22) * rows + (sc(20) if title else 0)
        rect = pygame.Rect(x, y, width or sc(370), h)
        self.panel(s, rect, alpha)
        pygame.draw.rect(s, su.color, (x, y, sc(4), h))
        cy = y + sc(6)
        room = rect.w - sc(24)
        if title:
            s.blit(self.render_fit(self.small, title, (255, 220, 120), room), (x + sc(12), cy))
            cy += sc(20)
        for f, txt, col in lines:
            if isinstance(txt, list):          # multi-coloured line: [(text, colour), ...]
                self.blit_parts(s, f, txt, x + sc(12), cy, room)
            else:
                s.blit(self.render_fit(f, txt, col, room), (x + sc(12), cy))
            cy += f.get_height() + sc(2)
        params = [(k_, v_) for k_, v_ in SU.KINDS[su.kind]["params"].items()
                  if not (su.kind == "battery" and k_ == ("dmg" if su.elem == "revive" else "heal"))]
        for i, ((lbl, val), (name, (lo, hi, _, _))) in enumerate(zip(stats, params)):
            col = (230, 230, 230)
            if compare is not None and compare.kind == su.kind and abs(su.p[name] - compare.p[name]) > 1e-6:
                better = (su.p[name] > compare.p[name]) == (hi > lo)
                col = (110, 255, 120) if better else (255, 100, 90)
            col_x = x + sc(12) + (i % 3) * sc(118)
            row_y = cy + (i // 3) * sc(22)
            s.blit(self.render_fit(self.small, lbl, (130, 135, 150), sc(62)), (col_x, row_y))
            s.blit(self.small.render(val, True, col), (col_x + sc(66), row_y))
        return rect

    def draw_ring(self, gx, gy, q):
        k = max(0.0, q.life / q.max)
        rx = q.size * HW
        rect = pygame.Rect(0, 0, rx * 2, rx)
        rect.center = (gx, gy)
        c = q.color
        pygame.draw.ellipse(self.screen, (int(c[0] * k), int(c[1] * k), int(c[2] * k)), rect, max(1, int(sc(4) * k + 1)))
        self.add_glow(gx, gy, int(rx * 0.7) + 2, (int(c[0] * k * 0.35), int(c[1] * k * 0.35), int(c[2] * k * 0.35)))

    def draw_bullet(self, hx, hy, tx, ty, b):
        s = self.screen
        c = b.color
        if b.hostile:
            self.add_glow(hx, hy, sc(16), (c[0] // 2, c[1] // 2, c[2] // 2))
            pygame.draw.circle(s, (255, 200, 160), (hx, hy), sc(3.5))
        else:
            self.add_glow(hx, hy, sc(10), (c[0] // 3, c[1] // 3, c[2] // 3))
            pygame.draw.line(s, c, (tx, ty), (hx, hy), sc(3))
            pygame.draw.line(s, (255, 255, 255), ((tx + hx) / 2, (ty + hy) / 2), (hx, hy), max(1, sc(1.2)))

    def draw_particle(self, x, y, q, ox, oy):
        s = self.screen
        k = max(0.0, q.life / q.max)
        kind = q.kind
        if kind == "blood":
            pygame.draw.circle(s, q.color, (x, y), max(1, q.size * S * 0.5))
        elif kind == "chunk":
            sz = max(2, int(q.size * S))
            pygame.draw.rect(s, q.color, (x - sz / 2, y - sz / 2, sz, sz))
        elif kind == "shell":
            c = q.color if not q.rest else (q.color[0] * 3 // 4, q.color[1] * 3 // 4, q.color[2] * 3 // 4)
            wd, ht = max(2, int(sc(1.5 * q.size))), max(1, int(sc(q.size)))
            pygame.draw.rect(s, c, (x - wd // 2, y - ht // 2, wd, ht))
            if q.size >= 4:               # laser battery: a dying red charge strip
                pygame.draw.rect(s, (255, 70, 60) if not q.rest else (110, 30, 30), (x - wd // 2 + 1, y - 1, max(1, wd // 3), 2))
            elif q.size >= 2.5:           # shotgun hull: brass base
                pygame.draw.rect(s, (200, 160, 60), (x - wd // 2, y - ht // 2, max(1, wd // 4), ht))
        elif kind == "spark":
            a, b = to_screen(q.x - q.vx * 0.025, q.y - q.vy * 0.025, q.z - q.vz * 0.025)
            pygame.draw.line(s, q.color, (a + ox, b + oy), (x, y), max(1, sc(1.5)))
        elif kind == "smoke":
            r = max(2, int(q.size * HW))
            img = smoke_surf(r, int(150 * k), q.color)
            s.blit(img, (x - r, y - r))
        elif kind == "fire":
            c = q.color
            r = max(2, int(q.size * S * (0.4 + k * 0.6)))
            self.add_glow(x, y, r, (int(c[0] * k), int(c[1] * k), int(c[2] * k)))
        elif kind == "glow":
            c = q.color
            self.add_glow(x, y, sc(6), (int(c[0] * k * 0.6), int(c[1] * k * 0.6), int(c[2] * k * 0.6)))
            pygame.draw.rect(s, c, (x - sc(1), y - sc(1), sc(2), sc(2)))
        elif kind == "twinkle":               # a four-pointed sparkle that pulses as it fades
            tw = 0.55 + 0.45 * abs(math.sin(q.life * 22 + q.size))
            ln = max(1, int(sc(q.size) * (0.5 + k) * tw))
            v = int(255 * min(1.0, k * 1.6))
            col = (v, v, v)
            self.add_glow(x, y, ln + sc(2), (int(35 * k), int(35 * k), int(32 * k)))
            pygame.draw.line(s, col, (x - ln, y), (x + ln, y), 1)
            pygame.draw.line(s, col, (x, y - ln), (x, y + ln), 1)
        elif kind == "ember":                 # a hot red speck that cools as it rises
            c = q.color
            f = 0.35 + 0.65 * k
            col = (int(c[0] * f), int(c[1] * f * f), int(c[2] * f * f))
            self.add_glow(x, y, sc(4), (int(90 * k), int(18 * k), int(6 * k)))
            pygame.draw.rect(s, col, (x - max(1, sc(q.size) // 2), y - max(1, sc(q.size) // 2), max(1, sc(q.size)), max(1, sc(q.size))))

    # ------------------------------------------------------------ HUD
    def tier_text(self, font, txt, rarity, default_col):
        """Weapon name lettered for its tier: Demonic = black with a red outline, Eldritch = black with green, Sacred = white."""
        spec = WP.TIER_TEXT.get(rarity)
        if not spec:
            return font.render(txt, True, default_col)
        col, out = spec
        key = ("tiertext", id(font), txt, rarity)
        img = self._tint.get(key)
        if img is None:
            base = font.render(txt, True, col)
            if out is None:
                img = base
            else:
                ol = font.render(txt, True, out)
                img = pygame.Surface((base.get_width() + 4, base.get_height() + 4), pygame.SRCALPHA)
                for dx, dy in ((-2, 0), (2, 0), (0, -2), (0, 2), (-1, -1), (1, 1), (-1, 1), (1, -1)):
                    img.blit(ol, (2 + dx, 2 + dy))
                img.blit(base, (2, 2))
            self._tint[key] = img
        return img

    def panel(self, s, rect, alpha=125):
        """The dark box behind menu rows, cards and labels: blended, dithered, or solid (GRAPHICS > TRANSPARENCY)."""
        mode = perf.transp
        if mode == "opaque":
            s.fill((8, 8, 14), rect)
            return
        cache = self._tint.setdefault("panelcache", {})
        ph = perf.dither_phase()
        key = (rect.size, alpha, mode, ph)
        bg = cache.get(key)
        if bg is None:
            if len(cache) > 400:
                cache.clear()
            bg = pygame.Surface(rect.size, pygame.SRCALPHA)
            bg.fill((8, 8, 14, alpha))
            if perf.dithering():
                bg = A.dithered(bg, phase=ph)
            cache[key] = bg
        s.blit(bg, rect.topleft)

    def weapon_card(self, s, wp, x, y, compare=None, title=None, alpha=None):
        B = WP.BRANDS[wp.brand]
        lines = [(self.mid, wp.name, ("tier", wp.rarity, wp.color)),
                 (self.small, "%s %s  -  LVL %d" % (wp.rarity_name, wp.st["label"], wp.level), (170, 175, 190)),
                 (self.small, [(wp.brand.upper(), B["color"]), ("  -  " + B["blurb"], (150, 150, 165))], None),
                 (self.small, WP.brand_summary(wp.brand), tuple(int(c_ * 0.8 + 40) for c_ in B["color"]))]
        for m in wp.mods:
            lines.append((self.small, "+ %s: %s" % (m["adj"], m["desc"]), (150, 220, 160)))
        st_ = wp.st
        fx_ = WP.TIER_FX.get(wp.rarity)
        if wp.rarity == WP.VOID and st_.get("doom"):
            lines.append((self.small, "DOOM: opens a vast black hole (pulls %.0f tiles), then a reactor-sized blast" % st_["void"],
                          (235, 235, 245)))
            lines.append((self.small, "       that destroys everything in it - including you, if you're close", (235, 235, 245)))
        elif wp.rarity == WP.VOID:
            lines.append((self.small, "VOID: hits open a black hole (pulls %.1f tiles), then explode"
                          % st_["void"], (235, 235, 245)))
        elif wp.rarity == WP.CHAOS:
            lines.append((self.small, "CHAOS: a new damage type every shot", wp.color))
        elif wp.rarity == WP.SACRED:
            lines.append((self.small, "SACRED: heals you %.0f integrity/s while wielded" % fx_["regen"], (255, 255, 255)))
        elif wp.rarity == WP.ELDRITCH:
            lines.append((self.small, "ELDRITCH: drains %.0f integrity/s while wielded, heals you %d%% of damage dealt"
                          % (-fx_["regen"], round(fx_["leech"] * 100)), (90, 255, 90)))
        elif wp.rarity == WP.DEMONIC:
            lines.append((self.small, "DEMONIC: burns you %.1f integrity/s while wielded, +%d%% damage"
                          % (-fx_["regen"], round(st_["demonic_bonus"] * 100)), (255, 70, 50)))
        if st_.get("smite"):
            lines.append((self.small, "SMITING: %d%% chance a hit calls down %s"
                          % (max(1, round(st_["smite"] * 100)), WP.SMITE_LABEL[st_["smite_kind"]]),
                          (255, 120, 50) if st_["smite_kind"] == "hellfire" else (255, 250, 220)))
        import damage as DM
        sec = DM.secondary(st_)
        main_ = st_["dtype"].upper() + ((" (%s)" % DM.AMMO_LABEL[st_["ammo"]]) if st_.get("ammo") else "")
        if wp.rarity == WP.CHAOS:
            main_ = "CHAOS - ANY OF THEM"
        lines.append((self.small, [("DAMAGE: ", (130, 135, 150)), (main_, DM.COLOR[st_["dtype"]] if wp.rarity != WP.CHAOS else wp.color)]
                      + [x_ for t in sec for x_ in (("  +  ", (130, 135, 150)), (t.upper(), DM.COLOR[t]))], None))
        if st_.get("shell"):
            n_ = max(1, st_["barrels"])
            lines.append((self.small, "SHELLS: %s  (%s)" % (WP.SHELLS[st_["shell"]]["label"],
                          ("one slug" if n_ == 1 else "%d slugs, one per barrel" % n_)), (255, 215, 150)))
        elif WP.is_shotgun(wp.arch):
            lines.append((self.small, "SHELLS: Buckshot", (255, 215, 150)))
        if st_.get("barrels"):
            lines.append((self.small, "Break-action: all %d barrels fire at once, reload every shot" % st_["barrels"], (255, 200, 120)))
        if st_.get("ammo"):
            lines.append((self.small, "AMMO: " + {"pen": "Penetrating Core  (+2 pierce, x1.35 robots & constructs)",
                                                   "exp": "Expanding  (x1.35 undead & mutants, x0.75 robots & constructs)"}[st_["ammo"]],
                          (230, 230, 235)))
        if st_.get("salvo"):
            lines.append((self.small, "Fires %d-missile homing barrages" % st_["salvo"], (255, 200, 120)))
        if st_.get("cluster"):
            lines.append((self.small, "Shells burst into %d bouncing bomblets" % st_["cluster"], (255, 200, 120)))
        if st_.get("chain"):
            lines.append((self.small, "Lightning chains %d targets, ricochets %d walls" % (st_["chain"], st_["bounce"]), (170, 190, 255)))
        if st_["proj"] == "wave":
            lines.append((self.small, "Rings sweep a %d deg cone, hitting everything" % round(math.degrees(st_["cone"] * 2)), (235, 160, 255)))
        if wp.st.get("heavy", 1.0) > 1.0:
            lines.append((self.small, "LIGHT: +%d%% move speed" % round((wp.st["heavy"] - 1) * 100), (140, 230, 255)))
        if wp.st.get("heavy", 1.0) < 1.0:
            extra = "  -  spins up" if wp.st.get("spinup") else ("  -  pierces %d walls" % wp.st["wallpierce"] if wp.st.get("wallpierce") else "")
            lines.append((self.small, "HEAVY: -%d%% move speed%s" % (round((1 - wp.st["heavy"]) * 100), extra), (255, 170, 90)))
        stats = wp.card_lines()
        other = dict(compare.card_lines()) if compare else {}
        h = sc(12) + sum(f.get_height() + sc(2) for f, _, _ in lines) + sc(22) * 2 + (sc(20) if title else 0)
        widest = max(sum(f.size(p_)[0] for p_, _ in t_) if isinstance(t_, list) else f.size(t_)[0] for f, t_, _ in lines)
        if title:
            widest = max(widest, self.small.size(title)[0])
        wdt = max(sc(370), min(widest + sc(24), min(sc(520), W - sc(20))))   # grow a little for long lines, then shrink them
        rect = pygame.Rect(x, y, wdt, h)
        room = wdt - sc(24)
        self.panel(s, rect, alpha or 125)
        pygame.draw.rect(s, wp.color, (x, y, sc(4), h))
        cy = y + sc(6)
        if title:
            s.blit(self.render_fit(self.small, title, (255, 220, 120), room), (x + sc(12), cy))
            cy += sc(20)
        for f, txt, col in lines:
            if isinstance(txt, list):          # multi-coloured line: [(text, colour), ...]
                self.blit_parts(s, f, txt, x + sc(12), cy, room)
            elif isinstance(col, tuple) and col and col[0] == "tier":
                s.blit(self.fit(self.tier_text(f, txt, col[1], col[2]), room + sc(4)), (x + sc(10), cy - 2))
            else:
                s.blit(self.render_fit(f, txt, col, room), (x + sc(12), cy))
            cy += f.get_height() + sc(2)
        cx = x + sc(12)
        for i, (lbl, val) in enumerate(stats):
            col = (230, 230, 230)
            if compare and lbl in other:
                try:
                    mine, theirs = float(val.split("/")[0].split("s")[0].split(" ")[0]), float(other[lbl].split("/")[0].split("s")[0].split(" ")[0])
                    better = mine < theirs if lbl == "RELOAD" else mine > theirs
                    if abs(mine - theirs) > 1e-6:
                        col = (110, 255, 120) if better else (255, 100, 90)
                except ValueError:
                    pass
            col_x = cx + (i % 3) * sc(118)
            row_y = cy + (i // 3) * sc(22)
            s.blit(self.render_fit(self.small, lbl, (130, 135, 150), sc(52)), (col_x, row_y))
            s.blit(self.small.render(val, True, col), (col_x + sc(56), row_y))
        return rect

    def draw_player_hud(self, s, p, right=False):
        w = self.world
        bw = sc(180)
        c = self.PLAYER_COLORS[p.idx % 4] if len(w.players) > 1 else (150, 210, 230)
        tag = (self.pname(p) + "  ") if len(w.players) > 1 else ""
        label = self.font.render("%sINTEGRITY  %d / %d" % (tag, max(0, p.hp), p.max_hp) if p.alive else "%sDOWN" % tag, True, c)
        x = W - sc(16) - max(bw + sc(4), label.get_width()) if right else sc(16)
        y = sc(260) if right else sc(14)
        s.blit(label, (x, y))
        pygame.draw.rect(s, (20, 20, 28), (x, y + sc(18), bw + sc(4), sc(14)))
        frac = max(0.0, p.hp / p.max_hp)
        col = ((60, 220, 255), (70, 240, 200), (255, 215, 90), (190, 140, 255))[p.idx % 4] if frac > 0.35 else (255, 70, 50)
        pygame.draw.rect(s, col, (x + sc(2), y + sc(20), int(bw * frac), sc(10)))
        by = y + sc(40)
        for kind, (mag, left) in sorted(p.buffs.items()):
            title, bcol = WP.BUFFS[kind][0], WP.BUFFS[kind][1]
            s.blit(self.small.render("%s  %.0fs" % (title, left), True, bcol), (x, by))
            pygame.draw.rect(s, bcol, (x, by + sc(15), int(bw * min(1.0, left / 20)), sc(3)))
            by += sc(22)
        if p.perm_dmg > 1.001:
            s.blit(self.small.render("CALIBRATED  +%d%% dmg" % round((p.perm_dmg - 1) * 100), True, (255, 180, 80)), (x, by))
            by += sc(22)
        for su in p.equipped():
            s.blit(self.small.render(su.name, True, su.color), (x, by))
            if su.kind in SU.SHIELDS:
                cap = max(1, su.p["capacity"])
                k = 1 - su.down / su.p["recharge"] if su.down > 0 else su.charge / cap
                pygame.draw.rect(s, (30, 34, 44), (x, by + sc(16), bw, sc(4)))
                pygame.draw.rect(s, (90, 90, 120) if su.down > 0 else (110, 200, 255) if su.kind == "shield" else SU.KINDS[su.kind]["color"],
                                 (x, by + sc(16), int(bw * k), sc(4)))
            elif su.kind == "medbot" and su.healing:
                s.blit(self.small.render("+%.1f/s" % su.p["heal"], True, (120, 255, 150)), (x + bw - sc(40), by))
            elif su.kind in ("mgturret", "mortar"):
                if su.rebuild_t > 0:
                    st_txt, st_col = "REBUILD %.0fs" % su.rebuild_t, (255, 140, 90)
                elif su.deployed is not None:
                    st_txt, st_col = "DEPLOYED %d/%d" % (max(0, su.deployed.hp), su.p["hp"]), (170, 220, 120)
                else:
                    st_txt, st_col = "[B] DEPLOY" if self.on_pad(p) else "[F] DEPLOY", (200, 200, 160)
                im_ = self.small.render(st_txt, True, st_col)
                s.blit(im_, (x + bw - im_.get_width(), by))
            by += sc(22)
        # always-on weapon readout: name, ammo, stowed gun. The full card only fades in after a swap / pickup.
        wp = p.weapon
        name_img = self.tier_text(self.mid, wp.name, wp.rarity, wp.color)
        bx = W - sc(16) - max(sc(220), name_img.get_width()) if right else sc(16)
        top = H - sc(108)
        s.blit(name_img, (bx, top))
        ax, ay = bx, top + sc(34)
        oy_ = top + sc(80)
        # (the gun card that used to pop up here on a pickup or swap is gone: the message line says what you took)
        if wp.reload_t > 0:
            k = 1 - wp.reload_t / wp.st["reload"]
            s.blit(self.mid.render("RELOADING", True, (255, 200, 90)), (ax, ay))
            pygame.draw.rect(s, (40, 40, 50), (ax, ay + sc(30), sc(150), sc(6)))
            pygame.draw.rect(s, (255, 200, 90), (ax, ay + sc(30), int(sc(150) * k), sc(6)))
        else:
            inf = "infinite" in p.buffs
            txt = "INF" if inf else "%d / %d" % (wp.ammo, wp.st["mag"])
            s.blit(self.ammo_font.render(txt, True, (240, 240, 240) if wp.ammo or inf else (255, 80, 70)), (ax, ay - sc(4)))
        other = p.weapons[1 - p.cur]
        s.blit(self.small.render("%s  %s" % ("[Y]" if self.on_pad(p) else "[Q]", other.name), True,
                                 tuple(int(c_ * 0.7) for c_ in other.color)), (ax, oy_))
        # a barrel / your turret in reach: say what E / A will do with it
        tg = getattr(w, "pickup_by", {}).get(p.idx)
        if tg is not None and tg[0] in ("barrel", "turret") and p.alive:
            key = "[A]" if self.on_pad(p) else "[E]"
            if tg[0] == "barrel":
                bx_, by_ = tg[1][0] + 0.5, tg[1][1] + 0.5
                elem = w.barrel_kind.get(tg[1], "chem")
                name = {"fire": "Fire Barrel", "chem": "Chem Barrel", "rad": "Rad Barrel", "shrap": "Shrapnel Barrel"}.get(elem, "Barrel")
                txt, col = "%s  PICK UP %s" % (key, name), SU.ELEMENT_COLOR.get(elem, (230, 230, 230))
            else:
                bx_, by_ = tg[1].x, tg[1].y
                if p.gear[p.sel] is None:
                    txt, col = "%s  PACK UP %s  ->  slot %d" % (key, tg[1].mod.label, p.sel + 1), (170, 230, 140)
                else:
                    txt, col = "Select an empty slot (%s) to pack up the %s" % ("D-PAD" if self.on_pad(p) else "1-4", tg[1].mod.label), (255, 170, 130)
            ox, oy = self.last_o
            gx, gy = to_screen(bx_, by_, 1.6)
            img = self.render_fit(self.font, txt, col, W - sc(40))
            r_ = img.get_rect(midbottom=(gx + ox, gy + oy - sc(8)))
            self.panel(s, r_.inflate(sc(14), sc(8)), 190)
            s.blit(img, r_)
        # nearby loot: a one-line tag over it (no card - full stats are in GEAR & BACKPACK)
        lt = w.near_loot_by.get(p.idx)
        if lt is not None and p.alive:
            ox, oy = self.last_o
            gx, gy = to_screen(lt.x, lt.y, 1.1)
            key = "[A]" if self.on_pad(p) else "[E]"
            who = (self.pname(p) + " ") if len(w.players) > 1 else ""
            it = lt.item
            txt = "%s%s  TAKE  -  %s %s" % (who, key, it.rarity_name, it.name)
            img = self.render_fit(self.small, txt, it.color, W - sc(40))
            r_ = img.get_rect(midbottom=(gx + ox, gy + oy - sc(6)))
            r_.clamp_ip(pygame.Rect(sc(6), sc(60), W - sc(12), H - sc(70)))
            self.panel(s, r_.inflate(sc(12), sc(6)), 190)
            s.blit(img, r_)

    def draw_team(self, s, others):
        """Net play: a slim integrity bar for each of the other players, under your own."""
        y = sc(54)
        for p in others:
            c = self.PLAYER_COLORS[p.idx % 4]
            txt = "%s  %s" % (self.pname(p), CH.CHARS[p.char]["name"]) + ("" if p.alive else "  -  DOWN")
            img = self.small.render(txt, True, c)
            s.blit(img, (sc(16), y))
            frac = max(0.0, p.hp / p.max_hp) if p.alive else 0.0
            pygame.draw.rect(s, (20, 20, 28), (sc(16), y + sc(14), sc(120), sc(6)))
            pygame.draw.rect(s, c, (sc(17), y + sc(15), int(sc(118) * frac), sc(4)))
            y += sc(26)

    def draw_dpad_faded(self, s, p, cx, cy):
        """The D-pad cross, shown after a D-pad press and faded out over its last half second."""
        a = min(1.0, p.dpad_t / 0.5)
        if a >= 1.0:
            self.draw_dpad(s, p, cx, cy)
            return
        bw, bh = sc(420), sc(300)
        layer = pygame.Surface((bw, bh), pygame.SRCALPHA)
        self.draw_dpad(layer, p, bw // 2, bh // 2)
        layer.fill((255, 255, 255, int(255 * a)), special_flags=pygame.BLEND_RGBA_MULT)
        s.blit(layer, (cx - bw // 2, cy - bh // 2))

    def draw_dpad(self, s, p, cx, cy):
        """The four module slots as a D-pad cross: icon, cooldown dimming, a flash when used."""
        b = sc(40)
        for k, (dx, dy) in enumerate(((0, -1), (1, 0), (0, 1), (-1, 0))):
            rect = pygame.Rect(0, 0, b, b)
            rect.center = (cx + dx * (b + sc(4)), cy + dy * (b + sc(4)))
            su = p.gear[k]
            self.panel(s, rect, 150)
            if su is None:
                pygame.draw.rect(s, (60, 64, 76), rect, 1)
                continue
            sp = self.spr[su.sprite]
            icon = self.inv_icon(sp.get(sp.first_anim, 0, 0), b, b)
            busy = 0.0
            if su.kind in ("core", "jets", "decoy") and su.cd > 0:
                busy = min(1.0, su.cd / max(0.1, su.p.get("cooldown", 1.0)))
            elif su.kind == "skull" and su.state != "idle":
                busy = 1.0
            elif su.kind == "grenade" and su.cd > 0:
                busy = min(1.0, su.cd / su.p["cooldown"])
            elif su.kind in SU.SHIELDS and su.down > 0:
                busy = su.down / su.p["recharge"]
            s.blit(icon, icon.get_rect(center=rect.center))
            if busy > 0:
                sh = pygame.Surface((b, int(b * busy)), pygame.SRCALPHA)
                sh.fill((0, 0, 0, 160))
                s.blit(sh, (rect.x, rect.bottom - int(b * busy)))
            col = su.color
            if su.kind in ("mgturret", "mortar") and su.deployed is not None:
                col = (120, 230, 120)
            pygame.draw.rect(s, (255, 255, 255) if su.flash > 0 else col, rect, max(1, sc(2)))
        k = p.sel
        dx, dy = ((0, -1), (1, 0), (0, 1), (-1, 0))[k]
        rect = pygame.Rect(0, 0, b, b)
        rect.center = (cx + dx * (b + sc(4)), cy + dy * (b + sc(4)))
        pygame.draw.rect(s, (255, 230, 120), rect.inflate(sc(6), sc(6)), max(2, sc(3)))
        su = p.gear[k]
        if su is not None:
            nm = self.fit(self.small_text(su.label, (255, 230, 120), 0.75), sc(220))
            s.blit(nm, (cx - nm.get_width() // 2, cy - b * 1.5 - sc(10) - nm.get_height()))
        hint = self.small_text("D-PAD select   B / RB use" if self.on_pad(p) else "1-4 select   F use", (120, 125, 140), 0.75)
        s.blit(hint, (cx - hint.get_width() // 2, cy + b * 1.5 + sc(10)))

    def draw_hud(self, s):
        w = self.world
        mine = self.local_players()
        for k, p in enumerate(mine):
            self.draw_player_hud(s, p, right=k == 1)
        if self.net is not None:
            self.draw_team(s, [p for p in w.players if p not in mine])
        for p in mine:
            if p.alive and any(p.gear) and p.dpad_t > 0:
                if len(mine) > 1:
                    self.draw_dpad_faded(s, p, W / 2 + (-sc(150) if p.idx == 0 else sc(150)), H - sc(90))
                else:
                    self.draw_dpad_faded(s, p, W - sc(90), H - sc(110))
        scr = self.mid.render("%07d" % w.score, True, (240, 240, 240))
        s.blit(scr, (W / 2 - scr.get_width() / 2, sc(10)))
        info = self.font.render(("SECTOR %d   -   SPAWNERS %d   -   find the exit portal" % (w.depth, len(w.spawners))) if w.spawners
                                else ("SECTOR %d   -   find the exit portal" % w.depth), True, (160, 170, 190))
        s.blit(info, (W / 2 - info.get_width() / 2, sc(38)))
        self.draw_minimap(s)
        self.draw_down_arrows(s)
        if len(w.players) == 1 and self.state == "play" and self.net is None and int(self.time * 0.5) % 2 == 0:
            hint = self.small.render("P2: press BACK / SELECT on a controller to pick a body and join", True, (90, 200, 200))
            s.blit(hint, (W / 2 - hint.get_width() / 2, H - sc(22)))
        # messages
        my = int(H * 0.66)
        for txt, col, t in reversed(w.messages):
            img = self.font.render(txt, True, col)
            img.set_alpha(int(255 * min(1.0, t)))
            s.blit(img, (W / 2 - img.get_width() / 2, my))
            my -= sc(24)
        for b in w.bosses:
            if not b.awake:
                continue
            bw_, bh_ = sc(600), sc(14)
            bx_, by_ = W / 2 - bw_ / 2, sc(64)
            title = self.mid.render(b.title, True, b.color)
            s.blit(title, (W / 2 - title.get_width() / 2, by_))
            pygame.draw.rect(s, (25, 10, 10), (bx_, by_ + sc(30), bw_, bh_))
            pygame.draw.rect(s, b.color, (bx_ + sc(2), by_ + sc(32), int((bw_ - sc(4)) * max(0, b.hp) / b.maxhp), bh_ - sc(4)))
            for f in (0.33, 0.66):
                pygame.draw.line(s, (0, 0, 0), (bx_ + bw_ * f, by_ + sc(30)), (bx_ + bw_ * f, by_ + sc(30) + bh_), max(1, sc(2)))
            break
        if w.bosses and not any(b.awake for b in w.bosses):
            pass
        elif w.bosses:
            hint = self.small.render("the portal is sealed until the guardian falls", True, (255, 140, 120))
            s.blit(hint, (W / 2 - hint.get_width() / 2, sc(112)))
        name, t = self.banner
        if t > 0:
            img = self.big.render(name, True, (230, 240, 255))
            img.set_alpha(int(255 * min(1.0, t)))
            s.blit(img, (W / 2 - img.get_width() / 2, H * 0.28))

    def draw_minimap(self, s):
        w = self.world
        L = w.level
        mm = self.minimap
        for x, y in w.explore_dirty:
            c = (120, 128, 150, 230) if L.solid[L.i(x, y)] == 1 else (45, 50, 62, 200)
            mm.set_at(((y - x) + L.W, (x + y) // 2), c)
        w.explore_dirty.clear()
        scale = 1.6 * S
        out = pygame.transform.scale(mm, (int(mm.get_width() * scale), int(mm.get_height() * scale)))
        left, top = W - out.get_width() - sc(12), sc(12)

        def mpos(x, y):
            return (left + ((y - x) + L.W) * scale, top + (x + y) / 2 * scale)
        bg = pygame.Surface(out.get_size(), pygame.SRCALPHA)
        bg.fill((0, 0, 0, 110))
        s.blit(bg, (left, top))
        s.blit(out, (left, top))
        ex, ey = L.exit
        if w.explored[L.i(int(ex), int(ey))] and int(self.time * 3) % 2:
            pygame.draw.circle(s, (80, 220, 255), mpos(ex, ey), sc(3))
        for sp in w.spawners:
            if w.explored[L.i(int(sp.x), int(sp.y))]:
                pygame.draw.circle(s, (150, 255, 80), mpos(sp.x, sp.y), sc(2))
        for pl in w.players:
            c = (255, 255, 255) if len(w.players) == 1 else self.PLAYER_COLORS[pl.idx % 4]
            if pl.alive:
                pygame.draw.circle(s, c, mpos(pl.x, pl.y), sc(2.5))
            else:                                        # downed: a big blinking blip, easy to spot
                cc = self.PLAYER_COLORS[pl.idx % 4]
                if int(self.time * 3) % 2:
                    pygame.draw.circle(s, cc, mpos(pl.x, pl.y), sc(5))
                pygame.draw.circle(s, cc, mpos(pl.x, pl.y), sc(8), max(1, sc(1.5)))

    # ------------------------------------------------------------ title: pages, settings, the story intro
    TITLE_PAGES = {
        "main": (("local", "LOCAL PLAY"), ("online", "ONLINE PLAY"), ("settings", "SETTINGS"), ("update", "UPDATE"),
                 ("quit", "QUIT")),
        "update": (("install", "DOWNLOAD AND INSTALL"), ("back", "BACK")),
        "local": (("start", "START RUN"), ("back", "BACK")),
        "online": (("host", "HOST NET GAME"), ("join", "JOIN NET GAME"), ("back", "BACK")),
        "settings": (("graphics", "GRAPHICS"), ("numbers", "DAMAGE NUMBERS"),
                     ("sound", "SOUND VOLUME"), ("music", "MUSIC VOLUME"), ("fullscreen", "FULLSCREEN"),
                     ("intro", "STORY AT STARTUP"), ("story", "TELL ME A NEW STORY"), ("back", "BACK")),
        "graphics": (("demand", "RESOLUTION"), ("particles", "PARTICLES"), ("weather", "WEATHER"),
                     ("transp", "TRANSPARENCY"), ("perf", "SHOW DEMAND / FPS"), ("back", "BACK")),
        "pause": (("resume", "RESUME"), ("gear", "GEAR & BACKPACK"), ("settings", "SETTINGS"), ("quit_title", "QUIT TO TITLE")),
    }
    PAGE_TITLES = {"local": "LOCAL PLAY", "online": "ONLINE PLAY", "settings": "SETTINGS", "graphics": "GRAPHICS",
                   "update": "UPDATE"}
    SETTING_PAGES = ("settings", "graphics")       # pages of rows with values (LEFT / RIGHT change them)
    SETTINGS = ("demand", "particles", "weather", "transp", "perf", "numbers", "sound", "music", "fullscreen", "intro")
    SETTING_HELP = {
        "perf": "A corner readout of the demand mode really running, its sprite size, resolution and frame rate (F3 any time).",
        "numbers": "Coloured damage numbers over whatever you hit (also Q / Y on the pause screen).",
        "sound": "Volume of gunfire, monsters and everything else.",
        "music": "Volume of the soundtrack.",
        "fullscreen": "Fill the screen, or play in a window (F11 any time).",
        "intro": "Show a new escape story every time the game starts.",
        "graphics": "Resolution, particles, weather and transparency - how hard this machine works.",
        "particles": "Sparks, smoke, blood and gibs: what share of them this machine draws. Graphics only.",
        "weather": "The snow, ash and embers drifting over the screen (OFF for none).",
        "transp": "See-through things (glows, beams, smoke, shadows, panels, walls in front of you): blended; a checker "
                  "pattern flipped every frame (HIGH-SPEED DITHER); a still checker (DITHERED); or solid (OPAQUE).",
        "story": "Generate a fresh escape story and play it now.",
        "back": "Settings are saved as you change them.",
    }

    def menu_page(self):
        """The menu page on screen: a title page, or the pause screen's menu / settings."""
        if self.state == "pause":
            return "pause" if self.pause_page == "menu" else ("graphics" if self.pause_page == "graphics" else "settings")
        return self.title_page

    def page_items(self, page):
        items = list(self.TITLE_PAGES[page])
        if page == "settings":
            if self.state == "pause":
                items = [it for it in items if it[0] != "story"]
        elif page == "graphics":
            if perf.needs_restart():
                items.insert(1, ("restart", "RESTART NOW TO APPLY"))
        elif page == "pause" and self.net is not None:
            items[-1] = ("quit_title", "LEAVE NET GAME")
        elif page == "main":
            st = self.updater.status
            if st == "off" and not self.updater.git:     # offline (a development copy shows why it won't update)
                items = [it for it in items if it[0] != "update"]
            elif st in ("available", "done"):
                items = [("update", "UPDATE AVAILABLE") if it[0] == "update" else it for it in items]
        elif page == "update":
            st = self.updater.status
            if st == "available":
                items = [("install", "DOWNLOAD AND INSTALL"), ("back", "BACK")]
            elif st == "done":
                items = [("restart", "RESTART NOW")]
            elif st in ("checking", "downloading"):
                items = [("wait", "PLEASE WAIT...")]
            else:
                items = [("recheck", "CHECK AGAIN"), ("back", "BACK")]
        return items

    # ---- the pause screen: gear (the backpack grid) <-> menu <-> settings
    def open_pause(self, page="gear"):
        self.state, self.pause_page, self.menu_i = "pause", page, 0
        self._quit_arm = -99.0

    def toggle_pause(self):
        """START: in and out of the gear page."""
        if self.state == "play":
            self.open_pause("gear")
        elif self.state == "pause" and self.pause_page == "gear":
            self.state = "play"

    def pause_escape(self):
        """ESC: gear -> menu, settings -> menu, menu -> back to the game."""
        if self.pause_page == "menu":
            self.state = "play"
        else:
            self.pause_page, self.menu_i = "menu", 0
        sfx.play("tink", 0.5)

    def pause_menu_button(self):
        return pygame.Rect(int(W / 2 - sc(260)), H - sc(64), sc(520), sc(34))

    def pause_input(self):
        """Pause-screen input for the menu / settings pages (local and net games alike).
        True when it took this frame's input, so the backpack grid and the game don't see it."""
        if self.pause_page == "gear":
            click = False
            if self.inputs[0].keyboard:
                down = pygame.mouse.get_pressed()[0]
                click = down and not self._mouse_was and self.pause_menu_button().collidepoint(pygame.mouse.get_pos())
                self._mouse_was = down
            if self.any_pressed("menu") or click:
                self.pause_page, self.menu_i = "menu", 0
                sfx.play("tink", 0.5)
                return True
            return False
        if self.any_pressed("menu"):              # TAB / SELECT: back to the gear page
            self.pause_page = "gear"
            sfx.play("tink", 0.5)
            return True
        self.update_title(0.0)
        return True

    def quit_to_title(self):
        if self.net is not None:
            self.leave_net()
            return
        self.save_best()
        self.world = None
        self.transition = 0.0
        self.state, self.title_page, self.menu_i = "title", "main", 0
        self.pause_page = "gear"
        sfx.stop_loops()
        sfx.music("requiem")

    def menu_back(self):
        if self.state == "pause":
            if self.pause_page == "graphics":
                self.pause_page, self.menu_i = "settings", 0
            elif self.pause_page == "settings":
                self.pause_page, self.menu_i = "menu", 2
            else:
                self.state = "play"
            sfx.play("tink", 0.5)
        elif self.title_page == "graphics":
            self.title_go("settings")
            self.menu_i = 0
        else:
            self.title_go("main")

    def update_caption(self):
        import assets
        pygame.display.set_caption("Skulls & Stuff   [%s demand - %s sprites]" % (
            perf.MODES[perf.local]["label"], perf.size_word(assets.TILE_W)))

    def toggle_perf(self):
        self.show_perf = not self.show_perf
        self.save_settings()

    def draw_perf(self, s):
        """The corner readout: what's really running, so there's no guessing."""
        import assets
        dm = perf.MODES[perf.local]
        fps = self._clock.get_fps() if self._clock else 0.0
        w = self.world if self.state not in ("title", "intro") else None
        lines = [("DEMAND %s" % dm["label"], (120, 230, 255)),
                 ("%s sprites (tile %d px)  -  drawing at %d x %d" % (perf.size_word(assets.TILE_W),
                                                                     assets.TILE_W, W, H), (215, 220, 230)),
                 ("%.0f FPS   update %.1f ms   draw %.1f ms" % (fps, self._perf[0], self._perf[1]), (215, 220, 230)),
                 ("particles %d%%   gibs %d%%   weather %d%%" % (100 * dm["keep"], 100 * dm["gibs"], 100 * dm["weather"])
                  + ("   (%d particles, %d gibs, %d monsters now)" % (len(w.particles), len(w.gibs), len(w.enemies)) if w else ""),
                  (170, 180, 200))]
        if perf.needs_restart():
            lines.append(("sprite size changes when you restart", (255, 170, 90)))
        imgs = [self.small.render(t, True, c) for t, c in lines]
        bw = max(i.get_width() for i in imgs) + sc(16)
        bh = sum(i.get_height() + sc(2) for i in imgs) + sc(10)
        r = pygame.Rect(W - bw - sc(10), H - bh - sc(30), bw, bh)
        self.panel(s, r, 200)
        y = r.y + sc(5)
        for i in imgs:
            s.blit(i, (r.x + sc(8), y))
            y += i.get_height() + sc(2)

    def draw_pause_menu(self, s):
        self.overlay(s, 200)
        page = self.menu_page()
        self.center_text(s, self.big, self.PAGE_TITLES[page] if page in self.SETTING_PAGES else ("MENU" if self.net is not None else "PAUSED"),
                         sc(48), (235, 240, 255))
        if self.net is not None:
            self.center_text(s, self.small, "The game keeps running for everyone while you're in here", sc(92), (255, 170, 130))
        self.draw_menu_items(s)
        if page in self.SETTING_PAGES:
            self.draw_title_settings(s)
            hint = "UP / DOWN choose   -   LEFT / RIGHT change   -   %s back" % ("B" if self.on_pad() else "ESC")
        else:
            key = self.page_items(page)[self.menu_i][0]
            if key == "quit_title" and self.time - self._quit_arm < 3.0:
                self.center_text(s, self.font, "This run will end. Select it again to confirm." if self.net is None else
                                 "Select it again to leave the game.", H - sc(48), (255, 140, 120))
            hint = ("D-PAD choose   -   A select   -   B resume   -   SELECT gear" if self.on_pad() else
                    "UP / DOWN choose   -   ENTER select   -   ESC resume   -   TAB gear")
        self.center_text(s, self.small, hint, H - sc(14), (200, 190, 140))

    def title_go(self, page):
        """Switch title page; going back to the main menu highlights the page you came from."""
        if self.state == "pause":                 # the pause menu's SETTINGS / GEAR
            self.pause_page, self.menu_i = page, 0
            sfx.play("tink", 0.5)
            return
        keys = [k for k, _ in self.TITLE_PAGES["main"]]
        self.menu_i = keys.index(self.title_page) if page == "main" and self.title_page in keys else 0
        self.title_page = page
        sfx.play("tink", 0.5)

    def end_intro(self):
        self.state, self.title_page, self.menu_i = "title", "main", 0
        sfx.play("start", 0.7)

    def toggle_fullscreen(self):
        try:
            pygame.display.toggle_fullscreen()
            self.fullscreen = not self.fullscreen
        except pygame.error:
            pass

    def setting_value(self, key):
        if key == "demand":
            return perf.MODES[perf.local]["label"]
        if key == "particles":
            return "%d%%" % round(perf.particles * 100)
        if key == "weather":
            return "%d%%" % round(perf.weather * 100) if perf.weather > 0 else "OFF"
        if key == "transp":
            return perf.TRANSP_LABEL[perf.transp]
        if key == "perf":
            return "ON" if self.show_perf else "OFF"
        if key in ("sound", "music"):
            return "%d%%" % round(100 * (self.sound_vol if key == "sound" else self.music_vol))
        return "ON" if {"numbers": self.damage_numbers, "fullscreen": self.fullscreen, "intro": self.intro_on}[key] else "OFF"

    def change_setting(self, key, d, wrap=False):
        """LEFT / RIGHT (d = -1 / +1) on a settings row; A / ENTER / click steps it and wraps round."""
        if key == "demand":
            i = perf.ORDER.index(perf.local) + d
            if not wrap and not 0 <= i < len(perf.ORDER):
                return
            perf.local = perf.ORDER[i % len(perf.ORDER)]
            perf.apply_preset(perf.local)               # fills in its particles / weather / transparency
            self.update_caption()
        elif key in ("particles", "weather"):
            steps = perf.PARTICLE_STEPS if key == "particles" else perf.WEATHER_STEPS
            v = perf.step(steps, getattr(perf, key), -d, wrap)     # RIGHT = more
            if v is None:
                return
            setattr(perf, key, v)
        elif key == "transp":
            v = perf.step(perf.TRANSP, perf.transp, d, wrap)
            if v is None:
                return
            perf.transp = v
            self._tint.pop("panelcache", None)
        elif key == "perf":
            self.show_perf = not self.show_perf
        elif key in ("sound", "music"):
            v = round((self.sound_vol if key == "sound" else self.music_vol) + 0.1 * d, 1)
            if wrap and v > 1.0:
                v = 0.0
            v = max(0.0, min(1.0, v))
            if key == "sound":
                self.sound_vol = v
                sfx.set_levels(sound=v)
            else:
                self.music_vol = v
                sfx.set_levels(music_=v)
        elif key == "numbers":
            self.toggle_numbers()
            return
        elif key == "fullscreen":
            self.toggle_fullscreen()
        elif key == "intro":
            self.intro_on = not self.intro_on
        self.save_settings()
        sfx.play("swap", 0.6)

    def menu_mouse(self, rects):
        """The mouse on a menu: pointing at a box highlights it, clicking it picks it. Returns the click position."""
        if not self.inputs[0].keyboard:
            return None
        down = pygame.mouse.get_pressed()[0]
        pos = pygame.mouse.get_pos()
        over = next((i for i, r in enumerate(rects) if r.collidepoint(pos)), None)
        if over is not None and pos != self._mouse_pos:
            self.menu_i = over
        self._mouse_pos = pos
        clicked = down and not self._mouse_was and over is not None
        self._mouse_was = down
        if clicked:
            self.menu_i = over
            return pos
        return None

    def update_title(self, dt):
        page = self.menu_page()
        items = self.page_items(page)
        self.menu_i = min(self.menu_i, len(items) - 1)
        if page == "local":
            for i, inp_ in enumerate(self.inputs[:2]):
                self.pick_char(i, inp_)
        if self.any_pressed("nav_up") or self.any_pressed("nav_down"):
            self.menu_i = (self.menu_i + (1 if self.any_pressed("nav_down") else -1)) % len(items)
            sfx.play("tink", 0.5)
        rects = self.title_menu_rects()
        click = self.menu_mouse(rects)
        key = items[self.menu_i][0]
        if page in self.SETTING_PAGES and key in self.SETTINGS and click is None:
            d = self.any_pressed("nav_right") - self.any_pressed("nav_left")
            if d:
                self.change_setting(key, d)
        if click is not None or any(("start" in i.pressed or "a" in i.pressed or "confirm" in i.pressed) for i in self.inputs):
            self.title_select(key, click, rects[self.menu_i])
        elif self.any_pressed("deploy") and page != "main":
            self.menu_back()

    def title_select(self, key, click=None, rect=None):
        page = self.menu_page()
        if page in self.SETTING_PAGES and key in self.SETTINGS:
            left = click is not None and rect.right - sc(190) <= click[0] < rect.right - sc(130)   # the "<" steps down
            self.change_setting(key, -1 if left else 1, wrap=True)
        elif key in ("local", "online", "settings", "graphics"):
            self.title_go(key)
        elif key == "update":
            if self.updater.status in ("idle", "error", "current"):
                self.updater.check()
            self.title_go("update")
        elif key == "recheck":
            self.updater.check()
            sfx.play("tink", 0.5)
        elif key == "install":
            self.updater.install()
            sfx.play("start")
        elif key == "back":
            self.menu_back()
        elif key == "resume":
            self.state = "play"
        elif key == "gear":
            self.pause_page = "gear"
            sfx.play("tink", 0.5)
        elif key == "quit_title":
            if self.time - self._quit_arm < 3.0:
                self.quit_to_title()
            else:
                self._quit_arm = self.time
                sfx.play("tink", 0.7)
        elif key == "restart":
            self.save_settings()
            self.save_best()
            if self.net is not None:
                self.leave_net()
            self.restart_req = self.quit_req = True
        elif key == "quit":
            self.quit_req = True
        elif key == "story":
            self.story = STORY.generate()
            self.state, self.intro_t, self._intro_typed = "intro", 0.0, 0
        elif key == "start":
            sfx.play("start")
            self.new_world(1)
            self.state = "play"
        elif key == "host":
            sfx.play("start")
            try:
                self.net = NP.HostSession(self)
            except OSError as ex:
                self.net = None
                self.title_msg = ("Can't host a game here: %s" % (ex.strerror or ex), 8.0)
        elif key == "join":
            sfx.play("start")
            self.net = NP.JoinScreen(self)

    # the startup cards, before the story: the warnings, then a word from the management
    SPLASH = (
        ("legal", 9.0),
        ("drugs", 3.5),
    )
    SPLASH_MIN = 0.6            # a press only skips a card after it has been up this long (no skipping by accident)
    SPLASH_FADE = 0.45
    LEGAL = (
        ("WARNING", None),
        ("CONTENT", "This game contains poorly drawn violence: skeletons, crude robots, mutants, gore, "
                    "explosions and a great deal of falling apart. None of it is real. Please do not try any of it at home."),
        ("PHOTOSENSITIVITY", "Flashing lights, explosions, lightning and rapidly changing patterns appear throughout this "
                             "game. A small number of people may have seizures when exposed to certain lights or patterns, "
                             "even with no history of epilepsy. If you or anyone in your family has an epileptic condition, "
                             "talk to a doctor before playing. Stop playing at once and see a doctor if you feel dizzy, "
                             "or have blurred vision, eye or muscle twitches, disorientation, loss of awareness, or any "
                             "involuntary movement. Play in a well-lit room, sit back from the screen and take breaks."),
        ("", "Any resemblance to actual skeletons, living or dead, is purely coincidental."),
    )

    def update_splash(self, dt):
        self.splash_t += dt
        _, dur = self.SPLASH[self.splash_i]
        click = self.menu_mouse([pygame.Rect(0, 0, W, H)])
        pressed = click is not None or any(k in i.pressed for i in self.inputs for k in ("start", "a", "confirm", "deploy"))
        if self.splash_t >= dur or (pressed and self.splash_t >= self.SPLASH_MIN):
            self.splash_i += 1
            self.splash_t = 0.0
            if self.splash_i >= len(self.SPLASH):
                self.end_splash()

    def end_splash(self):
        self.state = self.splash_next
        if self.state == "intro":
            self.intro_t, self._intro_typed = 0.0, 0
        elif self.state == "title":
            self.end_intro()

    def splash_fade(self):
        """0..1: how far the current card has faded in (and, near its end, back out). Quantised so text caches."""
        _, dur = self.SPLASH[min(self.splash_i, len(self.SPLASH) - 1)]
        t = self.splash_t
        k = min(1.0, t / self.SPLASH_FADE, max(0.0, dur - t) / self.SPLASH_FADE)
        return round(max(0.0, k) * 12) / 12.0

    def draw_splash(self, s):
        s.fill((0, 0, 0))
        if self.splash_i >= len(self.SPLASH):
            return
        k = self.splash_fade()

        def col(c):
            return tuple(int(v * k) for v in c)
        kind, _ = self.SPLASH[self.splash_i]
        if kind == "legal":
            if not hasattr(self, "story_font"):
                self.story_font = pygame.font.Font(None, max(sc(26), 14))
            f = self.story_font
            x, width = sc(110), W - sc(220)
            y = sc(46)
            title, _ = self.LEGAL[0]
            img = self.render_fit(self.big, title, col((255, 200, 60)), width)
            s.blit(img, img.get_rect(midtop=(W / 2, y)))
            y += img.get_height() + sc(14)
            for head, body in self.LEGAL[1:]:
                if head:
                    hd = self.render_fit(self.mid, head, col((255, 90, 60)), width)
                    s.blit(hd, (x, y))
                    y += hd.get_height() + sc(4)
                c = (215, 222, 210) if head else (140, 150, 160)
                for row in self.wrap(f, body, width):
                    img = self.render_fit(f, row, col(c), width)
                    s.blit(img, (x, y))
                    y += f.get_linesize()
                y += sc(14)
        else:                                       # a word from the management
            pulse = 0.85 + 0.15 * math.sin(self.time * 3.0)
            for i, (txt, c, yy) in enumerate((("WINNERS", (255, 255, 255), H / 2 - sc(70)),
                                              ("DON'T DO", (255, 255, 255), H / 2),
                                              ("DRUGS", (255, 60, 50), H / 2 + sc(70)))):
                cc = col(c) if i < 2 else col(tuple(int(v * pulse) for v in c))
                cc = tuple(int(v) // 8 * 8 for v in cc)
                img = self.render_fit(self.big, txt, cc, W - sc(60))
                s.blit(img, img.get_rect(center=(W / 2, yy)))
            pygame.draw.line(s, col((120, 30, 30)), (W / 2 - sc(160), H / 2 + sc(118)), (W / 2 + sc(160), H / 2 + sc(118)), max(1, sc(2)))

    # the intro: the story types itself out, a line at a time
    INTRO_CPS = 65              # characters per second
    INTRO_PAUSE = 0.45          # beat between lines

    def intro_times(self):
        """When each story line starts typing, and when the whole thing is done."""
        t, starts = 0.6, []
        for ln in self.story.lines:
            starts.append(t)
            t += len(ln) / self.INTRO_CPS + self.INTRO_PAUSE
        return starts, t

    def update_intro(self, dt):
        self.intro_t += dt
        starts, end = self.intro_times()
        lines = self.story.lines
        typed = sum(max(0, min(len(ln), int((self.intro_t - st) * self.INTRO_CPS))) for ln, st in zip(lines, starts))
        last = getattr(self, "_intro_typed", 0)
        if typed > last and typed // 4 != last // 4:
            sfx.play("tink", 0.12)
        before_status = sum(len(ln) for ln in lines[:-1])
        if last <= before_status < typed:
            sfx.play("klaxon", 0.5)                      # the status line
        self._intro_typed = typed
        click = self.menu_mouse([pygame.Rect(0, 0, W, H)])
        if click is not None or any(k in i.pressed for i in self.inputs for k in ("start", "a", "confirm", "deploy")):
            if self.intro_t < end:
                self.intro_t = end                       # first press: show it all
                self._intro_typed = sum(len(ln) for ln in lines)
            else:
                self.end_intro()

    @staticmethod
    def wrap(font, text, width):
        out, cur = [], ""
        for word in text.split(" "):
            t = (cur + " " + word).strip()
            if cur and font.size(t)[0] > width:
                out.append(cur)
                cur = word
            else:
                cur = t
        return out + ([cur] if cur else [])

    def draw_intro(self, s):
        self.draw_title_bg(s, dim=205)
        for y in range(0, H, max(2, sc(3))):                          # scanlines
            pygame.draw.line(s, (0, 0, 0), (0, y), (W, y))
        if not hasattr(self, "story_font"):
            self.story_font = pygame.font.Font(None, max(sc(26), 14))
        f = self.story_font
        x, width = sc(90), W - sc(180)
        st = self.story
        hd = self.small.render(st.header, True, (90, 230, 120))
        s.blit(hd, (x, sc(34)))
        pygame.draw.line(s, (40, 110, 60), (x, sc(52)), (W - x, sc(52)))
        starts, end = self.intro_times()
        y = sc(68)
        lh = f.get_linesize()
        cursor = None
        n = len(st.lines)
        for i, (ln, t0) in enumerate(zip(st.lines, starts)):
            k = max(0, min(len(ln), int((self.intro_t - t0) * self.INTRO_CPS)))
            if k == 0:
                break
            if i == n - 1:                                            # the status line: big, red, centred
                img = self.mid.render(ln[:k], True, (255, 70, 50))
                y += sc(10)
                x0 = W / 2 - self.mid.size(ln)[0] / 2
                s.blit(img, (x0, y))
                cursor = (x0 + img.get_width() + sc(3), y, self.mid.get_linesize())
                continue
            col = (255, 220, 120) if i == n - 2 else ((150, 200, 160) if i == 0 else (215, 222, 210))
            shown = ln[:k]
            used = 0
            for row in self.wrap(f, ln, width):                     # wrap the whole line, so words don't jump rows
                part = shown[used:used + len(row)]
                used += len(row) + 1
                if part:
                    img = f.render(part, True, col)
                    s.blit(img, (x, y))
                    cursor = (x + img.get_width() + sc(3), y, lh)
                y += lh
                if used > len(shown):
                    break
            y += sc(7)
        if cursor and int(self.time * 3) % 2 == 0:
            pygame.draw.rect(s, (90, 230, 120), (cursor[0], cursor[1] + sc(3), sc(10), cursor[2] - sc(8)))
        if self.intro_t >= end:
            if int(self.time * 2) % 2 == 0:
                self.center_text(s, self.font, "Press START / ENTER / A", H - sc(24), (255, 220, 120))
        else:
            hint = self.small.render("any button: skip", True, (90, 120, 100))
            s.blit(hint, (W - hint.get_width() - sc(16), H - sc(22)))

    def title_menu_rects(self):
        page = self.menu_page()
        n = len(self.page_items(page))
        w_, h_, gap, y0 = {"main": (sc(320), sc(46), sc(14), sc(214)) if n <= 4 else (sc(320), sc(40), sc(10), sc(196)),
                           "local": (sc(280), sc(40), sc(10), H - sc(132)),
                           "online": (sc(320), sc(44), sc(12), sc(316)),
                           "pause": (sc(360), sc(46), sc(14), sc(170)),
                           "settings": (sc(560), sc(36), sc(8), sc(100)),
                           "graphics": (sc(560), sc(40), sc(10), sc(110)),
                           "update": (sc(380), sc(44), sc(12), sc(340))}[page]
        if page == "settings" and n > 8:          # more rows (RESTART NOW): pack them tighter
            h_, gap, y0 = (sc(32), sc(7), sc(96)) if n == 9 else (sc(30), sc(6), sc(92))
        return [pygame.Rect(int(W / 2 - w_ / 2), int(y0 + i * (h_ + gap)), int(w_), int(h_)) for i in range(n)]

    def draw_floor_scroll(self, s):
        """The old scrolling floor (a fallback if a background map can't be built)."""
        t = self.time
        fl = self.spr["floor_metal"].get("idle", 0)
        alt = [self.spr[n].get("idle", 0) for n in ("floor_grate", "floor_gore", "floor_cables", "floor_bones")]
        fax, fay = self.spr["floor_metal"].ax, self.spr["floor_metal"].ay
        for cx in range(-14, 16):
            for cy in range(-14, 16):
                sx = (cy - cx) * HW + W / 2 + (t * 20 * S) % (HW * 2) - HW
                sy = (cx + cy) * HH + H / 2 + sc(60) + (t * 10 * S) % (HH * 2)
                if -sc(40) < sx < W + sc(40) and -sc(20) < sy < H + sc(40):
                    h = (cx * 7 + cy * 13) % 11
                    s.blit(alt[h % 4] if h < 4 else fl, (sx - fax, sy - fay))

    def draw_title_bg(self, s, vig=True, dim=150):
        """Behind the title, intro and lobby screens: a real generated sector, as if on a security camera."""
        s.fill((12, 10, 18))
        if self.title_scene is None:
            try:
                self.title_scene = TitleScene(self)
            except Exception:
                import traceback
                traceback.print_exc()
                self.title_scene = False
        if self.title_scene:
            try:
                self.title_scene.draw(s)
            except Exception:
                import traceback
                traceback.print_exc()
                self.title_scene = False
        if not self.title_scene:
            self.draw_floor_scroll(s)
        if dim:
            self.overlay(s, dim, (6, 5, 10))
        if vig:
            s.blit(self.vig, (0, 0), special_flags=pygame.BLEND_MULT)

    def draw_title(self, s):
        page = self.title_page
        self.draw_title_bg(s, dim={"main": 125, "local": 150}.get(page, 170))
        if page == "main":
            self.draw_title_main(s)
        else:
            self.center_text(s, self.big, self.PAGE_TITLES[page], sc(48), (235, 240, 255))
            getattr(self, "draw_title_" + page)(s)
        self.draw_menu_items(s)
        if self.title_msg[1] > 0:
            self.center_text(s, self.mid, self.title_msg[0], H - sc(76) if page != "local" else sc(150), (255, 140, 120))
        pad = self.on_pad()
        back = ("" if page == "main" else "B back") if pad else ("ESC quit" if page == "main" else "ESC back")
        hint = ("D-PAD choose   -   A select" if pad else "UP / DOWN choose   -   ENTER select") + ("   -   " + back if back else "")
        if page in self.SETTING_PAGES:
            hint = ("D-PAD choose   -   LEFT / RIGHT change" if pad else "UP / DOWN choose   -   LEFT / RIGHT change") + "   -   " + back
        elif page == "local":
            hint = ("LEFT / RIGHT your body" + (" (each player on their own controller)" if len(self.inputs) > 1 else "")
                    + "   -   UP / DOWN choose   -   ENTER / A select   -   " + back)
        self.center_text(s, self.small, hint, H - sc(14), (200, 190, 140))
        if self.title_scene:
            self.title_scene.draw_label(s)

    def draw_menu_items(self, s):
        page = self.menu_page()
        for i, ((key, label), r) in enumerate(zip(self.page_items(page), self.title_menu_rects())):
            on = i == self.menu_i
            self.panel(s, r, 220 if on else 175)
            pygame.draw.rect(s, (255, 230, 120) if on else (70, 76, 96), r, max(2, sc(3)) if on else 1)
            col = (255, 255, 255) if on else (165, 170, 185)
            f = self.font if page in self.SETTING_PAGES else self.mid
            if page in self.SETTING_PAGES and key in self.SETTINGS:
                vx = r.right - sc(150)
                img = self.render_fit(f, label, col, vx - sc(40) - (r.x + sc(16)))
                s.blit(img, (r.x + sc(16), r.centery - img.get_height() / 2))
                if key in ("sound", "music"):
                    v = self.sound_vol if key == "sound" else self.music_vol
                    for k in range(10):
                        c = (255, 220, 120) if k < round(v * 10) else (55, 58, 72)
                        pygame.draw.rect(s, c, (vx - sc(8) + k * sc(8), r.centery - sc(6), sc(6), sc(12)))
                    val = self.small.render(self.setting_value(key), True, col)
                    s.blit(val, (r.right - sc(24) - val.get_width(), r.centery - val.get_height() / 2))
                else:
                    val = f.render(self.setting_value(key), True, (255, 220, 120) if on else col)
                    s.blit(val, (vx + sc(75) - val.get_width() / 2, r.centery - val.get_height() / 2))
                if on:
                    for ch, ax in (("<", vx - sc(22) if key in ("sound", "music") else vx + sc(8)), (">", r.right - sc(10))):
                        a = f.render(ch, True, (255, 230, 120))
                        s.blit(a, (ax - a.get_width() / 2, r.centery - a.get_height() / 2))
            else:
                if key == "restart":
                    col = (255, 200, 120) if on else (220, 160, 90)
                elif key == "quit_title" and self.time - self._quit_arm < 3.0:
                    label, col = label + " - SURE?", (255, 140, 120)
                img = self.render_fit(f, label, col, r.w - sc(20))
                s.blit(img, img.get_rect(center=r.center))

    def draw_title_main(self, s):
        y = sc(96)
        for dx, dy, c in ((sc(4), sc(4), (0, 0, 0)), (sc(2), sc(2), (150, 20, 20))):
            sh = self.big.render("SKULLS & STUFF", True, c)
            s.blit(sh, sh.get_rect(center=(W / 2 + dx, y + dy)))
        logo = self.big.render("SKULLS & STUFF", True, (235, 240, 255))
        s.blit(logo, logo.get_rect(center=(W / 2, y)))
        self.center_text(s, self.font, self.story.tagline, y + sc(46), (255, 95, 75))
        self.center_text(s, self.small, "an isometric twin-stick shooter  -  procedurally generated sectors",
                         y + sc(70), (150, 165, 190))
        info = []
        if self.best:
            info.append("Best %d" % self.best)
        info.append("Demand: %s%s" % (perf.MODES[perf.local]["label"], "  (restart to apply sprite size)" if perf.needs_restart() else ""))
        info.insert(0, "Version %s%s" % (self.version_code(), {"available": "  - UPDATE AVAILABLE", "current": "  (newest)"}.get(
            self.updater.status, "")))
        dev = self.input.device_name
        info.append(("Controller: %s" % dev) if dev else "No controller (plug one in any time)")
        for i, ln in enumerate(info):
            img = self.small.render(ln, True, (150, 160, 180))
            s.blit(img, (W - img.get_width() - sc(16), sc(14) + i * sc(17)))

    def version_code(self):
        """The game version as net play sees it (a hash of the code): equal codes can play together."""
        v = getattr(self, "_version_code", None)
        if v is None:
            import net
            v = self._version_code = net.game_version()
        return v

    def draw_title_update(self, s):
        """What the updater knows: the newest version on GitHub, what an update downloads, progress."""
        u = self.updater
        st = u.status
        y = sc(126)

        def line(txt, col=(200, 205, 220), f=None):
            nonlocal y
            self.center_text(s, f or self.font, txt, y, col)
            y += sc(28)
        if st == "checking":
            line("Checking GitHub for a newer version...")
        elif st == "error":
            line(u.error, (255, 140, 120))
        elif st == "off":
            line(u.error)
        elif u.latest:
            line("Newest version: \"%s\"" % u.latest["message"][:70], (235, 240, 255), self.mid)
            line("%s   (%s)" % (u.latest["date"], u.latest["sha"][:8]), (150, 160, 180), self.small)
            if st == "current":
                line("You're up to date.", (120, 230, 140))
            elif st == "available":
                line(u.summary())
                line("Your save, settings and installed libraries aren't touched." +
                     ("  New sprites are shrunk for the Pi as they arrive." if u.plan and u.plan.get("half") else ""),
                     (150, 160, 180), self.small)
            elif st == "downloading":
                line("Downloading %d of %d files..." % (u.done_files, len(u.plan["get"])))
                bar = pygame.Rect(W // 2 - sc(260), y, sc(520), sc(18))
                pygame.draw.rect(s, (40, 44, 58), bar)
                pygame.draw.rect(s, (120, 220, 140), (bar.x, bar.y, int(bar.w * u.progress()), bar.h))
                pygame.draw.rect(s, (200, 205, 220), bar, 1)
                y += sc(30)
            elif st == "done":
                line("Updated! Restart to play the new version.", (120, 230, 140))
        y = max(y, sc(290))
        line("This copy is version %s - everyone in a net game needs the same one." % self.version_code(),
             (150, 160, 180), self.small)

    def draw_title_local(self, s):
        lines = [
            "Pad: L-STICK move - R-STICK aim - RT fire - A pick up - X reload - Y swap - LB dash - D-PAD module - B/RB use - START menu",
            "Keys: WASD move - MOUSE aim - CLICK fire - E pick up - R reload - Q swap - SHIFT dash - 1-4 module - F use - ENTER menu",
        ]
        for i, ln in enumerate(lines):
            self.center_text(s, self.small, ln, sc(92 + i * 18), (185, 190, 205))
        self.draw_char_row(s, list(range(min(2, len(self.inputs)))), H / 2 + sc(40))
        p2 = ("PLAYER 2 READY  -  each of you picks a body with LEFT / RIGHT" if len(self.inputs) > 1 else
              "CO-OP: a 2nd controller presses BACK / SELECT to join")
        self.center_text(s, self.small, p2, H - sc(34), (90, 230, 210))
        if self.best:
            img = self.small.render("Best %d" % self.best, True, (150, 160, 180))
            s.blit(img, (W - img.get_width() - sc(16), sc(14)))

    def draw_title_online(self, s):
        mode = perf.MODES[perf.local]["label"]
        lines = [
            ("Up to 4 players, each on their own screen. Windows, Mac, Linux and Raspberry Pi play together.", (215, 220, 230)),
            ("Everyone needs the same version of the game.", (215, 220, 230)),
            ("Same Wi-Fi: the host's game shows up in the JOIN list.  Over the internet: Tailscale (F1 on the host / join screen).",
             (170, 180, 200)),
            ("The host gets a game name - it's the password, so only give it to friends.", (170, 180, 200)),
            ("Demand modes only change each player's own graphics (yours: %s), so anyone can play with anyone." % mode,
             (120, 230, 255)),
        ]
        for i, (ln, c) in enumerate(lines):
            self.center_text(s, self.font if i < 2 else self.small, ln, sc(118 + i * 30), c)
        if self.player_name:
            self.center_text(s, self.small, "Your name: %s  (N in the lobby to change it)" % self.player_name, sc(282), (255, 220, 120))

    def draw_title_graphics(self, s):
        self.draw_title_settings(s)

    def draw_title_settings(self, s):
        items = self.page_items(self.menu_page())
        key = items[min(self.menu_i, len(items) - 1)][0]
        if key == "demand":
            dm = perf.MODES[perf.local]
            help_ = "%s: %s. Picking one also sets the three below to suit; change them after if you like." % (
                dm["label"], dm["blurb"])
            if perf.is_raspberry_pi():
                help_ += " (This looks like a Raspberry Pi.)"
            if os.environ.get("SKULLS_DEMAND"):
                help_ = "SKULLS_DEMAND=%s is set, so this setting isn't saved." % os.environ["SKULLS_DEMAND"]
        elif key == "restart":
            help_ = "Saves your settings and restarts in %s with %s sprites%s." % (
                perf.MODES[perf.local]["label"], perf.size_word(perf.MODES[perf.local]["tile"] or 128),
                " - this run ends" if self.state == "pause" and self.net is None else
                (" - you'll leave the net game" if self.net is not None else ""))
        else:
            help_ = self.SETTING_HELP.get(key, "")
        self.center_text(s, self.font, help_, H - sc(48), (170, 185, 210))
        if perf.needs_restart():
            self.center_text(s, self.font, "The rest change now; the resolution changes on a restart (RESTART NOW, or next launch).",
                             H - sc(72), (255, 170, 90))

    def draw_char_row(self, s, who, row_y, chars=None, tag_dy=128):
        """Character select: three bodies walking in place, tops spinning; a P1 / P2 tag over each player's pick."""
        chars = self.chars if chars is None else chars
        t = self.time
        guns = ("carbine", "shotgun_2", "rocket", "flamer", "sniper", "auto_shotgun", "plasma", "chaingun", "coil_rifle", "shotgun_4")
        arch = guns[int(t / 2.5) % len(guns)]
        for i, ch in enumerate(CH.ORDER):
            C = CH.CHARS[ch]
            legs, torso = self.spr[C["legs"]], self.spr[C["torso"] + arch]
            picked = [k for k in who if chars[k] == ch]
            z = 1.5 if picked else 1.15
            big_l = pygame.transform.scale_by(legs.get("walk", 1, t * 10), z)
            big_t = pygame.transform.scale_by(torso.get("idle", int(-t * 4 + i * 5) % 16), z)
            bob = -abs(math.sin(t * 10 / 8 * math.tau)) * sc(3) * z
            cx, cy = W / 2 + (i - 1) * sc(300), row_y
            sh = pygame.transform.scale_by(shadow(sc(14)), z)
            s.blit(sh, (cx - sh.get_width() / 2, cy - sh.get_height() / 2))
            if not picked:
                big_l.set_alpha(150)
                big_t.set_alpha(150)
            s.blit(big_l, (cx - legs.ax * z, cy - legs.ay * z))
            s.blit(big_t, (cx - torso.ax * z, cy - torso.ay * z + bob))
            col = (235, 240, 255) if picked else (130, 135, 150)
            nm = self.mid.render(C["name"], True, col)
            s.blit(nm, (cx - nm.get_width() / 2, cy + sc(18)))
            info = "%s  -  %s" % (C["cat"].upper(), "   ".join(CH.stat_lines(ch)))
            im = self.small.render(info, True, (170, 180, 200) if picked else (100, 105, 120))
            s.blit(im, (cx - im.get_width() / 2, cy + sc(44)))
            de = self.small.render(C["desc"], True, (150, 160, 180) if picked else (90, 95, 110))
            s.blit(de, (cx - de.get_width() / 2, cy + sc(60)))
            for k in picked:
                tag = self.mid.render("P%d" % (k + 1), True, self.PLAYER_COLORS[k])
                s.blit(tag, (cx - tag.get_width() / 2 + (picked.index(k) - (len(picked) - 1) / 2) * sc(40), cy - sc(tag_dy)))


def relaunch(windowed):
    """RESTART NOW: start the game again (the sprite size is chosen at startup)."""
    import subprocess
    pygame.quit()
    os.environ["SKULLS_RESTARTED"] = "1"
    args = [a for a in sys.argv[1:] if a != "--windowed"] + (["--windowed"] if windowed else [])
    if getattr(sys, "frozen", False):
        cmd = [sys.executable] + args
    else:
        cmd = [sys.executable, os.path.abspath(sys.argv[0])] + args
    if os.name == "nt":
        subprocess.Popen(cmd, cwd=os.getcwd())
    else:
        os.execv(cmd[0], cmd)


if __name__ == "__main__":
    if "--rare-loot" in sys.argv:     # test launcher: everything rolls Mythical / Demonic / Eldritch / Sacred
        WP.RARE_ONLY = True
    game = Game(windowed="--windowed" in sys.argv)
    game.run()
    if game.restart_req:
        relaunch(not game.fullscreen)
