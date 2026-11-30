# Props modelled too small next to the characters (a body bag half a skeleton's height): scaled up here, model and
# canvas together, so the sprite is crisp and anchored the same way. Exec'd last by build_assets.py.
PROP_SCALE = {"bodybag": 1.7, "feast": 1.7, "chest": 1.6, "spectable": 1.5, "sarcophagus": 1.5, "swampcorpse": 1.5,
              "corpse": 1.4, "cauldron": 1.4}


def _scaled(builder, k):
    def build():
        root, pose = builder()
        root.scale = (root.scale[0] * k, root.scale[1] * k, root.scale[2] * k)
        return root, pose
    return build


for _n, _k in PROP_SCALE.items():
    if _n in ASSETS:
        _b, _d, _a, _res, _tz = ASSETS[_n]
        ASSETS[_n] = (_scaled(_b, _k), _d, _a, (int(round(_res[0] * _k)), int(round(_res[1] * _k))), _tz * _k)
