#include "rpggame.h"

// Camera and movement profiles.
//
// The engine on its own gives a first or third person view where the mouse
// turns the player and the keys move relative to where the player looks.
// These profiles let a game package pick something else without new code:
// a camera that follows the player from a fixed angle (side, top-down,
// isometric, chase) and movement that goes where the keys point on screen,
// optionally locked to a vertical plane for side-scrolling platformers, or
// to a strip along a curved path, seen from the side, for platformers and
// brawlers in the manner of Klonoa or Golden Axe.
//
// Everything is plain variables, so packages, map scripts and the console
// can change them at any time; config/rpg/profiles.cfg has ready presets.

extern float jumpvel;

namespace view
{
	static void resetstate();
	static void resetview();
	static bool squareview();

	// the view's modes (see "The view's mode" below)
	enum { VIEW_NONE = 0, VIEW_FPS, VIEW_TPS, VIEW_CHASE, VIEW_SIDE, VIEW_PATH, VIEW_AREA, VIEW_INTERIOR, VIEW_MAP, NUMVIEWS };
	static const char * const viewnames[NUMVIEWS] = { "none", "fps", "tps", "chase", "side", "path", "area", "interior", "map" };

	// a view a site of the map says it is seen in (movenode, moveedge,
	// movezone): one of those it may be, by name; "" (or one it may not be,
	// with a word on the console): none said, as its shape says
	static int siteview(const char *name, const char *what, int a, int b, int c = VIEW_NONE)
	{
		if(!name || !*name) return VIEW_NONE;
		loopi(NUMVIEWS) if(!strcmp(name, viewnames[i]))
		{
			if(i == a || i == b || (c != VIEW_NONE && i == c)) return i;
			break;
		}
		if(c != VIEW_NONE) conoutf(CON_WARN, "%s: view \"%s\": it is %s, %s or %s", what, name, viewnames[a], viewnames[b], viewnames[c]);
		else conoutf(CON_WARN, "%s: view \"%s\": it is %s or %s", what, name, viewnames[a], viewnames[b]);
		return VIEW_NONE;
	}
	SVAR(viewdefault, ""); // the map's view, where the player is on no site of it (no paths): area, interior or chase; "": interior by storeys (interiorstorey), area if not

	// Camera profiles
	//   0: engine camera, first or third person (see thirdperson)
	//   1: follow camera, looking at the player from a fixed direction
	VARF(camprofile, 0, 0, 1, resetstate());
	FVARF(camyaw, -360, 0, 360, resetstate());
	FVAR(campitch, -90, -10, 90);
	FVAR(camdist, 0, 64, 4096);        // distance from the point it looks at
	FVAR(camheight, -1024, 0, 1024);   // that point is this far above the player's eyes
	VAR(camsmooth, 0, 100, 10000);     // milliseconds to cover most of the way to the player; 0 snaps
	VAR(camcollide, 0, 0, 1);          // pull the camera in front of walls
	FVAR(camradius, 0, 4, 64);         // with camcollide, how far it keeps from them
	FVAR(camturnspeed, 0, 0, 10);      // mouse turns the follow camera around the player; 0 keeps it fixed
	FVAR(camfov, 0, 0, 150);           // the follow camera's field of view; 0: the player's own (fov)
	// (with moveprofile 3, the view's modes have their own: see below)

	// The view's modes, with moveprofile 3 (see "The view's mode" below):
	// each its own camera, from its own variables, so that one is tuned
	// without the others changing. pitch: how far it looks down; dist: how
	// far it keeps from the point it looks at; height: that point is this
	// far above the player's eyes (on a path, over its middle); fov: its
	// field of view (0: the player's own). A long lens, narrow and from far
	// away, makes the view nearly flat, as a drawing.
	// side: a street, seen from the side (platforms)
	FVAR(sidepitch, -90, -5, 90);
	FVAR(sidedist, 0, 520, 4096);
	FVAR(sideheight, -1024, 12, 1024);
	FVAR(sidefov, 0, 35, 150);
	VAR(sidecut, 0, 1, 2);             // don't draw what stands between the camera and the strip, cut upright at
	                                   // its near edge: 1 when walls (not the ground's mesh, nor trees) hide the
	                                   // player, indoors; 2 always
	VAR(sidelift, 0, 1, 1);            // where nothing is cut: raise the camera over what hides the player
	// path: a path of the world, from beside it, turning with it (as in FF X)
	FVAR(pathpitch, -90, -5, 90);
	FVAR(pathdist, 0, 520, 4096);
	FVAR(pathheight, -1024, 12, 1024);
	FVAR(pathfov, 0, 35, 150);
	VAR(pathlift, 0, 1, 1);
	// on paths and streets (path and side views), the camera moved by hand
	// (the mouse, the right stick): round the player, all the way if wanted,
	// and up and down, up to a point. Let go of it, after pathlookwait it
	// settles over pathlookback: on the side of the path it was turned to,
	// the nearer of the two (where the path doesn't keep it to one, as a
	// street's front), at its slope. The player's movement goes along the
	// path still
	FVAR(pathlook, 0, 1, 10);           // how fast; 0: not by hand
	FVAR(pathlookpitch, 0, 40, 90);     // how far up or down from its slope
	FVAR(pathlooklow, -90, -8, 0);      // but no lower than this slope (unless its own is)
	VAR(pathlookwait, 0, 700, 10000);
	FVAR(pathlookback, 1, 900, 10000);
	// in a street (the side view), only in its half, the one it is seen
	// from, never past its cut: this far round, either way, from looking
	// straight across it
	FVAR(sidelookyaw, 0, 70, 90);
	// area: a square, from higher up, to show the ways out; the mouse, the
	// shoulder buttons, Z and X turn it round the player (areaturn: how fast)
	FVAR(areapitch, -90, -35, 90);
	FVAR(areadist, 0, 380, 4096);
	FVAR(areaheight, -1024, 12, 1024);
	FVAR(areafov, 0, 35, 150);
	FVAR(areaturn, 0, 1, 10);
	VAR(arealift, 0, 1, 1);
	// an area off the paths (a yard, a map with none): the chase camera
	FVAR(yardpitch, -90, -25, 90);
	FVAR(yarddist, 32, 220, 4096);
	FVAR(yardheight, -1024, 6, 1024);
	FVAR(yardfov, 0, 75, 150);
	// chase: a zone of open ground (a lake to swim in, round the walls of a
	// castle), the chase camera near the player and low, behind it. Turned
	// or raised by hand (the mouse, the right stick), it goes back behind
	// the player and to its slope a moment after it is let go (chasewait,
	// then chaseback, ms); a zone (movezone) may give its own pitch and dist
	FVAR(chasepitch, -90, -18, 90);
	FVAR(chasedist, 32, 120, 4096);
	FVAR(chaseheight, -1024, 6, 1024);
	FVAR(chasefov, 0, 70, 150);
	VAR(chasewait, 0, 900, 10000);
	VAR(chaseback, 1, 700, 10000);
	// interior: a building by storeys, the chase camera looking down on the
	// storey the player is on as on a plan; everything higher than
	// interiorstorey over its floor is cut away (the storeys above, the
	// roof, the tops of the walls). A building in the map (movezone) has its
	// own storey, pitch and dist; these are for a map that is all one
	// building (no paths; interiorstorey 0: none, an area)
	FVAR(interiorpitch, -90, -60, 90);
	FVAR(interiordist, 32, 190, 4096);
	FVAR(interiorheight, -1024, 6, 1024);
	FVAR(interiorfov, 0, 75, 150);
	FVAR(interiorstorey, 0, 0, 1024);
	FVAR(interiorstoreytime, 1, 250, 10000); // how quickly the cut follows the player up and down stairs
	FVAR(interiorstoreyopen, 0, 256, 4096);  // from how high above it the cut comes down, going in under a roof
	FVAR(interiorcamunder, 0, 24, 1024);    // the camera turned down under the cut: how far under it the cut is gone (0: it stays)

	// map: the whole world from high up, to go about it or to travel; its
	// way round stays as it was (it doesn't turn with the player, so that
	// the map reads as a map): the mouse, freecamround and the wheel turn it
	// and bring it nearer. viewmap goes into it and out (the M key)
	FVAR(mappitch, -90, -70, 90);
	FVAR(mapdist, 32, 1400, 16384);
	FVAR(mapheight, -1024, 0, 1024);
	FVAR(mapfov, 0, 50, 150);
	VAR(mapsmooth, 0, 400, 10000);    // ms to cover most of the way to the player

	// how the upright cut of a street goes (side)
	FVAR(camcutmargin, 0, 8, 1024);    // how far in front of the strip the cut is (upright): walls further than
	                                   // that in front of it go
	VAR(camcuttime, 0, 250, 10000);    // milliseconds the cut takes to come in from the camera, or go back
	FVAR(camcutfloor, 0, 2, 64);       // with the cut: what is lower than the floor under the player and this stays (0: everything is cut)
	VAR(movecamleft, 0, 0, 1);         // on paths: the camera always on the left of a path, as the path goes: levels made so (tiled_side.py)
	FVAR(camcutwall, 0, 48, 1024);     // with sidecut 1: how far in front of the strip a front wall makes it indoors too
	FVAR(camcutroof, 0, 256, 4096);    // with sidecut 1: how high above the player a roof makes a place indoors
	FVAR(camliftmax, 0, 40, 80);       // the camera raised over what hides the player (sidelift, pathlift): how many degrees at most
	FVAR(camliftwide, 0, 32, 256);
	VAR(camliftnarrow, 0, 400, 5000);    // raised, how long what hides the player must be narrow (ms) to come down
	// with moveprofile 3, off the paths and squares (yard, interior): a
	// chase camera, the mouse turning it round the player and up and down,
	// kept in front of walls; its pitch, dist, height and fov are the mode's
	VAR(freecam, 0, 1, 1);
	FVAR(freecamslack, 0, 0.25f, 1);    // the leash: the player goes this much nearer or further before it pulls
	VAR(freecampull, 1, 250, 10000);    // milliseconds to take up most of the slack
	FVAR(freecamturn, 0, 1, 10);        // how fast the mouse turns it round the player
	VAR(freecamzoomtime, 1, 600, 10000); // a trigger held: milliseconds to go twice as near, or as far
	static float chasezoom = 1;         // nearer or further than the mode's dist (the wheel and the triggers)
	static float mapyaw = 0, mapzoom = 1; // the map's view: its way round, and nearer or further than mapdist

	// Movement profiles
	//   0: free; the mouse turns the player and keys move relative to the view
	//   1: screen; keys move relative to the follow camera and the player turns to face where it goes
	//   2: plane; like 1, but only left and right, locked to the vertical plane facing the camera
	//   3: paths; left and right go along a path (movepath, moveedge), up and
	//      down across it, within movepathwidth; the camera looks at the path
	//      from its side, turning as it curves. Where paths meet (movenode)
	//      the player walks freely and leaves by the path it chooses.
	// 1 to 3 need the follow camera; with the engine camera they behave as 0.
	VARF(moveprofile, 0, 0, 3, resetstate());
	FVAR(movepathwidth, 0, 32, 4096);  // for 3: how wide the strip along the path is
	VAR(airjumps, 0, 0, 100);          // extra jumps allowed before landing again

	// What the player uses (the "hover" reference, see worlduse)
	//   0: whatever the crosshair points at, within reach
	//   1: the closest thing in front of the player
	//   2: 1 under the follow camera, which has no crosshair, otherwise 0
	VAR(hovermode, 0, 2, 2);
	FVAR(hoverreach, 0, 12, 1024);     // for 1: the biggest gap between the player and what it can use
	VAR(hovermarker, 0, 1, 2);         // name it above the chosen thing: 0 never, 1 when chosen by closeness, 2 always

	static bool planeset = false, camset = false;
	static float planeoffset = 0;
	static vec camfocus(0, 0, 0);
	static int jumpsused = 0;

	// The paths of moveprofile 3: lines through points on the ground, each
	// knowing how far along it every point is, and the places where paths
	// meet (nodes): round, free to walk across, where the player chooses the
	// path to go on by. Where the player is on a path is kept from frame to
	// frame, so that a path passing near itself doesn't make it jump.
	struct pathedge
	{
		vector<vec2> pts;
		vector<float> len;
		int from, to; // ids of the nodes at its ends; -1: a dead end
		float width;  // how wide the strip along it is; 0: movepathwidth
		int cut;      // the view cut on it: -1 never, 0 as sidecut says, 1 always
		int side;     // the camera: 1 always on its left as it goes, -1 on its right, 0 as movecamleft says
		int view;     // side or path (VIEW_NONE: side if it has a side, or movecamleft, or there are no nodes; path if not)

		pathedge() : from(-1), to(-1), width(0), cut(0), side(0), view(VIEW_NONE) {}

		float half() const { return (width > 0 ? width : movepathwidth) / 2; }

		float length() { return len.length() ? len.last() : 0; }

		// the point at a distance along it
		vec2 point(float at)
		{
			if(pts.empty()) return vec2(0, 0);
			if(at <= 0) return pts[0];
			loopi(pts.length() - 1) if(at <= len[i+1])
			{
				float seg = len[i+1] - len[i];
				return vec2(pts[i]).lerp(pts[i+1], seg > 0 ? (at - len[i]) / seg : 0);
			}
			return pts.last();
		}

		// which way it goes there, smoothed over its corners
		vec2 dir(float at)
		{
			vec2 d = vec2(point(at + 24)).sub(point(at - 24));
			if(d.iszero() && pts.length() > 1) d = vec2(pts.last()).sub(pts[0]);
			return d.iszero() ? vec2(1, 0) : d.normalize();
		}

		// how far along it the point nearest to p is, and how far that is
		// from p: near where the player was if it can (within 64 units)
		float project(const vec2 &p, float near, float &dist)
		{
			float best = -1, bestdist = 1e16f;
			loopk(2)
			{
				loopi(pts.length() - 1)
				{
					if(!k && near >= 0 && (len[i+1] < near - 64 || len[i] > near + 64)) continue;
					vec2 a = pts[i], ab = vec2(pts[i+1]).sub(a);
					float len2 = ab.squaredlen(),
					      t = len2 > 0 ? clamp(vec2(p).sub(a).dot(ab) / len2, 0.0f, 1.0f) : 0;
					float d = vec2(a).add(vec2(ab).mul(t)).dist(p);
					if(d < bestdist) { bestdist = d; best = len[i] + t * (len[i+1] - len[i]); }
				}
				if(near < 0 || (best >= 0 && bestdist <= 2*half())) break;
			}
			dist = bestdist;
			return max(best, 0.0f);
		}
	};

	struct pathnode
	{
		int id;
		vec2 o;
		float radius;
		int cut; // as a path's
		bool level; // the camera stays as on the paths, rather than rising to look down
		int view;   // side or area (as level says, VIEW_NONE)
	};

	static vector<pathedge> edges;
	static vector<pathnode> nodes;
	static int curedge = -1, curnode = -1, camside = 1; // camside: the camera on the left (1) or right (-1) of the path
	static float pathat = -1, pathcamyaw = 0;
	static float lookturn = 0, lookpitch = 0; // the path's camera moved by hand (pathlook): turn not yet made, and up or down
	static int lookmillis = 0;
	static bool lookable = false;           // the view is one of a path or a street, where it can be
	static float cutamount = 0; // how far in the cut has come, 0 to 1
	static int cutseen = 0;     // when walls last hid the player indoors
	static float liftnow = 0;   // degrees the camera is raised by to see the player
	static float liftheld = 0;  // the lift wanted lately, and when
	static int liftheldmillis = 0;
	static int liftnarrowmillis = -1; // since when what hides the player, while raised, is narrow
	static bool pathcamset = false;

	static float freeyaw = 0, freepitch = 0, freemoveyaw = 0, freeup = 0, freeturn = 0;
	static int freezoom = 0; // a trigger held: -1 nearer, 1 further
	static vec freepos(0, 0, 0); // where the camera is, on its leash
	static int freefwd = 0, freeside = 0; // the keys held, last frame: while they stay, the player keeps going the same way
	static bool wasfree = false; // the chase camera was the view's, last frame
	static bool storeyset = false;
	static int freepitchmillis = 0, freeturnmillis = 0, storeyseen = 0;
	static float storeyopen = 1; // by storeys: 0 cut (indoors), 1 not (outdoors), and on the way
	static float storeyz = -1e6f;

	static void resetstate()
	{
		planeset = camset = pathcamset = false;
		wasfree = false;
		resetview();
		curedge = curnode = -1;
		camside = 1;
		pathat = -1;
		jumpsused = 0;
		liftnow = liftheld = 0;
		liftnarrowmillis = -1;
	}

	// on respawning or teleporting: the paths stay
	void reset()
	{
		resetstate();
	}

	// the level's floors (movefloor)
	static vector<vec> floorpts;
	static hashtable<int, vector<int> > floorgrid; // floorpts by squares of 64

	// Places off the paths, in a map that has paths: a building, walked
	// freely with the chase camera, by storeys if storey is over 0 (the
	// interior view, as interiorstorey), as it looks down (pitch) and from
	// how far (dist; 0 for both: the mode's); with no storeys, a yard (the
	// area view, off the paths). A path goes into it, through its door:
	// along the path into the box, the player is in it, free; out of the
	// box, back on the path.
	struct movezone
	{
		vec lo, hi;
		float storey, pitch, dist;
		int view; // interior or area (VIEW_NONE: interior if by storeys, area if not)

		bool inside(const vec &p, float margin) const
		{
			return p.x >= lo.x + margin && p.x <= hi.x - margin && p.y >= lo.y + margin && p.y <= hi.y - margin &&
			       p.z >= lo.z && p.z <= hi.z;
		}
		float size() const { return (hi.x - lo.x) * (hi.y - lo.y) * max(hi.z - lo.z, 1.0f); }
	};
	static vector<movezone> zones;
	static int curzone = -1;

	// whether a building (a place off the paths, a zone) stands between two
	// points, seen from above
	static bool zonebetween(const vec &from, const vec &to)
	{
		loopv(zones)
		{
			const movezone &z = zones[i];
			float t0 = 0, t1 = 1;
			vec2 a(from), dv = vec2(to).sub(a);
			bool miss = false;
			loopk(2)
			{
				float lo = k ? z.lo.y : z.lo.x, hi = k ? z.hi.y : z.hi.x, o = k ? a.y : a.x, dd = k ? dv.y : dv.x;
				if(fabs(dd) < 1e-6f) { if(o < lo || o > hi) miss = true; continue; }
				float u0 = (lo - o) / dd, u1 = (hi - o) / dd;
				if(u0 > u1) swap(u0, u1);
				t0 = max(t0, u0); t1 = min(t1, u1);
			}
			if(!miss && t0 <= t1) return true;
		}
		return false;
	}

	static void leavezone()
	{
		if(curzone < 0) return;
		curzone = -1;
		curedge = curnode = -1; // onto the path the player is at, then
		storeyz = -1e6f;
		storeyopen = 1;
		storeyseen = 0;
	}

	static void clearpaths()
	{
		leavezone();
		zones.setsize(0);
		edges.setsize(0);
		nodes.setsize(0);
		resetstate();
	}

	// on a new map: its script sets paths again if it wants them
	static void unforceview();
	void newmap()
	{
		unforceview(); // a new map: its own view, not what the script asked for in the last
		clearpaths();
		floorpts.setsize(0);
		floorgrid.clear();
	}

	// "never" (or "no", "0"): -1; "always" ("yes", "1"): 1; anything else, as sidecut says: 0
	static int parsecut(const char *s)
	{
		if(!strcmp(s, "never") || !strcmp(s, "no") || !strcmp(s, "0")) return -1;
		if(!strcmp(s, "always") || !strcmp(s, "yes") || !strcmp(s, "1")) return 1;
		return 0;
	}

	static void parsepoints(const char *points, pathedge &e)
	{
		vector<char *> list;
		explodelist(points, list);
		for(int i = 0; i + 1 < list.length(); i += 2)
		{
			vec2 p(parsefloat(list[i]), parsefloat(list[i+1]));
			if(e.pts.length() && e.pts.last().dist(p) < 1e-3f) continue;
			e.len.add(e.pts.length() ? e.len.last() + e.pts.last().dist(p) : 0);
			e.pts.add(p);
		}
		list.deletearrays();
	}

	// movepath "x1 y1 x2 y2 ...": one path for moveprofile 3, through these
	// points on the ground, in place of any there were; "" clears them
	ICOMMAND(movepath, "s", (const char *points),
	{
		clearpaths();
		pathedge e;
		parsepoints(points, e);
		if(e.pts.length() >= 2) edges.add(e);
	});

	// movepathclear: no paths
	ICOMMAND(movepathclear, "", (), clearpaths());

	static int findnode(int id)
	{
		loopv(nodes) if(nodes[i].id == id) return i;
		return -1;
	}

	// movenode id x y radius [cut] [level]: a place where paths meet, round,
	// free to walk across. cut: "never", "always", or as sidecut says (left
	// out). In it the camera rises to look down and show the ways out
	// (areapitch, areadist), or, with level 1, stays as on the paths,
	// level, from the side, as in a square of a street
	// view: "side" or "area" (left out: as level says)
	ICOMMAND(movenode, "ifffsis", (int *id, float *x, float *y, float *radius, const char *cut, int *level, const char *view),
	{
		int i = findnode(*id);
		pathnode &n = i >= 0 ? nodes[i] : nodes.add();
		n.id = *id;
		n.o = vec2(*x, *y);
		n.radius = max(*radius, 8.0f);
		n.cut = parsecut(cut);
		n.level = *level != 0;
		n.view = siteview(view, "movenode", VIEW_SIDE, VIEW_AREA);
		resetstate();
	});

	// moveedge from to "x1 y1 x2 y2 ..." [width] [cut] [side]: a path between
	// two nodes (-1 for a dead end), from the middle of one to the middle of
	// the other; width: of the strip along it (movepathwidth if left out or
	// 0); cut: "never", "always", or as sidecut says (left out); side: the
	// camera always on its left as it goes (1), on its right (-1), or as
	// movecamleft says (0, left out), as for a level seen from the side;
	// view: "side" or "path" (left out: side with a side, or movecamleft, or
	// no nodes; path if not)
	ICOMMAND(moveedge, "iisfsis", (int *from, int *to, const char *points, float *width, const char *cut, int *side, const char *view),
	{
		pathedge e;
		e.from = *from;
		e.to = *to;
		e.width = max(*width, 0.0f);
		e.cut = parsecut(cut);
		e.side = clamp(*side, -1, 1);
		e.view = siteview(view, "moveedge", VIEW_SIDE, VIEW_PATH);
		parsepoints(points, e);
		if(e.pts.length() >= 2) edges.add(e);
		resetstate();
	});

	// movezone x1 y1 z1 x2 y2 z2 [storey] [pitch] [dist] [view]: a place off
	// the paths (see movezone above): storey as interiorstorey (0, or left
	// out: the map's), pitch and dist (0, or left out: the mode's); view:
	// "interior" or "area" (left out: interior with a storey, area if not).
	// In a map with no paths too: a castle's yard, as an area, in a castle
	// seen by storeys
	ICOMMAND(movezone, "fffffffffs", (float *x1, float *y1, float *z1, float *x2, float *y2, float *z2, float *storey, float *pitch, float *dist, const char *view),
	{
		movezone &z = zones.add();
		z.lo = vec(min(*x1, *x2), min(*y1, *y2), min(*z1, *z2));
		z.hi = vec(max(*x1, *x2), max(*y1, *y2), max(*z1, *z2));
		z.storey = max(*storey, 0.0f);
		z.pitch = *pitch;
		z.dist = max(*dist, 0.0f);
		z.view = siteview(view, "movezone", VIEW_INTERIOR, VIEW_AREA, VIEW_CHASE);
	});

	// movezonecur: which zone the player is in, counting from 0, -1 none
	ICOMMAND(movezonecur, "", (), intret(curzone));

	// movepathlength: how long the path the player is on is (0 in a node)
	ICOMMAND(movepathlength, "", (), floatret(edges.inrange(curedge) ? edges[curedge].length() : 0));

	// movepathat: how far along it the player is
	ICOMMAND(movepathat, "", (), floatret(edges.inrange(curedge) ? max(pathat, 0.0f) : 0));

	// movepathedge: which path the player is on, counting from 0 in the order
	// they were given; -1 in a node
	ICOMMAND(movepathedge, "", (), intret(edges.inrange(curedge) ? curedge : -1));

	// movepathnode: the id of the node the player is in, -1 on a path
	ICOMMAND(movepathnode, "", (), intret(nodes.inrange(curnode) ? nodes[curnode].id : -1));

	static bool onpath()
	{
		return edges.length() > 0 && curzone < 0;
	}

	// into a zone, or out of it: by the player's feet, a little way in or out
	// (so that going along its edge doesn't flicker)
	static void updatezone(rpgent *d)
	{
		if(zones.empty()) return;
		vec feet = vec(d->o).sub(vec(0, 0, d->eyeheight));
		// the smallest the player is in: a place may be in another (a
		// building's yard in it); in by 2 units to go in, out by 2 to leave
		int best = -1;
		float bestsize = 1e30f;
		loopv(zones) if(zones[i].inside(feet, i == curzone ? -2 : 2) && zones[i].size() < bestsize)
		{
			best = i;
			bestsize = zones[i].size();
		}
		if(best == curzone) return;
		leavezone();
		if(best >= 0)
		{
			curzone = best;
			curedge = curnode = -1;
			storeyz = -1e6f;
		}
	}

	// the yaw of a camera looking across edge e at a point, from side k
	static float edgecamyaw(pathedge &e, float at, int k)
	{
		vec2 t = e.dir(at), f = vec2(t.y, -t.x).mul(k);
		return atan2f(-f.x, f.y) / RAD;
	}

	static float yawgap(float a, float b)
	{
		float d = a - b;
		while(d > 180) d -= 360;
		while(d < -180) d += 360;
		return fabs(d);
	}

	// go onto edge i: the camera keeps to the side nearer to where it looks
	static void enteredge(int i, float at)
	{
		curedge = i;
		curnode = -1;
		pathat = at;
		camside = edges[i].side ? edges[i].side : movecamleft || !pathcamset || yawgap(edgecamyaw(edges[i], at, 1), pathcamyaw) <= yawgap(edgecamyaw(edges[i], at, -1), pathcamyaw) ? 1 : -1;
	}

	// where the player is when it starts: in a node, or on the nearest path
	static void locate(const vec2 &p)
	{
		loopv(nodes) if(p.dist(nodes[i].o) <= nodes[i].radius)
		{
			curnode = i;
			curedge = -1;
			return;
		}
		int best = -1;
		float bestdist = 1e16f, bestat = 0;
		loopv(edges)
		{
			float dist, at = edges[i].project(p, -1, dist);
			if(dist < bestdist) { best = i; bestdist = dist; bestat = at; }
		}
		if(best >= 0) enteredge(best, bestat);
	}

	void defaults()
	{
		camprofile = 0;
		camyaw = 0;
		campitch = -10;
		camdist = 64;
		camheight = 0;
		camsmooth = 100;
		camcollide = 0;
		camturnspeed = 0;
		moveprofile = 0;
		airjumps = 0;
		resetstate();
	}

	// lock the plane to wherever the player is now
	ICOMMAND(moveplane, "", (), planeset = false);

	static bool active()
	{
		return !editmode && !camera::cutscene;
	}

	static int effectivemove()
	{
		if(camprofile != 1) return 0;
		if(moveprofile == 3 && !onpath()) return 1; // no path yet: move as on screen
		return moveprofile;
	}

	static vec planenormal()
	{
		return vec(camyaw * RAD, 0.0f);
	}

	// the chase camera's buttons: round the player by 45 degrees; nearer or
	// further, a step (the wheel) or while held (the triggers)
	ICOMMAND(freecamround, "f", (float *deg), { freeturn += *deg; freeturnmillis = lastmillis; });
	static bool inmapview();
	ICOMMAND(freecamzoom, "f", (float *steps),
	{
		float &zoom = inmapview() ? mapzoom : chasezoom;
		zoom = clamp(zoom * powf(1.15f, *steps), 0.2f, 5.0f);
	});
	ICOMMAND(freecamnearer, "D", (int *down), freezoom = *down ? -1 : (freezoom < 0 ? 0 : freezoom));
	ICOMMAND(freecamfurther, "D", (int *down), freezoom = *down ? 1 : (freezoom > 0 ? 0 : freezoom));

	// off the paths, with moveprofile 3, or in the chase view: the chase camera
	static bool inchaseview();
	static bool infree()
	{
		return freecam && camprofile == 1 && moveprofile == 3 && (!onpath() || inchaseview());
	}

	bool mousemove(int &dx, int &dy, float &cursens)
	{
		if(!active() || camprofile != 1) return false;

		// the map's view: round, by hand
		if(inmapview())
		{
			freeturn += dx * cursens * max(freecamturn, 0.25f);
			return true;
		}

		if(infree() && freecamturn > 0)
		{
			// round the player, and up and down
			freeturn += dx * cursens * freecamturn;
			freepitch = clamp(freepitch - dy * cursens * freecamturn, -80.0f, 10.0f);
			// by storeys, let go of it, it goes back to its slope (and the
			// chase view, behind the player too)
			if(dy) freepitchmillis = lastmillis;
			if(dx) freeturnmillis = lastmillis;
			return true;
		}

		// on a path or a street: the camera moved by hand, for a moment
		if(pathlook > 0 && lookable)
		{
			lookturn += dx * cursens * pathlook;
			lookpitch = clamp(lookpitch - dy * cursens * pathlook, -pathlookpitch, pathlookpitch);
			if(dx || dy) lookmillis = lastmillis;
			return true;
		}

		// in a square (the area view on the paths): round the player
		if(squareview() && areaturn > 0)
		{
			freeturn += dx * cursens * areaturn;
			// and up and down, for a moment (pathlook, as on paths)
			if(pathlook > 0)
			{
				lookpitch = clamp(lookpitch - dy * cursens * pathlook, -pathlookpitch, pathlookpitch);
				if(dy) lookmillis = lastmillis;
			}
			return true;
		}

		if(camturnspeed > 0)
		{
			camyaw += dx * cursens * camturnspeed;
			while(camyaw < -180) camyaw += 360;
			while(camyaw > 180) camyaw -= 360;
			if(effectivemove() == 2) planeset = false;
		}
		return true; // the mouse never turns the player under the follow camera
	}

	// whether the world's cubes stand between two points: walls, not map
	// models (the ground's mesh, trees), which the view cut leaves be
	// whether anything stands between two points: the world's cubes only
	// (walls), or with models too (the ground's mesh, trees)
	static bool between(const vec &from, const vec &to, bool models = false)
	{
		vec ray = vec(to).sub(from);
		float mag = ray.magnitude();
		if(mag <= 0) return false;
		ray.div(mag);
		float hit = raycube(from, ray, mag, models ? RAY_CLIPMAT|RAY_POLY : 0);
		if(hit >= mag) return false;
		// the edge of the world, on the way to a camera outside it, isn't a wall
		vec at = vec(ray).mul(hit).add(from);
		float edge = getworldsize() - 1;
		return at.x > 1 && at.y > 1 && at.z > 1 && at.x < edge && at.y < edge && at.z < edge;
	}

	// The floors of the level, as its maker gives them (movefloor): points
	// on the floor of the paths, the squares, each storey of a building, at
	// its height. Crates, platforms, steps and dips are no floor, nor the
	// bottom of a pool: the maker knows which is which, and leaves them out
	static inline int floorkey(int gx, int gy) { return (gx << 16) ^ (gy & 0xFFFF); }

	// movefloor "x1 y1 z1 x2 y2 z2 ...": more of the floors; "" clears them.
	// (The paths don't clear them: a level sets its paths as it is loaded and
	// as it is entered, its floors once; a new map clears them)
	ICOMMAND(movefloor, "s", (const char *text),
	{
		vector<char *> list;
		explodelist(text, list);
		if(list.empty()) { floorpts.setsize(0); floorgrid.clear(); }
		for(int i = 0; i + 2 < list.length(); i += 3)
		{
			vec f(parsefloat(list[i]), parsefloat(list[i+1]), parsefloat(list[i+2]));
			floorpts.add(f);
			floorgrid[floorkey(int(floor(f.x / 64)), int(floor(f.y / 64)))].add(floorpts.length() - 1);
		}
		list.deletearrays();
	});

	// what is under a point: the world's cubes, the ground's mesh; and the
	// top of water or lava, not the bottom of the pool
	static float groundat(const vec &o)
	{
		float z = o.z - min(raycube(o, vec(0, 0, -1), 1024, RAY_CLIPMAT|RAY_POLY), 1024.0f);
		for(int up = 0; up < 64; up++)
		{
			int vol = lookupmaterial(vec(o.x, o.y, z + 0.5f)) & MATF_VOLUME;
			if(vol != MAT_WATER && vol != MAT_LAVA) break;
			z += 1;
		}
		return z;
	}

	VAR(camcutpit, 0, 12, 256); // with the view cut: a hole deeper than this below the floor is a pit, and the floor goes down with the player in it

	// The floor of the place the player is on, for the view cut: what is
	// lower than it isn't cut. The highest of the level's floors near the
	// player that isn't above what the player stands on (give or take a
	// dip): on a crate, a platform, in a dip, it is the floor round them. In
	// a pit, and where the level gives no floors, what the player stands on
	static float cutfloor(rpgent *d, float reach = 48, float above = -1)
	{
		if(above < 0) above = camcutpit;
		float ground = groundat(d->o), best = -1e16f;
		int gx0 = int(floor((d->o.x - reach) / 64)), gx1 = int(floor((d->o.x + reach) / 64)),
		    gy0 = int(floor((d->o.y - reach) / 64)), gy1 = int(floor((d->o.y + reach) / 64));
		for(int gx = gx0; gx <= gx1; gx++) for(int gy = gy0; gy <= gy1; gy++)
		{
			vector<int> *cell = floorgrid.access(floorkey(gx, gy));
			if(cell) loopv(*cell)
			{
				const vec &f = floorpts[(*cell)[i]];
				if(f.z > ground + above || f.z <= best) continue;
				if(vec2(f).squaredist(vec2(d->o)) > reach*reach) continue;
				best = f.z;
			}
		}
		return best > -1e16f ? best : ground;
	}

	// indoors: under a roof of cubes, looking up from the player's head and
	// a little to either side along the path (skylights don't count)
	static bool roofed(rpgent *d, const vec &side)
	{
		loopi(3)
		{
			vec from = vec(d->o).add(vec(side).mul((i - 1) * 48.0f));
			if(i != 1 && between(d->o, from)) continue; // a wall beside
			if(raycube(from, vec(0, 0, 1), camcutroof, 0) < camcutroof) return true;
		}
		return false;
	}

	// and closed in front: a wall between the player and the camera, along
	// the path to either side as well, so that a platform overhead and a
	// column in front aren't a house's front wall. Looked for level at the
	// player's chest; and, down in a pit or in water (low), up toward the
	// camera as well: the player's chest is below the bottom of the wall in
	// front then, which still hides the player from the camera above. Only
	// then: on the ground, a balcony or a platform overhead, between the
	// player and the camera, isn't a wall
	static bool walledin(rpgent *d, const vec &side, const vec &ahead, float reach, const vec &cam, bool low)
	{
		vec chest = vec(d->o).sub(vec(0, 0, d->eyeheight / 2)), back = vec(ahead).neg();
		loopi(3)
		{
			vec at = vec(chest).add(vec(side).mul((i - 1) * 24.0f));
			if(i != 1 && between(chest, at)) continue; // in a wall beside: closed there
			if(raycube(at, back, reach, 0) < reach) continue;
			if(!low) return false;
			// toward the camera, from the chest and from the eyes
			bool closed = false;
			loopj(2)
			{
				vec from = vec(at).add(vec(0, 0, j * d->eyeheight / 2)), up = vec(cam).sub(from);
				float len = up.magnitude();
				if(len <= 0) continue;
				up.div(len);
				len = min(len, reach * 2);
				if(raycube(from, up, len, 0) < len) { closed = true; break; }
			}
			if(!closed) return false;
		}
		return true;
	}

	// what the place the player is in says about the cut
	static int placecut()
	{
		if(edges.inrange(curedge)) return edges[curedge].cut;
		if(nodes.inrange(curnode)) return nodes[curnode].cut;
		return 0;
	}

	VAR(camtrace, 0, 0, 1);
	static bool followyawset = false;
	static float followyaw = 0;
	// viewyaw: which way the view looks, level, last frame (the follow
	// camera's, or the player's): the keys go by it, as on screen
	ICOMMAND(viewyaw, "", (), floatret(followyawset ? followyaw : (game::player1 ? game::player1->yaw : 0.0f)));

	// which way the follow camera looks, if it is the one in use: the
	// minimap turns with it rather than with the player, who turns about
	// whenever it goes the other way along a path
	static bool caminside = false;
	bool camerainside() { return caminside; }

	bool camerayaw(float &yaw)
	{
		if(!followyawset) return false;
		yaw = followyaw;
		return true;
	}

	// --- The view's mode -------------------------------------------------
	// Which kind of view the player is in (docs/view-modes.md): side (a street, seen
	// from the side, platforms), path (a path of the world, as in FF X), area
	// (a square or a yard, free, from above, as in Zelda), interior (a
	// building, by storeys), map (the whole world from high up), and the
	// engine's own (fps, tps) or the chase camera (chase). And where the
	// player is that says so: the site (a path, a node or a zone).
	// The site changes at once, and the keys go by it (premove); the view
	// follows it with a margin: once the player is far enough into the new
	// site (viewindist and so on), or long enough (viewintime), whichever
	// comes first; or at once, if meanwhile the old view loses sight of the
	// player (a building's wall, going in at its door). Brushing past a door
	// or along a square's edge changes nothing. 0: at once.
	// viewmode and viewsite, read only (and so on the control channel, as
	// any variable, when they change); viewnext: the view it is going to,
	// while it waits.
	SVARO(viewmode, "none");
	SVARO(viewsite, "");
	SVARO(viewnext, "");
	VARP(viewintime, 0, 250, 5000);    // into a building: ms in it, or
	VARP(viewindist, 0, 12, 1024);     // units in from where the player came in
	VARP(viewouttime, 0, 200, 5000);   // out of one
	VARP(viewoutdist, 0, 8, 1024);
	VARP(viewmovetime, 0, 500, 5000);  // between the others: a path, a street, a square
	VARP(viewmovedist, 0, 32, 1024);
	// into a square from a path or a street: only after this long in it, or
	// once the player has stood still viewareastill ms; not by the way gone,
	// so that crossing a square from one path to another, the view doesn't go
	// up and down again
	VARP(viewareatime, 0, 1500, 10000);
	VARP(viewareastill, 0, 250, 5000);
	VARP(viewblendtime, 0, 600, 5000); // ms from one view's camera to the next's
	static int curview = VIEW_NONE, nextview = VIEW_NONE, nextmillis = 0;
	static int viewzone = -1;    // the building the view is in: the player's, and a moment longer going out
	// a view the script asks for (viewforce, view.force in Lua): at once,
	// without margin, until it lets go; and the next change of camera's
	// time, if it says (-1: viewblendtime)
	static int forcedview = VIEW_NONE, forcedblend = -1;
	static bool forcedchanged = false;
	static vec nextfrom(0, 0, 0);

	// the camera of a view: what it looks at, which way and how steeply,
	// from how far, and its field of view (0: the player's)
	struct campose
	{
		vec focus;
		float yaw, pitch, dist, fov;
		vec pos() const { return vec(focus).sub(vec(yaw * RAD, pitch * RAD).mul(dist)); }
	};
	// one view's camera to the next's: from where it was (blendfrom), when
	// the view changed (blendmillis), to where the new one wants to be:
	// what it looks at, the way, the slope, how far, over viewblendtime,
	// easing in and out. Never two cameras mixed: the old one stops where it
	// was. Changing again on the way, the next starts from where it got to
	static campose blendfrom, lastpose;
	static int blendmillis = -1, blendtime = 0;
	static bool lastposeset = false;
	static int viewcam = -1;     // which camera the view had, last frame: 0 the path's, 1 the chase one
	static int lastview = VIEW_NONE;

	static void resetview()
	{
		curview = nextview = lastview = VIEW_NONE;
		viewzone = -1;
		chasezoom = 1;
		blendmillis = -1;
		lastposeset = false;
		viewcam = -1;
	}

	static int zoneview(int i)
	{
		const movezone &z = zones[i];
		return z.view ? z.view : z.storey > 0 ? VIEW_INTERIOR : VIEW_AREA;
	}

	static int pickview()
	{
		if(!game::player1 || !game::connected) return VIEW_NONE;
		if(camprofile != 1) return isthirdperson() ? VIEW_TPS : VIEW_FPS;
		switch(moveprofile)
		{
			case 3:
				// as the site says (the map), or as its shape does
				if(zones.inrange(curzone)) return zoneview(curzone);
				if(nodes.inrange(curnode)) return nodes[curnode].view ? nodes[curnode].view : nodes[curnode].level ? VIEW_SIDE : VIEW_AREA;
				// a path seen from the side (a street's, in the world), or one
				// alone, with no nodes (a street, a level of its own): side
				if(edges.inrange(curedge))
				{
					const pathedge &e = edges[curedge];
					return e.view ? e.view : e.side || movecamleft || nodes.empty() ? VIEW_SIDE : VIEW_PATH;
				}
				// no site: the map's view (viewdefault), or, a building of
				// its own by storeys (interiorstorey), interior
				{
					int def = siteview(viewdefault, "viewdefault", VIEW_INTERIOR, VIEW_AREA, VIEW_CHASE);
					if(def) return def;
				}
				return interiorstorey > 0 ? VIEW_INTERIOR : VIEW_AREA;
			case 2: return VIEW_SIDE;
			case 1: return camturnspeed > 0 ? VIEW_CHASE : VIEW_AREA;
			default: return VIEW_CHASE;
		}
	}

	static bool inchaseview() { return curview == VIEW_CHASE; }

	static void setsvar(char *&var, const char *val)
	{
		if(strcmp(var, val)) { delete[] var; var = newstring(val); }
	}

	static void updateview(physent *camera1)
	{
		rpgent *d = game::player1;
		int want = pickview();
		if(forcedview && want != VIEW_NONE && camprofile == 1) want = forcedview;
		string site = "";
		if(want != VIEW_NONE && camprofile == 1 && moveprofile == 3)
		{
			if(zones.inrange(curzone)) formatstring(site, "zone %d", curzone);
			else if(nodes.inrange(curnode)) formatstring(site, "node %d", nodes[curnode].id);
			else if(edges.inrange(curedge)) formatstring(site, "path %d", curedge);
		}
		setsvar(viewsite, site);
		if(want == curview) nextview = VIEW_NONE;
		else
		{
			if(want != nextview) { nextview = want; nextmillis = lastmillis; nextfrom = d ? d->o : vec(0, 0, 0); }
			// at once: from nothing (a new map), to or from another game's
			// camera, and the map's
			bool go = !d || curview <= VIEW_CHASE || want <= VIEW_CHASE || want == VIEW_MAP || curview == VIEW_MAP || forcedchanged;
			if(!go)
			{
				int t = viewmovetime, dist = viewmovedist;
				// (how long the player has stood still, for a square)
				static int stillmillis = -1;
				if(vec2(d->vel).magnitude() > 2 || stillmillis < 0 || lastmillis < stillmillis) stillmillis = lastmillis;
				if(want == VIEW_INTERIOR) { t = viewintime; dist = viewindist; }
				else if(curview == VIEW_INTERIOR) { t = viewouttime; dist = viewoutdist; }
				if(want == VIEW_AREA && (curview == VIEW_PATH || curview == VIEW_SIDE))
					go = lastmillis - nextmillis >= viewareatime || lastmillis - max(stillmillis, nextmillis) >= viewareastill;
				else go = lastmillis - nextmillis >= t || nextfrom.dist(d->o) >= dist;
				// the old view doesn't show the player any more: no waiting
				// (not out of a building: its walls, cut away, still stand
				// between its camera and the player)
				if(!go && camera1 && curview != VIEW_INTERIOR)
				{
					vec waist = vec(d->o).sub(vec(0, 0, d->eyeheight / 2)), ray = vec(waist).sub(camera1->o);
					float len = ray.magnitude();
					go = len > 0 && raycube(camera1->o, ray.div(len), len, 0) < len - 2;
				}
			}
			if(go) { curview = want; nextview = VIEW_NONE; }
		}
		forcedchanged = false;
		setsvar(viewmode, viewnames[curview]);
		setsvar(viewnext, nextview != VIEW_NONE ? viewnames[nextview] : "");
	}

	// viewforce MODE [ms]: the view is MODE, at once, whatever the site
	// says, until viewforce "" lets go (and the site's view comes back, at
	// once too); ms: how long the camera takes to go there (left out, or
	// -1: viewblendtime; 0: a cut). For cut scenes, the map, and the like
	ICOMMAND(viewforce, "sb", (const char *mode, int *ms),
	{
		int v = VIEW_NONE;
		if(*mode)
		{
			loopi(NUMVIEWS) if(i >= VIEW_CHASE && !strcmp(mode, viewnames[i])) v = i;
			if(!v) { conoutf(CON_WARN, "viewforce: no view \"%s\" (chase, side, path, area, interior, map)", mode); return; }
		}
		if(v == VIEW_MAP && forcedview != VIEW_MAP) { mapyaw = lastposeset ? lastpose.yaw : camyaw; }
		forcedview = v;
		forcedblend = *ms == INT_MIN ? -1 : max(*ms, -1);
		forcedchanged = true;
	});
	static void unforceview()
	{
		forcedview = VIEW_NONE;
		forcedblend = -1;
		mapzoom = 1;
	}

	// viewforced: the view the script asks for, "" none
	ICOMMAND(viewforced, "", (), result(forcedview ? viewnames[forcedview] : ""));
	// viewmap [1 or 0]: into the map's view, or out of it (left out: the other)
	ICOMMAND(viewmap, "b", (int *on),
	{
		bool want = *on == INT_MIN ? forcedview != VIEW_MAP : *on != 0;
		if(want == (forcedview == VIEW_MAP)) return;
		if(want) { mapyaw = lastposeset ? lastpose.yaw : camyaw; forcedview = VIEW_MAP; }
		else forcedview = VIEW_NONE;
		forcedblend = -1;
		forcedchanged = true;
	});

	// whether the view's camera is the chase one: in a building, and in an
	// area off the paths (a yard, a map with none); the path's camera
	// otherwise, in a square too (from higher up: areapitch, areadist)
	static bool chaseview()
	{
		return curview == VIEW_INTERIOR || (curview == VIEW_AREA && !onpath()) || (curview == VIEW_CHASE && moveprofile == 3);
	}

	// The camera of each mode, from its variables: how far it looks down,
	// from how far, how high over the player's eyes it looks, its field of
	// view; and for the interior, how high a storey is (0: not by storeys).
	// Each mode reads only its own (with moveprofile 3; the other games'
	// cameras, the cam* variables of profiles.cfg)
	struct viewset { float pitch, dist, height, fov, storey; };
	static viewset viewparams(int view)
	{
		viewset v = { campitch, camdist, camheight, camfov, 0 };
		if(view == VIEW_MAP) return { mappitch, clamp(mapdist * mapzoom, 32.0f, 16384.0f), mapheight, mapfov, 0 };
		if(moveprofile != 3 || camprofile != 1) return v;
		switch(view)
		{
			case VIEW_SIDE: v = { sidepitch, sidedist, sideheight, sidefov, 0 }; break;
			case VIEW_PATH: v = { pathpitch, pathdist, pathheight, pathfov, 0 }; break;
			case VIEW_AREA:
				if(onpath()) v = { areapitch, areadist, areaheight, areafov, 0 };
				else
				{
					v = { yardpitch, yarddist, yardheight, yardfov, 0 };
					if(zones.inrange(curzone))
					{
						if(zones[curzone].pitch) v.pitch = zones[curzone].pitch;
						if(zones[curzone].dist > 0) v.dist = zones[curzone].dist;
					}
					v.dist = clamp(v.dist * chasezoom, 32.0f, 4096.0f);
				}
				break;
			case VIEW_CHASE:
				v = { chasepitch, chasedist, chaseheight, chasefov, 0 };
				if(zones.inrange(curzone))
				{
					if(zones[curzone].pitch) v.pitch = zones[curzone].pitch;
					if(zones[curzone].dist > 0) v.dist = zones[curzone].dist;
				}
				v.dist = clamp(v.dist * chasezoom, 32.0f, 4096.0f);
				break;
			case VIEW_INTERIOR:
				v = { interiorpitch, interiordist, interiorheight, interiorfov, interiorstorey };
				// the building's own (the one the view is in: a moment
				// longer than the player, going out)
				if(zones.inrange(viewzone))
				{
					const movezone &z = zones[viewzone];
					if(z.storey > 0) v.storey = z.storey;
					if(z.pitch) v.pitch = z.pitch;
					if(z.dist > 0) v.dist = z.dist;
				}
				v.dist = clamp(v.dist * chasezoom, 32.0f, 4096.0f);
				break;
		}
		return v;
	}

	static bool inmapview() { return curview == VIEW_MAP && camprofile == 1; }

	// the area view in a square, on the paths: the path's camera, from higher up
	static bool squareview()
	{
		return moveprofile == 3 && camprofile == 1 && curview == VIEW_AREA && onpath();
	}

	static float angleto(float from, float to)
	{
		float diff = to - from;
		while(diff > 180) diff -= 360;
		while(diff < -180) diff += 360;
		return diff;
	}

	// the camera on its way from the old view's to the new one's
	static campose blendview(const campose &to)
	{
		if(blendmillis < 0 || blendtime <= 0 || lastmillis - blendmillis >= blendtime) { blendmillis = -1; return to; }
		float k = clamp(float(lastmillis - blendmillis) / blendtime, 0.0f, 1.0f);
		k = k * k * (3 - 2 * k);
		campose p;
		p.focus = vec(blendfrom.focus).lerp(to.focus, k);
		p.yaw = blendfrom.yaw + angleto(blendfrom.yaw, to.yaw) * k;
		p.pitch = blendfrom.pitch + (to.pitch - blendfrom.pitch) * k;
		p.dist = blendfrom.dist + (to.dist - blendfrom.dist) * k;
		p.fov = blendfrom.fov > 0 && to.fov > 0 ? blendfrom.fov + (to.fov - blendfrom.fov) * k : to.fov;
		return p;
	}

	// Whether what a ray from the point the camera looks at to the camera
	// hits, hit along it, only hides the player, rather than being where the
	// camera is: the lintel of a door the player goes through, the wall over
	// a gate, the stairs or the roof the player goes under. The camera isn't
	// pulled in for it (it would rush in and out again as the player goes
	// by, or before the view changes, going in): it keeps its distance, and
	// what hides the player is cut, or the camera rises over it, or the
	// player is out from under it in a moment. Pulled in only where the
	// camera itself would be in something, or touching it (passing over a
	// wall's top, a few units over it, it is let be). camoccluder: how far along the way from the
	// player such hits are let be (1: all of it; 0: whatever is hit pulls
	// the camera in, as it was)
	FVAR(camoccluder, 0, 1, 1);
	static bool occluder(const vec &from, const vec &dir, float len, float hit)
	{
		if(hit >= len * camoccluder - 1e-3f) return false;
		vec end = vec(dir).mul(len).add(from), back = vec(dir).neg();
		return raycube(end, back, len - hit, RAY_CLIPMAT|RAY_POLY) > 2;
	}

	bool recomputecamera(physent *&camera1, physent &tempcamera, bool &detachedcamera)
	{
		updateview(camera1);
		rpgent *d = game::player1;
		viewcut = modelcut = 0;
		viewcutfloor = -1e6f;
		viewcutbox = vec4(-1e9f, -1e9f, 1e9f, 1e9f);
		viewcutwall = viewcutspan = vec4(0, 0, 0, 0);
		viewcutsection = 0;
		modelcutover = false;
		viewfov = 0;
		shadowfocus = 0;
		followyawset = false;
		if(!active() || camprofile != 1 || !d) return false;
		// the building the view is in: one seen by storeys; a moment longer
		// going out (not into a yard: out of it, the view isn't its own)
		if(zones.inrange(curzone) && zoneview(curzone) == VIEW_INTERIOR) viewzone = curzone;
		else if(curview != VIEW_INTERIOR || zones.inrange(curzone)) viewzone = -1;
		// the mode's own camera
		viewset vs = viewparams(curview);
		viewfov = vs.fov; // narrow, from far away, flattens the view like a long lens

		float yawnow = camyaw;
		vec target = vec(d->o).add(vec(0, 0, vs.height));
		if(effectivemove() == 3)
		{
			if(curedge < 0 && curnode < 0) locate(vec2(d->o));
			float want = pathcamset ? pathcamyaw : camyaw;
			if(edges.inrange(curedge))
			{
				// from the side of the path, looking across it at its middle
				pathedge &e = edges[curedge];
				vec2 mid = e.point(pathat);
				want = edgecamyaw(e, pathat, camside);
				target = vec(mid.x, mid.y, d->o.z + vs.height);
			}
			// moved by hand (pathlook): it turns as it is turned, and nothing
			// pulls it meanwhile; let go of it, it settles on the side of the
			// path it is nearer to (one of the two the path has), unless
			// the path keeps it to one
			lookable = curview == VIEW_PATH || curview == VIEW_SIDE;
			bool held = lookable && lastmillis - lookmillis <= pathlookwait && lastmillis >= lookmillis;
			if(!lookable) lookturn = 0;
			if(lookturn && pathcamset)
			{
				pathcamyaw += lookturn;
				lookturn = 0;
				while(pathcamyaw > 180) pathcamyaw -= 360;
				while(pathcamyaw < -180) pathcamyaw += 360;
				// a street: in its own half (sidelookyaw)
				if(curview == VIEW_SIDE && edges.inrange(curedge))
				{
					float base = edgecamyaw(edges[curedge], pathat, camside), off = pathcamyaw - base;
					while(off > 180) off -= 360;
					while(off < -180) off += 360;
					pathcamyaw = base + clamp(off, -sidelookyaw, sidelookyaw);
				}
			}
			// while it is moved by hand, and as it settles, it is on the side
			// it is nearer to (and the stick, which goes as the screen shows
			// the path, with it)
			bool settling = lastmillis - lookmillis < pathlookwait + 4 * pathlookback && lastmillis >= lookmillis;
			if(lookable && curview != VIEW_SIDE && (held || settling) && edges.inrange(curedge) && !edges[curedge].side)
			{
				pathedge &e = edges[curedge];
				camside = yawgap(edgecamyaw(e, pathat, 1), pathcamyaw) <= yawgap(edgecamyaw(e, pathat, -1), pathcamyaw) ? 1 : -1;
			}
			static bool washeld = false;
			if(washeld && !held && curview != VIEW_SIDE && edges.inrange(curedge) && !edges[curedge].side)
			{
				pathedge &e = edges[curedge];
				camside = yawgap(edgecamyaw(e, pathat, 1), pathcamyaw) <= yawgap(edgecamyaw(e, pathat, -1), pathcamyaw) ? 1 : -1;
				want = edgecamyaw(e, pathat, camside);
			}
			washeld = held;
			// in a node it keeps looking the way it was, at the player
			if(!pathcamset || camsmooth <= 0) { pathcamyaw = want; pathcamset = true; }
			else if(!held)
			{
				float diff = want - pathcamyaw;
				while(diff > 180) diff -= 360;
				while(diff < -180) diff += 360;
				// back from where it was turned by hand, over pathlookback
				float rate = lastmillis - lookmillis < pathlookwait + 4 * pathlookback ? max(float(camsmooth) * 3, pathlookback) : float(camsmooth) * 3;
				pathcamyaw += diff * (1 - expf(-float(curtime) / rate));
			}
			// in a square, turned by hand round the player (areaturn, and
			// freecamround's buttons: 45 degrees over a moment)
			if(freeturn && curview == VIEW_AREA && onpath())
			{
				float step = freeturn;
				if(fabs(freeturn) > 30) step = freeturn * min(1.0f, float(curtime) / 120.0f);
				pathcamyaw -= step;
				while(pathcamyaw > 180) pathcamyaw -= 360;
				while(pathcamyaw < -180) pathcamyaw += 360;
				freeturn -= step;
				if(fabs(freeturn) < 0.01f) freeturn = 0;
			}
			yawnow = pathcamyaw;
		}
		// the chase camera, in a building or a yard (chaseview): it starts
		// where it means to be, round the player the way the camera was, and
		// the view's change of camera (blendview) brings the camera there.
		// Back on a path, the path's camera turns from the way it looked
		bool free = chaseview();
		if(free && !wasfree)
		{
			vec focus = vec(d->o).add(vec(0, 0, vs.height));
			vec2 off = camera1 ? vec2(camera1->o).sub(vec2(focus)) : vec2(0, 0);
			if(off.iszero()) off = vec2(sinf(yawnow * RAD), -cosf(yawnow * RAD));
			freepitch = vs.pitch;
			freeturn = freeup = 0;
			storeyset = false;
			float flat = vs.dist * cosf(freepitch * RAD);
			off.normalize().mul(flat);
			freepos = vec(focus.x + off.x, focus.y + off.y, focus.z + flat * tanf(-freepitch * RAD));
		}
		if(!free && wasfree && lastposeset) { pathcamyaw = yawnow = lastpose.yaw; pathcamset = true; }
		// from one chase view to another (a yard, a building): the new one's
		// slope, not what the last had or was turned to (the change of
		// camera brings it there)
		else if(free && wasfree && curview != lastview) { freepitch = vs.pitch; freeup = 0; }
		wasfree = free;
		if(!camset || camsmooth <= 0 || camfocus.dist(target) > max(vs.dist * 4, 256.0f))
		{
			camfocus = target;
			camset = true;
		}
		else
		{
			float t = 1 - expf(-float(curtime) / camsmooth);
			camfocus.add(vec(target).sub(camfocus).mul(t));
		}

		float pitchnow = vs.pitch, dist = vs.dist;
		// moved up or down by hand on a path or a street (pathlook); let go
		// of it, back to its slope
		if(effectivemove() == 3 && (lookable || squareview()))
		{
			// never lower than a little over the player (or than its own slope,
			// if that is lower): down by the ground, the player would be
			// hidden, and the camera rise over it again (arealift) or go in
			lookpitch = clamp(lookpitch, -85.0f - vs.pitch, max(vs.pitch, pathlooklow) - vs.pitch);
			if(lastmillis - lookmillis > pathlookwait || lastmillis < lookmillis)
				lookpitch -= lookpitch * (1 - expf(-float(curtime) / pathlookback));
			pitchnow += lookpitch;
		}
		else { lookpitch = 0; lookable = false; }
		// far away: spend the sun's shadow maps around the player
		// (in steps, so that the maps don't change size, and shadows shimmer,
		// as the camera goes up and down a little)
		if(dist >= 192) shadowfocus = ceilf(dist / 64) * 64;
		vec dir(yawnow * RAD, pitchnow * RAD);
		int place = effectivemove() == 3 ? placecut() : -1;
		bool cutting = (sidecut || place > 0) && place >= 0 && effectivemove() == 3;
		if(!cutting) cutamount = 0;
		vec side = vec(dir.y, -dir.x, 0);
		if(!side.iszero()) side.normalize();
		bool indoors = false;
		if(effectivemove() == 3 && roofed(d, side))
		{
			vec ahead = vec(dir.x, dir.y, 0);
			float keep = edges.inrange(curedge) ? edges[curedge].half() : nodes.inrange(curnode) ? nodes[curnode].radius : 0;
			vec cam = vec(camfocus).sub(vec(dir).mul(dist));
			bool low = d->o.z - d->eyeheight < cutfloor(d) - 2;
			indoors = !ahead.iszero() && walledin(d, side, ahead.normalize(), 2 * keep + camcutmargin + camcutwall, cam, low);
		}

		// on paths, where nothing is cut: up over a hill or a rock that hides
		// the player, rather than in close to it; quickly up, slowly down.
		// Not indoors where the view is cut: the cut shows the player there
		float wantlift = 0;
		int lift = curview == VIEW_SIDE ? sidelift : curview == VIEW_PATH ? pathlift : curview == VIEW_AREA && !free ? arealift : 0;
		// (nor while one view changes to another: out of a building's door,
		// its sides would seem a wall to rise over)
		if(effectivemove() == 3 && lift && cutamount <= 0 && dist > 0 && !(cutting && indoors) && !zones.inrange(curzone) && blendmillis < 0)
		{
			// only what stands in front of the strip (or the node): what is in
			// it (crates, steps) is where the player plays, and the player may
			// go behind it without the camera bobbing up and down
			vec2 mid = edges.inrange(curedge) ? edges[curedge].point(pathat) : nodes.inrange(curnode) ? nodes[curnode].o : vec2(d->o);
			float keep = edges.inrange(curedge) ? edges[curedge].half() : nodes.inrange(curnode) ? nodes[curnode].radius : 0;
			vec2 toward(-dir.x, -dir.y);
			if(!toward.iszero()) toward.normalize();
			float ahead = max(keep - vec2(d->o).sub(mid).dot(toward), 0.0f); // from the player to the strip's near edge
			vec head = vec(d->o).sub(vec(0, 0, 2)), waist = vec(d->o).sub(vec(0, 0, d->eyeheight / 2));
			// over hills and walls: no other models, trees however big (those
			// in front aren't drawn, and the camera would rise over a tree
			// by the path), only the ground's (mdlnocut)
			raymodelground = true;
			// whether the camera at a lift sees the point from, past the strip
			auto sees = [&](vec from, const vec &cam) -> bool
			{
				vec ray = vec(cam).sub(from);
				float flat = vec2(ray).dot(toward);
				if(flat <= ahead) return true;
				from.add(ray.mul(ahead / flat)); // where the ray leaves the strip
				return !between(from, cam, true);
			};
			// only over what is wide, as a hill or a wall: not a column or a
			// post, which hide the player a moment as the player goes by, and
			// beside which the camera sees along the path. Once up, it comes
			// down for what is narrow only when it has been so a while: the
			// edge of a hill, going by, would seem narrow and wide by turns,
			// and the camera go up and down again and again
			vec cam0 = vec(camfocus).sub(vec(yawnow * RAD, pitchnow * RAD).mul(dist));
			bool narrow = false;
			for(int s = -1; s <= 1 && !narrow; s += 2)
				if(sees(vec(waist).add(vec(side).mul(s * camliftwide)), cam0)) narrow = true;
			if(!narrow) liftnarrowmillis = -1;
			else if(liftnow >= 1)
			{
				if(liftnarrowmillis < 0 || lastmillis < liftnarrowmillis) liftnarrowmillis = lastmillis;
				if(lastmillis - liftnarrowmillis < camliftnarrow) narrow = false;
			}
			if(!narrow) for(float lift = 0; lift <= camliftmax; lift += 5)
			{
				vec cam = vec(camfocus).sub(vec(yawnow * RAD, (pitchnow - lift) * RAD).mul(dist));
				wantlift = lift;
				if(sees(head, cam) || sees(waist, cam)) break;
			}
			raymodelground = false;
		}
		// and what it wanted lately, a moment longer: over a hill's uneven
		// top, the player hidden and seen by turns, it doesn't bob
		if(wantlift >= liftheld || lastmillis - liftheldmillis > 800 || lastmillis < liftheldmillis)
		{
			liftheld = wantlift;
			liftheldmillis = lastmillis;
		}
		else wantlift = liftheld;
		float liftrate = camsmooth > 0 ? 1 - expf(-float(curtime) / (camsmooth * (wantlift > liftnow ? 2 : 8))) : 1;
		liftnow += (wantlift - liftnow) * liftrate;
		if(liftnow > 0.05f) dir = vec(yawnow * RAD, (pitchnow - liftnow) * RAD);

		// where the strip along the path (or the node) begins on the camera's
		// side, a little in front of it, measured level: the cut is upright
		float stripcut = 0;
		// the near edge of the strip, fixed in the world: an upright plane
		// along the path there (or facing the camera, in a node), its normal
		// away from the camera, and the stretch along it the camera sees
		vec2 stripnormal(0, 0), stripalong(0, 0);
		float stripedge = 0, stripat = 0, stripspan = 0;
		if(effectivemove() == 3)
		{
			vec cam = vec(camfocus).sub(vec(dir).mul(dist));
			vec2 mid = edges.inrange(curedge) ? edges[curedge].point(pathat) : nodes.inrange(curnode) ? nodes[curnode].o : vec2(d->o);
			float keep = edges.inrange(curedge) ? edges[curedge].half() : nodes.inrange(curnode) ? nodes[curnode].radius : 0;
			vec2 ahead(dir.x, dir.y);
			if(!ahead.iszero()) ahead.normalize();
			stripcut = max(vec2(mid).sub(vec2(cam)).dot(ahead) - keep - camcutmargin, 0.0f);
			if(edges.inrange(curedge))
			{
				vec2 along = edges[curedge].dir(pathat), across(-along.y, along.x);
				stripnormal = across.dot(ahead) < 0 ? across.neg() : across;
				stripalong = along;
			}
			else
			{
				stripnormal = ahead;
				stripalong = vec2(-ahead.y, ahead.x);
			}
			stripedge = stripnormal.dot(mid) - keep - camcutmargin;
			stripat = stripalong.dot(vec2(d->o));
			stripspan = 0.6f * dist + 160;
			// trees and rocks in front of it are never drawn; and while the
			// camera is high, as in a square, where the player can be anywhere,
			// those that stand across the line from the camera to the player
			modelcut = stripcut;
			if(curview == VIEW_AREA && !free)
			{
				modelcutover = true;
				modelcutpos = vec(d->o).sub(vec(0, 0, d->eyeheight / 2));
			}
		}

		// in a building (its zone), from its door on: its own cut, level, by
		// storeys (below), not this one. Outside, a building hiding the
		// player isn't cut either: upright, it would take half of it away,
		// anyhow, and leave the player hidden by the rest
		// (Only in a street seen from the side: the side mode's own; in the
		// other modes nothing is cut upright)
		if(cutting && (zones.inrange(curzone) || curview != VIEW_SIDE)) { cutting = false; cutamount = 0; }
		if(cutting)
		{
			// a cut through everything nearer than the strip along the path, or
			// than the near side of a node: walls and rocks in front go, and the
			// camera stays where it is. Always with sidecut 2, or where the path
			// says so; with sidecut 1, only indoors (under a roof) while walls
			// hide the player (the world's cubes: the ground's mesh and trees
			// don't count), and a little longer, so that it doesn't flicker
			vec cam = vec(camfocus).sub(vec(dir).mul(dist));
			bool want = sidecut >= 2 || place > 0;
			if(!want)
			{
				vec feet = vec(d->o).sub(vec(0, 0, d->eyeheight - 4));
				if(indoors && (between(cam, d->o) || between(cam, feet)) && !zonebetween(cam, d->o)) cutseen = lastmillis;
				want = cutseen && lastmillis - cutseen < 500;
			}
			// it comes in from the camera, and goes back to it
			float step = camcuttime > 0 ? float(curtime) / camcuttime : 1;
			cutamount = want ? min(cutamount + step, 1.0f) : max(cutamount - step, 0.0f);
			float k = cutamount * cutamount * (3 - 2 * cutamount);
			// fixed to the street, not to the camera: the near edge of its
			// strip, in the stretch of it the camera sees, coming in from
			// where the camera is (step 2 of the view's modes)
			if(k > 0 && !stripnormal.iszero())
			{
				float from = stripnormal.dot(vec2(cam));
				viewcut = 1e5f;
				viewcutwall = vec4(stripnormal.x, stripnormal.y, from + (stripedge - from) * k, 1);
				viewcutspan = vec4(stripalong.x, stripalong.y, stripat - stripspan, stripat + stripspan);
			}
			// the ground in front stays: what is lower than the floor
			// under the player isn't cut (camcutfloor); cutfloor() says
			// which floor that is
			// (down in water, or a pit, below that floor: the ground in front
			// stays only up to it, not camcutfloor above it, where the
			// bottom of a wall in front would hide the player in it)
			if(camcutfloor && viewcut > 0)
			{
				float floor = cutfloor(d), feet = d->o.z - d->eyeheight;
				viewcutfloor = floor + (feet < floor - 2 ? 1.0f : float(camcutfloor));
			}
		}

		if(!cutting && camcollide && dist > 0)
		{
			// a thin cone of rays rather than one, so that a slope passing
			// beside the camera doesn't cut through the view
			vec back = vec(dir).neg(), right, up;
			right.cross(dir, vec(0, 0, 1));
			if(right.iszero()) right = vec(1, 0, 0);
			right.normalize();
			up.cross(right, dir).normalize();
			float limit = dist;
			// on paths and streets, trees don't pull it in: those between it
			// and the player aren't drawn, and one behind it, where the camera
			// would be in its branches, is a moment's leaves as it goes by,
			// not a reason to rush in to the player and out again. Only the
			// ground's models (mdlnocut) count, as when it rises over a hill
			bool groundonly = curview == VIEW_PATH || curview == VIEW_SIDE;
			if(groundonly) raymodelground = true;
			loopi(5)
			{
				vec to = vec(back).mul(dist);
				if(i) to.add(vec(i < 3 ? right : up).mul(i&1 ? camradius : -camradius));
				float len = to.magnitude();
				if(len <= 0) continue;
				float hit = raycube(camfocus, to.div(len), len, RAY_CLIPMAT|RAY_POLY);
				if(hit < len && !occluder(camfocus, to, len, hit)) limit = min(limit, dist*hit/len);
			}
			if(groundonly) raymodelground = false;
			dist = clamp(limit - 2, 0.0f, dist);
		}

		vec campos = vec(camfocus).sub(vec(dir).mul(dist));
		float camyawnow = yawnow, campitchnow = pitchnow - (liftnow > 0.05f ? liftnow : 0);
		vec lookat = camfocus;
		if(free)
		{
			// the chase camera, on a leash: it stays where it is until the
			// player goes too far from it, or too near, and then it is
			// pulled after the player, or pushed back; and it always turns
			// to look at the player. As the player goes across, it is
			// dragged round behind. The mouse and the right stick move it
			// round the player and up and down; the wheel and the triggers
			// bring it nearer or further
			if(freezoom) chasezoom = clamp(chasezoom * powf(2.0f, freezoom * float(curtime) / freecamzoomtime), 0.2f, 5.0f);
			vec focus = vec(d->o).add(vec(0, 0, vs.height));
			lookat = focus;
			vec2 off = vec2(freepos).sub(vec2(focus));
			if(off.iszero()) off = vec2(0, -1);
			// by storeys, the camera keeps the way round it was, as over a
			// plan: it isn't dragged round behind the player
			static vec2 storeyoff(0, -1);
			if(vs.storey > 0)
			{
				if(!storeyset) { storeyoff = vec2(off).normalize(); storeyset = true; }
				off = vec2(storeyoff).mul(off.magnitude());
			}
			else storeyset = false;
			if(freeturn)
			{
				// round the player: by the mouse at once, by a button's 45 degrees over a moment
				float step = freeturn;
				if(fabs(freeturn) >= 45 - 1e-3f || fabs(freeturn) > 30) step = freeturn * min(1.0f, float(curtime) / 120.0f);
				off.rotate_around_z(-step * RAD);
				if(vs.storey > 0) storeyoff = vec2(off).normalize();
				freeturn -= step;
				if(fabs(freeturn) < 0.01f) freeturn = 0;
			}
			// by storeys, a moment after the player lets go of it, the
			// camera goes back slowly to its slope
			if(vs.storey > 0 && lastmillis - freepitchmillis > 700)
				freepitch += (vs.pitch - freepitch) * (1 - expf(-float(curtime) / 900.0f));
			// the chase view: a moment after it is let go, back to its slope,
			// and round behind the player, the way it faces
			if(curview == VIEW_CHASE)
			{
				float back = 1 - expf(-float(curtime) / chaseback);
				if(lastmillis - freepitchmillis > chasewait) freepitch += (vs.pitch - freepitch) * back;
				if(!freeturn && lastmillis - freeturnmillis > chasewait)
				{
					float now = atan2f(off.y, off.x) / RAD, want = atan2f(-cosf(d->yaw * RAD), sinf(d->yaw * RAD)) / RAD;
					off.rotate_around_z(angleto(now, want) * back * RAD);
				}
			}
			float tilt = max(freepitch - freeup, -80.0f);
			float flat = off.magnitude(), want = vs.dist * cosf(tilt * RAD);
			// by storeys, no slack: the plan stays put round the player,
			// rather than the camera coming nearer and going further
			float slack = vs.storey > 0 ? 0.0f : freecamslack;
			float lo = want * (1 - slack), hi = want * (1 + slack);
			float to = flat < lo ? lo : (flat > hi ? hi : flat);
			float pull = 1 - expf(-float(curtime) / freecampull);
			flat += (to - flat) * pull;
			off.normalize().mul(flat);
			// a wall behind it, or something between it and the player: up,
			// slowly, looking down over the player; down again, more slowly,
			// when the way is clear lower down
			vec waist = vec(d->o).sub(vec(0, 0, d->eyeheight / 2));
			auto clear = [&](float t, float f) -> bool
			{
				vec at = vec(focus.x + off.x / max(off.magnitude(), 1e-3f) * f, focus.y + off.y / max(off.magnitude(), 1e-3f) * f, focus.z + f * tanf(-t * RAD));
				vec ray = vec(at).sub(focus);
				float len = ray.magnitude();
				return len <= 0 || (raycube(focus, vec(ray).div(len), len, RAY_CLIPMAT|RAY_POLY) >= len && !between(at, waist));
			};
			float wantup = freeup;
			bool storeycut = vs.storey > 0;
			if(storeycut) wantup = 0; // by storeys, what hides the player is cut away: nothing to look over
			else if(!clear(tilt, flat)) wantup = min(freeup + 15, 60.0f);
			else if(freeup > 0 && clear(max(freepitch - max(freeup - 10, 0.0f), -80.0f), flat)) wantup = max(freeup - 10, 0.0f);
			freeup += (wantup - freeup) * (1 - expf(-float(curtime) / (wantup > freeup ? 300.0f : 1200.0f)));
			tilt = max(freepitch - freeup, -80.0f);
			float h = flat * tanf(-tilt * RAD);
			freepos = vec(focus.x + off.x, focus.y + off.y, focus.z + h);
			// it can't go through walls: against one, it stays in front of
			// it, and slides along it as it is pulled
			vec show = freepos, ray = vec(freepos).sub(focus);
			float len = ray.magnitude();
			// (by storeys nothing stops it while it is over the cut: what is
			// between it and the player is cut away, and the walls the cut
			// leaves are lower than the camera, which looks over them. Lower
			// down, the slope turned up by hand, it would go into the walls,
			// or under the floor: there they stop it, as elsewhere; from the
			// player to it, under the cut, all that is there is drawn)
			// The cut's height as it is drawn: none where nothing is cut
			// (out of doors), all of the walls there
			// (going in under a roof, where it will be once it has come
			// down: the camera doesn't rush in under the roof meanwhile)
			float cutz = 1e9f;
			// the first moment in by storeys (through a door, from a square
			// or a path): where the cut will be, and that it is there, now,
			// not a frame later. Else, meanwhile, the walls and the roof
			// stop the camera on its way down to the player, and it goes
			// in to the player's side, and out again
			if(storeycut && storeyz < -1e5f)
			{
				storeyz = cutfloor(d, 24, 2) + vs.storey;
				if(raycube(d->o, vec(0, 0, 1), camcutroof, 0) < camcutroof) storeyseen = lastmillis;
			}
			bool goingin = storeyseen && lastmillis - storeyseen < 400;
			if(storeycut && storeyz > -1e5f && (storeyopen < 1 || goingin))
			{
				float k = goingin ? 0.0f : storeyopen * storeyopen * (3 - 2 * storeyopen);
				cutz = storeyz + k * interiorstoreyopen;
			}
			if(len > 0 && (!storeycut || freepos.z < cutz + 8))
			{
				// a thin cone of rays, not one: the view's near edge, beside
				// the camera, mustn't go into a wall it passes close to
				vec fwd = vec(ray).div(len), right, up;
				right.cross(fwd, vec(0, 0, 1));
				if(right.iszero()) right = vec(1, 0, 0);
				right.normalize();
				up.cross(right, fwd).normalize();
				float limit = len, edge = max(camradius, 6.0f);
				loopi(5)
				{
					vec to = vec(ray);
					if(i) to.add(vec(i < 3 ? right : up).mul(i&1 ? edge : -edge));
					float l = to.magnitude();
					if(l <= 0) continue;
					float hit = raycube(focus, to.div(l), l, RAY_CLIPMAT|RAY_POLY);
					if(hit < l && !occluder(focus, to, l, hit)) limit = min(limit, len * hit / l);
				}
				if(limit < len) show = freepos = vec(focus).add(vec(fwd).mul(max(limit - camradius, 4.0f)));
			}
			// looking at the player
			float fyaw, fpitch;
			vectoyawpitch(vec(focus).sub(show), fyaw, fpitch);
			campos = show;
			camyawnow = fyaw;
			campitchnow = fpitch;
			shadowfocus = len >= 192 ? ceilf(len / 64) * 64 : 0;
		}

		// the map's view: high over the player, its way round as it was
		// (mapyaw), turned only by hand; nothing cut, nothing raised
		if(curview == VIEW_MAP)
		{
			if(freeturn)
			{
				float step = freeturn;
				if(fabs(freeturn) > 30) step = freeturn * min(1.0f, float(curtime) / 120.0f);
				mapyaw -= step;
				while(mapyaw > 180) mapyaw -= 360;
				while(mapyaw < -180) mapyaw += 360;
				freeturn -= step;
				if(fabs(freeturn) < 0.01f) freeturn = 0;
			}
			if(freezoom) mapzoom = clamp(mapzoom * powf(2.0f, freezoom * float(curtime) / freecamzoomtime), 0.2f, 5.0f);
			static vec mapfocus(0, 0, 0);
			vec want = vec(d->o).add(vec(0, 0, vs.height));
			if(viewcam != 2 || mapsmooth <= 0 || mapfocus.dist(want) > vs.dist) mapfocus = want;
			else mapfocus.add(vec(want).sub(mapfocus).mul(1 - expf(-float(curtime) / mapsmooth)));
			lookat = mapfocus;
			camyawnow = mapyaw;
			campitchnow = vs.pitch;
			campos = vec(mapfocus).sub(vec(mapyaw * RAD, vs.pitch * RAD).mul(vs.dist));
			viewcut = modelcut = 0;
			modelcutover = false;
			viewcutwall = viewcutspan = vec4(0, 0, 0, 0);
			viewcutfloor = -1e6f;
			shadowfocus = 0;
		}

		// from the old view's camera to this one's (blendview), when the
		// view changes, or its camera does (into a yard, from a square)
		{
			vec look(camyawnow * RAD, campitchnow * RAD);
			campose want;
			want.dist = max(vec(lookat).sub(campos).dot(look), 0.0f);
			want.focus = vec(campos).add(vec(look).mul(want.dist));
			want.yaw = camyawnow;
			want.pitch = campitchnow;
			want.fov = viewfov;
			int cam = curview == VIEW_MAP ? 2 : free ? 1 : 0;
			if(lastposeset && (curview != lastview || cam != viewcam))
			{
				// (not from the other end of the map: put there, it goes there)
				if(lastpose.focus.dist(want.focus) < 1024 || curview == VIEW_MAP || lastview == VIEW_MAP)
				{
					blendfrom = lastpose;
					blendmillis = lastmillis;
					blendtime = forcedblend >= 0 ? forcedblend : viewblendtime;
					forcedblend = -1;
				}
				else blendmillis = -1;
			}
			lastview = curview;
			viewcam = cam;
			campose now = blendview(want);
			campos = now.pos();
			camyawnow = now.yaw;
			campitchnow = now.pitch;
			viewfov = now.fov;
			lastpose = now;
			lastposeset = true;
			// the keys go as the camera looks, off the paths (premove)
			freeyaw = camyawnow;
		}
		// by storeys: all of the view higher than the storey over the
		// player's floor is cut away (viewcut everywhere); the cut follows
		// the player up and down the stairs, a moment after
		if(vs.storey > 0 && curview == VIEW_INTERIOR)
		{
			// only indoors, under a roof, as on the paths: outdoors (the
			// courtyard, the walk on the walls) nothing is cut. The cut comes
			// down from above going in, and goes up going out
			// and where walls hide the player from the camera, as on the paths
			bool hidden = false;
			{
				vec feet = vec(d->o).sub(vec(0, 0, d->eyeheight - 4)), ray = vec(feet).sub(campos);
				float len = ray.magnitude();
				hidden = len > 0 && raycube(campos, ray.div(len), len, 0) < len - 2;
			}
			if(hidden || raycube(d->o, vec(0, 0, 1), camcutroof, 0) < camcutroof) storeyseen = lastmillis;
			bool inside = storeyseen && lastmillis - storeyseen < 400;
			float step = interiorstoreytime > 0 ? float(curtime) / (interiorstoreytime * 2) : 1;
			storeyopen = inside ? max(storeyopen - step, 0.0f) : min(storeyopen + step, 1.0f);
			// the floor of the storey, or of the stairs as the player goes
			// up and down them (their steps are floors too: the cut goes up
			// and down with the player; a crate isn't one)
			// (only what is right under the player: a step a little further
			// on, or the foot of the stairs, isn't the floor yet, or the cut
			// would go up and down by the stairs as the player goes by)
			float want = cutfloor(d, 24, 2) + vs.storey;
			if(storeyz < -1e5f || fabs(want - storeyz) > 512) storeyz = want;
			else storeyz += (want - storeyz) * (1 - expf(-float(curtime) / interiorstoreytime));
			// the camera turned down by hand under the cut: it is inside the
			// storey, with nothing over the player to take away; the cut goes
			// up out of the way as it goes down (all of it once it is
			// interiorcamunder under it), and comes down again as it rises
			float under = 0;
			if(interiorcamunder > 0)
			{
				under = clamp((storeyz + 4 - campos.z) / interiorcamunder, 0.0f, 1.0f);
				under = under * under * (3 - 2 * under);
			}
			float open = max(storeyopen, under);
			if(open < 1)
			{
				float k = open * open * (3 - 2 * open);
				viewcut = 1e5f;
				// in a building in a street or in the world (a movezone): no
				// further than its far side, from the camera, level. What is
				// beyond it, a hill, the trees, isn't cut (it would show
				// black where it is cut open); what is between the camera
				// and it is, as it would hide it
				if(zones.inrange(viewzone))
				{
					const movezone &z = zones[viewzone];
					vec2 ahead(-sinf(camyawnow * RAD), cosf(camyawnow * RAD)); // as vec(yaw, 0)
					float far = 0;
					loopj(4)
					{
						vec2 c(j&1 ? z.hi.x : z.lo.x, j&2 ? z.hi.y : z.lo.y);
						far = max(far, vec2(c).sub(vec2(campos)).dot(ahead));
					}
					viewcut = max(far + 16, 1.0f);
					// and only the building: not what stands between it and
					// the camera, or by it (another house, a hill: cut, they
					// would show black)
					// (and what hangs on its walls outside: the windows'
					// frames, which would hang in the air over the cut)
					viewcutbox = vec4(z.lo.x - 12, z.lo.y - 12, z.hi.x + 12, z.hi.y + 12);
				}
				viewcutfloor = storeyz + k * interiorstoreyopen;
				viewcutsection = 1;
			}
		}
		else { storeyz = -1e6f; storeyopen = 1; storeyseen = 0; }

		if(camtrace) conoutf("camtrace %s %d p %.0f %.0f %.0f cam %.0f %.0f %.0f yaw %.0f pitch %.0f zone %d node %d edge %d next %s blend %d cut %.0f wall %.2f %.2f %.0f %.0f span %.0f %.0f", viewmode, lastmillis, d->o.x, d->o.y, d->o.z, campos.x, campos.y, campos.z, camyawnow, campitchnow, curzone, curnode, curedge, viewnext, blendmillis >= 0 ? lastmillis - blendmillis : -1, viewcut, viewcutwall.x, viewcutwall.y, viewcutwall.z, viewcutwall.w, viewcutspan.z, viewcutspan.w);
		tempcamera = *d;
		tempcamera.reset();
		tempcamera.type = ENT_CAMERA;
		tempcamera.o = campos;
		tempcamera.yaw = camyawnow;
		followyaw = camyawnow;
		followyawset = true;
		tempcamera.pitch = campitchnow;
		tempcamera.roll = 0;

		camera1 = &tempcamera;
		detachedcamera = true;
		// inside a wall or the ground for a moment (pulled through one): the
		// view shows nothing then, rather than the world from inside out
		{
			vec look = vec(d->o).sub(campos);
			float l = look.magnitude();
			// (not where the view is cut: in front of the cut on a path, or
			// over it by storeys, the wall it is in isn't drawn)
			bool cutaway = viewcut > 0 && (viewcutsection ? campos.z > viewcutfloor : true);
			caminside = !cutaway && l > 1 && raycube(campos, look.div(l), 1, RAY_CLIPMAT) <= 0;
		}
		return true;
	}

	// Turn the key state into movement for the current profile. Runs before
	// the player is moved; the engine's key commands rebuild move and strafe
	// from k_up/k_down/k_left/k_right on every press and release, so
	// overwriting them here does not confuse the input handling.
	// movekeys FWD SIDE: the player's movement keys held, as by a script or
	// a test (tools/test_view.py) rather than the keyboard: FWD 1 up, -1
	// down, SIDE 1 right, -1 left, 0 none. movekeys 0 0 lets go
	// how far the player means to go: 1 the keys, or the gamepad's left
	// stick as far as it is tilted (0 to 1): walking or running (tiltspeed;
	// r_movetilt reads it)
	static float movetilt = 0;
	ICOMMAND(r_movetilt, "", (), floatret(movetilt));

	// How fast the player goes by how far the stick is tilted (movetilt), its
	// full speed being maxspeed (the keys: full speed). A little, walking:
	// from half walkspeed up to walkspeed, the stick to stickwalk; further,
	// from a jog (jogspeed) to full speed, a run. In between no one goes: the
	// animations have nothing for it (a walk in fast motion, or a jog in slow
	// motion), as people walk fast rather than jog slowly.
	FVARP(stickwalk, 0.1f, 0.6f, 0.95f);
	FVARP(walkspeed, 1, 15, 1000);
	FVARP(jogspeed, 1, 28, 1000);
	float tiltspeed(float maxspeed)
	{
		if(movetilt <= 0 || movetilt >= 1) return maxspeed;
		if(movetilt < stickwalk) return min(maxspeed, walkspeed * (0.5f + 0.5f * movetilt / stickwalk));
		float jog = min(jogspeed, maxspeed);
		return jog + (maxspeed - jog) * (movetilt - stickwalk) / (1 - stickwalk);
	}

	// movedir DX DY: the player goes that way in the world, whatever the
	// keys and the view say (a script walking the player somewhere, a test);
	// movedir 0 0 lets go
	static vec2 movedirection(0, 0);
	ICOMMAND(movedir, "ff", (float *dx, float *dy), movedirection = vec2(*dx, *dy));

	ICOMMAND(movekeys, "ii", (int *fwd, int *side),
	{
		rpgent *d = game::player1;
		if(!d) return;
		d->k_up = *fwd > 0;
		d->k_down = *fwd < 0;
		d->k_right = *side > 0;
		d->k_left = *side < 0;
		d->move = clamp(*fwd, -1, 1);
		d->strafe = -clamp(*side, -1, 1);
	});

	void premove(rpgent *d)
	{
		if(d != game::player1 || !active() || d->state == CS_DEAD) return;

		if(d->physstate >= PHYS_SLOPE || d->inwater) jumpsused = 0;
		else if(d->jumping && jumpsused < airjumps)
		{
			// in the air, jumping is only set by a fresh key press: the engine
			// clears it on every jump it makes and on release
			d->jumping = false;
			d->vel.z = max(d->vel.z, d->jumpvel * (::jumpvel / 200.0f));
			d->falling = vec(0, 0, 0);
			jumpsused++;
			game::physicstrigger(d, true, 1, 0);
		}

		int profile = effectivemove();
		if(!profile) return;

		int fwd = profile == 2 ? 0 : int(d->k_up) - int(d->k_down),
		    side = int(d->k_right) - int(d->k_left);
		// The gamepad's left stick, analog: any way, not only the eight of
		// the keys, and how far it is tilted (movetilt: walking or running,
		// tiltspeed). The
		// eight ways are still what fwd and side say, so that a way held
		// keeps the player going on while the camera swings round
		float stickx = 0, sticky = 0;
		bool stick = gamepadleft(stickx, sticky);
		if(stick)
		{
			float a = atan2f(sticky, stickx) / (M_PI / 4);
			int oct = int(floorf(a + 0.5f)) & 7;
			static const int ofwd[8] = { 0, 1, 1, 1, 0, -1, -1, -1 }, oside[8] = { 1, 1, 0, -1, -1, -1, 0, 1 };
			fwd = profile == 2 ? 0 : ofwd[oct];
			side = oside[oct];
			if(profile == 2) sticky = 0;
			movetilt = min(sqrtf(stickx*stickx + sticky*sticky), 1.0f);
		}
		else movetilt = fwd || side ? 1 : 0;

		vec forward(camyaw * RAD, 0.0f), right(-forward.y, forward.x, 0); // what strafing right does at this yaw
		if(infree() || inmapview())
		{
			// as the chase camera (or the map's view) looks when the keys were pressed: while
			// they are held, the player goes on the same way as the camera
			// swings round behind it
			if(fwd != freefwd || side != freeside || freeturn) { freemoveyaw = freeyaw; freefwd = fwd; freeside = side; }
			forward = vec(freemoveyaw * RAD, 0.0f);
			right = vec(-forward.y, forward.x, 0);
		}
		else if(profile == 3)
		{
			if(curedge < 0 && curnode < 0) locate(vec2(d->o));
			if(edges.inrange(curedge))
			{
				// right goes along the path as the screen shows it, up away
				// from the camera; while a way is held, as it was when it was
				// pressed (the camera turned by hand to the other side
				// meanwhile, the player goes on the same way)
				static int moveside = 1, moveedge = -1, movefwd = 0, movestrafe = 0;
				if(fwd != movefwd || side != movestrafe || curedge != moveedge || (!fwd && !side)) { moveside = camside; moveedge = curedge; movefwd = fwd; movestrafe = side; }
				vec2 t = edges[curedge].dir(pathat).mul(moveside);
				right = vec(t.x, t.y, 0);
				forward = vec(t.y, -t.x, 0);
			}
			else
			{
				// in a node, as on screen: as the camera looked when the keys
				// were pressed, while they are held (turned by hand meanwhile,
				// the player goes on the same way)
				if(fwd != freefwd || side != freeside) { freemoveyaw = pathcamyaw; freefwd = fwd; freeside = side; }
				forward = vec(freemoveyaw * RAD, 0.0f);
				right = vec(-forward.y, forward.x, 0);
			}
		}
		vec want = stick ? vec(forward).mul(sticky).add(vec(right).mul(stickx)) : vec(forward).mul(fwd).add(vec(right).mul(side));
		if(!movedirection.iszero()) want = vec(movedirection.x, movedirection.y, 0);

		if(want.iszero())
		{
			d->move = d->strafe = 0;
			return;
		}

		float yaw, pitch;
		vectoyawpitch(want, yaw, pitch);
		d->yaw = yaw;
		d->pitch = 0;
		d->move = 1;
		d->strafe = 0;
	}

	bool usenearby()
	{
		return hovermode == 1 || (hovermode == 2 && camprofile == 1 && !editmode);
	}

	// The closest thing the player can reach that is in front of it, or that
	// it is touching from any side. Platforms are left out: the player stands
	// on them all the time.
	rpgent *nearby(rpgent *d)
	{
		if(!game::curmap || d->state == CS_DEAD) return NULL;

		vec facing(d->yaw * RAD, 0.0f);
		float dbottom = d->o.z - d->eyeheight, dtop = d->o.z + d->aboveeye;
		rpgent *best = NULL;
		float bestscore = 1e16f;

		loopv(game::curmap->objs)
		{
			rpgent *o = game::curmap->objs[i];
			if(o == d || o->type() == ENT_PLATFORM) continue;

			vec delta = vec(o->o).sub(d->o);
			delta.z = 0;
			float hdist = delta.magnitude(),
			      gap = hdist - o->radius - d->radius,
			      obottom = o->o.z - o->eyeheight, otop = o->o.z + o->aboveeye,
			      vgap = max(0.0f, max(obottom - dtop, dbottom - otop));
			if(gap > hoverreach || vgap > hoverreach) continue;

			float front = hdist > 1e-3f ? delta.dot(facing) / hdist : 1;
			if(front < 0 && gap > 0) continue; // behind the player and not touching it

			vec hit, mid(o->o.x, o->o.y, (obottom + otop) / 2);
			if(!raycubelos(d->o, mid, hit)) continue;

			// closer is better, and straight ahead beats off to the side
			float score = max(gap, 0.0f) + vgap + (1 - front) * hoverreach;
			if(score < bestscore)
			{
				best = o;
				bestscore = score;
			}
		}
		return best;
	}

	static bool marked = false;

	void markhover(rpgent *h)
	{
		marked = h && !editmode && !camera::cutscene && hovermarker && (hovermarker == 2 || usenearby());
		if(!marked) return;

		// (obstacles, triggers and platforms have no name: only the prompt)
		const char *given = h->getname();
		if(!given) given = "";
		string name;
		if(h->type() == ENT_ITEM && ((rpgitem *) h)->quantity > 1)
			formatstring(name, "%s (%d)", given, ((rpgitem *) h)->quantity);
		else
			copystring(name, given);

		vec top(h->o.x, h->o.y, h->o.z + h->aboveeye + 3);
		// grow with the distance so that it reads the same from a far camera
		float size = clamp(camera1->o.dist(top) / 30, 1.5f, 10.0f);
		// and under it what E does with it (not while it is being talked to:
		// E answers then)
		if(!rpggui::chattingwith(h))
		{
			const char *verb = h->type() == ENT_CHAR ? "Talk" : h->type() == ENT_ITEM ? "Take" : h->type() == ENT_CONTAINER ? "Open" : "Use";
			// the button of the action (config/rpg/gamepad.cfg)
			const char *key = getalias("label_interact");
			defformatstring(prompt, "[%s] %s", key && *key ? key : "B", verb);
			particle_textcopy(top, prompt, PART_TEXT, 1, 0xC8D0D8, size * 0.7f);
			top.z += size * 0.75f;
		}
		if(name[0]) particle_textcopy(top, name, PART_TEXT, 1, 0xFFE080, size);
	}

	// 1 when the thing the player would use is named above it, so the HUD
	// need not name it again
	ICOMMAND(hovermarked, "", (), intret(marked ? 1 : 0));

	// Move the player back by push, raised as a step if that runs into a
	// slope, unless it would put it inside something.
	static void pushback(rpgent *d, const vec &push)
	{
		if(push.iszero()) return;
		vec o = d->o, newpos = d->newpos;
		static const float lifts[] = { 0, 1, 2, 4, 8, 12, 16 };
		bool moved = false;
		loopi(sizeof(lifts)/sizeof(lifts[0]))
		{
			vec step = vec(push).add(vec(0, 0, lifts[i]));
			d->o = vec(o).add(step);
			d->newpos = vec(newpos).add(step);
			if(!collide(d)) { moved = true; break; }
		}
		if(!moved)
		{
			d->o = o;
			d->newpos = newpos;
		}
		vec dir = vec(push).normalize();
		float out = -dir.dot(d->vel);
		if(out > 0) d->vel.add(vec(dir).mul(out));
	}

	// Keep the player within a node or the strip along a path, going from one
	// to the other where they meet.
	static void keeponpath(rpgent *d)
	{
		vec2 p(d->o);
		if(curedge < 0 && curnode < 0) locate(p);
		if(nodes.inrange(curnode))
		{
			const pathnode &n = nodes[curnode];
			float dist = p.dist(n.o);
			if(dist <= n.radius) return;
			// out of the node: onto one of its paths, if it is on one, or
			// onto one it is by (a building's doorstep by a path)
			loopk(2) loopv(edges) if((edges[i].from == n.id || edges[i].to == n.id) == !k)
			{
				float across, at = edges[i].project(p, -1, across);
				if(across <= edges[i].half()) { enteredge(i, at); return; }
			}
			// out of it into a place off the paths, through its door (a
			// building by a square)
			vec feet = vec(d->o).sub(vec(0, 0, d->eyeheight));
			loopv(zones) if(zones[i].inside(feet, 0)) return;
			vec2 back = vec2(n.o).sub(p).mul((dist - n.radius) / dist);
			pushback(d, vec(back.x, back.y, 0));
			return;
		}
		if(!edges.inrange(curedge)) return;

		pathedge &e = edges[curedge];
		float dist;
		pathat = e.project(p, pathat, dist);
		// into the node at either end
		loopk(2)
		{
			int n = findnode(k ? e.to : e.from);
			if(n >= 0 && p.dist(nodes[n].o) < nodes[n].radius - 4)
			{
				curnode = n;
				curedge = -1;
				return;
			}
		}

		vec2 mid = e.point(pathat), t = e.dir(pathat), n(-t.y, t.x);
		vec2 off = vec2(p).sub(mid);
		float across = off.dot(n), along = off.dot(t), half = e.half();
		vec push(0, 0, 0);
		if(fabs(across) > half) push.add(vec(n.x, n.y, 0).mul((fabs(across) - half) * (across > 0 ? -1 : 1)));
		// past either end: only the part beyond it
		if((pathat <= 0 && along < 0) || (pathat >= e.length() && along > 0)) push.add(vec(t.x, t.y, 0).mul(-along));
		if(push.iszero()) return;
		// out of this path but on another, where two run together or cross:
		// that one, so that the player can choose where they part
		loopv(edges) if(i != curedge)
		{
			float dist, at = edges[i].project(p, -1, dist);
			if(dist <= edges[i].half()) { enteredge(i, at); return; }
		}
		// or in a node it doesn't go to, by it (a building's doorstep)
		loopv(nodes) if(p.dist(nodes[i].o) < nodes[i].radius - 4)
		{
			curnode = i;
			curedge = -1;
			return;
		}
		// out of it into a place off the paths: through its door, as walls
		// keep the player out of it elsewhere (into it, a little further on)
		vec feet = vec(d->o).sub(vec(0, 0, d->eyeheight));
		loopv(zones) if(zones[i].inside(feet, 0)) return;
		pushback(d, push);
	}

	// Keep the player on the plane after it moved.
	void postmove(rpgent *d)
	{
		if(d != game::player1 || !active()) return;
		if(moveprofile == 3) updatezone(d);
		if(effectivemove() == 3) { keeponpath(d); return; }
		if(effectivemove() != 2) return;

		vec n = planenormal();
		if(!planeset)
		{
			planeoffset = n.dot(d->o);
			planeset = true;
			return;
		}

		float off = n.dot(d->o) - planeoffset;
		if(fabs(off) > 1e-3f)
		{
			vec o = d->o, newpos = d->newpos;
			d->o.sub(vec(n).mul(off));
			d->newpos.sub(vec(n).mul(off));
			if(collide(d))
			{
				// physics pushed us off the plane into a spot we can't go back
				// from; stay put and try again next frame
				d->o = o;
				d->newpos = newpos;
			}
		}
		d->vel.sub(vec(n).mul(n.dot(d->vel)));
		d->falling.sub(vec(n).mul(n.dot(d->falling)));
	}
}
