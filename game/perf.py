"""Demand modes: HIGH / MID / LOW / SUPERLIGHT - graphics only.

Every mode plays the same game: the same monsters, in the same numbers, with the same health and behaviour, so
players on different modes can share a net game. Lower modes only trim what you see on this machine: fewer
particles, gibs and weather, and LOW draws with half-size sprites at 960 x 540, stretched to the screen (a
quarter of the pixels; the sprite size is chosen at startup, so a change to or from LOW needs a restart -
the settings page offers one).

SUPERLIGHT goes a step further for the weakest machines (a Raspberry Pi 3): 32-pixel sprites at 480 x 270,
stretched to the screen - a quarter of LOW's pixels again - and the fewest effects.

  local  - this machine's choice (saved; a Raspberry Pi 4 / 5 starts on LOW, a Pi 3 on SUPERLIGHT, a PC on HIGH)
  boot   - the mode the game started in; it fixed the sprite size
"""
import os
import json

ORDER = ("superlight", "low", "mid", "high")
MODES = {
    # fx: share of the particle budget;  keep: share of cosmetic particles actually spawned;  gibs: share of gibs;
    # weather: share of the snow / ash / embers drifting over the screen;
    # tile: sprite tile width to draw with (None = the size installed); half: smaller than full size
    "high": dict(label="HIGH", fx=1.0, keep=1.0, gibs=1.0, weather=1.0, tile=None, half=False,
                 blurb="full-size sprites at full resolution, every particle and gib"),
    "mid":  dict(label="MID", fx=0.6, keep=0.7, gibs=0.6, weather=0.6, tile=None, half=False,
                 blurb="full-size sprites; about 70% of the particles, 60% of the gibs and weather"),
    "low":  dict(label="LOW", fx=0.35, keep=0.45, gibs=0.35, weather=0.35, tile=64, half=True,
                 blurb="half-size sprites at 960 x 540; about 45% of the particles, a third of the gibs and weather"),
    "superlight": dict(label="SUPERLIGHT", fx=0.2, keep=0.3, gibs=0.2, weather=0.15, tile=32, half=True,
                       blurb="quarter-size sprites at 480 x 270; about a third of the particles, a fifth of the gibs"),
}


def pi_model():
    """'Raspberry Pi 4 Model B ...' or '' (not a Pi)."""
    try:
        with open("/proc/device-tree/model", "rb") as fh:
            m = fh.read().decode("ascii", "ignore").strip(chr(0)).strip()
        return m if "raspberry pi" in m.lower() else ""
    except OSError:
        return ""


def is_raspberry_pi():
    return bool(pi_model())


def is_old_pi():
    """A Pi 3 (or older / a Zero): SUPERLIGHT by default."""
    m = pi_model().lower()
    return bool(m) and not any(k in m for k in ("pi 4", "pi 5", "pi 400", "pi 500", "compute module 4", "compute module 5"))


def default_mode():
    env = os.environ.get("SKULLS_DEMAND", "").lower()
    if env in MODES:
        return env
    if is_raspberry_pi():
        return "superlight" if is_old_pi() else "low"
    return "high"


def saved_mode():
    """The demand mode saved by the settings page (None if there isn't one, or SKULLS_DEMAND overrides it)."""
    if os.environ.get("SKULLS_DEMAND", "").lower() in MODES:
        return None
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    try:
        with open(os.environ.get("SKULLS_SAVE") or os.path.join(root, "save.json")) as fh:
            m = json.load(fh).get("demand")
        return m if m in MODES else None
    except Exception:
        return None


local = saved_mode() or default_mode()
boot = local          # the mode the game started in: it fixed the sprite size (see half_res)


def target_tile():
    """The sprite tile width to draw with (None: as installed). Decided once, at startup
    (SKULLS_RES=full / half / quarter overrides)."""
    env = os.environ.get("SKULLS_RES", "").lower()
    if env in ("full", "half", "quarter"):
        return {"full": None, "half": 64, "quarter": 32}[env]
    return MODES[boot]["tile"]


def half_res():
    """Draw with smaller-than-full sprites? (kept for older callers)"""
    return target_tile() is not None


def needs_restart():
    """The sprite size the current setting wants differs from the one loaded."""
    return MODES[local]["tile"] != MODES[boot]["tile"] and not os.environ.get("SKULLS_RES")


def cycle(mode):
    return ORDER[(ORDER.index(mode) - 1) % len(ORDER)]     # HIGH -> MID -> LOW -> HIGH


def FX():
    """This machine's cosmetic budget."""
    return MODES[local]["fx"]


def KEEP():
    """Share of cosmetic particles this machine spawns."""
    return MODES[local]["keep"]


def GIBS():
    """Share of gibs this machine spawns."""
    return MODES[local]["gibs"]


def WEATHER():
    """Share of the screen weather this machine draws."""
    return MODES[local]["weather"]


def sprites_label():
    """What the loaded sprites really are (read from the asset loader, not the setting)."""
    import assets
    return "%s sprites (tile %d px)" % (size_word(assets.TILE_W), assets.TILE_W)


def size_word(tile):
    """128 px tiles are full size, 64 half, 32 quarter."""
    return {128: "full-size", 64: "half-size", 32: "quarter-size"}.get(tile, "%d px" % (tile or 128))
