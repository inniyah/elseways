# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The autorig authors
"""Numerical constants of the method.

Values marked "Annex A" are those observed in the reference program.
Decision of 14-11-2026: they are kept as they are, except for changes
justified as a technical improvement. Every change must:
  1. be noted here next to the original Annex A value,
  2. be recorded in REGISTRO_SALA_LIMPIA.md with its reason, and
  3. be validated with tools/compare_reference.py without worsening any
     pair that already meets the acceptance criteria.
Constants not from Annex A (own design) are marked as such.
"""

# Discretization
TAU = 0.003                 # distance field tolerance (paper §3.1)
MIN_MEDIAL_DEPTH = 2 * TAU  # minimum depth of a medial point (paper §3.1)
MEDIAL_MIN_COS = 0.0        # Annex A: angle ≥ 90° (the paper says 120°)
MAX_SPHERES = 1000          # Anexo A
GRADIENT_PROBE = 0.001      # Annex A: half side of the probing cube, in units of τ

# Normalization (Annex A)
NORMALIZED_SIZE = 0.9
NORMALIZED_CENTER = 0.5

# Visibility query (Annex A)
VISIBILITY_TOL = 0.002
VISIBILITY_SAMPLES = 100

# Gabriel edges: samples along the edge (Annex A)
EDGE_DEPTH_SAMPLES = 101
