"""Sprite loading + isometric math. Sprites come from blender/build_assets.py."""
import os
import json
import math
import random
import pygame

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SPR_DIR = os.path.join(ROOT, "assets", "sprites")
MANIFEST = os.path.join(SPR_DIR, "manifest.json")


def _read_manifest():
    try:
        with open(MANIFEST) as fh:
            return json.load(fh)
    except Exception:
        return None


_manifest = _read_manifest()
_FULL_W = (_manifest or {}).get("_meta", {}).get("tile_w", 64)
# LOW demand: 64-pixel tiles (a 960 x 540 frame), SUPERLIGHT: 32 (480 x 270), shrunk from whatever set is
# installed (the PC set is 128, the Raspberry Pi edition's already 64); never bigger than what's installed
import perf  # noqa: E402
_TARGET = perf.target_tile()
SHRINK = min(1.0, _TARGET / _FULL_W) if _TARGET else 1.0     # MID 96 = 3/4, LOW 64 = 1/2, SUPERLIGHT 32 = 1/4
HALF = SHRINK < 1.0
TILE_W = int(_FULL_W * SHRINK)
S = TILE_W / 64.0            # global pixel scale (1 = 64px tiles, 2 = 128px tiles)

# 2:1 dimetric projection, must match the Blender camera (rot 60/0/135)
HALF_W = TILE_W / 2.0
HALF_H = TILE_W / 4.0
ZPIX = (HALF_W / math.cos(math.radians(45))) * math.cos(math.radians(30))
TAU = math.tau


def to_screen(x, y, z=0.0):
    """World (tile units, z up) -> screen offset in pixels (before camera offset)."""
    return (y - x) * HALF_W, (x + y) * HALF_H - z * ZPIX


def screen_to_world_dir(dx, dy):
    """A direction on screen -> normalized direction on the ground plane."""
    wx = dy / HALF_H - dx / HALF_W
    wy = dy / HALF_H + dx / HALF_W
    l = math.hypot(wx, wy)
    if l < 1e-9:
        return 0.0, 0.0
    return wx / l, wy / l


def dir_index(wx, wy, n):
    """World direction -> sprite direction index (sprites rendered at angle 2*pi*i/n)."""
    a = math.atan2(wy, wx)
    return int(round(a / (TAU / n))) % n


def outlined(surf, color=(10, 6, 10), r=None):
    mask = pygame.mask.from_surface(surf, 100)
    sil = mask.to_surface(setcolor=(*color, 255), unsetcolor=(0, 0, 0, 0))
    out = pygame.Surface(surf.get_size(), pygame.SRCALPHA)
    r = max(1, int(S)) if r is None else r
    for d in range(1, r + 1):
        for dx, dy in ((-d, 0), (d, 0), (0, -d), (0, d)):
            out.blit(sil, (dx, dy))
    if r > 1:
        for dx, dy in ((-1, -1), (1, 1), (-1, 1), (1, -1)):
            out.blit(sil, (dx, dy))
    out.blit(surf, (0, 0))
    return out


_BAYER = None


def dithered(surf, alpha=255, phase=0):
    """A copy where every pixel is either fully shown or not at all, in a fine 4x4 checker (ordered dither):
    see-through by pattern instead of by blending. alpha scales how much of it shows."""
    global _BAYER
    import numpy as np
    if _BAYER is None:
        b = np.array([[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]], dtype=np.float32)
        _BAYER = (b + 0.5) / 16.0
    out = surf.copy()
    w, h = out.get_size()
    a = pygame.surfarray.pixels_alpha(out)
    thr = np.tile(_BAYER, ((w + 3) // 4, (h + 3) // 4))[:w, :h]
    if phase:
        thr = (thr + 0.5) % 1.0                     # the complementary pattern (HIGH-SPEED DITHER's other frame)
    a[:] = np.where(a.astype(np.float32) * (alpha / 255.0) / 255.0 > thr, 255, 0).astype(a.dtype)
    del a
    return out


def _light_arrays(surf):
    import numpy as np
    rgb = pygame.surfarray.array3d(surf).astype(np.float32)
    k = rgb.max(axis=2) / 255.0                      # how lit each pixel is
    return np, rgb, k


def light_dithered(surf, phase=0):
    """Additive light (a glow, a beam, a flame) as a pattern: each pixel fully lit or off, in the same 4x4
    checker as everything else dithered - lit as often as it was bright, so on average it adds the same light."""
    global _BAYER
    np, rgb, k = _light_arrays(surf)
    if _BAYER is None:
        dithered(pygame.Surface((1, 1), pygame.SRCALPHA))        # builds the matrix
    w, h = surf.get_size()
    thr = np.tile(_BAYER, ((w + 3) // 4, (h + 3) // 4))[:w, :h]
    if phase:
        thr = (thr + 0.5) % 1.0
    # how often to light each pixel: at most half the time, so even a glow's bright middle is a pattern (and
    # HIGH-SPEED DITHER visibly swaps it every frame) - lit at the brightness that keeps the total light the same
    kmax = max(float(k.max()), 1e-6)
    cover = 0.5 * k / kmax
    on = cover > thr
    boost = np.where(cover > 0, 1.0 / np.maximum(cover, 1e-6), 0.0)[..., None]
    lit = np.clip(rgb * boost, 0, 255)              # lit cover of the time at rgb / cover: the same light on average
    out_rgb = np.where(on[..., None], lit, 0).astype(np.uint8)
    out = pygame.Surface((w, h))
    pygame.surfarray.blit_array(out, out_rgb)
    return out


def light_solid(surf, cut=0.22):
    """Additive light drawn solid (TRANSPARENCY: OPAQUE): its bright part as plain colour, the faint edge gone."""
    np, rgb, k = _light_arrays(surf)
    w, h = surf.get_size()
    peak = max(1e-6, float(k.max()))
    out = pygame.Surface((w, h), pygame.SRCALPHA)
    col = np.clip(rgb / peak, 0, 255).astype(np.uint8)
    pygame.surfarray.blit_array(out, col)
    a = pygame.surfarray.pixels_alpha(out)
    a[:] = np.where(k / peak > cut, 255, 0).astype(a.dtype)
    del a
    return out


class Sprite:
    def __init__(self, name, meta, outline=False):
        self.name = name
        if outline and meta.get("outlined") and TILE_W >= 64:
            outline = False               # baked into the images (tools/bake_outlines.py): nothing to do at load
        # (at SUPERLIGHT's tiny size the shrunk baked outline goes faint, so a crisp 1-pixel one is drawn over it)
        self.dirs = meta["dirs"]
        self.anims = meta["anims"]
        self.ax, self.ay = meta["anchor"]
        if HALF:
            self.ax, self.ay = self.ax * SHRINK, self.ay * SHRINK
        self.frames = {}
        for anim, n in self.anims.items():
            per_dir = []
            for d in range(self.dirs):
                fr = []
                for f in range(n):
                    p = os.path.join(SPR_DIR, name, "%s_%02d_%02d.png" % (anim, d, f))
                    s = pygame.image.load(p).convert_alpha()
                    if HALF:
                        w, h = s.get_size()
                        s = pygame.transform.smoothscale(s, (max(1, round(w * SHRINK)), max(1, round(h * SHRINK))))
                    if outline:
                        s = outlined(s)
                    fr.append(s)
                per_dir.append(fr)
            self.frames[anim] = per_dir
        self.first_anim = next(iter(self.anims))
        self._flash = {}
        self._fade = {}

    def get(self, anim, d, f=0):
        fr = self.frames[anim][d % self.dirs]
        return fr[int(f) % len(fr)]

    def flash(self, surf):
        s = self._flash.get(id(surf))
        if s is None:
            m = pygame.mask.from_surface(surf, 100)
            s = m.to_surface(setcolor=(255, 255, 255, 230), unsetcolor=(0, 0, 0, 0))
            self._flash[id(surf)] = s
        return s

    def faded(self, surf, alpha=90):
        """See-through (a wall in front of you): blended, or - GRAPHICS > TRANSPARENCY dithered / opaque -
        a checker pattern (walls in front stay patterned even on OPAQUE, so you can always see yourself)."""
        mode = "blend" if perf.transp == "transparent" else "dither"
        ph = perf.dither_phase()
        key = (id(surf), mode, alpha, ph)
        s = self._fade.get(key)
        if s is None:
            if mode == "blend":
                s = surf.copy()
                s.set_alpha(alpha)
            else:
                s = dithered(surf, alpha, ph)
            self._fade[key] = s
        return s


OUTLINED = {"player_legs", "player_torso", "zombie", "spider", "leech", "drone", "health", "power", "spawner"}
# every creature gets the dark outline: all monsters (the original ones and the bestiary's), every boss, and all three
# playable bodies (legs and every gun-holding torso) - worked out from the game's own lists, so new ones get it too
_BASE_MONSTERS = ("zombie", "leech", "spider", "drone", "crawler", "spitter", "bloater", "brute", "turret", "walker",
                  "skull", "hellspawn", "wretch", "stalker", "mimic")
OUTLINE_PREFIXES = ("gib_", "torso_", "cbtorso_", "mttorso_", "sup_", "st_", "boss_")


def _creatures():
    names = set(OUTLINED) | set(_BASE_MONSTERS)
    try:
        import bestiary
        names |= set(bestiary.ENEMIES)
    except Exception:
        pass
    try:
        import characters
        names |= {c["legs"] for c in characters.CHARS.values()}
    except Exception:
        pass
    return names


def outlined_name(name):
    return name in _CREATURES or name.startswith(OUTLINE_PREFIXES)


def load_all():
    if not _manifest:
        raise SystemExit("No sprites found. Run build_assets.bat first (renders assets with Blender).")
    global _CREATURES
    _CREATURES = _creatures()
    return {name: Sprite(name, meta, outlined_name(name))
            for name, meta in _manifest.items() if not name.startswith("_")}


# ---------------------------------------------------------------- procedural fx surfaces
_glow_cache = {}


def glow(radius, color):
    radius = max(2, int(radius))
    key = (radius, color)
    s = _glow_cache.get(key)
    if s is None:
        s = pygame.Surface((radius * 2, radius * 2), pygame.SRCALPHA)
        for r in range(radius, 0, -1):
            k = (1 - r / radius) ** 1.6
            pygame.draw.circle(s, (int(color[0] * k), int(color[1] * k), int(color[2] * k)), (radius, radius), r)
        _glow_cache[key] = s
    return s


_shadow_cache = {}


def shadow(rx):
    """The soft shadow under things: blended, dithered, or a solid dark ellipse (GRAPHICS > TRANSPARENCY)."""
    rx = max(2, int(rx))
    mode = perf.transp
    ph = perf.dither_phase()
    s = _shadow_cache.get((rx, mode, ph))
    if s is None:
        s = pygame.Surface((rx * 2, rx), pygame.SRCALPHA)
        if mode == "opaque":
            pygame.draw.ellipse(s, (22, 20, 24, 255), s.get_rect())
        else:
            pygame.draw.ellipse(s, (0, 0, 0, 90), s.get_rect())
            if perf.dithering():
                s = dithered(s, phase=ph)
        _shadow_cache[(rx, mode, ph)] = s
    return s


_splat_cache = {}


def splat(color, radius, variant):
    """Irregular blood/goo splat squashed into iso perspective. radius in pixels."""
    radius = max(3, int(radius))
    key = (color, radius, variant)
    s = _splat_cache.get(key)
    if s is not None:
        return s
    rng = random.Random(variant * 7919 + radius)
    size = radius * 5
    base = pygame.Surface((size, size), pygame.SRCALPHA)
    c = size // 2
    dark = tuple(max(0, int(v * 0.6)) for v in color)
    lite = tuple(min(255, int(v * 1.35 + 8)) for v in color)
    blobs = [(c, c, radius)]
    for _ in range(rng.randint(4, 8)):
        a = rng.uniform(0, math.tau)
        d = rng.uniform(0.3, 1.0) * radius
        blobs.append((c + math.cos(a) * d, c + math.sin(a) * d, radius * rng.uniform(0.3, 0.65)))
    for x, y, r in blobs:
        pygame.draw.circle(base, (*dark, 235), (x, y), r + max(1, radius // 8))
    for x, y, r in blobs:
        pygame.draw.circle(base, (*color, 235), (x, y), r)
    # spatter droplets + streaks flung outward
    for _ in range(rng.randint(6, 14)):
        a = rng.uniform(0, math.tau)
        d = rng.uniform(1.1, 2.3) * radius
        r = max(1, radius * rng.uniform(0.06, 0.18))
        x, y = c + math.cos(a) * d, c + math.sin(a) * d
        pygame.draw.circle(base, (*color, 230), (x, y), r)
        if rng.random() < 0.4:
            pygame.draw.line(base, (*color, 220), (c + math.cos(a) * radius * 0.8, c + math.sin(a) * radius * 0.8), (x, y),
                             max(1, int(r)))
    # glossy highlight
    pygame.draw.circle(base, (*lite, 200), (c - radius * 0.3, c - radius * 0.3), max(1, radius * 0.22))
    s = pygame.transform.smoothscale(base, (size, size // 2))
    _splat_cache[key] = s
    return s


def vignette(size):
    w, h = size
    s = pygame.Surface(size)
    s.fill((85, 85, 95))
    steps = 40
    for i in range(steps):
        k = i / steps
        c = int(255 - 170 * (1 - k) ** 2.2)
        rect = pygame.Rect(0, 0, w * (1.5 - 0.6 * k), h * (1.6 - 0.65 * k))
        rect.center = (w // 2, h // 2)
        pygame.draw.ellipse(s, (c, c, c), rect)
    return s
