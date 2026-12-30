# The view's modes

How the platformer's world is seen, with the follow camera and paths
(`camprofile 1`, `moveprofile 3`): the camera, how the player moves, and what
is cut away so that the player is seen. All of it is in
`src/rpggame/rpgview.cpp`.

The view is in one mode at a time, which says how the camera goes and what
is hidden. Each mode is tuned by its own variables, so tuning one doesn't
change the others.

| Mode | Where | The camera | Hidden |
|---|---|---|---|
| `side` | streets and levels seen from the side (platforms) | from the side, square to the street, a long lens | what stands between the camera and the street, where it is covered (`sidecut`): cut upright at the near edge of its strip |
| `path` | the paths of the world, between squares (as in FF X) | beside the path, turning with it | nothing |
| `area` | squares; yards, open places off the paths (as in Zelda) | from higher up, looking down; turned by hand | nothing |
| `interior` | buildings, by storeys | the chase camera, looking down on the storey as on a plan | everything over the player's storey, in that building only |
| `map` | the whole world, to go about it | very high, its way round as it was; turned by hand | nothing |

The other games' cameras (`profiles.cfg`: first and third person, top down,
isometric, chase) are modes too: `fps`, `tps`, `chase`; and `area` for top
down and isometric.

`viewmode` says the mode, `viewsite` the site the player is on (`zone N`,
`node ID`, `path N`), `viewnext` the mode the view is about to change to.
The external panel (`tools/control/panel.py`) shows them.

## Sites, and the mode each is seen in

The player is always on a site of the map: a path (`moveedge`), a square
where paths meet (`movenode`), or a place off the paths (`movezone`): a
building, or a yard. The map says how each is seen:

```
movenode ID X Y RADIUS [cut] [level] [view]      view: side or area
moveedge FROM TO "X1 Y1 ..." [width] [cut] [side] [view]   view: side or path
movezone X1 Y1 Z1 X2 Y2 Z2 [storey] [pitch] [dist] [view]  view: interior or area
viewdefault MODE   where the player is on no site (a map without paths): interior or area
```

Where a site says nothing, its shape does: a zone with a storey is an
interior, one without an area; a level node (`level`) is side, another an
area; a path with a side (`side`, `movecamleft`), or a path alone with no
nodes, is side, another a path; with no site, `viewdefault`, or an
interior if the map has a storey (`interiorstorey`), or an area. Where
zones overlap (a building's yard in the building), the player is in the
smallest of them.

The tools of `tools/` write them:

- `tiled_world.py`: a square's `view` (`high` or `area`, `side`), a path's
  `view` (`side`, `path`), buildings as interiors, and rectangles of class
  `yard` as areas, its own and those of its buildings (the county's castle).
- `tiled_side.py`: its streets, side; its squares, level; its buildings,
  interiors, and their yards, areas.
- `tiled_building.py`: a map that is all one building, by storeys
  (`mapview = "storey"`), and its rectangles of class `yard` (a courtyard,
  open to the sky) as areas. The castle's courtyard is two of them.

`mapscripts/pathlevel.lua` reads `mapview` (`storey`, `interior`, `area`) into
`viewdefault` and `interiorstorey`.

## The site and the view: a margin between them

The site changes at once, and the keys go by it: how the player moves and
where the player may be. The view follows the site with a margin, so that
going along the edge of a site doesn't make it flicker: it changes once the
player is far enough into the new site, or long enough in it, whichever
comes first.

| Change | Time | Distance |
|---|---|---|
| into an interior | `viewintime` 250 ms | `viewindist` 12 |
| out of one | `viewouttime` 200 ms | `viewoutdist` 8 |
| between the others | `viewmovetime` 500 ms | `viewmovedist` 32 |

0 changes at once. Meanwhile, if the old view loses sight of the player (a
building's wall, going in at its door), it changes at once. Brushing past
a door, or a castle's gate, changes nothing.

## One change of camera

When the mode changes, or the camera it uses (the path's, the chase one,
the map's), the camera goes from where it was to where the new mode wants
it over `viewblendtime` (600 ms), easing in and out. What goes from one to
the other is what the camera looks at, its way round (the shorter way), its
slope, its distance and its field of view: never two cameras mixed. If the
mode changes again on the way, the next change starts from where the camera
got to. The player put far away (over 1024 units) isn't followed there: the
camera goes there at once.

## What is hidden: fixed to the site

Each cut is the site's, fixed in the world, not to the camera:

- **side**: an upright plane along the near edge of the street's strip
  (`camcutmargin` in front of it), over the stretch of the street the camera
  sees. What is in front of it, between it and the camera, and higher than
  the floor under the player (`camcutfloor`), isn't drawn; what it goes
  through shows dark, in section. With `sidecut 1` only where the street is
  covered (a roof within `camcutroof`, a front wall within `camcutwall`)
  and walls hide the player; with 2 always. It comes in over `camcuttime`.
  A building in front of the street that hides the player isn't cut: the
  player goes into it, and it is an interior then.
- **interior**: everything higher than the storey (`interiorstorey`, or the
  building's own) over the floor right under the player, only in the
  building's box (and 12 units round it, for the windows' frames on its
  walls); only under a roof, or where walls hide the player. It comes down
  from above going in (`interiorstoreyopen`) and follows the player up and
  down the stairs (`interiorstoreytime`). Where it goes through something
  solid it puts a flat black lid on the cut (`src/engine/cutcap.cpp`,
  `cutlids`): made from the world's cubes, since a world of cubes has no
  faces where solids meet (a wall's foot on the floor), and through the cut
  top of a thin or hollow wall (a well) the view would go down to what is
  below. They are made again only when the cut moves, its box changes or
  the world does (about 0.05 ms over the whole county); `cutlidtris` says
  how many triangles they have.
- **path, area, map**: nothing.

In the engine these are the shaders' cut: `viewcutwall` (the upright plane:
its normal, how far along it, on), `viewcutspan` (the stretch along it),
`viewcutbox` (the building's box), `viewcutfloor` (how high the cut begins),
and `viewcut` (an upright plane at a distance from the camera, the oldest
form, still the far bound). Whole models and particles go by the same test
(`inviewcut`).

## Each mode's variables

| Mode | Variables (defaults) |
|---|---|
| `side` | `sidepitch` -5, `sidedist` 520, `sideheight` 12, `sidefov` 35, `sidecut` 1, `sidelift` 1 |
| `path` | `pathpitch` -5, `pathdist` 520, `pathheight` 12, `pathfov` 35, `pathlift` 1 |
| `area`, a square | `areapitch` -35, `areadist` 380, `areaheight` 12, `areafov` 35, `arealift` 1, `areaturn` 1 |
| `area`, a yard | `yardpitch` -25, `yarddist` 220, `yardheight` 6, `yardfov` 75 |
| `interior` | `interiorpitch` -60, `interiordist` 190, `interiorheight` 6, `interiorfov` 75, `interiorstorey` 0, `interiorstoreytime` 250, `interiorstoreyopen` 256 |
| `map` | `mappitch` -70, `mapdist` 1400, `mapheight` 0, `mapfov` 50, `mapsmooth` 400 |

pitch: how far it looks down; dist: how far it keeps from what it looks at;
height: that point is this far over the player's eyes (on a path, over its
middle); fov: its field of view (0: the player's own); lift: on paths and
in squares, where nothing is cut, it rises over the hills and walls that
hide the player, by `camliftmax` degrees at most: not over what is narrow
(a column, a post: the player seen `camliftwide` to either side), and once
up, it comes down when what hides the player has been narrow for
`camliftnarrow` ms; not while one view changes to another (out of a
building's door, its sides would seem a wall). A building (`movezone`)
may have its own storey, pitch and dist (0: the mode's).

The chase camera of yards and interiors goes on a leash (`freecam`,
`freecamslack`, `freecampull`) and is turned round the player by the mouse
(`freecamturn`).

Neither camera is pulled in to the player for what only hides the player:
the lintel of a door or the wall over a gate the player goes through, the
stairs or the roof the player goes under. It keeps its distance, and what
hides the player is cut, or the camera rises over it, or the player is out
from under it in a moment (or the view changes, going in). It is pulled in
only where it would be in something, or touching it (`camoccluder` 1; 0
pulls it in for whatever stands between, as it was). `campitch`, `camdist`, `camheight` and `camfov` are the
other games' follow camera.

## By hand

- **Turning**: in squares, yards, interiors and the map, the mouse turns the
  camera round the player; `freecamround DEG` takes it round (Z and X, the
  shoulder buttons: 45 degrees). On paths and streets it doesn't turn yet.
- **Nearer and further**: `freecamzoom STEPS` (the wheel), `freecamnearer`
  and `freecamfurther` (the triggers, held), in yards, interiors and the map.
- **The keys** move the player as on screen there, the way the camera
  looked when they were pressed, while they are held.
- **The map**: `viewmap` goes into it and out (M in the platformer).

## Scripts

```
viewforce MODE [ms]    the view is MODE at once, whatever the site says, until
                       viewforce ""; ms: how long the camera takes to go there
                       (-1 or left out: viewblendtime; 0: a cut)
viewforced             what is asked for, "" none
viewmap [1|0]          the map's view, or out of it (left out: the other)
movekeys FWD SIDE      the movement keys held, as by a script (1, 0, -1 each)
movedir DX DY          the player goes that way in the world (0 0: the keys again)
viewyaw                which way the view looks, level
```

A new map lets go of what was asked for. In Lua (`config/rpg/actors.lua`):

```lua
local mode, site = view.mode()
view.force("interior", 300)   -- a cut scene in the building
view.force(nil)
view.map(true)
view.set("side", "dist", 400) -- or view.set("side", "sidedist", 400)
print(view.get("interior", "storey"))
```

A map script sets its own camera as it is loaded and entered
(`mapscripts/side.lua`, `village.lua`: `profile_side`), so that a level
doesn't keep the last one's.

## Looking into it

- `camtrace 1` writes every frame's camera on the console: the mode, the
  time, the player, the camera, its way round and slope, the zone, node and
  path, the mode it waits for, how far into a change of camera it is (-1:
  none), and the cut (its distance, the plane, the stretch).
- `tools/test_view.py BINARY` walks the county, the castle, the lane and the
  side level in the game (a build with the control channel, under
  `xvfb-run`): into the inn and out, along the street by the castle's gate
  and brushing it, along a path, into the map's view and out, a script's
  forced interior, the castle's yard and a room, out through the castle's
  gate and in, under the stairs of its yard. It fails where the camera
  jumps (outside a change of camera, faster than 700 units or 240 degrees a
  second), where it is pulled in to the player going through a door or
  under something (to less than half the distance it had), or where the
  view goes through other modes than expected. `VIEWTEST_DEBUG=1` prints
  the distances and what pulled the camera in. `--set NAME
  VALUE` tries a variable (`--set viewblendtime 0` makes it fail: the
  camera snaps), `--shots DIR` keeps a screenshot of each walk.

## Not done yet

- Each mode as a piece of its own in the code (enter, pose, move, hide,
  turn): `recomputecamera` is still one function, with a table of each
  mode's camera (`viewparams`).
- Turning by hand on paths, and in streets within the cut.
- The map's view: the map's fog limits what is seen from so high; the player
  doesn't go faster there.
- The yards of a building put in a street or in the world.
- The tops of the walls the cut goes through: dark, not a texture of their
  own.

## What the cut costs

A cut view draws back faces (the black section of what it opens), which
draws every wall twice. In a cut by storeys the lids (cutcap.cpp) already
cover all it opens, so there the back faces are left out (`cutbackfaces 1`,
the default; 2 draws them always, as before; 0 never). Measured in the
castle seen from above: about 2 ms less of g-buffer at 2560x1440. A cut from
the side (streets) still draws them: there the section below the street
floor is made of them. `nocut 1` draws the view whole, the camera where the
cut has it, to compare.

Before the g-buffer, the engine draws the world's depth alone, so that each
pixel is then shaded once, by the surface that is seen, and asks the card
what is hidden (occlusion queries). While the view was cut, it didn't: that
pass knew nothing of the cut and would have kept what it takes away. Now it
does (the shader nocolorcut, gviewcutprepass in config/glsl/shared.cfg):
what the cut may take away doesn't go into the depth (a little more than the
g-buffer takes, never less, or something seen would be hidden). `cutprepass
0` goes back to no depth pass while the view is cut, to compare.

And the world shaders test the cut first thing (gviewcutearly): what is
surely cut away is thrown out before any texture is read; gnormpackdef
decides the rest, as before.
