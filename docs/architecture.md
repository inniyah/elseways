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
- A meter of time per phase (input, apply, render, simulation, Lua,
  loading) decides with figures what to move to other cores next.

## In what order

1. The actors' Lua API with intents and the fixed tick, all on the main
   thread at first.
2. The meter of time per phase.
3. The pool of worker threads, the NPCs' AI on worker states, and
   `simthreads`.
4. Then other systems: paths, loading resources and generating the world
   in the background.
