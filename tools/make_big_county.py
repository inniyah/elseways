#!/usr/bin/env python3
"""A big county, to measure how big a world the engine and the tools take:
tools/tiled/county.tmx again N x N times, side by side, joined by paths
(each market to the next village east, each lake to the next hill south).

    python3 tools/make_big_county.py N OUT.tmx [name]

N 4 makes a world 8192 units a side (about 800 m), N 8, 16384. Only the
first county keeps the street level (the path with "level", and what
has "once": the chase zones round its castle), the start and the
townsfolk; the others' squares and buildings get their
place in their names ("village 2,1"). Then, as any world:

    python3 tools/tiled_world.py OUT.tmx ROOT
"""

import copy
import os
import sys
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    n, out = int(sys.argv[1]), sys.argv[2]
    name = sys.argv[3] if len(sys.argv) > 3 else os.path.splitext(os.path.basename(out))[0]
    src = os.path.join(HERE, "tiled", "county.tmx")
    tree = ET.parse(src)
    root = tree.getroot()
    w, h = int(root.get("width")), int(root.get("height"))
    tw = int(root.get("tilewidth"))
    side_w, side_h = w * tw, h * tw
    root.set("width", str(w * n))
    root.set("height", str(h * n))
    for p in root.find("properties"):
        if p.get("name") == "name":
            p.set("value", name)

    # the ground: the same heights, n x n times
    layer = root.find("layer")
    data = layer.find("data")
    rows = [r for r in data.text.strip().split("\n")]
    grid = [r.rstrip(",").split(",") for r in rows]
    big = []
    for _ in range(n):
        for r in grid:
            big.append(",".join(r * n))
    data.text = "\n" + ",\n".join(big) + "\n"
    layer.set("width", str(w * n))
    layer.set("height", str(h * n))

    # what is on it: the first county as it is; the others moved, renamed,
    # and without what there is only one of
    nextid = int(root.get("nextobjectid"))
    groups = {g.get("name"): g for g in root.findall("objectgroup")}
    originals = {k: list(g) for k, g in groups.items()}
    for i in range(n):
        for j in range(n):
            if i == 0 and j == 0:
                continue
            dx, dy = i * side_w, j * side_h
            where = "%d,%d" % (i, j)
            for gname, objs in originals.items():
                for o in objs:
                    props = o.find("properties")
                    pnames = {p.get("name") for p in props} if props is not None else set()
                    # (once: what goes with the street level, as the
                    # chase zones round its castle)
                    if o.get("type") in ("start", "critter") or "level" in pnames or "once" in pnames:
                        continue
                    c = copy.deepcopy(o)
                    c.set("id", str(nextid))
                    nextid += 1
                    c.set("x", str(float(o.get("x")) + dx))
                    c.set("y", str(float(o.get("y")) + dy))
                    if c.get("name"):
                        c.set("name", "%s %s" % (c.get("name"), where))
                    groups[gname].append(c)
    # the paths between them
    sq = {o.get("name"): (float(o.get("x")) + float(o.get("width")) / 2,
                          float(o.get("y")) + float(o.get("height")) / 2) for o in originals["squares"]}
    for i in range(n):
        for j in range(n):
            joins = []
            if i + 1 < n:
                joins.append(("market", (0, 0), "village", (side_w, 0)))
            if j + 1 < n:
                joins.append(("lake", (0, 0), "hill", (0, side_h)))
            for a, ao, b, bo in joins:
                ax, ay = sq[a][0] + i * side_w + ao[0], sq[a][1] + j * side_h + ao[1]
                bx, by = sq[b][0] + i * side_w + bo[0], sq[b][1] + j * side_h + bo[1]
                mx, my = (bx - ax) / 2, (by - ay) / 2
                o = ET.SubElement(groups["paths"], "object", id=str(nextid), x=str(ax), y=str(ay))
                nextid += 1
                # a little bend, so that it isn't a ruler's line
                ET.SubElement(o, "polyline", points="0,0 %g,%g %g,%g" % (mx + my * 0.15, my - mx * 0.15, bx - ax, by - ay))
    root.set("nextobjectid", str(nextid))
    tree.write(out, encoding="UTF-8", xml_declaration=True)
    print("wrote %s: %d x %d units" % (out, side_w * n, side_h * n))


if __name__ == "__main__":
    main()
