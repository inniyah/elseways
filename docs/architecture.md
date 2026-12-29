# Harmos: threads, the simulation and Lua

Decided on 2026-12-29. These are rules that the rest of the engine and the
game's scripts build on: change them only on purpose, here first.

## The main thread

One thread does what touches the machine and what the player sees:

- input (keyboard, mouse, gamepads), the network, the control channel;
- the player's own movement and physics, so that control has no delay;
- applying changes to the world (below);
- rendering (OpenGL), sound commands, the UI;
- CubeScript, and the main Lua state.

Tesseract's renderer prepares everything on this thread (culling, shadows,
the octree, GL calls). Splitting it is not planned: it would be a different
renderer. One thread here means no races, and code that is easy to debug.

## The world: read by many, written at one point

Everything else that happens in the world (NPCs thinking and moving, the
world changing: doors, walls broken, blocks, objects) runs on worker
threads, one per core, under one rule:

**The world is written at one point of each frame, on the main thread, and
only read the rest of the time.**

    main thread:   [input]-[APPLY changes]-[render ...............]-[input]-[APPLY]- ...
                                  |                                          ^
                                  v  world, read only                        | intents
    workers:                  [NPCs think, decide, ask for changes] ---------+

1. **Apply (write).** The intents of the last tick are applied in a fixed
   order (by actor id). When two clash (the same door, the same cell), a
   fixed rule decides (the first wins, or it is refused and the actor hears
   so next tick).
2. **Read.** Rendering and the workers both read the world, which nobody
   writes meanwhile; reading in parallel is safe. What a worker decides is
   not a change but an **intent**, queued for the next apply.

An NPC reacts one tick late. That is what almost every game does, and it
doesn't show.

## The simulation tick

- A **fixed tick**, 20 to 30 a second, apart from the frame rate. The
  renderer interpolates between ticks. The AI doesn't depend on how fast a
  machine draws, and the workers have a whole frame to work in.
- **Deterministic**: each actor has a random generator of its own, and
  intents are sorted before they are applied. The same inputs give the
  same game: easier to debug, to replay, to save.
- NPCs' movement with collisions is computed on the workers (reading the
  octree) and applied as an intent.

## Two languages, each its own ground

Decided on 2026-12-29. **CubeScript is the engine's language**: it sets up,
tunes and drives the machine, runs commands, and holds no state of the game.
**Lua is the game's language**: whatever happens in the world, and whatever
a saved game keeps. The question that settles it nearly always: is it kept
in a saved game, or does an NPC need it? Then it is Lua.

CubeScript:
- the engine's settings and variables (graphics, sound, controls,
  `config.cfg`);
- keys, and the debug actions (`devaction`, `config/dev.cfg`);
- the console and the control channel (`exec`);
- resources: textures, materials (`texsurface`), models, shaders, sounds;
- a map's set-up, its `-art.cfg`: textures, sky, fog, views and camera
  paths (`movezone`, `moveedge`), zones of surfaces. Engine data, made by
  the tools;
- the engine's menus and HUD (Tesseract's UI). A menu that needs the game's
  data (an inventory, a dialogue, a relation) asks the game for it
  (`r_relationname`...); it works nothing out. A game's own parts of the HUD
  may be Lua (`hud.lua`);
- the game's manifest, `games/<game>.cfg`: what the engine needs set up for
  it (the standard HUD, materials, keys, camera). What the game is, its
  maps and rules are Lua.

Lua:
- rules (winning, losing, counters, clocks, checkpoints);
- actors and NPCs: behaviour, perception, intents. The only thing that runs
  on the worker states;
- quests, dialogue, the journal, cutscenes;
- map scripts (`mapscripts/*.lua`): what happens in a map (doors, triggers,
  day and night);
- the definitions of the game's content: items, creatures, factions,
  effects, recipes. Lua tables (`docs/actors.md`), because the worker
  states run no CubeScript but need them, and as tables they load alike in
  every state. For now they are applied through the `r_*` commands that
  `rpgconfig` reads;
- the state of a game being played, and saving it.

How they talk without treading on each other:
1. **CubeScript to Lua, by events only** (`luacall`, `handler()`): a key, a
   menu or a trigger tells Lua that something happened; Lua decides.
2. **Lua to CubeScript, from the main state only, to ask the engine** for
   something (a setting, an effect, opening a menu: `engine.*`). Worker
   states have no `engine.*`: they have their API of reading and intents.
3. **CubeScript holds no state of the game.** No aliases such as
   `has_key = 1`: that is Lua's, and goes with the saved game.
4. **Lua defines no resources and no keys**: no textures, models or
   `bind`. That is the engine's set-up.
5. **A piece of data lives on one side.** If both need it, one has it and
   the other asks.

Where each is going: a build for players (without `HARMOS_DEV`) leaves out
the console and the control channel, but CubeScript stays, reading the
configuration, resources, `-art.cfg` files and the UI: the engine's
configuration language, ever narrower. Lua grows with everything that is
the game's, beginning with the actors.

## Why Lua (5.4)

Chosen on 2026-12-29 over Luau, Wren, Squirrel, AngelScript, JavaScript
(QuickJS), Python and C#: it is the one that has, with no buts, what this
design needs. Many cheap, independent interpreters (no global lock); a C
function can yield a coroutine (`lua_yieldk`), so slow calls wait without a
wrapper; the engine may run scripts from inside a call a script made
(triggers); incremental and generational collection, tunable per state, for
the short-lived garbage of each tick with no spikes; a small C library, MIT,
that builds anywhere, and the scripting language most game developers
already know. Its grammar is the price. Types can come later as Teal, which
compiles to plain Lua outside the engine; another grammar would compile to
Lua source too, never to bytecode: the engine loads source only (binary
chunks can't be checked). Lua will be built into the repository before the
first release, to fix its version and patch it.

## Lua

Lua has no global lock: each `lua_State` is an interpreter of its own, and
states run in parallel. So:

- **The main state** (main thread) orchestrates: quests, dialogue, rules,
  the UI, the player's events. It may touch the world directly.
- **Worker states**, one per worker thread, run the NPCs, shared out among
  them. Their API reads (positions, rays, "do I see the player?", paths) and
  asks for changes, queued as intents. They can't change the world or run
  CubeScript: neither the CubeScript interpreter nor the engine's structures
  are made for threads.
- **States share no tables.** What an actor needs of another it reads from
  the world or gets as a message.
- **What takes long is asynchronous**: paths, loading, generating. The
  script asks and its coroutine yields until the result comes, that frame
  or a later one; to whoever writes the script it reads as a plain call.
  This is so from the first version of the API, even while everything
  still runs on the main thread, so that scripts don't change when the
  work moves to other cores.
- Coroutines are the usual way to wait (cutscenes, dialogue, behaviours)
  rather than state machines on timers.
- A limit on instructions (`lua_sethook`) stops a runaway script with an
  error instead of freezing the game.

## Debugging

- `simthreads 0` runs exactly the same on the main thread alone: the same
  code, with no parallelism, for what goes wrong only "sometimes".
- A meter of time per phase decides with figures what to move to other
  cores next: `meter 1` (F10) shows it on the screen, the panel's Meter tab
  as a tree (src/engine/meter.cpp). The main loop's phases (input, world,
  ui, effects, render, swap, and wait, the time left over), the world's
  (entities, actors, collisions), and the actor host's (events, thinking by
  type of actor, applying).

## In what order

1. The actors' Lua API with intents and the fixed tick, all on the main
   thread at first. Done: see `docs/actors.md`. What actors ask for is
   already queued and applied once per tick in id order, so the worker
   threads change where actors run, not what they write. And all the
   content of the four games is Lua: definitions, scripts, map scripts,
   rules; their manifests and HUD stay CubeScript, as said above.
2. The meter of time per phase. Done.
3. The pool of worker threads, the NPCs' AI on worker states, and
   `simthreads`.
4. Then other systems: paths, loading resources and generating the world
   in the background. Routes: done (`src/rpggame/rpgroutes.cpp`). A
   character asks for a route when where it goes changes; a worker thread
   finds it with A* over a copy of the waypoints as they were then (made
   again only when they change); the main thread gives it to the character
   at the start of the world's update (the meter's `world/routes`), if it
   is still there, still wants it, and the waypoints are the same. Until
   then it goes on as it was. `asyncroutes 0` finds them there and then;
   `routespending` and `routesfound` say how many. The first code with the
   standard library's threads: `tools.h` uses the standard's placement
   `new` for it.
