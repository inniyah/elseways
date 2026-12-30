# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The autorig authors
"""Autorig: from-scratch implementation of the method of Baran and Popović
(2007) following the clean-room functional specification. Core in NumPy only."""
from .mesh import Mesh, load_obj, load_mesh, weld, diagnose, Normalization
from .sdf import SignedDistanceGrid
from .geometry import WindingNumber
from .discretize import discretize, Discretization
from . import constants
from .pipeline import rig_mesh, rig_mesh_best, Rig, load_rig_npz
