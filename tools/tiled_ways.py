"""The ways the characters walk: waypoints and the links between them, as the
engine reads them (src/rpggame/waypoint.cpp, loadwaypoints: a map's
NAME.wpt), for the routes of its characters (src/rpggame/rpgroutes.cpp, A*
over them). Made by the tools from what they know of a level: the squares
and paths of the world, and the floors, doors and stairs of its buildings.

A character goes from the waypoint nearest to it to the one nearest to
where it is going, along the links, then straight there.
"""

import math
import struct
import gzip


class Ways:
    def __init__(self):
        self.nodes = []        # (x, y, z): where a character's feet go
        self.links = set()     # (a, b), a < b: both ways

    def add(self, p):
        self.nodes.append((float(p[0]), float(p[1]), float(p[2])))
        return len(self.nodes) - 1

    def link(self, a, b):
        if a != b:
            self.links.add((min(a, b), max(a, b)))

    def extend(self, other):
        """other's nodes and links, added: their indices here, in order."""
        base = len(self.nodes)
        self.nodes += other.nodes
        for a, b in other.links:
            self.links.add((a + base, b + base))
        return list(range(base, base + len(other.nodes)))

    def near(self, p, among, maxdist, maxdz=16, count=2):
        """The count nodes of among nearest to p, within maxdist (along the
        ground) and maxdz (up or down)."""
        got = []
        for i in among:
            x, y, z = self.nodes[i]
            d = math.hypot(x - p[0], y - p[1])
            if d <= maxdist and abs(z - p[2]) <= maxdz:
                got.append((d, i))
        got.sort()
        return [i for d, i in got[:count]]

    def neighbours(self):
        out = [[] for _ in self.nodes]
        for a, b in self.links:
            out[a].append(b)
            out[b].append(a)
        return out

    def keep(self, wanted):
        """Only the nodes in wanted (a set of indices), and their links."""
        new, keep = {}, []
        for i in range(len(self.nodes)):
            if i in wanted:
                new[i] = len(keep)
                keep.append(self.nodes[i])
        self.nodes = keep
        self.links = set((new[a], new[b]) for a, b in self.links if a in new and b in new)
        return new

    def reached(self, starts):
        """The nodes that starts lead to, along the links."""
        nb = self.neighbours()
        seen, todo = set(starts), list(starts)
        while todo:
            n = todo.pop()
            for m in nb[n]:
                if m not in seen:
                    seen.add(m)
                    todo.append(m)
        return seen

    def write(self, path):
        """As the engine reads it: OWPT, how many, then each one's position
        and links (numbered from 1), gzipped."""
        if len(self.nodes) > 65000:
            raise ValueError("too many waypoints: %d" % len(self.nodes))
        nb = self.neighbours()
        data = bytearray(b"OWPT")
        data += struct.pack("<H", len(self.nodes))
        for i, (x, y, z) in enumerate(self.nodes):
            ls = sorted(nb[i])[:255]
            data += struct.pack("<fffB", x, y, z, len(ls))
            for l in ls:
                data += struct.pack("<H", l + 1)
        with gzip.open(path, "wb") as f:
            f.write(bytes(data))
