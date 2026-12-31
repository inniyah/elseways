# Characters from meshes

Each folder: a mesh (OBJ), autorig's manifest (`character.yaml`) and, if
saved, its rig (`NAME_weights.npz` and `NAME.yaml`). Made into the game's
models by `tools/make_character.py` (see `tools/README.md`, "Characters
from a mesh: autorig"):

    python3 tools/make_character.py tools/characters/male/character.yaml ~/.harmos

Both are made into the repository too (`media/models/elseways/characters/`,
with `.` as the root), as the game's townsfolk wear them: made again
there when their manifest changes. A copy in `~/.harmos` goes first.

- `mannequin`: Quaternius, Universal Animation Library (Standard), CC0.
- `male`: "Low poly human male", VideroBoy, CC0
  (https://opengameart.org/content/low-poly-human-male); its rig is
  computed when it is made; it has no UVs, so it is dressed by parts
  (`engine: colours` in its manifest).
