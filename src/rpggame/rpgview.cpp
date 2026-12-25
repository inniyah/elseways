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

	// Movement profiles
	//   0: free; the mouse turns the player and keys move relative to the view
	//   1: screen; keys move relative to the follow camera and the player turns to face where it goes
	//   2: plane; like 1, but only left and right, locked to the vertical plane facing the camera
	//   3: path; left and right go along the path (movepath), up and down
	//      across it, within movepathwidth; the camera looks at the path
	//      from the side where the player is, turning as it curves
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

	// The path of moveprofile 3: points on the ground (x, y) and how far
	// along it each one is. Where the player is on it is kept from frame to
	// frame, so that a path passing near itself doesn't make it jump.
	static vector<vec2> path;
	static vector<float> pathlen;
	static float pathat = -1, pathcamyaw = 0;
	static bool pathcamset = false;

	static void resetstate()
	{
		planeset = camset = pathcamset = false;
		pathat = -1;
		jumpsused = 0;
	}

	// on respawning or teleporting: the path stays
	void reset()
	{
		resetstate();
	}

	// on a new map: its script sets a path again if it wants one
	void newmap()
	{
		resetstate();
		path.setsize(0);
		pathlen.setsize(0);
	}

	// movepath "x1 y1 x2 y2 ...": the path for moveprofile 3, through these
	// points on the ground; "" clears it
	ICOMMAND(movepath, "s", (const char *points),
	{
		path.setsize(0);
		pathlen.setsize(0);
		vector<char *> list;
		explodelist(points, list);
		for(int i = 0; i + 1 < list.length(); i += 2)
		{
			vec2 p(parsefloat(list[i]), parsefloat(list[i+1]));
			if(path.length() && path.last().dist(p) < 1e-3f) continue;
			pathlen.add(path.length() ? pathlen.last() + path.last().dist(p) : 0);
			path.add(p);
		}
		list.deletearrays();
		resetstate();
	});

	// movepathlength: how long the path is
	ICOMMAND(movepathlength, "", (), floatret(pathlen.length() ? pathlen.last() : 0));

	// movepathat: how far along the path the player is
	ICOMMAND(movepathat, "", (), floatret(max(pathat, 0.0f)));

	// the point at a distance along the path
	static vec2 pathpoint(float at)
	{
		if(path.empty()) return vec2(0, 0);
		if(at <= 0) return path[0];
		loopi(path.length() - 1) if(at <= pathlen[i+1])
		{
			float seg = pathlen[i+1] - pathlen[i];
			return vec2(path[i]).lerp(path[i+1], seg > 0 ? (at - pathlen[i]) / seg : 0);
		}
		return path.last();
	}

	// which way the path goes there, smoothed over its corners
	static vec2 pathdir(float at)
	{
		vec2 dir = vec2(pathpoint(at + 24)).sub(pathpoint(at - 24));
		if(dir.iszero() && path.length() > 1) dir = vec2(path.last()).sub(path[0]);
		return dir.iszero() ? vec2(1, 0) : dir.normalize();
	}

	// how far along the path the point nearest to p is: near where the player
	// was if it can (within 64 units), otherwise anywhere
	static float pathproject(const vec2 &p, float near)
	{
		float best = -1, bestdist = 1e16f;
		loopk(2)
		{
			loopi(path.length() - 1)
			{
				if(!k && near >= 0 && (pathlen[i+1] < near - 64 || pathlen[i] > near + 64)) continue;
				vec2 a = path[i], ab = vec2(path[i+1]).sub(a);
				float len2 = ab.squaredlen(),
				      t = len2 > 0 ? clamp(vec2(p).sub(a).dot(ab) / len2, 0.0f, 1.0f) : 0;
				float d = vec2(a).add(vec2(ab).mul(t)).dist(p);
				if(d < bestdist) { bestdist = d; best = pathlen[i] + t * (pathlen[i+1] - pathlen[i]); }
			}
			if(best >= 0 && (near < 0 || bestdist <= movepathwidth)) break;
			if(near < 0) break;
		}
		return max(best, 0.0f);
	}

	static bool onpath()
	{
		return path.length() >= 2;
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

	bool recomputecamera(physent *&camera1, physent &tempcamera, bool &detachedcamera)
	{
		rpgent *d = game::player1;
		if(!active() || camprofile != 1 || !d) return false;

		float yawnow = camyaw;
		vec target = vec(d->o).add(vec(0, 0, camheight));
		if(effectivemove() == 3)
		{
			// from the side of the path, looking across it at its middle
			if(pathat < 0) pathat = pathproject(vec2(d->o), -1);
			vec2 t = pathdir(pathat), mid = pathpoint(pathat);
			float want = atan2f(-t.y, -t.x) / RAD; // the yaw that looks along (t.y, -t.x)
			if(!pathcamset || camsmooth <= 0) { pathcamyaw = want; pathcamset = true; }
			else
			{
				float diff = want - pathcamyaw;
				while(diff > 180) diff -= 360;
				while(diff < -180) diff += 360;
				pathcamyaw += diff * (1 - expf(-float(curtime) / (camsmooth * 3)));
			}
			yawnow = pathcamyaw;
			target = vec(mid.x, mid.y, d->o.z + camheight);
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

		vec dir(yawnow * RAD, campitch * RAD);
		float dist = camdist;
		if(camcollide && dist > 0)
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
		tempcamera.pitch = campitch;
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
			// right goes along the path, up away from the camera, across it
			if(pathat < 0) pathat = pathproject(vec2(d->o), -1);
			vec2 t = pathdir(pathat);
			right = vec(t.x, t.y, 0);
			forward = vec(t.y, -t.x, 0);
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

	// Keep the player within the strip along the path, and on it between its ends.
	static void keeponpath(rpgent *d)
	{
		pathat = pathproject(vec2(d->o), pathat);
		vec2 mid = pathpoint(pathat), t = pathdir(pathat), n(-t.y, t.x);
		vec2 off = vec2(d->o).sub(mid);
		float across = off.dot(n), along = off.dot(t), half = movepathwidth / 2;
		vec push(0, 0, 0);
		if(fabs(across) > half) push.add(vec(n.x, n.y, 0).mul((fabs(across) - half) * (across > 0 ? -1 : 1)));
		// past either end: only the part beyond it
		if((pathat <= 0 && along < 0) || (pathat >= pathlen.last() && along > 0)) push.add(vec(t.x, t.y, 0).mul(-along));
		if(push.iszero()) return;

		vec o = d->o, newpos = d->newpos;
		d->o.add(push);
		d->newpos.add(push);
		if(collide(d))
		{
			d->o = o;
			d->newpos = newpos;
		}
		vec dir = vec(push).normalize();
		float out = -dir.dot(d->vel);
		if(out > 0) d->vel.add(vec(dir).mul(out));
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
