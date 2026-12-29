"""What lives in a level, drawn in Tiled: the RPG's entities, whose behaviour
is the game's Lua (docs/actors.md). Shared by tools/tiled_side.py,
tiled_building.py and tiled_world.py.

Object classes (harmos.tiled-project):
  critter, item, obstacle, container, platform, trigger
      a point: the entity, made from its definition (critters/NAME.lua,
      items/NAME.lua...), the property definition or else the object's name.
      yaw: where it faces (degrees); item: amount. Critters, obstacles,
      containers and triggers stand on the ground under the point.
  platform, as a polyline (or a polygon)
      a platform that goes along it: route points at each point, tagged tag,
      tag + 1... (the property tag, or 100, 110, 120... by order), there and
      back along a polyline, round and round along a polygon. The way back
      goes through other points at the same places, tagged tag + 50 onwards.
      A platform's script may stop it at one with move_to(tag).
"""

ACTORS = ("critter", "item", "obstacle", "container", "platform", "trigger")
STANDING = ("critter", "obstacle", "container", "trigger")


def is_actor(kind):
    return kind in ACTORS


class Actors:
    """Puts a level's actors in a map: m a harmosmap.Map, nprop the tool's
    reader of properties, problem the tool's exception for a mistake in the
    level."""

    def __init__(self, m, nprop, problem, yaw=0):
        self.m, self.nprop, self.yaw = m, nprop, yaw
        self.Problem = problem
        self.platforms = 0
        self.count = 0

    def definition(self, o, kind):
        d = str(self.nprop(o.properties, "definition", "") or o.name or "").strip()
        if not d:
            raise self.Problem("object %d: a %s needs its definition (the property definition, or its name)" % (o.id, kind))
        return d

    def place(self, o, kind, pos):
        """A point object: its entity at pos (x, y, z), standing where the
        tool says (the ground for those that stand)."""
        yaw = int(float(self.nprop(o.properties, "yaw", self.yaw)))
        attrs = [yaw]
        if kind == "item":
            attrs.append(int(self.nprop(o.properties, "amount", 1)))
        self.m.add_entity(kind, pos, attrs, name=self.definition(o, kind))
        self.count += 1

    def route(self, o, points):
        """A platform along points (x, y, z each): the platform at the first,
        and the route points; closed when the object is a polygon."""
        if len(points) < 2:
            raise self.Problem("object %d: a platform's way has two points at least" % o.id)
        tag = int(self.nprop(o.properties, "tag", 100 + 10 * self.platforms))
        self.platforms += 1
        n = len(points)
        if n > 50:
            raise self.Problem("object %d: a platform's way has 50 points at most" % o.id)
        if o.shape == "polygon":
            for i, p in enumerate(points):
                self.m.add_entity("platformroute", p, [tag + i, tag + (i + 1) % n, 0, 0, 0])
        else:
            # there: tag .. tag + n - 1; back: tag + 50 + i at the points
            # between the ends, so that each point leads one way only
            back = lambda i: tag + 50 + i
            for i, p in enumerate(points):
                nxt = tag + i + 1 if i < n - 1 else (back(n - 2) if n > 2 else tag)
                self.m.add_entity("platformroute", p, [tag + i, nxt, 0, 0, 0])
            for i in range(n - 2, 0, -1):
                nxt = back(i - 1) if i > 1 else tag
                self.m.add_entity("platformroute", points[i], [back(i), nxt, 0, 0, 0])
        x, y, z = points[0]
        self.m.add_entity("platform", (x, y, z), [int(float(self.nprop(o.properties, "yaw", self.yaw)))],
                          name=self.definition(o, "platform"))
        self.count += 1
