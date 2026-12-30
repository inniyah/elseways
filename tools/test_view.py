#!/usr/bin/env python3
"""A walk through the view's modes (docs/view-modes.md), in the game itself:
the camera mustn't jump, and the view must change where the map says, and
only there.

    python3 tools/test_view.py BINARY [--root DIR] [--shots DIR] [--visible] [--set NAME VALUE]

BINARY is the game (harmos64.bin, a build with the control channel: the
developers' build, HARMOS_DEV). It runs with the repository as its data
(--root), a home of its own in a temporary folder, into which the tools of
tools/ make the maps it walks (county, castle and the buildings they use),
and under xvfb-run unless --visible. Close any other game first: the
control channel is on its usual port. With --shots, a screenshot at each
step goes into DIR. --set sets a variable of the game before the walks
(as many as wanted): to try a margin or a camera, say. VIEWTEST_DEBUG=1 in the
environment prints the camera's distances on the walks that keep it.

Each walk places the player, holds keys for a while, and reads the camera
of every frame (camtrace) on the control channel:
  - outside a change of view, the camera goes at most MAXSPEED units, and
    turns at most MAXTURN degrees, a second (a jump is far more);
  - the views it goes through are those expected, in order: brushing past
    a door or a gate changes nothing;
  - going through a door or a gate ("keep"), the camera keeps its distance
    from the player (at least KEEP of the most it had): it isn't pulled in
    by the lintel (camoccluder).
It says what it saw, and fails (exit 1) if anything is wrong.
"""

import argparse
import math
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "control"))
import harmos_control as hc  # noqa: E402

MAXSPEED = 700.0   # units a second, the camera outside a change of view
MAXTURN = 240.0    # degrees a second, its way round
MAXTILT = 150.0    # degrees a second, its slope

KEEP = 0.5         # of its distance, going through a door

TRACE = re.compile(r"camtrace (\S+) (\d+) p (\S+) (\S+) (\S+) cam (\S+) (\S+) (\S+) yaw (\S+) pitch (\S+) "
                   r"zone (\S+) node (\S+) edge (\S+) next (\S*) ?blend (\S+)")

# the walks: (name, map or None, where to put the player or None, what to do,
# the views it should go through). What to do: ("hold", (fwd, side), seconds),
# the movement keys held (movekeys: 1 up or right, -1 down or left);
# ("go", (x, y), seconds), towards that point of the world (movedir, its
# way again every moment);
# ("wait", seconds), ("do", cubescript). Put somewhere, or in a new map,
# the player has SETTLE seconds before the frames count: the camera goes
# there at once, as it should, and settles
SETTLE = 2.0
WALKS = [
    ("square into the inn", "county", (340, 948, 200),
     [("hold", (0, -1), 2.5), ("wait", 1.0)], ["area", "interior"]),
    ("out of the inn to the square", None, None,
     [("hold", (0, 1), 2.5), ("wait", 1.0)], ["interior", "area"]),
    ("along the street by the castle's gate", None, (1150, 935, 200),
     [("hold", (0, -1), 3.0)], ["side"]),
    ("brushing the castle's gate", None, (960, 935, 200),
     [("hold", (1, 0), 0.6), ("hold", (-1, 0), 0.6), ("wait", 0.5)], ["side"]),
    # out of the castle's gate into the street, then behind the column by
    # it: the camera stays level (the column hides the player a moment)
    ("out of the county's castle, behind a column", None, (960, 900, 180),
     [("go", (960, 942), 3.0), ("go", (1024, 942), 3.0), ("wait", 2.0)], ["interior", "side"], "level"),
    ("a path of the world", None, (478, 624, 175),
     [("hold", (0, -1), 2.0)], ["path"]),
    ("the map's view, and back", None, (340, 948, 200),
     [("do", "viewmap"), ("wait", 1.5), ("hold", (1, 0), 1.0), ("do", "viewmap"), ("wait", 1.5)],
     ["area", "map", "area"]),
    ("a script asks for the interior", None, (1150, 935, 200),
     [("do", 'lua [view.force("interior", 300)]'), ("wait", 1.0),
      ("do", 'lua [view.force(nil)]'), ("wait", 1.0)], ["side", "interior", "side"]),
    ("the castle's yard", "castle", None, [("wait", 1.0)], ["area"]),
    ("out through the castle's gate", None, (1024, 860, 140),
     [("go", (1028, 700), 2.5), ("wait", 1.0)], ["area", "interior"], "keep"),
    ("in through the castle's gate", "castle", (1028, 720, 140),
     # first away from it, so that the camera, dragged behind, is between
     # the player and the wall: going back to the gate, the wall over it is
     # between them
     [("go", (1028, 620), 1.2), ("go", (1028, 880), 4.0), ("wait", 1.0)], ["interior", "area"], "keep"),
    ("a room of the castle", None, (792, 1144, 140), [("wait", 1.5)], ["interior"]),
    ("under the stairs of the castle's yard", None, (1170, 992, 140),
     [("go", (1285, 992), 2.5), ("wait", 1.0)], ["area", "interior"], "keep"),
    ("the yard of the county's castle", "county", (808, 700, 200), [("wait", 1.5)], ["area"]),
    ("a street seen from the side", "lane", None, [("wait", 1.0), ("hold", (0, 1), 1.5)], ["side"]),
    ("the side level after a level of paths", "side", None, [("wait", 1.0)], ["side"]),
]

MAPS = [("tiled_building.py", "cottage.tmx"), ("tiled_building.py", "inn.tmx"),
        ("tiled_building.py", "castle.tmx"), ("tiled_world.py", "county.tmx"),
        ("tiled_side.py", "lane.tmx")]


def make_maps(home):
    for tool, tmx in MAPS:
        src = os.path.join(HERE, "tiled", tmx)
        if not os.path.exists(src):
            continue
        r = subprocess.run([sys.executable, os.path.join(HERE, tool), src, home], capture_output=True, text=True)
        if r.returncode:
            sys.exit("%s %s: %s" % (tool, tmx, (r.stderr or r.stdout)[-800:]))


def start(binary, root, home, visible):
    cmd = [binary, "-u" + home, "-w800", "-h600", "--control", "-xnewgame platformer"]
    if not visible:
        if not shutil.which("xvfb-run"):
            sys.exit("no xvfb-run: install it (xvfb), or run with --visible")
        cmd = ["xvfb-run", "-a", "-s", "-screen 0 1024x768x24"] + cmd
    log = open(os.path.join(home, "game.log"), "w")
    game = subprocess.Popen(cmd, cwd=root, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    client = None
    for _ in range(60):
        time.sleep(1)
        if game.poll() is not None:
            sys.exit("the game stopped: see %s" % log.name)
        try:
            client = hc.Client()
            client.connect()
            break
        except Exception:
            client = None
    if not client:
        sys.exit("no control channel: a build with HARMOS_DEV, and no other game running")
    return game, client


def stop(game):
    try:
        os.killpg(game.pid, signal.SIGTERM)
        time.sleep(2)
        os.killpg(game.pid, signal.SIGKILL)
    except Exception:
        pass


def towards(client, to):
    """The way to the point to from where the player is, or None there."""
    pos = client.exec("result (r_get_pos player)").result.split()
    if len(pos) < 2:
        return None
    dx, dy = to[0] - float(pos[0]), to[1] - float(pos[1])
    n = math.hypot(dx, dy)
    return (dx / n, dy / n) if n >= 8 else None


def check(samples, expected, keep=False, level=False):
    """What is wrong with these frames: jumps, the views gone through, (keep)
    the camera pulled in to the player, and (level) the camera raised over
    what hides the player in the last view (sidelift)."""
    problems = []
    if level:
        last = [sm["pitch"] for sm in samples if sm["view"] == expected[-1] and sm["blend"] < 0]
        if os.environ.get("VIEWTEST_DEBUG"):
            print("    pitches: " + " ".join("%.0f" % p for p in last))
        if last and max(last) - min(last) > 10:
            problems.append("the camera tilted from %.0f to %.0f degrees" % (max(last), min(last)))
    if keep and samples:
        dists = [math.dist(s["cam"], s["player"]) for s in samples]
        if os.environ.get("VIEWTEST_DEBUG"):
            print("    distances: " + " ".join("%.0f@%.0f,%.0f" % (d, sm["player"][0], sm["player"][1]) for d, sm in zip(dists, samples)))
        if min(dists) < KEEP * max(dists):
            problems.append("the camera came in to %.0f from %.0f" % (min(dists), max(dists)))
    for a, b in zip(samples, samples[1:]):
        dt = (b["t"] - a["t"]) / 1000.0
        # (a change of view is a blend, in viewblendtime: not a jump; one
        # without it is)
        if dt <= 0 or a["blend"] >= 0 or b["blend"] >= 0:
            continue
        moved = math.dist(a["cam"], b["cam"])
        turned = abs((b["yaw"] - a["yaw"] + 180) % 360 - 180)
        tilted = abs(b["pitch"] - a["pitch"])
        if moved / dt > MAXSPEED or turned / dt > MAXTURN or tilted / dt > MAXTILT:
            problems.append("a jump at %d ms (%s): %.0f units, %.0f and %.0f degrees in %.0f ms"
                            % (b["t"], b["view"], moved, turned, tilted, dt * 1000))
    views = []
    for s in samples:
        if not views or views[-1] != s["view"]:
            views.append(s["view"])
    if views != expected:
        problems.append("views %s, not %s" % (" > ".join(views) or "none", " > ".join(expected)))
    return problems, views


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("binary")
    ap.add_argument("--root", default=os.path.dirname(HERE), help="the game's data (the repository)")
    ap.add_argument("--shots", help="a screenshot at each walk into this folder")
    ap.add_argument("--visible", action="store_true", help="on the screen, not under xvfb-run")
    ap.add_argument("--only", help="only the walks whose names have this in them")
    ap.add_argument("--set", nargs=2, action="append", default=[], metavar=("NAME", "VALUE"),
                    help="a variable of the game, before the walks (viewblendtime 0, say)")
    args = ap.parse_args(argv)

    home = tempfile.mkdtemp(prefix="harmos-view-")
    print("making the maps in %s ..." % home)
    make_maps(home)
    game, client = start(os.path.abspath(args.binary), os.path.abspath(args.root), home, args.visible)
    lines = []
    client.subscribe(["console"], lambda ev: lines.append(ev.get("text", "")))
    failed = 0
    try:
        time.sleep(4)
        for k, v in args.set:
            client.exec("%s %s" % (k, v))
        onmap = None
        for walk in WALKS:
            name, mapname, place, steps, expected = walk[:5]
            # (--only: the walks named so, each on its map)
            if mapname:
                onmap = mapname
            if args.only and args.only not in name:
                continue
            if args.only and not mapname:
                mapname = onmap
            keep = "keep" in walk[5:]
            level = "level" in walk[5:]
            if mapname:
                client.exec("map %s" % mapname)
                time.sleep(5)
            if place:
                client.exec('lua [game.place(world.player(), { %g, %g, %g })]' % place)
            if place or mapname:
                time.sleep(SETTLE)
            del lines[:]
            client.exec("camtrace 1")
            for step in steps:
                if step[0] == "wait":
                    time.sleep(step[1])
                elif step[0] == "do":
                    client.exec(step[1])
                elif step[0] == "go":
                    end = time.time() + step[2]
                    while time.time() < end:
                        way = towards(client, step[1])
                        client.exec("movedir %g %g" % (way or (0, 0)))
                        time.sleep(0.2)
                    client.exec("movedir 0 0")
                elif step[0] == "hold":
                    client.exec("movekeys %d %d" % step[1])
                    time.sleep(step[2])
                    client.exec("movekeys 0 0")
            client.exec("camtrace 0")
            if args.shots:
                client.exec("screenshot")
            samples = []
            for line in list(lines):
                m = TRACE.search(line)
                if m:
                    samples.append({"view": m.group(1), "t": int(m.group(2)),
                                    "cam": tuple(float(m.group(i)) for i in (6, 7, 8)),
                                    "player": tuple(float(m.group(i)) for i in (3, 4, 5)),
                                    "yaw": float(m.group(9)), "pitch": float(m.group(10)),
                                    "blend": int(m.group(15))})
            problems, views = check(samples, expected, keep, level)
            if not samples:
                problems = ["no frames: camtrace said nothing"]
            print("%-40s %s  (%d frames: %s)" % (name, "ok" if not problems else "FAILED", len(samples),
                                                 " > ".join(views)))
            for p in problems:
                print("    " + p)
            failed += bool(problems)
    finally:
        client.close()
        stop(game)
        if args.shots:
            os.makedirs(args.shots, exist_ok=True)
            for f in os.listdir(home):
                if f.endswith(".png"):
                    shutil.move(os.path.join(home, f), os.path.join(args.shots, f))
    print("%d of %d walks wrong" % (failed, len(WALKS)) if failed else "all %d walks right" % len(WALKS))
    shutil.rmtree(home, ignore_errors=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
