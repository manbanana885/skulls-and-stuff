"""Bake the dark outline into every creature's sprite images (monsters, bosses, the three playable bodies, gibs...).

    python tools/bake_outlines.py

The game used to draw these outlines as it loaded the sprites, which doubled the loading time; baked into the PNGs
they cost nothing at startup. Each baked sprite is marked "outlined" in assets/sprites/manifest.json, so running this
again only touches sprites rendered since (build_assets.bat runs it after Blender). Which sprites get an outline is
the game's own rule (assets.outlined_name)."""
import os
import sys
import json

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "game"))
os.environ["SKULLS_RES"] = "full"            # work on the images as they are on disk
import pygame  # noqa: E402

pygame.init()
pygame.display.set_mode((1, 1))
import assets as A  # noqa: E402


def main():
    man_path = A.MANIFEST
    with open(man_path) as fh:
        man = json.load(fh)
    A._CREATURES = A._creatures()
    tile = man.get("_meta", {}).get("tile_w", 128)
    r = max(1, tile // 64)                 # 2 px on the 128-pixel set, 1 px on the Pi edition's 64
    done = files = 0
    for name, meta in man.items():
        if name.startswith("_") or meta.get("outlined") or not A.outlined_name(name):
            continue
        d = os.path.join(A.SPR_DIR, name)
        for fn in sorted(os.listdir(d)):
            if fn.endswith(".png"):
                p = os.path.join(d, fn)
                img = pygame.image.load(p).convert_alpha()
                pygame.image.save(A.outlined(img, r=r), p)
                files += 1
        meta["outlined"] = True
        done += 1
    with open(man_path, "w") as fh:
        json.dump(man, fh)
    print("outlines baked into %d sprites (%d images)" % (done, files))


if __name__ == "__main__":
    main()
