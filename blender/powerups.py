# Power-up pickup: a screaming skull over crossed bones, like the skull and crossbones on a pirate flag.
# Rendered bone-white with glowing eye sockets; the game tints it each power-up's colour and adds a glow.
# Exec'd by build_assets.py after stations.py.

mat("pu_bone", (0.92, 0.90, 0.84), 0.0, 0.45)
mat("pu_shade", (0.05, 0.04, 0.05), 0.0, 0.9)
mat("pu_eye", (1.0, 1.0, 1.0), 0.0, 0.3, emit=(1.0, 1.0, 1.0), strength=7.0)


def build_powerup_skull():
    r = tile_root()
    # it spins about the vertical axis like a coin; upright, face out along the spin's +x
    spin = empty("pu_spin", (0, 0, 0.3), r)
    face = empty("pu_face", (0, 0, 0.0), spin)
    face.scale = (0.65, 0.65, 0.65)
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
    jaw = empty("pu_jaw", (0.02, 0, -0.14), head)          # hinged at the back: it drops open to scream
    box("pu_mand", (0.18, 0.22, 0.05), (0.09, 0, -0.07), M["pu_bone"], jaw)
    box("pu_ramusL", (0.05, 0.03, 0.12), (0.0, 0.11, -0.02), M["pu_bone"], jaw)
    box("pu_ramusR", (0.05, 0.03, 0.12), (0.0, -0.11, -0.02), M["pu_bone"], jaw)
    for k in range(6):                                     # lower teeth
        box("pu_lt%d" % k, (0.03, 0.026, 0.045), (0.17, -0.075 + k * 0.03, -0.03), M["tooth"], jaw)

    def pose(anim, t):
        jaw.rotation_euler.y = math.radians(36 + 16 * math.sin(4 * PI * t))      # screaming, jaw working
        head.rotation_euler.x = math.radians(6 * math.sin(4 * PI * t))           # a little shake
        spin.rotation_euler.z = PI / 4 + 2 * PI * t                              # one full turn per cycle
        spin.location.z = 0.3 + 0.02 * math.sin(4 * PI * t)
    return r, pose


ASSETS["powerup_skull"] = (build_powerup_skull, 1, {"idle": 16}, (80, 80), 0.3)


# Health pickup: a specimen vial lying diagonally, glowing green fluid, a red cross on a white label.
mat("vial_fluid", (0.12, 0.75, 0.15), 0.0, 0.2, emit=(0.15, 1.0, 0.2), strength=1.1)
mat("vial_glass", (0.85, 0.95, 0.9), 0.0, 0.05, alpha=0.3)
mat("vial_label", (0.94, 0.94, 0.9), 0.0, 0.6)
mat("vial_cross", (0.85, 0.05, 0.05), 0.0, 0.4)
mat("vial_cap", (0.18, 0.2, 0.22), 0.6, 0.35)


def build_health_vial():
    r = tile_root()
    spin = empty("hv_spin", (0, 0, 0.3), r)                           # turns about the vertical axis like the skulls
    vial = empty("hv_vial", (0, 0, 0), spin, (math.radians(45), 0, 0))   # lying on the diagonal
    L, R_ = 0.6, 0.12
    cyl("hv_fluid", R_ * 0.86, L * 0.72, (0, 0, -L * 0.1), M["vial_fluid"], vial, segs=14)
    sphere("hv_bottom", R_ * 0.86, (0, 0, -L * 0.46), M["vial_fluid"], vial, (1, 1, 0.8), 12, 8, True)
    cyl("hv_glass", R_, L, (0, 0, 0), M["vial_glass"], vial, segs=16, caps=False)
    sphere("hv_glassb", R_, (0, 0, -L / 2), M["vial_glass"], vial, (1, 1, 0.8), 14, 8, True)
    cyl("hv_cap", R_ * 1.05, 0.07, (0, 0, L / 2 + 0.02), M["vial_cap"], vial, segs=14)
    cyl("hv_cork", R_ * 0.8, 0.05, (0, 0, L / 2 + 0.07), M["vial_cap"], vial, segs=12)
    for k in range(5):                                                 # bubbles in the fluid
        sphere("hv_bub%d" % k, 0.016 + 0.006 * (k % 2), (0.045 * math.cos(k * 2.1), 0.045 * math.sin(k * 2.1), -0.2 + k * 0.08),
               M["glow_white"], vial, segs=6, rings=4)
    # the label and its red cross on the side facing out (+x of the vial)
    for side in (1, -1):                                               # a label each side, so it shows most of the turn
        box("hv_label%d" % side, (0.012, 0.17, 0.19), (side * (R_ + 0.004), 0, 0.0), M["vial_label"], vial)
        box("hv_crossv%d" % side, (0.014, 0.05, 0.15), (side * (R_ + 0.012), 0, 0.0), M["vial_cross"], vial)
        box("hv_crossh%d" % side, (0.014, 0.14, 0.05), (side * (R_ + 0.012), 0, 0.0), M["vial_cross"], vial)

    def pose(anim, t):
        spin.rotation_euler.z = PI / 4 + 2 * PI * t
        spin.location.z = 0.3 + 0.02 * math.sin(4 * PI * t)
    return r, pose


ASSETS["health_vial"] = (build_health_vial, 1, {"idle": 16}, (80, 80), 0.3)
