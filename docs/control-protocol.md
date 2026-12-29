# The control channel of Harmos

Tools outside the game (a console, panels, editors) talk to a running game
through its control channel: a TCP connection, lines of JSON. The game
works the same with or without tools connected; a tool that hangs or goes
doesn't stop it, and can connect again at any time.

This is protocol version **0**: it may still change, and the version will
say so.

## Starting it

    ./harmos.sh --control            # listens on 127.0.0.1:28790
    ./harmos.sh --control=28800      # another port

or from the game's console: `/controllisten [PORT]`, `/controlstop`, and
`(controlport)` for the port it listens on (0: none). It listens on
127.0.0.1 only: tools on the same machine. At most 8 tools at once.

The reference client is `tools/control/harmos_control.py` (Python, standard
library only). On it, `tools/control/console.py` is a console, and
`tools/control/panel.py` a panel (PySide6: `pip install PySide6-Essentials`)
with the console, the variables and the maps, built from Tiled and loaded:

    python3 tools/control/console.py [--port PORT]
    python3 tools/control/panel.py [--port PORT]

## Messages

One JSON object per line (UTF-8, `\n` at the end of each). The tool sends
requests, each with an `op` and, if it wants an answer it can tell apart,
an `id` (a number or a string) that the answer carries back:

    {"id": 1, "op": "exec", "code": "map county"}
    {"id": 1, "ok": true, "result": "", "output": ["read map ..."]}

An answer has `ok`; when it is `false`, `error` says why:

    {"id": 2, "ok": false, "error": "no op bogus"}

A message the game can't read is answered without an `id`.

Events come from the game when they happen, with `event` and no `id`:

    {"event": "console", "kind": "info", "text": "..."}

Requests run on the game's main thread, between frames, in the order they
come, as if typed into its console; what takes long (loading a map) holds
the game for as long as it takes, as it would from the console.

## Hello

On connecting, the game sends:

    {"event": "hello", "protocol": 0, "engine": "Harmos", "version": "0.2.0",
     "capabilities": ["exec", "get", "set", "list", "subscribe", "console", "var", "map",
                      "dev", "meter"]}

`capabilities` lists the ops and events it knows; tools check them before
using anything beyond the core, and new ones are added there without
breaking old tools. The tool may answer with the version it speaks:

    {"id": 0, "op": "hello", "protocol": 0}

and gets an error if the game speaks another.

## Ops

### exec

Runs CubeScript as the console would (`luacall` for Lua).

    {"id": 1, "op": "exec", "code": "echo (+ 1 2)"}
    {"id": 1, "ok": true, "result": "", "output": ["3"]}

`result` is what the code returns (`result`, a variable's value, a
command's return), as a string; `output`, the console lines it wrote,
without their colours. If it wrote an error line, `ok` is `false` and
`error` is the first one; `result` and `output` are there anyway.

### get

    {"id": 2, "op": "get", "name": "camsmooth"}
    {"id": 2, "ok": true, "ident": {"name": "camsmooth", "type": "int",
     "min": 0, "max": 10000, "persist": true, "value": 300}}

What is known of a variable, an alias or a command. `type` is `int`,
`float`, `string`, `alias` or `command`; numbers have `min` and `max`
(a variable with `min` above `max` is read-only), and `hex` if shown in
hexadecimal (colours); `persist` (saved in the player's configuration),
`readonly` and `mapvar` (a map's own, reset with each map) are there when
true. Commands have `args`, the letters of their arguments, and no
`value`.

### set

    {"id": 3, "op": "set", "name": "camsmooth", "value": 250}
    {"id": 3, "ok": true, "ident": {..., "value": 250}}

Sets a variable, as the console does (a value out of its range goes to its
edge, and the answer is an error with the variable as it is left), or an
alias (its value, as a string). The answer has the ident as `get` gives
it. Commands can't be set.

### list

    {"id": 4, "op": "list", "what": "vars", "prefix": "cam", "values": true}
    {"id": 4, "ok": true, "items": [{"name": "camcollide", ...}, ...]}

The variables (`vars`), `commands`, `aliases` or `all` (by default) whose
names start with `prefix` (`""` by default), sorted by name, each as `get`
gives it; with their values only if `values` is true.

### dev.list, dev.run (capability `dev`)

Debug actions: what one does to the game while making it (load the map
again, a screenshot, pause, the hour of the day), each a command of its
own named `dev_...`, defined with `devaction dev_NAME GROUP LABEL CODE`
(`config/dev.cfg`, and the game's own: `games/platformer.cfg`). Its key,
the panels and a tool all run the same thing.

    {"id": 6, "op": "dev.list"}
    {"id": 6, "ok": true, "items": [{"name": "dev_reload_map", "group": "map",
     "label": "Load the map again", "keys": ["F8"]}, ...]}

`keys` are the keys bound to it, `edit F1` for one bound in edit mode.

    {"id": 7, "op": "dev.run", "name": "dev_pause"}

runs one, and answers as `exec` does. Only debug actions run this way.

### subscribe, unsubscribe

    {"id": 5, "op": "subscribe", "events": ["console", "var", "map"]}

Starts (or stops) the events named for this tool.

## Events

### console

Every line the game's console gets, as it gets it: `kind` is `info`,
`warn`, `error`, `debug` or `echo`, and `text` the line without its
colours. The lines an `exec` writes come as events too, to whoever is
subscribed, besides going in its answer's `output`.

### var

    {"event": "var", "name": "camsmooth", "value": 250}

A variable changed, whoever changed it (a tool, the console, a script, the
game): looked for ten times a second, so a variable that changes faster
comes at its last value. Read-only variables (the engine's figures, as
`lastmillis`) don't come.

### map

    {"event": "map", "name": "county"}

A map was loaded.

### meter (capability `meter`)

    {"event": "meter", "phases": [{"path": "world/actors/think", "depth": 2,
     "avg": 0.412, "max": 1.031, "calls": 9.5}, ...]}

The time each phase of a frame takes (src/engine/meter.cpp), twice a
second while a tool is subscribed: `avg` is the average per frame over the
last half second, in milliseconds, `max` its worst frame, `calls` how many
times a frame it ran (for the actors' phases: events delivered, turns of
thinking, requests applied). A phase is part of the one its path starts
with, and comes after it; `frame` is the whole frame. Timing is on only
while someone listens or the `meter` variable shows it on the screen.

## What is coming

Planned (see the design notes): edition (`edit.*`) and the game's state
(`game.*`) as their own namespaces, each announced in `capabilities`. A
build of the game for players will leave the channel out.
