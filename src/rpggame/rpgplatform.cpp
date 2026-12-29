#include "rpggame.h"

VAR(route_tag, 1, 0, -1);

const char *rpgplatform::getmdl() const
{
	if(temp.mdloverride) return temp.mdloverride;
	if(mdl && mdl[0]) return mdl;
	return DEFAULTMODEL;
}

// where a route point leads: the platform's routes (r_platform_addroute), or
// else the point's own, its second to fourth attributes (tags of other route
// points, 0 for none: the maps of tools/tiled_side.py)
static void routesfrom(rpgplatform *p, extentity &e, vector<int> &out)
{
	vector<int> *own = p->routes.access(e.attr[0]);
	if(own) { out = *own; return; }
	for(int i = 1; i <= 3 && i < e.attr.length(); i++) if(e.attr[i]) out.add(e.attr[i]);
}

// a character it would come down on if it moved by move: under it, its head
// in the way, not one riding it
rpgent *rpgplatform::blocker(const vec &move)
{
	float bottom = o.z - eyeheight, newbottom = bottom + move.z;
	vec2 at = vec2(o).add(vec2(move));
	loopv(game::curmap->objs)
	{
		rpgent *d = game::curmap->objs[i];
		if(d == this || d->type() != ENT_CHAR || d->state == CS_DEAD || stack.find(d) >= 0) continue;
		float head = d->o.z + d->aboveeye;
		if(head <= newbottom || head > bottom + 1) continue;
		if(vec2(d->o).dist(at) >= radius + d->radius) continue;
		return d;
	}
	return NULL;
}

void rpgplatform::riders(const vec &move)
{
	float top = o.z + aboveeye;
	vec2 at = vec2(o).add(vec2(move));
	loopv(game::curmap->objs)
	{
		rpgent *d = game::curmap->objs[i];
		if(d == this || d->type() == ENT_PLATFORM || d->state == CS_DEAD || stack.find(d) >= 0) continue;
		float feet = d->o.z - d->eyeheight;
		if(feet < top - 1 || feet > top + move.z) continue;
		if(vec2(d->o).dist(at) >= radius + d->radius) continue;
		d->o.z += top - feet; // on it, then up with it
		stack.add(d);
	}
}

void rpgplatform::update()
{
	if(!entities::ents.inrange(target) || entities::ents[target]->type != PLATFORMROUTE)
	{
		target = -1;
		float closest = 1e16f;
		loopv(entities::ents)
		{
			extentity &e = *entities::ents[i];
			if(e.type != PLATFORMROUTE) continue;
			vector<int> next;
			routesfrom(this, e, next);
			if(next.length() && e.o.dist(o) < closest)
			{
				target = i;
				closest = e.o.dist(o);
			}
		}
	}

	float delta = speed * curtime / 1000.f;
	while(flags & F_ACTIVE && target >= 0 && delta > 0)
	{
		float dist = min(delta, entities::ents[target]->o.dist(o));
		if(dist > 0) //avoid divide by 0 for normalisation
		{
			vec move = vec(entities::ents[target]->o).sub(o).normalize().mul(dist);
			// someone under it, going down: it turns back where it came
			// from (and its script hears of it, blocked) instead of going
			// through them
			rpgent *under = move.z < 0 ? blocker(move) : NULL;
			if(under)
			{
				if(entities::ents.inrange(lasttarget)) swap(target, lasttarget);
				getsignal("blocked", false, under);
				break;
			}
			delta -= dist;

			// going up: whoever stands on it (or just over it) goes up with it
			// too, though not stepped on it this frame, and so isn't left
			// in it (it can go further up in a frame than a step of theirs)
			if(move.z > 0) riders(move);

			o.add(move);
			loopv(stack) {stack[i]->o.add(move); stack[i]->resetinterp();}
		}

		// not there yet: the time of this frame is spent (dist can't be more
		// than delta, so delta never went below 0, and every frame counted
		// as an arrival)
		if(entities::ents[target]->o.dist(o) > 0.01f) break;
		route_tag = entities::ents[target]->attr[0];

		// asked to stop here (move_to): it waits, its target where it is
		if(holdtag >= 0 && route_tag == holdtag)
		{
			holdtag = -1;
			flags &= ~F_ACTIVE;
			getsignal("arrived", true, this);
			break;
		}

		vector<int> detours;
		routesfrom(this, *entities::ents[target], detours);
		lasttarget = target;
		target = -1;

		// we pick a random one; we test up to n times if we fail to get a destination
		// Ideally this loop will only ever run once
		loopi(detours.length())
		{
			int tag = detours[rnd(detours.length())];
			loopvj(entities::ents)
			{
				extentity &e = *entities::ents[j];
				if(e.type == PLATFORMROUTE && e.attr[0] == tag)
				{
					target = j;
					break;
				}
			}
			if(target >= 0) break;
		}

		getsignal("arrived", true, this);
	}

	stack.setsize(0);
}

void rpgplatform::render(int flags)
{
	vec4 col(colour, temp.alpha);
	rendermodel(getmdl(), ANIM_MAPMODEL|ANIM_LOOP, vec(o).sub(vec(0, 0, eyeheight)), yaw, pitch, roll, flags | MDL_CULL_DIST | MDL_CULL_OCCLUDED, NULL, NULL, 0, 0, getscale(), col);
}

void rpgplatform::init(const char *base)
{
	game::loadingrpgplatform = this;
	rpgscript::config->setref(this, true);

	defformatstring(file, "%s/%s.cfg", game::datapath("platforms"), base);
	rpgexecfile(file);

	game::loadingrpgplatform = NULL;
	rpgscript::config->setnull(true);
}

bool rpgplatform::validate()
{
	if(!script)
	{
		ERRORF("Platform %p uses invalid script - trying fallback: null", this);
		script = DEFAULTSCR;

		if(!script) return false;
	}

	return true;
}
