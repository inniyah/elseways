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
library only), and `tools/control/console.py` a console built on it:

    python3 tools/control/console.py [--port PORT]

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
     "capabilities": ["exec", "subscribe", "console"]}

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

### subscribe, unsubscribe

    {"id": 2, "op": "subscribe", "events": ["console"]}

Starts (or stops) the events named for this tool.

## Events

### console

Every line the game's console gets, as it gets it: `kind` is `info`,
`warn`, `error`, `debug` or `echo`, and `text` the line without its
colours. The lines an `exec` writes come as events too, to whoever is
subscribed, besides going in its answer's `output`.

## What is coming

Planned, in this order (see the design notes): `get`, `set` and `list` for
variables and commands, with `var` and `map` events; debug actions as
named commands (`dev.*`); edition (`edit.*`) and the game's state
(`game.*`) as their own namespaces, each announced in `capabilities`. A
build of the game for players will leave the channel out.
