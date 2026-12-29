"""The control channel of Harmos, from Python: connect to a running game,
run CubeScript in it, hear what it says. Protocol version 0
(docs/control-protocol.md).

    import harmos_control as hc

    with hc.Client() as game:              # the game, started with --control
        print(game.exec("echo (+ 1 2)"))   # its console's lines and result
        game.set("camsmooth", 250)
        print(game.get("camsmooth")["value"])
        game.subscribe(["console", "var"], print)

Requests wait for their answer; events (what the game says when it says it)
go to the function given to subscribe, from a thread of the client's own.
Only the standard library: any tool can carry it.
"""

import json
import queue
import socket
import threading

PROTOCOL = 0
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 28790


class ControlError(Exception):
    """The game answered with an error, or the connection is gone."""


class Result:
    """What an exec gives back: the result of the code, the console lines it
    wrote, and whether it went wrong (error: the first error line)."""

    def __init__(self, msg):
        self.ok = bool(msg.get("ok"))
        self.result = msg.get("result", "")
        self.output = msg.get("output", [])
        self.error = msg.get("error")

    def __str__(self):
        return self.result

    def __repr__(self):
        return "Result(ok=%r, result=%r, output=%r)" % (self.ok, self.result, self.output)


class Client:
    def __init__(self, host=DEFAULT_HOST, port=DEFAULT_PORT, timeout=10.0):
        self.host, self.port, self.timeout = host, port, timeout
        self.sock = None
        self.hello = None
        self._next = 1
        self._waiting = {}
        self._lock = threading.Lock()
        self._handlers = []
        self._reader = None
        self.on_close = None

    # ---- connection ----

    def connect(self):
        """Connect, and read the game's hello (its version, what it can do)."""
        self.sock = socket.create_connection((self.host, self.port), timeout=self.timeout)
        self.sock.settimeout(None)
        self._file = self.sock.makefile("r", encoding="utf-8", newline="\n")
        line = self._file.readline()
        if not line:
            raise ControlError("the game closed the connection")
        self.hello = json.loads(line)
        if self.hello.get("event") != "hello":
            raise ControlError("no hello from the game: %r" % self.hello)
        if self.hello.get("protocol") != PROTOCOL:
            raise ControlError("the game speaks protocol %r, this client %d"
                               % (self.hello.get("protocol"), PROTOCOL))
        self._reader = threading.Thread(target=self._read, daemon=True)
        self._reader.start()
        self.request("hello", protocol=PROTOCOL)
        return self

    def close(self):
        sock, self.sock = self.sock, None
        if sock:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            sock.close()

    @property
    def connected(self):
        return self.sock is not None

    def __enter__(self):
        return self.connect()

    def __exit__(self, *exc):
        self.close()

    # ---- requests ----

    def request(self, op, **args):
        """Send a request and wait for its answer (a dict); ControlError if
        the answer is an error."""
        msg = self._send(op, args)
        if not msg.get("ok"):
            raise ControlError(msg.get("error") or "error")
        return msg

    def exec(self, code):
        """Run CubeScript as if typed into the console: a Result, ok or not
        (an error in the code doesn't raise)."""
        return Result(self._send("exec", {"code": code}))

    def get(self, name):
        """What is known of a variable, alias or command: a dict with name,
        type (int, float, string, alias, command), value; min, max for
        numbers; persist, readonly, mapvar when they are so."""
        return self.request("get", name=name)["ident"]

    def set(self, name, value):
        """Set a variable (checked as the console does: a value out of its
        range is put in it, with an error) or an alias; what get gives after."""
        msg = self._send("set", {"name": name, "value": value})
        if not msg.get("ok") and "ident" not in msg:
            raise ControlError(msg.get("error") or "error")
        return msg["ident"]

    def list(self, what="all", prefix="", values=False):
        """The variables, commands or aliases (what: vars, commands, aliases,
        all) whose names start with prefix, by name; with their values if
        asked."""
        return self.request("list", what=what, prefix=prefix, values=values)["items"]

    def dev_list(self):
        """The game's debug actions: dicts with name (dev_...), group, label
        and keys (the keys bound to it; "edit F1" for one in edit mode)."""
        return self.request("dev.list")["items"]

    def dev_run(self, name):
        """Run a debug action: a Result, as exec gives."""
        return Result(self._send("dev.run", {"name": name}))

    def subscribe(self, events, handler=None):
        """Hear of events ("console", "var", "map", "meter"): each goes to handler
        (a dict, with "event"), and to the handlers given before."""
        if handler:
            self._handlers.append(handler)
        return self.request("subscribe", events=list(events))

    def unsubscribe(self, events):
        return self.request("unsubscribe", events=list(events))

    def _send(self, op, args):
        if not self.sock:
            raise ControlError("not connected")
        with self._lock:
            rid = self._next
            self._next += 1
            box = queue.Queue(1)
            self._waiting[rid] = box
        msg = dict(args, id=rid, op=op)
        try:
            self.sock.sendall((json.dumps(msg) + "\n").encode("utf-8"))
        except OSError as e:
            self._waiting.pop(rid, None)
            raise ControlError("connection lost: %s" % e)
        answer = box.get()
        if answer is None:
            raise ControlError("connection lost")
        return answer

    def _read(self):
        try:
            for line in self._file:
                try:
                    msg = json.loads(line)
                except ValueError:
                    continue
                if "event" in msg:
                    for h in list(self._handlers):
                        try:
                            h(msg)
                        except Exception:
                            pass
                    continue
                box = self._waiting.pop(msg.get("id"), None)
                if box:
                    box.put(msg)
        except (OSError, ValueError):
            pass
        # gone: wake whoever waits
        closing = self.sock is None
        self.sock = None
        with self._lock:
            for box in self._waiting.values():
                box.put(None)
            self._waiting.clear()
        if self.on_close and not closing:
            self.on_close()
