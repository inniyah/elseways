# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The autorig authors
"""Usage: python -m autorig model.obj template.yaml output/prefix [--resolution 128]"""
import sys

from .mesh import load_mesh
from .pipeline import rig_mesh
from .skeleton import load_template


def main(argv):
    if len(argv) < 3:
        print(__doc__)
        return 2
    res = 128
    if "--resolution" in argv:
        i = argv.index("--resolution")
        res = int(argv[i + 1])
        argv = argv[:i] + argv[i + 2:]
    mesh = load_mesh(argv[0])
    sk = load_template(argv[1])
    rig = rig_mesh(mesh, sk, resolution=res, verbose=True)
    if not rig.success:
        print("Could not rig the model:", "; ".join(rig.warnings))
        return 1
    y, npz = rig.save(argv[2])
    print(f"saved: {y}, {npz}")
    print("timings:", {k: round(v, 1) for k, v in rig.timings.items()})
    return 0


sys.exit(main(sys.argv[1:]))
