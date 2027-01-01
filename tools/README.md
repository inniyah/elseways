# Tools

## ewsmap.py: maps from Python

Read, edit and write Elseways maps (`.ogz`) from Python 3, with no other
dependencies. Useful for generating levels, editing many maps at once, or
converting from other formats.

```python
import math, sys; sys.path.insert(0, "tools")
import ewsmap as lm

m = lm.Map.new(1024)                                     # or lm.Map.load("x.ogz")
m.fill((0, 0, 0), (1024, 1024, 128), tex=2)              # solid box, slot 2 everywhere
m.fill((160, 448, 128), (192, 576, 144), tex=(3, 5))     # sides slot 3, top slot 5
m.carve((320, 0, 96), (384, 1024, 128))                  # empty box
m.set_material((320, 0, 96), (384, 1024, 112), lm.MAT_WATER)
m.set_texture((0, 0, 112), (1024, 1024, 128), 4, faces=["+z"])
m.ramp((160, 448, 128), (256, 576, 176), "+x", tex=3)    # top rises from z 128 to 176
m.heightfield((0, 0, 96), (1024, 1024, 256),             # terrain from a function
              lambda x, y: 160 + 40 * math.sin(x / 95.0), tex=(4, 2))
m.shape((0, 0, 128), 16, [8, 8, 0, 0])                   # one cube, top corners in eighths
lv = lm.levels_from(height, (0, 0, 96), (64, 64), step=8) # terrain by levels, no steps:
lm.limit_slopes(lv)                                      # neighbours one level apart at most
m.level_terrain((0, 0, 96), lv, step=8, tex=(4, 2))
m.optimize()                                             # merge identical cubes

m.add_entity("playerstart", (96, 512, 128), [270])
m.add_entity("critter", (312, 512, 144), [0], name="guide")
m.vars["sunlight"] = 0xE0D0A0

for e in m.entities_of("critter"):
    print(e.name, e.pos, e.attrs)
x, y, z, size, cube = m.cube_at(100, 100, 100)

m.save("games/mygame/maps/mymap.ogz")
```

What to know:

* **Faithful.** Loading and saving gives back the same bytes, for Elseways
  (MLAM 4) and Tesseract (TMAP 1) maps, each saved in its own format. Old
  Cube 2 maps (OCTA) are refused: load and save them in the engine first.
  A damaged map raises `MapError` rather than anything else.
* **Coordinates** are world units. Boxes go from `lo` (included) to `hi`
  (excluded). Edits split cubes as needed; they stay cheap when they follow
  the grid you work at (16, 32...), as in the editor.
* **Textures** are slot numbers, the order of `texture` lines in the map's
  `-art.cfg`. Faces are `-x +x -y +y -z +z`; `+z` is the top.
* **Slopes** work like pushing corners in the editor: `ramp`, `heightfield`
  and `shape` set the four top corners of cubes, in eighths of the cube
  (for cubes of 16, steps of 2 units).
* **Terrain has small steps** where a slope crosses from one layer of cubes
  to the next: a cube has eight corners and can't be "sloped, then flat",
  so the slope is cut at its edge. Terrain shaped in the editor has the
  same. `heightfield(..., minsize=4)` splits those cubes to make the steps
  smaller, at the price of many more cubes. A ramp is exact when it crosses
  each layer at a cube's edge: the one above rises 16 units every 32, so
  with cubes of 16 it does.
* **Terrain by levels** has no steps: `level_terrain` takes whole heights
  in levels of `step` units, and with touching corners at most one level
  apart (`limit_slopes` makes them so, lowering peaks) every slope stays
  within one layer of cubes, as in Populous. A level of 8 on cubes of 16
  gives slopes of up to 27 degrees; a level of 16, 45 degrees.
* **Deformed cubes** (slopes and corners, from here or from the editor) are
  kept, but an edit can't cut through one; `MapError` says which and where.
* **After geometry edits** the saved map leaves out merged faces and the
  precalculated visibility, which would no longer match; the engine works
  without them. In the engine, `/remip` and `/savemap` merge faces again
  (faster rendering) and `/pvs` recomputes visibility. Editing only
  entities or variables keeps everything.
* **Entities**: `type` is a number or a name from `ENTITY_TYPES` (engine and
  RPG types); `name` is the RPG definition the entity spawns.

**Smooth terrain as a mesh.** `TerrainMesh` turns a height function into
tiles of OBJ models with no steps at all, which the player walks on through
their triangles:

```python
t = lm.TerrainMesh(height, area=(0, 0, 1024, 1024), tile=256, grid=8)
t.material("textures/legacy/pk02/pk02_sand01_C.png", lambda x, y, z, slope: z < 150,
           normalmap="textures/legacy/pk02/pk02_sand01_N.png")
t.material("textures/legacy/blindabuser/ba_rock_new.png", lambda x, y, z, slope: slope > 34)
t.material("textures/legacy/blindabuser/ba_grass_new.png")         # everything else
models = t.write(".", "generated/mymap")                     # media/models/generated/mymap/...
m.add_models(models)                                         # one mapmodel entity per tile
art = "mapmodelreset\n" + lm.mapmodel_cfg(models)             # for the map's -art.cfg
```

Up to four materials. At each point the first one whose test passes (world
x, y, z and the slope in degrees) is used, and the engine blends them over
`blend` units (12 by default) where they meet. Each tile gets a small weight
map (`weights.png`, `weights=64` pixels a side) whose red, green, blue and
alpha say how much of each material goes where. Materials are matte unless
given `spec=` (percent). Model textures show their own colours as they are,
so a texture that looks right on cubes may look too bright here. The mesh
is not part of the map's cubes: in the editor it is a map model (you can
move or delete the tiles, not reshape them) and the editor's texture
blending doesn't apply to it. The minimap does show it. It costs a few
tenths of a millisecond a frame more than cubes.

Any OBJ model can blend textures the same way, with these lines in its
`obj.cfg`:

```
objlayer <mesh> <n> <texture> [<normal map>] [<shine %>]   // n from 0 to 3
objlayermap <mesh> <weights.png> <su> <sv> <ou> <ov>        // weights at texcoords * s + o
```

If one layer has a normal map, all need one.

**Building on it.** Cubes and the mesh live together: the engine draws
both and the player collides with both, so a hill may run through a wall.
To put a house of cubes on the hills, flatten the ground under it a little
below its floor (so the grass doesn't show through), then build:

```python
t.flatten((384, 256), (480, 320), 174, margin=32)       # flat at 174, back to the hills over 32
way = t.route((512, 512), (432, 336), avoid=lambda x, y, z: z < 148)  # around the water
t.path(way, width=14)
t.material("textures/legacy/blindabuser/ba_dirtstones.png",     # before the others: paths and yards
           lambda x, y, z, slope: t.near_path(x, y) or t.on_flat(x, y))
...
m.house((400, 264, 176), (64, 48), wall=3, floor=6, roof=7, base=4, door="+y")
```

`house` makes walls with a door and windows, a 45 degree roof along the
longer side, a stone base and a light inside, all of cubes the editor can
change afterwards. With `lightgroup=N` the light asks the script alias
`light_N` for its radius and colour, so `daynight.lua` (in
`config/rpg/utilities`) can turn it on at dusk: `daynight_lights(N, radius,
colour, on, off)`. It needs a grid of 8 and a shorter side that is a
multiple of 16. `t.height(x, y)` gives the ground with its flattening, for
placing things on it.

**People walking.** The engine's characters find their way along the map's
waypoints, `<map>.wpt` next to the `.ogz`. `Waypoints` writes them from
paths:

```python
way = t.route(square, door, avoid=water_or_houses)   # climbs 26 degrees at most
t.path(way, width=14)                                # cut level into the hillside
wp = lm.Waypoints()
wp.add_path(way, t.height)                           # after every path is cut
wp.save("games/elseways/maps/mymap.wpt")
```

`path()` levels the ground across a path (`grade`, 16 units to each side
by default): the engine's characters slide down anything steeper than 30
degrees, sideways too, so a path along a hillside needs it. Where paths
meet, the nearest one decides. A character is sent round places with
`r_action_patrol self "10 1" 4000 1` (location entities by tag, waiting
4 s at each); see `games/elseways/scripts/villager.cfg`.

**Trees, bushes, grass and stones.** `Props` scatters map models over the
ground by rules, keeping them clear of each other; place the big things
first:

```python
props = lm.Props(seed=7)
props.scatter(t.height, ["legacy/vini/tree", "legacy/wind/trees/green1"], spacing=30, room=22,
              where=lambda x, y, z, slope: slope < 28 and not t.near_path(x, y, extra=10))
props.scatter(t.height, ["legacy/wind/trees/grass1"], spacing=22, chance=0.45, room=6)
m.add_props(props, first=len(models))        # after the terrain tiles
art += props.mapmodel_cfg(first=len(models))
```

Trees in media/models collide only at their trunk, and grass, shrubs and
mushrooms not at all.

**Shaping by hand, smooth in the end.** The editor's heightmap mode shapes
ground of cubes by hand: E for edit mode, select an area, H, and the mouse
wheel raises and lowers it (hold 9 and turn the wheel for another brush).
Its cubes have the same facets as `heightfield`, so turn the result into a
mesh: save it (`/savemap sculpt`) and run

```sh
python3 tools/examples/sculpt_to_mesh.py games/elseways/maps/sculpt.ogz
```

which writes `sculptmesh` next to it: the same ground, rounded off and
smooth, with grass, rock and sand, its water, entities and settings, and
without the cubes of the ground. The shaped map stays as it was, to change
and convert again. In your own scripts, `m.ground(x, y)` is the height of
the surface at a point, `HeightGrid.from_map(m, smooth=16)` a height
function for `TerrainMesh` from it, and `m.water_level()` the top of the
water.

**Seeing changes at once.** In the engine, `/mapwatch 1` reloads the current
map whenever its file changes, keeping where you stand and look (and edit
mode); `/reloadmap` does it once. Run your script, look at the result,
change the script, run it again. The game starts the map afresh on each
reload, so new entities appear (and map scripts run their "load" again).

Examples:

* `games/elseways/maps/side.py` builds the side-view demo level.
* `examples/village_tower.py` edits an existing map: a tower and an apple
  next to where the player starts in the village.
* `examples/hills.py` makes rolling hills with a lake from a height
  function; `examples/levels.py` makes the same hills by levels, without
  steps; `examples/hills_mesh.py` makes them as a smooth mesh (see below),
  with grass on the flat, rock on the slopes and sand by the water.
* `examples/village_hills.py` puts six houses on those hills, on
  flattened ground, with dirt paths from a square that go around the lakes
  and the houses, a villager for each house that walks to the square
  and back, and groves, pines, bushes, grass and stones around. Try it
  with `/profile_chase`.
* `examples/path_level.py` makes a level along a path over the hills,
  seen from the side: left and right go along it, up and down a little
  across it, with floating platforms and steps up to a lookout
  (`moveprofile 3`, started by `games/elseways/mapscripts/pathlevel.lua`
  for any map whose `-art.cfg` sets `mappath`).
* `examples/path_graph.py` joins squares by such paths: in a square the
  player walks freely and leaves by the path it chooses (`movenode` and
  `moveedge`, in the map's `mapgraph`).
* `examples/cave_castle.py` makes a path through a cave and a castle,
  with platforms at different heights inside, seen with the view cut open
  (`sidecut`): what stands in front isn't drawn and shows dark where cut.
  For that, the ground has to be solid: `terrain.write(..., bottom=...)`
  closes it underneath, and `m.flood(terrain.height, level)` puts water
  only where the ground is low, not under the hills. The cut is made only
  indoors, under a roof, while walls hide the player; a wall in front of
  the path should stand 16 or more in front of the strip, so that the cut
  takes all of it.
* `examples/street_level.py` makes a wide street (`mappathwidth 128`), as
  in Double Dragon: room in depth for things at different heights in front
  and behind, such as a dock whose steps climb towards the back, a walkway
  behind crates, and a warehouse with a roof, which is seen cut open. A
  path of a graph can have its own width and say whether to cut:
  `moveedge from to "points" width cut`.
* `examples/sculpt_to_mesh.py` turns ground shaped in the editor into a
  smooth mesh (see above).
* `bench_terrain.sh` builds the three and prints the frame rate of each at
  the same spot.

`test_ewsmap.py` checks that every map in `games/` (or the ones given)
comes back byte for byte, and tries the edits.

`test_view.py BINARY` walks the maps these tools make in the game itself
(a build with the control channel, under `xvfb-run`), and checks that the
camera doesn't jump and that the view changes mode where the map says, and
only there (`docs/view-modes.md`).

## Levels drawn in Tiled

[Tiled](https://www.mapeditor.org) is a free 2D map editor. A world of
squares and paths for the game can be drawn in it, seen from above,
and made into a level:

    python3 tools/tiled_world.py tools/tiled/world.tmx .
    python3 tools/tiled_world.py tools/tiled/world.tmx . --watch

The second keeps watching, and makes the level again whenever the map is
saved; in the game, F8 loads the map again. Each time the ground goes in
a folder of its own (`media/models/generated/<name>/b<time>/`, the one
before removed): the game keeps the models it has loaded, and would show
the old ground under the same names. The map is added to
`games/elseways/game.lua` the first time, so `/map world` (its `name`)
plays it.

Open `tools/tiled/ews.tiled-project` in Tiled (File > Open Project):
the object classes below then show in the class list of an object, with
their properties. `tools/tiled/world.tmx` is an example to start from.

* **1 pixel is 1 unit** in the game, or `scale` units: with `scale` 2 a
  map of 1024 pixels makes a world of 2048, with 4 one of 4096. The world
  is the smallest the engine has that holds it (1024, 2048, ... 65536 a
  side). It must be a multiple of 256 units a side, the tiles square.
  North is at the top. Squares, forests and the hills' tiles grow with
  `scale`; the paths' width (`width`) and heights are in the game's units.
  Making the example takes about 2 s at 1024, 8 s at 2048, 30 s at 4096.
* **Map properties:** `water` the water's level (144), `width` the paths'
  width (32), `smoothing` how round the ground is, in pixels (64),
  `scale` units a pixel is (1), `name` the map's name. The ground's
  materials, by name (see Named materials below): `ground_shore` by the
  water (`sand`), `ground_path` on paths and squares (`dirt`),
  `ground_slope` on steep slopes (`scree`, stony earth), `ground` everywhere else
  (`grass`). The land: `relief` how high gentle rises and hollows over
  the tiles' heights are (16, 0 for none; less by the water, none under
  it), `relief_size` how far apart (384); `wild` how much grows in the
  wild, from 0 to 1 (0.5): groves and meadows between them, the trees
  never within 96 of a path or a square (the camera is there) and the
  big ones (which don't collide) not within 240; bushes, rocks (more on
  slopes and on rock and snow, where pines grow instead), flowers in the
  meadows by the ways. The same map makes the same land every time.
* **`terrain`**, a tile layer of the tileset `terrain.tsx`: each tile has
  a `height` (104 deep water, 128 water, 150 shore, 168 flat,
  192, 224, 264, 320 peak) and a `ground`, the name of a material
  (`grass`, `dirt`, `sand`, `rock`, `snow`, `cobbles` ...); the
  numbers on the tiles are their heights. Steep ground, the ground by water
  and paths and squares take the materials above. The ground blends 4
  materials at most, those of the map's properties and of its tiles
  together; with more, it says which.
* **`squares`**: ellipses, squares where paths meet, as big as drawn, or
  `radius` units if set (handy with `scale`); `cut` `auto`, `never` or
  `always` (the view cut, `sidecut`).
* **`paths`**: polylines, drawn with a few points and made into curves.
  An end on (or near) a square joins it; an end elsewhere is a dead end.
  `width`, `cut`.
* **`objects`**, by class: `start` a point, where the player starts (in
  the first square otherwise); `tree` a point, a tree (`model`,
  `scale`); `forest` a rectangle or polygon full of trees; `building` a point, a building of `tiled_building.py` (see
  "Buildings in a world map" below).

It warns about what it leaves out, and where a path is too steep to walk,
with the place in Tiled's pixels. `tiled.py` reads
Tiled's maps (TMX or JSON) for other tools.

## Levels seen from the side, in Tiled

`tiled_side.py` makes a path level from a map of Tiled drawn as the player
sees it: left to right along the path, bottom to top, in tiles of the
named materials (`tools/tiled/materials.tsx`, made by `make_tileset.py`
from the materials' names, `config/materials/`; run it again after adding materials).

    python3 tools/tiled_side.py tools/tiled/lane.tmx .
    python3 tools/tiled_side.py tools/tiled/lane.tmx . --watch

`tools/tiled/lane.tmx` is an example: a street at night with a house
behind it, a lamp post, platforms and a house to walk through (`/map
lane`). Depth is in the tile layers, from the back to the front:

* `back`: behind the path, walls and façades;
* `behind`: the back half of the path, as crates at the back;
* `middle`: the whole path, from the back wall to a little in front: the
  ground, floors, ceilings, platforms;
* `ahead`: the front half of the path;
* `front`: in front of the path, as the front wall of a house. Under a
  roof (a `middle` tile above the player), the view is cut open in front
  of the path, and it goes.

A tile is of its `material`, with `top` on its top face, if it has one
(`grass_dirt`: earth with grass on top). Each column's ground (the
`middle` tiles up from the bottom row) goes on towards the camera and
behind, as the ground of a street, not a shelf. Map properties: `cell`
units a tile is (16), `width` how far the player moves across the path
(64), `hour` the hour it starts at, for day and night (lamps are light
group 1 and windows group 2 in the example), `fill` the material
under everything (`rock`), `name`. Objects (points): `start`,
`light` (`radius`, `colour`, `group`), each with `depth`: `behind`,
`middle`, `ahead`, `back`, `front`, or a number from -1 (back) to 1
(front). The classes are in `ews.tiled-project`.

Pieces not on the grid of tiles, as objects:

* `window` (a point): a window's model on the face of the wall at its
  `depth` (`back`), its middle at the point: `model` is `window`,
  `window_arch`, `window_shutters` (or any model), with
  `scale`. Its glass glows at night, and `light` (true) puts a small light
  in front of it, lit at night too. Indoors (where a `front` wall is in
  front of it) it is lit always; `lit` says otherwise: `night` or
  `always`. The models are made by `make_models.py` (in `media/models/elseways`, textures from the named
  materials); the engine's `modelglow model percent` turns a model's glow,
  and the day and night script's `daynight_modelglow(model, percent, on,
  off)` does it by the hour.
* `arch` (a rectangle): an arch, of `material` (`stone`), `thickness` thick
  (8), with an opening of a round top; at `depth` `back`, or
  `middle` for a gate to walk through.
* `beam` (a rectangle): a beam across, from behind the back wall to the
  front, of `material` (`old_wood`): a mine's, a ceiling's. It is a
  model (`ewsmap.box_model`, under `media/models/generated/beams`),
  which the view cut indoors leaves whole rather than cut open: small
  models go whole or stay whole (`cutwhole`, 64, is how far in front of
  the cut they can stand out). The path's own cubes (`middle`) end short
  of the cut, so as not to be cut open either.
* `column` (a rectangle): a column of `material` (`stone`), with a base
  and a capital, at `depth` `front`.
* Lamps, points: `torch`, a torch on the wall (the model
  `legacy/deadkir/torch`) with a flame and a light that flickers, lit always, for
  caves, castles and mines; `lantern`, a lantern on an iron arm out of
  the wall; `streetlamp`, a street lamp of iron, standing on the ground
  under the point (at `depth` `behind`). The lanterns' glass glows and their
  light is on at night (light group 1), as the windows'. Every lamp's light
  casts shadows: a lantern's roof, arm and post cast theirs, and its glass,
  corners and floor are a model apart (`lantern_lit`, `streetlamp_lit`,
  tools/make_models.py) that casts none, as the light is inside.
  `scale`, `radius` and `colour` change them. In Python: `ewsmap.place_lamp(map, props,
  kind, x, y, z)`; the castle of `cave_castle.py` has torches.

The engine's lights have a flag more, 32: the light flickers, as a flame's.

Doors to other levels: `door`, a point on the ground at the door, with
`destination`, the level it leads to (its name, or its `.tmx`). Against
it at the back of the path (`depth` `back`; `front` for a door at the
front) for a moment, the player goes through, to the door of the same
name in that level: `name`, by default both levels' names, so that two
doors that lead to each other find each other with nothing said. The day
goes on from one level to the next. `tools/tiled/house.tmx` is the inside
of the first house of `lane.tmx`, through its door:

    python3 tools/tiled_side.py tools/tiled/lane.tmx .
    python3 tools/tiled_side.py tools/tiled/house.tmx .

Squares, where streets meet in the same map: `square`, a point on the path,
with `radius` (the path's width by default), `behind`, the `.tmx` of the
street that leaves it behind (away from the camera), and `ahead`, the one
in front. Each is a side level as any, drawn as its player sees it; it is
built turned a quarter round, its start at the square, with its camera on
its left as it goes (`movecamleft`). Leave the square, and the first
columns of the streets that leave it, free of walls. The streets are
joined as squares and paths (`mapgraph`); the view is cut always, but only
above the ground under the player (`camcutfloor`): what stands between the
camera and the player goes, the ground in front stays. `square.tmx` is a
square between `north.tmx` and `south.tmx`:

    python3 tools/tiled_side.py tools/tiled/square.tmx .

## Buildings drawn by floors

`tiled_building.py` makes a castle, a dungeon or a mansion from a map of
Tiled seen from above, two tile layers for each floor, from `0` at the
bottom: `storey_N`, what stands on it, and `floor_N`, its floor (the
ceiling of the floor below). A tile of `materials.tsx` in `storey_N` is a
wall of its material, as high as the floor (`height`, 64); the pieces of
`plan.tsx` are doors, windows (a model on each side, lit always inside),
stairs (up to the next floor where the tile's arrow points: turn it with
Z; next tiles of stairs are one flight, the floor above opened over it),
battlements, columns and empty tiles. Where `floor_N` has nothing there is
a hole: a courtyard, a well. Torches, lanterns, lights, the start
and doors to other levels are objects with their `storey`; those on a wall
hang on the wall next to them. `tools/tiled/castle.tmx` is a castle: a
curtain wall with a gate and a walk with battlements on top, a keep of two
floors and a roof, stairs from the courtyard to the walk, a well:

    python3 tools/tiled_building.py tools/tiled/castle.tmx .

The player walks freely in it, seen from above (`mapview = "storey"` in
its art), and by storeys where it is indoors, as the paths cut the view:
under a roof, or where walls hide the player from the camera, everything
higher than `mapstorey` (the storey's height less 20, or the map's
property `cut`) over the floor right under the player is cut away, the
storeys above, the roof, the tops of the walls, and what the cut opens is
flat black, as the walls of a plan; going in, the cut comes down from
above (`interiorstoreyopen`), and going out it goes up again. Outdoors (the
courtyard, the walk on the walls) nothing is cut. A rectangle of class
`yard` in the objects (on its `storey`) marks a place open to the sky,
a courtyard: there the view is an area, the chase camera lower and
further, as out of doors, rather than looking down on a plan (the
view's modes, `viewmode`). In a world map (`tiled_world.py`) a `yard`
rectangle is an open place off the paths, seen the same way; a path's
`view` property says how it is seen, `side` (as a street) or `path`. On the stairs the cut
goes up and down step by step: the steps are floors too (`mapfloor`),
crates are not. The flames and smoke of the storeys cut away aren't made.
The camera keeps its distance, the same way round as it goes; the mouse
and the right stick turn it round and tilt it, and a moment after they
let go it goes back slowly to its slope (`interiorstorey`; the wheel or the
triggers bring it nearer). Doors (`door`) lead to other levels: a
street seen from the side, a world map. `make_tileset.py` makes `plan.tsx`.

## A building in a street, in the same map

A side level can hold buildings of `tiled_building.py` behind its path: an
object `building`, a point, with `plan`, the building's
`.tmx`, and `door`, which of its doors to the outside on floor 0 (door
tiles in its outermost wall; 0, the one nearest the middle of its bottom
edge). The building is built behind the path, turned so that that door
opens onto the back of the path at the point, its floor 0 at the ground
there; whatever the level had there is cleared. Going up into the door,
the player leaves the path and walks freely in the building, with the
chase camera, by storeys as in a building of its own; out through the
door, back on the path, seen from the side again. The engine keeps the
building's box as a place off the paths (`movezone` in `mapgraph`).
`tools/tiled/town.tmx` is the street of `lane.tmx` with the castle of
`castle.tmx` behind it, its gate halfway along:

    python3 tools/tiled_side.py tools/tiled/town.tmx .

## The ground of a world map: cubes, or a mesh

`tiled_world.py` makes the ground of cubes by default (the map property
`ground_cubes`, 16; or 32, 64), shaped as in the editor with their corners
pushed: the same height as the mesh (relief, paths made level, squares and
plots flattened). Each column is of the material of its place; where two
meet, of the first with the other as its layer (`texlayer`), and the map's
blend map says, every 2 units, which of them shows: soft, uneven edges, as
the mesh's. The grass grows its blades on it (`texgrass`), only where it
shows. The engine works out which faces blend as the map loads
(`calcblendsurfaces`), as a map made outside the editor has none saved.
Each cube's corners stay within one layer of cubes (where the ground goes
through a layer, the line follows the cubes' edges), so the ground has no
steps; with cubes of 16 those lines and the banks round lakes and plots are
half as square as with 32. In `bigcounty8` (8192 a side) it takes about 4
minutes to make and writes no ground models (the mesh: 12 minutes and
262 MB). `ground_cubes 0`, or
`--cubes=0` on the command line, makes the ground a mesh, as before: for
the ground that cubes can't shape, such as rocks.

## Streets and buildings in a world map

A path of `tiled_world.py` can be a whole side level: a polyline in
`paths` with the property `level`, the level's `.tmx`. The path
runs straight then, north, south, east or west, from the square at one end
to the square at the other (a little off is put straight), and the level
is built in the middle of it, of cubes, its front (where the camera is) to
the left as the path goes, its ground at the height of the world there:
the world is flattened under it, and at its ends as high as its first and
last columns, for the rest of the path to come up to them. Along it the
camera stays in front of it, as in the level on its own (`moveedge`'s last
argument); its buildings (`building`) come with it, behind it, walked into
through their doors. Its floors, lamps, lit windows, fog, floors that
behave (`surface`) and doors are the world's. `tools/tiled/county.tmx` is
a world of four squares, the street of `town.tmx` with its castle between
two of them:

    python3 tools/tiled_world.py tools/tiled/county.tmx .

From the square where the player starts, east: the street, seen from the
side; halfway along, up into the castle's gate, seen from above by
storeys; out again, on along the street to the next square.

## Buildings in a world map

A building of `tiled_building.py` can stand in the world on its own, by a
square or a path: an object `building` in `objects`, a point where its
door goes, with `plan` (the building's `.tmx`) and `door` (which of its
doors to the outside on floor 0, the one nearest the middle of its
bottom edge in Tiled first, 0). Its door faces the square or path
nearest to the point, north, south, east or west, its floor 0 as high as
the ground there; the world is flattened under it and round it.

* By a **square**: its door's face a little into the square, so the
  player walks from the square straight in.
* By a **path**: it is set back from the path, as far as it takes for the
  path not to go over it (a path that isn't straight north, south, east
  or west), and the tool makes a doorstep: a little square from the
  middle of the path to inside the door, walked across freely, the
  camera up, as in any square. From the path, towards the building, onto
  it; on to the door.

In it, as in a building in a street: by storeys, with the chase camera
(`movezone`). A building over a path, a square (but the one it faces), a
level along a path or another building is an error, with its place in
Tiled. `tools/tiled/county.tmx` has the inn (`inn.tmx`, two floors) by
the village square, a cottage (`cottage.tmx`) by the market and another
by the path south of the village.

## Floors, for the view cut

Indoors, the view cut opens the front of what stands between the camera
and the player, but keeps what is lower than the floor under the player:
the ground in front stays. The floor is the path's, the square's, the
storey's, not the crate, the platform or the dip the player is on, nor the
bottom of a pool: each level says where its floors are, in its -art.cfg,
`mapfloor = "x1 y1 z1 x2 y2 z2 ..."`, points on them at their heights.
Near the player (48 round), the highest of them that isn't above what the
player stands on is the floor; if the player is deeper than `camcutpit`
(12) below it, in a pit, the floor goes down with the player.
`tiled_side.py` writes the ground along each path, with the crates and
dips narrower than 5 columns taken off (`ewsmap.floor_profile`);
`tiled_building.py` each storey's floor; `tiled_world.py` the ground along
the paths and on the squares. With no floors near, the floor is what the
player stands on.

## What lives in a level: actors

The importers (`tiled_side.py`, `tiled_building.py`, `tiled_world.py`, by
way of `tiled_actors.py`) put the game's entities where the objects of
these classes are; what they do is the game's Lua (`docs/actors.md`):

- `critter`, `item`, `obstacle`, `container`, `trigger`, `platform` (a
  point): the entity, made from its definition: the property `definition`,
  or else the object's name (`guide` is `critters/guide.lua`). `yaw` is
  where it faces (in a level seen from the side, towards the camera if not
  given), `amount` an item's quantity. Critters, obstacles, containers and
  triggers stand on the ground under the point.
- `platform` drawn as a polyline (or a polygon): a platform that goes
  along it, there and back (round and round for a polygon). Its points
  become route points tagged `tag`, `tag` + 1... (100, 110, 120... if not
  given; the way back goes through points tagged `tag` + 50 onwards), and
  the platform's script can send it to one and have it wait there
  (`self:move_to(tag)`). In a world map, `height` puts the way over the
  ground.

`tools/tiled/lane.tmx` has one of each kind the game has: the guide
at the start, a spike trap before the pit, a lift up to the upper floor and
a waterwheel that turns at the back; and a barrel with a padlock
that the guide's key opens.

## Where the characters walk, and the places they go to

`tiled_world.py` writes the ways of its characters as waypoints
(`<map>.wpt`, `tools/tiled_ways.py`; the engine finds their routes over
them, `src/rpggame/rpgroutes.cpp`): a waypoint every 32 units across each
square, every 24 along each path (not along a level: its street is the
player's), and in each building a waypoint on each tile one can stand on,
on each floor, up its stairs and out of its doors, linked to the nearest
square or path. `tiled_building.py` writes a building's own, what its doors
lead to.

The places they go to have names (`world.place("inn")` in Lua, and any
place a script names: `self:go("market")`): each square, each building
(its object's name, or its plan and number: a place inside it under its
roof; and `NAME door`, out of its door), and each `location` object (a
point, with a name; `radius`, 24). The map's `hour` property starts its
day and night. `tools/tiled/county.tmx` has three people with days of
their own (`games/elseways/scripts/townsfolk.lua`).

## Characters from a mesh: autorig

`tools/autorig/` is autorig (MIT): from a character's mesh (an OBJ, standing,
+Y up, facing +Z) it finds its skeleton among its templates (humanoid,
dog, horse...), the weight of each joint on each vertex, and moves it with
animations made for its template; `tools/autorig/README.md`, `GUIDE.md`
and `INTEGRATION.md` tell how. It comes with Quaternius's humanoid
animations (CC0), as its clips (`tools/autorig/animations/quaternius/`).

`make_character.py` makes the model the engine loads from autorig's
manifest, `character.yaml` (its keys in `tools/autorig/autorig/assetbuild.py`,
and `engine:` for the game):

    python3 tools/make_character.py tools/characters/male/character.yaml ~/.ews

It writes `media/models/elseways/characters/NAME/`: `NAME.iqm` (the mesh, the
skeleton and the animations, by `glb_iqm.py` from autorig's GLB), `iqm.cfg`
(the game's animations by name: `idle` from `Idle_Loop`, `forward` from
`Walk_Loop`...; tags for what it holds and wears, `tag_rhand`...) and its
skins. A mesh with UVs (`vt` in the OBJ) keeps them: each of its materials
(`usemtl`; in its `.mtl`, `map_Kd` is the texture, or `Kd` a colour) is a
mesh of its own with its texture, copied next to the model. A mesh with no
UVs is painted by the parts of the body: `engine: colours: {skin, shirt,
trousers, shoes}`, each part the joints that move it most (`PARTS` in
`make_character.py`; `parts: {neck: shirt}` moves a joint to another), or
one colour all over (`colour`). The hands and the head are tags made level
in the pose it stands in (its idle animation): what it holds hangs from its
hand, upright, and faces where it faces. A character's definition
uses it with `mdl = "elseways/characters/NAME"`. When the manifest asks for
the rig to be computed (`rig: {family: human}`), it takes some seconds,
and it is kept in `~/.cache/ews-characters` with autorig's GLB, made
again only when what they come from changes.

`tools/characters/` has two: `mannequin` (Quaternius's, with its rig saved)
and `male` (a low poly man, rigged when it is made). Both CC0.

## Grass, rays of light and particles

The material `grass` grows blades of grass on its tops, that sway
(`texgrass`, blades made by `make_materials.py`; how high, `grassheight` in
the map's art, and how far they are seen, `grassdist`, in
`games/elseways.cfg`). Torches show their light's rays in the air
(volumetric light; `rays` on `torch`, `lantern`, `streetlamp` and `light`
turns them on or off; `volscale` and `volcolour` in a map's art make them
stronger or weaker). The importers' object `particles`, with `kind`, puts
particles at its point: `fire` (fire and smoke), `smoke`, `steam`,
`fountain`, `snow` and `leaves`, these two falling over an area of `radius` from `height` above; `scale` and
`colour` change them. The castle smokes from its keep.

The wind blows where `windyaw` says (as the sun's yaw) and as fast as
`windspeed` (units a second, 24 a breeze): the grass sways with it, more in
more wind, and so do the models with `mdlwind N` in their configuration
(trees, bushes, plants: their top N units in a breeze, their foot not at
all). The shadows of clouds go over the sunlit ground with it:
`cloudshadow` (how dark, 0 none), `cloudshadowsize` (how big),
`cloudshadowcover` (how much of the sky) and `cloudshadowsoft` (their
edges). `side-art.cfg`, under every level made by the importers, sets a
breeze and some clouds; a level's art can change them.

## Woods: many trees at once, and how far they are seen

A wood is thousands of map models, and drawn one by one each would be a call
to the graphics card with its own matrices, which costs the CPU far more
than drawing them costs the card. The copies of a model that stands still
(no frames, nothing linked to it, no envmap of its own) are drawn together
instead, a call for each of its meshes, each copy with its place, its turn,
its size and its colour (instancing): in the view, in the shadows of the sun
and of the lights, and in the light they bounce. They sway in the wind and
are cut by the view cut as if drawn one by one. `modelinstancing 0` draws
them one by one, to compare; `mapmodelstats` says what the last frame drew
of the map models in view: how many one by one, and in how many calls how
many copies.

Far off, a map model goes when it looks small enough (`maxmodelradiusdistance`:
how far, in times its radius), and no further off than `mdlviewdist N`
in its model's configuration says: grass and small plants, which far off
show little and are many (`legacy/vini/grass` 600 units, the plants 800, the
bushes 1400). On the last of the way (`modelfade`, a fraction of it) it
fades out, not gone at once.

## Fog

Fog can lie low on the ground: `heightfog` (how thick: at 1, 100 units of
it let a third of the light through), `heightfogbase` (the height it is
thickest at, and below), `heightfogfalloff` (how high it rises, thinning
out) and `heightfogcolour` (0: as the fog's, `fogcolour`), in a map's art;
the importers write them from the map's properties `fog`,
`fog_height` and `fog_colour`, at the level's lowest ground (by the
water, in a world map). Banks of fog of their own, round and soft and
thickest in the middle, are `fogvolume X Y Z RX RY RZ DENSITY [COLOUR]`
(the four nearest the camera are drawn); in Tiled, the object `fog`, with
`radius`, `tall`, `density` and `colour`, puts one over the ground under
its point, and from Python `ewsmap.fog_volume()` and `fog_cfg()`. Fog is
no brighter than what it lies over, give or take: in a dark cave it doesn't
glow. The world map has a mist by its lake, and the cave of
`cave_castle.py` a blue one over its pool.

## Special materials of their own

Besides water1..4, lava1..4 and glass1..4, `config/specials.cfg` makes
kinds of water, lava and glass of their own, each with its settings
(`matkind NAME water|lava|glass`, `matkindset NAME SETTING VALUES`): rivers
that flow one way or another (`river_east`, `river_west`, `river_north`,
`river_south`: their waves go with them, and they push what is in them),
a lake, a swamp, lava that flows (`lavaflow_*`) and ice. In the editor they
are `/editmat river_east` and the rest; maps keep their names, and from
Python they are `lm.kind("river_east")`:

    m.set_material((x0, y0, z0), (x1, y1, z1), lm.kind("river_east"))

In Tiled they are painted: the tileset `tools/tiled/specials.tsx`
(`make_tileset.py` makes it) has a tile for each, of property `special`:
`water`, `lava`, `glass`, `death` (what kills), `clip` (an invisible
wall) and the kinds of `config/specials.cfg`, rivers with an arrow the
way they flow. In a side level, a tile layer `special` sets its tile's
cell across the whole depth of the path (the street of `lane.tmx` has a
ditch of water); in a world map, a layer `special` over the terrain makes
the water of its cells of that kind, or lava, and `death` and `clip` go
from the bottom up over the ground; in a building, `special_N` on floor N
fills what `empty` dug into it with water or lava (a pool, a moat), and
`death` and `clip` the whole storey. From Python:
`ewsmap.special_material(name)`.

Surfaces, floors that behave: how one goes on a floor, apart from how it
looks. `config/surfaces.cfg` has classes of them (`surface NAME`,
`surfaceset NAME KEY VALUE`): `ice`, that one slides on, `mud`, that one
sinks into a little and goes slowly in, `quicksand`, that swallows whoever
stays on it, `sticky`, `bouncy` and `embers`, that burn. The engine knows
`speed`, `grip` (how quickly one starts, turns and stops), `jump`,
`bounce` (what one keeps of one's fall, bounced back up), `sink` and
`sinkspeed` (how deep and how fast one sinks in: the model is drawn lower,
slower the deeper) and `swallow` (one goes on sinking, and dies all
under). Any other property is the game's: Lua hears of the player going
onto a class with one, being on it and leaving it
(`config/rpg/utilities/surfaces.lua`: a function by the property's name in
`surface_props`; `burn` is there, as an example).

A material's texture can be of a class: `texsurface CLASS` in
`config/materials/` (ice slides, snow and sand let one sink a little,
wet stone grips less), wherever it is, with nothing painted: what looks
like ice, is. Materials made for it: `mud`, `quicksand`, `embers`
(glowing), `resin` (sticky) and `mushroom` (a mushroom's cap, that
bounces), their textures from `make_materials.py`. `/echo (surfacehere)`
says what the player is on.

Where else: zones (boxes) of the map, that win over the texture under them
(mud that looks like earth, a hidden trap): `surfacezone NAME X1 Y1 Z1 X2
Y2 Z2` in its `-art.cfg`, cleared as a map starts; one is on a zone with one's feet in it
or on its top. In Tiled, a tile layer `surface` with the tiles of
`tools/tiled/surfaces.tsx` (`make_tileset.py` makes it, from
`config/surfaces.cfg`), painted on the ground they are (side levels; the
street of `lane.tmx` has a stretch of each). From Python:
`ewsmap.surface_zone()` and `surface_cfg()`.

Water foams where it is shallow, by its shores and round what stands in
it: `waterfoam` (how much, 0 to 1) and `waterfoamwidth` (down to how deep)
in a map's art, or a kind's `foam` (rivers more, the swamp hardly). Rings
of ripples spread from where something goes into the water or wades
through it (`waterripplespeed`; `waterripple X Y Z STRENGTH` makes one).

## Named materials

`config/materials/` holds ready-made materials, each an alias
`mat_<name>` that sets up one texture slot with its shader: stone, brick,
wood, roof tiles, metal, glass, lit windows, grass, sand, snow ... A comment
above each one says what it is. They come in sets, a file each, every set
with the same names: `elseways.cfg`, the game's (the set by default), and
`legacy.cfg`, with the textures that came with Lamiae
(`media/textures/legacy`). The game's set starts as a copy of legacy, and
its materials get textures of their own (`media/textures/elseways`) as
they are made. In a map's art file:

    exec "config/materials/elseways.cfg"
    mat_brick
    mat_lit_window

Each call adds one slot, after the ones already there. What they do:

* shine (`specscale`, `gloss`), as wet rock (`wet_rock`) or metal;
* reflection of the nearest `envmap` entity (`wet_rock`,
  `polished_metal`, `glass`);
* reflection of what is in the picture (screen reflections, `ssr`) on the
  most polished (`gloss` 2: `marble`, `wet_cobbles`, `ice`,
  `wet_rock`, `polished_metal`), as much as their `specscale` and
  `ssrscale` (0.6) say, up to `ssrdist` (384) away; `ssr 0` turns them
  off, `ssrdebug 1` shows where they are found (green) and not (blue);
* transparency (`glass`): the cubes need the `alpha` material;
* light of their own (`lit_window`, `lamp`, `lit_glass`): it only
  makes the surface bright; to light what is around, add a light.

A Tiled map says its set with its property `materials` (`legacy`, say);
from Python, `materials.use("legacy")` before the palette.

`materials.py` does the bookkeeping from Python: `Palette(art)` gives the
slot of each name, in the order first used, and `cfg()` gives the lines to
add to the art file. They also set `matslot_<name>`, so scripts can find
the slot. `examples/village_hills.py` uses it.

In the examples: the cave (`cave_castle.py`) is of dry rock outside and
wet rock inside, which shines and reflects, with a puddle; the castle of
stone blocks, a floor of polished marble that reflects it, planks, iron lintels, lit windows and lamps; the
street (`street_level.py`) of cobbles and brick, with the windows of the
houses behind it and street lamps lit at night. A path level's art file
can say `maphour = 21`: day and night go by from that hour (street lamps
are light group 1, windows group 2; `pathlevel.lua`).

`texparam slot name x y z w` changes a shader value of a slot while
playing. The day and night script uses it: `daynight_glow("lit_window",
r, g, b, on, off)` lights the windows from hour `on` to hour `off`.

`make_materials.py` draws the game's own materials (the set `elseways`)
in the look of a painted illustration: cobbles, brick, planks, roof tiles,
grass and dirt so far, each as colour, normals, heights (parallax) and a
shine map, so that the engine does the rest (`gloss` 0 dull, 1 satin, 2
polished and reflecting the picture; `wet_cobbles` uses the cobbles' maps
with gloss 2):

    python3 tools/make_materials.py [ROOT] [NAME ...]

`examples/materials_gallery.py` makes `materials`, a street with a column
of each material at dusk. It draws the window's textures and the
grass's blades too (`window`, `grass_blades`).
