"""Demand modes: HIGH / MID / LOW - graphics only.

Every mode plays the same game: the same monsters, in the same numbers, with the same health and behaviour, so
players on different modes can share a net game. Lower modes only trim what you see on this machine: fewer
particles, gibs and weather, and LOW draws with half-size sprites at 960 x 540, stretched to the screen (a
quarter of the pixels; the sprite size is chosen at startup, so a change to or from LOW needs a restart -
the settings page offers one).

  local  - this machine's choice (saved; a Raspberry Pi starts on LOW, a PC on HIGH)
  boot   - the mode the game started in; it fixed the sprite size
"""
import os
import json

ORDER = ("low", "mid", "high")
MODES = {
    # fx: share of the particle budget;  keep: share of cosmetic particles actually spawned;  gibs: share of gibs;
    # weather: share of the snow / ash / embers drifting over the screen;  half: half-size sprites at 960 x 540
    "high": dict(label="HIGH", fx=1.0, keep=1.0, gibs=1.0, weather=1.0, half=False,
                 blurb="full-size sprites at full resolution, every particle and gib"),
    "mid":  dict(label="MID", fx=0.6, keep=0.7, gibs=0.6, weather=0.6, half=False,
                 blurb="full-size sprites; about 70% of the particles, 60% of the gibs and weather"),
    "low":  dict(label="LOW", fx=0.35, keep=0.45, gibs=0.35, weather=0.35, half=True,
                 blurb="half-size sprites at 960 x 540; about 45% of the particles, a third of the gibs and weather"),
}


def is_raspberry_pi():
    try:
        with open("/proc/device-tree/model", "rb") as fh:
            return b"raspberry pi" in fh.read().lower()
    except OSError:
        return False


def default_mode():
    env = os.environ.get("SKULLS_DEMAND", "").lower()
    if env in MODES:
        return env
    return "low" if is_raspberry_pi() else "high"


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


def half_res():
    """Draw with half-size sprites at 960 x 540? Decided once, at startup (SKULLS_RES=half / full overrides)."""
    env = os.environ.get("SKULLS_RES", "").lower()
    if env in ("half", "full"):
        return env == "half"
    return MODES[boot]["half"]


def needs_restart():
    """The sprite size the current setting wants differs from the one loaded."""
    return MODES[local]["half"] != MODES[boot]["half"] and not os.environ.get("SKULLS_RES")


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
    return "%s sprites (tile %d px)" % ("half-size" if assets.HALF else "full-size", assets.TILE_W)
