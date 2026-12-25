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
	VAR(camcut, 0, 0, 2);              // on paths (moveprofile 3), don't draw what stands between the camera and the strip:
	                                   // 1 when walls (not the ground's mesh, nor trees) hide the player, 2 always
	FVAR(camcutmargin, 0, 8, 1024);    // how far before the strip the cut is
	VAR(camcuttime, 0, 250, 10000);    // milliseconds the cut takes to come in from the camera, or go back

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
	FVAR(movenodepitch, -90, -35, 90); // for 3: in a node the camera looks down this much more steeply,
	FVAR(movenodedist, 0, 110, 4096);  // and from this far, to show the ways out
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

		pathedge() : from(-1), to(-1) {}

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
				if(near < 0 || (best >= 0 && bestdist <= movepathwidth)) break;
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
	};

	static vector<pathedge> edges;
	static vector<pathnode> nodes;
	static int curedge = -1, curnode = -1, camside = 1; // camside: the camera on the left (1) or right (-1) of the path
	static float pathat = -1, pathcamyaw = 0, nodeblend = 0; // nodeblend: 0 on a path, 1 in a node, between them while going
	static float cutamount = 0; // how far in the cut has come, 0 to 1
	static int cutseen = 0;     // when walls last hid the player
	static bool pathcamset = false;

	static void resetstate()
	{
		planeset = camset = pathcamset = false;
		nodeblend = 0;
		curedge = curnode = -1;
		camside = 1;
		pathat = -1;
		jumpsused = 0;
	}

	// on respawning or teleporting: the paths stay
	void reset()
	{
		resetstate();
	}

	static void clearpaths()
	{
		edges.setsize(0);
		nodes.setsize(0);
		resetstate();
	}

	// on a new map: its script sets paths again if it wants them
	void newmap()
	{
		clearpaths();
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

	// movenode id x y radius: a place where paths meet, round, free to walk across
	ICOMMAND(movenode, "ifff", (int *id, float *x, float *y, float *radius),
	{
		int i = findnode(*id);
		pathnode &n = i >= 0 ? nodes[i] : nodes.add();
		n.id = *id;
		n.o = vec2(*x, *y);
		n.radius = max(*radius, 8.0f);
		resetstate();
	});

	// moveedge from to "x1 y1 x2 y2 ...": a path between two nodes (-1 for a
	// dead end), from the middle of one to the middle of the other
	ICOMMAND(moveedge, "iis", (int *from, int *to, const char *points),
	{
		pathedge e;
		e.from = *from;
		e.to = *to;
		parsepoints(points, e);
		if(e.pts.length() >= 2) edges.add(e);
		resetstate();
	});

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
		return edges.length() > 0;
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
		camside = !pathcamset || yawgap(edgecamyaw(edges[i], at, 1), pathcamyaw) <= yawgap(edgecamyaw(edges[i], at, -1), pathcamyaw) ? 1 : -1;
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

	bool mousemove(int &dx, int &dy, float &cursens)
	{
		if(!active() || camprofile != 1) return false;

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
	static bool wallbetween(const vec &from, const vec &to)
	{
		vec ray = vec(to).sub(from);
		float mag = ray.magnitude();
		if(mag <= 0) return false;
		return raycube(from, ray.div(mag), mag, 0) < mag;
	}

	bool recomputecamera(physent *&camera1, physent &tempcamera, bool &detachedcamera)
	{
		rpgent *d = game::player1;
		viewcut = 0;
		viewfov = 0;
		if(!active() || camprofile != 1 || !d) return false;
		viewfov = camfov; // narrow, from far away, flattens the view like a long lens

		float yawnow = camyaw;
		vec target = vec(d->o).add(vec(0, 0, camheight));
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
				target = vec(mid.x, mid.y, d->o.z + camheight);
			}
			// in a node it keeps looking the way it was, at the player
			if(!pathcamset || camsmooth <= 0) { pathcamyaw = want; pathcamset = true; }
			else
			{
				float diff = want - pathcamyaw;
				while(diff > 180) diff -= 360;
				while(diff < -180) diff += 360;
				pathcamyaw += diff * (1 - expf(-float(curtime) / (camsmooth * 3)));
			}
			yawnow = pathcamyaw;
			float wantblend = nodes.inrange(curnode) ? 1 : 0;
			nodeblend += (wantblend - nodeblend) * (camsmooth > 0 ? 1 - expf(-float(curtime) / (camsmooth * 4)) : 1);
		}
		if(!camset || camsmooth <= 0 || camfocus.dist(target) > max(camdist * 4, 256.0f))
		{
			camfocus = target;
			camset = true;
		}
		else
		{
			float t = 1 - expf(-float(curtime) / camsmooth);
			camfocus.add(vec(target).sub(camfocus).mul(t));
		}

		float pitchnow = campitch, dist = camdist;
		if(effectivemove() == 3)
		{
			pitchnow += (movenodepitch - campitch) * nodeblend;
			dist += (movenodedist - camdist) * nodeblend;
		}
		vec dir(yawnow * RAD, pitchnow * RAD);
		bool cutting = camcut && effectivemove() == 3;
		if(cutting)
		{
			// a cut through everything nearer than the strip along the path, or
			// than the near side of a node: walls and rocks in front go, and the
			// camera stays where it is. With camcut 1, only while walls hide the
			// player (the world's cubes: the ground's mesh and trees don't
			// count), and a little longer, so that it doesn't flicker at an edge
			bool want = camcut >= 2;
			if(!want)
			{
				vec cam = vec(camfocus).sub(vec(dir).mul(dist));
				vec feet = vec(d->o).sub(vec(0, 0, d->eyeheight - 4));
				if(wallbetween(cam, d->o) || wallbetween(cam, feet)) cutseen = lastmillis;
				want = cutseen && lastmillis - cutseen < 500;
			}
			// it comes in from the camera, and goes back to it
			float step = camcuttime > 0 ? float(curtime) / camcuttime : 1;
			cutamount = want ? min(cutamount + step, 1.0f) : max(cutamount - step, 0.0f);
			float keep = edges.inrange(curedge) ? movepathwidth / 2 : nodes.inrange(curnode) ? nodes[curnode].radius : 0,
			      k = cutamount * cutamount * (3 - 2 * cutamount);
			viewcut = max(dist - keep - camcutmargin, 0.0f) * k;
		}
		else if(camcollide && dist > 0)
		{
			// a thin cone of rays rather than one, so that a slope passing
			// beside the camera doesn't cut through the view
			vec back = vec(dir).neg(), right, up;
			right.cross(dir, vec(0, 0, 1));
			if(right.iszero()) right = vec(1, 0, 0);
			right.normalize();
			up.cross(right, dir).normalize();
			float limit = dist;
			loopi(5)
			{
				vec to = vec(back).mul(dist);
				if(i) to.add(vec(i < 3 ? right : up).mul(i&1 ? camradius : -camradius));
				float len = to.magnitude();
				if(len <= 0) continue;
				float hit = raycube(camfocus, to.div(len), len, RAY_CLIPMAT|RAY_POLY);
				if(hit < len) limit = min(limit, dist*hit/len);
			}
			dist = clamp(limit - 2, 0.0f, dist);
		}

		tempcamera = *d;
		tempcamera.reset();
		tempcamera.type = ENT_CAMERA;
		tempcamera.o = vec(camfocus).sub(vec(dir).mul(dist));
		tempcamera.yaw = yawnow;
		tempcamera.pitch = pitchnow;
		tempcamera.roll = 0;

		camera1 = &tempcamera;
		detachedcamera = true;
		return true;
	}

	// Turn the key state into movement for the current profile. Runs before
	// the player is moved; the engine's key commands rebuild move and strafe
	// from k_up/k_down/k_left/k_right on every press and release, so
	// overwriting them here does not confuse the input handling.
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

		vec forward(camyaw * RAD, 0.0f), right(-forward.y, forward.x, 0); // what strafing right does at this yaw
		if(profile == 3)
		{
			if(curedge < 0 && curnode < 0) locate(vec2(d->o));
			if(edges.inrange(curedge))
			{
				// right goes along the path as the screen shows it, up away from the camera
				vec2 t = edges[curedge].dir(pathat).mul(camside);
				right = vec(t.x, t.y, 0);
				forward = vec(t.y, -t.x, 0);
			}
			else
			{
				// in a node, as on screen
				forward = vec(pathcamyaw * RAD, 0.0f);
				right = vec(-forward.y, forward.x, 0);
			}
		}
		vec want = vec(forward).mul(fwd).add(vec(right).mul(side));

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

		string name;
		if(h->type() == ENT_ITEM && ((rpgitem *) h)->quantity > 1)
			formatstring(name, "%s (%d)", h->getname(), ((rpgitem *) h)->quantity);
		else
			copystring(name, h->getname());

		vec top(h->o.x, h->o.y, h->o.z + h->aboveeye + 3);
		// grow with the distance so that it reads the same from a far camera
		float size = clamp(camera1->o.dist(top) / 20, 2.0f, 16.0f);
		particle_textcopy(top, name, PART_TEXT, 1, 0xFFE080, size);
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
			// out of the node: onto one of its paths, if it is on one
			loopv(edges) if(edges[i].from == n.id || edges[i].to == n.id)
			{
				float across, at = edges[i].project(p, -1, across);
				if(across <= movepathwidth / 2) { enteredge(i, at); return; }
			}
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
		float across = off.dot(n), along = off.dot(t), half = movepathwidth / 2;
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
			if(dist <= half) { enteredge(i, at); return; }
		}
		pushback(d, push);
	}

	// Keep the player on the plane after it moved.
	void postmove(rpgent *d)
	{
		if(d != game::player1 || !active()) return;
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
