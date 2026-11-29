# Power-up pickup: a screaming skull over crossed bones, like the skull and crossbones on a pirate flag.
# Rendered bone-white with glowing eye sockets; the game tints it each power-up's colour and adds a glow.
# Exec'd by build_assets.py after stations.py.

mat("pu_bone", (0.92, 0.90, 0.84), 0.0, 0.45)
mat("pu_shade", (0.05, 0.04, 0.05), 0.0, 0.9)
mat("pu_eye", (1.0, 1.0, 1.0), 0.0, 0.3, emit=(1.0, 1.0, 1.0), strength=7.0)


def build_powerup_skull():
    r = tile_root()
    # face the camera (it looks down 30 degrees, from the +x +y corner), like a flag turned to the viewer
    face = empty("pu_face", (0, 0, 0.42), r, (0, -math.radians(30), PI / 4))
    face.scale = (1.3, 1.3, 1.3)
    # ---- crossed bones behind the skull
    for k, sgn in enumerate((-1, 1)):
        p1 = Vector((-0.08, -0.34, -0.30 * sgn))
        p2 = Vector((-0.08, 0.34, 0.30 * sgn))
        bone("pu_bone%d" % k, p1, p2, 0.045, M["pu_bone"], face)
        for e_, end in enumerate((p1, p2)):              # the knobbly ends
            d = (end - (p1 + p2) / 2).normalized()
            side = Vector((0, -d.z, d.y)) * 0.045
            sphere("pu_knob%d_%d_a" % (k, e_), 0.06, end + side, M["pu_bone"], face, segs=10, rings=7, smooth=True)
            sphere("pu_knob%d_%d_b" % (k, e_), 0.06, end - side, M["pu_bone"], face, segs=10, rings=7, smooth=True)
    # ---- the skull
    head = empty("pu_head", (0, 0, 0.0), face)
    sphere("pu_cran", 0.23, (0, 0, 0.07), M["pu_bone"], head, (0.85, 1.0, 1.05), 14, 10, True)
    sphere("pu_cheekL", 0.09, (0.12, 0.13, -0.04), M["pu_bone"], head, (0.8, 1.0, 0.8), 8, 6, True)
    sphere("pu_cheekR", 0.09, (0.12, -0.13, -0.04), M["pu_bone"], head, (0.8, 1.0, 0.8), 8, 6, True)
    box("pu_maxilla", (0.1, 0.2, 0.08), (0.13, 0, -0.1), M["pu_bone"], head)
    for side in (-1, 1):                                   # eye sockets with a glow deep inside
        sphere("pu_sock%d" % side, 0.07, (0.15, 0.085 * side, 0.08), M["pu_shade"], head, (0.7, 1.0, 1.15), 10, 8, True)
        sphere("pu_eye%d" % side, 0.03, (0.2, 0.085 * side, 0.075), M["pu_eye"], head, segs=8, rings=6, smooth=True)
    nose = [Vector((0.215, 0, 0.0)), Vector((0.215, 0.03, -0.06)), Vector((0.215, -0.03, -0.06))]
    for k in range(3):
        bone("pu_nose%d" % k, nose[k], nose[(k + 1) % 3], 0.012, M["pu_shade"], head)
    sphere("pu_nosefill", 0.025, (0.205, 0, -0.04), M["pu_shade"], head, (0.5, 1.0, 1.3), 6, 5)
    for k in range(6):                                     # upper teeth
        box("pu_ut%d" % k, (0.03, 0.026, 0.05), (0.19, -0.075 + k * 0.03, -0.15), M["tooth"], head)
    sphere("pu_mouth", 0.11, (0.1, 0, -0.22), M["pu_shade"], head, (0.9, 1.25, 1.3), 10, 8, True)   # the dark scream
    jaw = empty("pu_jaw", (0.02, 0, -0.14), head)          # hinged at the back: it drops open to scream
    box("pu_mand", (0.18, 0.22, 0.05), (0.09, 0, -0.07), M["pu_bone"], jaw)
    box("pu_ramusL", (0.05, 0.03, 0.12), (0.0, 0.11, -0.02), M["pu_bone"], jaw)
    box("pu_ramusR", (0.05, 0.03, 0.12), (0.0, -0.11, -0.02), M["pu_bone"], jaw)
    for k in range(6):                                     # lower teeth
        box("pu_lt%d" % k, (0.03, 0.026, 0.045), (0.17, -0.075 + k * 0.03, -0.03), M["tooth"], jaw)

    def pose(anim, t):
        jaw.rotation_euler.y = math.radians(42 + 18 * math.sin(2 * PI * t))      # screaming, jaw working
        head.rotation_euler.x = math.radians(6 * math.sin(2 * PI * t))           # a little shake
        face.location.z = 0.48 + 0.03 * math.sin(2 * PI * t)
    return r, pose


ASSETS["powerup_skull"] = (build_powerup_skull, 1, {"idle": 8}, (128, 128), 0.48)
