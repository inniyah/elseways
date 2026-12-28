#!/usr/bin/env python3
"""A console for Harmos, outside the game: what you type runs in the game as
in its own console, and what the game says shows here.

    ./harmos.sh --control            (the game, listening on 127.0.0.1:28790)
    python3 tools/control/console.py [--port PORT] [--host HOST]

Lines are CubeScript (map county, camsmooth 250, luacall ...); their
result, if any, is shown after "=". Tab completes the names of variables,
commands and aliases. Up and down go through the history
(kept in ~/.harmos_console_history). If the game isn't there, or goes, it
waits for it and connects again. Ctrl-D or /quit leaves the console; the
game goes on.
"""

import argparse
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harmos_control as hc

try:
    import readline
except ImportError:          # Windows: no line editing, the rest works
    readline = None

HISTORY = os.path.expanduser("~/.harmos_console_history")
COLOURS = sys.stdout.isatty() and os.name != "nt"
KINDS = {"error": "\033[31m", "warn": "\033[33m", "debug": "\033[90m", "echo": "\033[36m"}


def colour(kind, text):
    c = KINDS.get(kind) if COLOURS else None
    return c + text + "\033[0m" if c else text


class Console:
    def __init__(self, host, port):
        self.host, self.port = host, port
        self.client = None
        self.names = []
        self.matches = []
        self.lock = threading.Lock()

    def show(self, text):
        """A line from the game, while one may be typing: above the prompt."""
        with self.lock:
            if readline and sys.stdout.isatty():
                buf = readline.get_line_buffer()
                sys.stdout.write("\r\033[K" + text + "\n> " + buf)
            else:
                sys.stdout.write(text + "\n")
            sys.stdout.flush()

    def event(self, ev):
        if ev.get("event") == "console":
            self.show(colour(ev.get("kind"), ev.get("text", "")))

    def gone(self):
        self.show(colour("warn", "-- the game has gone; waiting for it"))

    def connect(self, quiet=False):
        """Connect, waiting for the game if it isn't there yet."""
        said = quiet
        while True:
            try:
                c = hc.Client(self.host, self.port).connect()
            except (OSError, hc.ControlError):
                if not said:
                    print(colour("warn", "-- waiting for the game on %s:%d (start it with --control)"
                                 % (self.host, self.port)))
                    said = True
                time.sleep(1)
                continue
            c.on_close = self.gone
            c.subscribe(["console"], self.event)
            h = c.hello
            print(colour("echo", "-- connected to %s %s (protocol %s)"
                         % (h.get("engine"), h.get("version"), h.get("protocol"))))
            self.client = c
            try:
                self.names = sorted(i["name"] for i in c.list())
            except hc.ControlError:
                self.names = []
            return c

    def complete(self, text, state):
        """Tab: the names of variables, commands and aliases (of the word
        being typed)."""
        if state == 0:
            self.matches = [n for n in self.names if n.startswith(text)]
        return self.matches[state] if state < len(self.matches) else None

    def run(self):
        if readline:
            try:
                readline.read_history_file(HISTORY)
            except OSError:
                pass
            readline.set_history_length(1000)
            readline.set_completer(self.complete)
            readline.set_completer_delims(" \t\n;[]()\"$@")
            readline.parse_and_bind("tab: complete")
        self.connect()
        try:
            while True:
                try:
                    line = input("> ")
                except EOFError:
                    print()
                    break
                except KeyboardInterrupt:
                    print()
                    continue
                line = line.strip()
                if not line:
                    continue
                if line in ("/quit", "/exit"):
                    break
                if not self.client or not self.client.connected:
                    self.connect(quiet=True)
                try:
                    r = self.client.exec(line)
                except hc.ControlError as e:
                    print(colour("error", "-- %s" % e))
                    continue
                if r.result:
                    self.show("= " + r.result)
        finally:
            if readline:
                try:
                    readline.write_history_file(HISTORY)
                except OSError:
                    pass
            if self.client:
                self.client.close()


def main(argv):
    ap = argparse.ArgumentParser(description="A console for Harmos, outside the game.")
    ap.add_argument("--host", default=hc.DEFAULT_HOST)
    ap.add_argument("--port", type=int, default=hc.DEFAULT_PORT)
    a = ap.parse_args(argv[1:])
    Console(a.host, a.port).run()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
