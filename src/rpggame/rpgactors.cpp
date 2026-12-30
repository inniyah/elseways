// Lua actors: the engine's side of the actor host.
//
// An actor type is a Lua file, scripts/NAME.lua, which returns its definition
// (see config/rpg/actors.lua, which is the host, and docs/architecture.md).
// An entity whose script has that name is an actor: its signals go to the
// host, which keeps its memory, its mailbox and its thinking coroutine.
//
// This file gives the host what it may read and ask for, as the functions of
// the __actorapi table, and drives it: a fixed simulation tick (simrate), the
// events, saving. Everything here runs on the main thread for now; the host
// queues what actors ask for and applies it once per tick, in id order, which
// is where the worker threads will plug in.

#include "rpggame.h"
#include <chrono>

extern "C" {
#include <lua.h>
#include <lauxlib.h>
}

extern int hit_friendly, hit_total; // rpgchar.cpp, set before the "hit" signal

// simulation ticks per second
VAR(simrate, 1, 20, 100);
// instructions an actor may run each time it thinks or answers an event
VAR(actorbudget, 1000, 200000, 100000000);

namespace actors
{
	static const char *const HOST = "config/rpg/actors.lua";

	// ids: every entity gets one when it's made; never reused in a session
	static int lastuid = 0;
	// allocated once and never freed: entities may outlive static destructors
	static hashtable<int, rpgent *> &ents() { static hashtable<int, rpgent *> *t = new hashtable<int, rpgent *>(); return *t; }
	static vector<int> &goneuids() { static vector<int> *v = new vector<int>(); return *v; }

	int newuid(rpgent *d) { int id = ++lastuid; ents()[id] = d; return id; }
	void gone(rpgent *d) { ents().remove(d->uid); goneuids().add(d->uid); }
	rpgent *find(int uid) { rpgent **d = ents().access(uid); return d ? *d : NULL; }

	static const char *const kinds[] = { "invalid", "char", "item", "obstacle", "container", "platform", "trigger" };
	static const char *kindname(rpgent *d) { int t = d->type(); return t >= 0 && t < int(sizeof(kinds) / sizeof(kinds[0])) ? kinds[t] : "invalid"; }

	static rpgent *checkent(lua_State *L, int arg)
	{
		lua_Integer id = luaL_checkinteger(L, arg);
		return find(int(id));
	}

	static rpgchar *tochar(rpgent *d) { return d && d->type() == ENT_CHAR ? (rpgchar *) d : NULL; }

	faction *getfaction(rpgent *d)
	{
		if(!d) return NULL;
		if(d->type() == ENT_CHAR) return ((rpgchar *) d)->faction;
		if(d->type() == ENT_CONTAINER) return ((rpgcontainer *) d)->faction;
		return NULL;
	}

	// as r_get_relationship in config/rpg/utility.cfg; false when either has no faction
	bool relation(rpgent *a, rpgent *b, int &rel)
	{
		faction *fa = getfaction(a), *fb = getfaction(b);
		if(!fa || !fb) return false;
		rel = fa == fb ? 100 : min(fa->getrelation(fb->key), fb->getrelation(fa->key));
		return true;
	}

	const char *relationname(int rel)
	{
		return rel <= 0 ? "hostile" : rel <= 30 ? "wary" : rel <= 60 ? "friendly" : "like";
	}

	static void pushvec(lua_State *L, const vec &o)
	{
		lua_createtable(L, 0, 3);
		lua_pushnumber(L, o.x); lua_setfield(L, -2, "x");
		lua_pushnumber(L, o.y); lua_setfield(L, -2, "y");
		lua_pushnumber(L, o.z); lua_setfield(L, -2, "z");
	}

	static extentity *findlocation(int tag)
	{
		loopv(entities::ents) if(entities::ents[i]->type == LOCATION && entities::ents[i]->attr[0] == tag) return entities::ents[i];
		return NULL;
	}

	/// the __actorapi functions: reads

	// info(id) -> type, saved record, name, item base; nothing when it's gone
	static int api_info(lua_State *L)
	{
		rpgent *d = checkent(L, 1);
		if(!d) return 0;
		script *s = d->getscript();
		lua_pushstring(L, s && s->key ? s->key : "");
		const char *saved = getlocal(d, "__actor");
		if(saved) lua_pushstring(L, saved); else lua_pushnil(L);
		lua_pushstring(L, d->getname() ? d->getname() : "");
		// what it was made from: critters/NAME, items/NAME...
		if(d->type() == ENT_ITEM) lua_pushstring(L, ((rpgitem *) d)->base ? ((rpgitem *) d)->base : "");
		else lua_pushnil(L);
		return 4;
	}

	static int api_pos(lua_State *L)
	{
		rpgent *d = checkent(L, 1);
		if(!d) return 0;
		pushvec(L, d->feetpos());
		return 1;
	}

	// yaw(id) -> where it faces, in degrees
	static int api_yaw(lua_State *L)
	{
		rpgent *d = checkent(L, 1);
		if(!d) return 0;
		lua_pushnumber(L, d->yaw);
		return 1;
	}

	// size(id) -> its box: radius (on the ground), height (from its feet)
	static int api_size(lua_State *L)
	{
		rpgent *d = checkent(L, 1);
		if(!d) return 0;
		lua_pushnumber(L, d->radius);
		lua_pushnumber(L, d->eyeheight + d->aboveeye);
		return 2;
	}

	static int api_kind(lua_State *L)
	{
		rpgent *d = checkent(L, 1);
		if(!d) return 0;
		lua_pushstring(L, kindname(d));
		return 1;
	}

	// state(id) -> "alive" or "dead", and health for characters
	static int api_state(lua_State *L)
	{
		rpgent *d = checkent(L, 1);
		if(!d) return 0;
		lua_pushstring(L, d->state == CS_DEAD ? "dead" : "alive");
		rpgchar *c = tochar(d);
		if(c) lua_pushnumber(L, c->health); else lua_pushnil(L);
		return 2;
	}

	static int api_player(lua_State *L)
	{
		lua_pushinteger(L, game::player1->uid);
		return 1;
	}

	// relation(a, b) -> score 0-100, name; nothing when either has no faction
	static int api_relation(lua_State *L)
	{
		rpgent *a = checkent(L, 1), *b = checkent(L, 2);
		int rel;
		if(!a || !b || !relation(a, b, rel)) return 0;
		lua_pushinteger(L, rel);
		lua_pushstring(L, relationname(rel));
		return 2;
	}

	static int api_faction(lua_State *L)
	{
		faction *f = getfaction(checkent(L, 1));
		if(!f) return 0;
		lua_pushstring(L, f->name ? f->name : f->key);
		return 1;
	}

	static int api_intent(lua_State *L)
	{
		rpgchar *c = tochar(checkent(L, 1));
		lua_pushstring(L, c ? ai::intent_current(c) : "");
		return 1;
	}

	/// the spatial grid: what is on the map, by squares of GRIDCELL units on
	/// the ground, so that perception looks only at what is near, not at the
	/// whole map. Made anew when the world has moved (once a frame, at most).

	static const int GRIDCELL = 128;
	struct gridentry { uint key; rpgent *d; };
	static vector<gridentry> grid;
	static mapinfo *gridmap = NULL;
	static int gridmillis = -1, gridsize = -1;

	static inline int gridcoord(float v) { return int(floorf(v / GRIDCELL)); }
	static inline uint gridkey(int x, int y) { return (uint(x + 32768) & 0xFFFF) << 16 | (uint(y + 32768) & 0xFFFF); }
	static bool gridless(const gridentry &a, const gridentry &b) { return a.key < b.key; }

	static void ensuregrid()
	{
		if(!game::curmap) { grid.setsize(0); return; }
		if(gridmap == game::curmap && gridmillis == lastmillis && gridsize == game::curmap->objs.length()) return;
		gridmap = game::curmap;
		gridmillis = lastmillis;
		gridsize = game::curmap->objs.length();
		grid.setsize(0);
		loopv(game::curmap->objs)
		{
			rpgent *d = game::curmap->objs[i];
			vec o = d->feetpos();
			gridentry &e = grid.add();
			e.key = gridkey(gridcoord(o.x), gridcoord(o.y));
			e.d = d;
		}
		grid.sort(gridless);
	}

	// calls f for each entity within radius of o (on the ground), of kind if given
	template<class F> static void neargrid(const vec &o, float radius, const char *kind, F f)
	{
		ensuregrid();
		if(grid.empty()) return;
		int x1 = gridcoord(o.x - radius), x2 = gridcoord(o.x + radius),
		    y1 = gridcoord(o.y - radius), y2 = gridcoord(o.y + radius);
		float r2 = radius * radius;
		// when the squares to look in cost more than the whole list (a
		// search each, of about 8 steps), the list
		if(float(x2 - x1 + 1) * float(y2 - y1 + 1) * 8 > grid.length())
		{
			loopv(grid)
			{
				rpgent *d = grid[i].d;
				if(kind && strcmp(kindname(d), kind)) continue;
				if(vec2(d->feetpos()).squaredist(vec2(o)) <= r2) f(d);
			}
			return;
		}
		for(int x = x1; x <= x2; x++) for(int y = y1; y <= y2; y++)
		{
			uint key = gridkey(x, y);
			// the first entry of the square: a binary search
			int lo = 0, hi = grid.length();
			while(lo < hi) { int mid = (lo + hi) / 2; if(grid[mid].key < key) lo = mid + 1; else hi = mid; }
			for(int i = lo; i < grid.length() && grid[i].key == key; i++)
			{
				rpgent *d = grid[i].d;
				if(kind && strcmp(kindname(d), kind)) continue;
				vec p = d->feetpos();
				if(vec2(p).squaredist(vec2(o)) > r2) continue;
				f(d);
			}
		}
	}

	// how far characters see, unless asked for less or more
	VAR(sightrange, 64, 1024, 16384);

	static void pushseen(lua_State *L, rpgent *self, rpgent *e, const vec &o, int n)
	{
		lua_createtable(L, 0, 6);
		lua_pushinteger(L, e->uid); lua_setfield(L, -2, "id");
		lua_pushstring(L, kindname(e)); lua_setfield(L, -2, "kind");
		pushvec(L, e->feetpos()); lua_setfield(L, -2, "pos");
		lua_pushnumber(L, e->feetpos().dist(o)); lua_setfield(L, -2, "dist");
		int rel;
		if(self && relation(self, e, rel)) { lua_pushstring(L, relationname(rel)); lua_setfield(L, -2, "relation"); }
		lua_pushboolean(L, e->state != CS_DEAD); lua_setfield(L, -2, "alive");
		lua_rawseti(L, -2, n);
	}

	// sees(id, kind, range) -> { {id, kind, pos, dist, relation, alive}, ... }
	// What a character sees: near it (the grid, within range, sightrange by
	// default), of kind if given ("char"), in front of it and not hidden
	// (its own sight test, a ray). Asking for a kind spares the rays.
	static int api_sees(lua_State *L)
	{
		rpgent *d = checkent(L, 1);
		const char *kind = luaL_optstring(L, 2, NULL);
		float range = float(luaL_optnumber(L, 3, sightrange));
		lua_newtable(L);
		rpgchar *c = tochar(d);
		if(!c || !game::curmap) return 1;
		vec o = c->feetpos();
		int n = 0;
		neargrid(o, range, kind, [&](rpgent *e)
		{
			if(e == d || !c->cansee(e)) return;
			pushseen(L, d, e, o, ++n);
		});
		return 1;
	}

	// near(x, y, z, radius, kind) -> the same entries, for what is near a
	// point (seen or not), relation left out
	static int api_near(lua_State *L)
	{
		vec o(luaL_checknumber(L, 1), luaL_checknumber(L, 2), luaL_checknumber(L, 3));
		float radius = float(luaL_checknumber(L, 4));
		const char *kind = luaL_optstring(L, 5, NULL);
		lua_newtable(L);
		int n = 0;
		neargrid(o, radius, kind, [&](rpgent *e) { pushseen(L, NULL, e, o, ++n); });
		return 1;
	}

	// location(tag) -> pos, radius; nothing when there's no such location
	static int api_location(lua_State *L)
	{
		extentity *l = findlocation(int(luaL_checkinteger(L, 1)));
		if(!l) return 0;
		pushvec(L, l->o);
		lua_pushinteger(L, max(8, int(l->attr[1])));
		return 2;
	}

	// nearest_location(x, y, z) -> tag, 0 if there are none
	static int api_nearest_location(lua_State *L)
	{
		vec o(luaL_checknumber(L, 1), luaL_checknumber(L, 2), luaL_checknumber(L, 3));
		int tag = 0;
		float best = 1e16f;
		loopv(entities::ents) if(entities::ents[i]->type == LOCATION)
		{
			float dist = entities::ents[i]->o.dist(o);
			if(dist < best) { best = dist; tag = entities::ents[i]->attr[0]; }
		}
		lua_pushinteger(L, tag);
		return 1;
	}

	// talker() -> the id of who the player is talking to
	static int api_talker(lua_State *L)
	{
		rpgent *d = rpgscript::talker ? rpgscript::talker->getent(0) : NULL;
		if(!d) return 0;
		lua_pushinteger(L, d->uid);
		return 1;
	}

	/// the __actorapi functions: changes, called only while applying

	static vec checkvec(lua_State *L, int arg)
	{
		return vec(luaL_checknumber(L, arg), luaL_checknumber(L, arg + 1), luaL_checknumber(L, arg + 2));
	}

	static int refuse(lua_State *L, const char *why)
	{
		lua_pushboolean(L, 0);
		lua_pushstring(L, why);
		return 2;
	}

	// apply(id, verb, ...) -> true, or false and why: C++ decides
	static int api_apply(lua_State *L)
	{
		rpgent *d = checkent(L, 1);
		const char *verb = luaL_checkstring(L, 2);
		if(!d) return refuse(L, "gone");

		// any entity: turn round, so many degrees a second (a gear, a fan)
		if(!strcmp(verb, "spin")) { d->spin = float(luaL_checknumber(L, 3)); lua_pushboolean(L, 1); return 1; }

		// platforms: along their routes (start), stopped (stop), or to a
		// route point where they wait (move_to tag), with an arrived event
		if(d->type() == ENT_PLATFORM)
		{
			rpgplatform *p = (rpgplatform *) d;
			if(!strcmp(verb, "start")) { p->holdtag = -1; p->flags |= rpgplatform::F_ACTIVE; }
			else if(!strcmp(verb, "stop")) p->flags &= ~rpgplatform::F_ACTIVE;
			else if(!strcmp(verb, "move_to"))
			{
				int tag = int(luaL_checkinteger(L, 3)), found = -1;
				loopv(entities::ents) if(entities::ents[i]->type == PLATFORMROUTE && entities::ents[i]->attr[0] == tag) { found = i; break; }
				if(found < 0) return refuse(L, "no route point with that tag");
				p->target = found;
				p->holdtag = tag;
				p->flags |= rpgplatform::F_ACTIVE;
			}
			else return refuse(L, "not for a platform");
			lua_pushboolean(L, 1);
			return 1;
		}

		rpgchar *c = tochar(d);
		if(!c) return refuse(L, "not a character");
		if(c->state == CS_DEAD && strcmp(verb, "stop")) return refuse(L, "dead");

		if(!strcmp(verb, "go")) ai::intent_go(c, checkvec(L, 3));
		else if(!strcmp(verb, "patrol"))
		{
			// patrol, wait, then x y z radius for each place
			int wait = int(luaL_checkinteger(L, 3));
			vector<vec> points;
			vector<float> radii;
			for(int i = 4; i + 3 <= lua_gettop(L); i += 4)
			{
				points.add(checkvec(L, i));
				radii.add(float(luaL_checknumber(L, i + 3)));
			}
			if(!points.length()) return refuse(L, "no places");
			ai::intent_patrol(c, points, radii, wait);
		}
		else if(!strcmp(verb, "follow") || !strcmp(verb, "watch") || !strcmp(verb, "attack"))
		{
			rpgent *t = checkent(L, 3);
			if(!t) return refuse(L, "no such target");
			if(t == d) return refuse(L, "itself");
			if(verb[0] == 'f') ai::intent_follow(c, t, float(luaL_optnumber(L, 4, 32)));
			else if(verb[0] == 'w') ai::intent_watch(c, t);
			else
			{
				rpgchar *tc = tochar(t);
				if(!tc) return refuse(L, "not a character");
				if(tc->state == CS_DEAD) return refuse(L, "target is dead");
				ai::intent_attack(c, tc);
			}
		}
		else if(!strcmp(verb, "flee"))
		{
			rpgent *t = checkent(L, 3);
			if(!t) return refuse(L, "no such target");
			ai::intent_flee(c, t, float(luaL_optnumber(L, 4, 256)));
		}
		else if(!strcmp(verb, "wander")) ai::intent_wander(c, checkvec(L, 3), int(luaL_checkinteger(L, 6)));
		else if(!strcmp(verb, "animate")) ai::intent_animate(c, int(luaL_checkinteger(L, 3)), int(luaL_checkinteger(L, 4)));
		else if(!strcmp(verb, "stop")) ai::intent_stop(c);
		else return refuse(L, "unknown intent");

		lua_pushboolean(L, 1);
		return 1;
	}

	// change_relation(a, b, delta): as r_mod_relationship, between their factions
	static int api_change_relation(lua_State *L)
	{
		rpgent *a = checkent(L, 1), *b = checkent(L, 2);
		int delta = int(luaL_checkinteger(L, 3)), rel;
		faction *fa = getfaction(a), *fb = getfaction(b);
		if(!fa || !fb || fa == fb || !relation(a, b, rel)) return 0;
		rel = clamp(rel + delta, 0, 100);
		fa->setrelation(fb->key, rel);
		fb->setrelation(fa->key, rel);
		lua_pushinteger(L, rel);
		return 1;
	}

	static int api_say(lua_State *L)
	{
		rpgent *d = checkent(L, 1);
		const char *text = luaL_checkstring(L, 2);
		// over the speaker's head, for as long as it takes to read (ms, if given)
		if(d) rpggui::say(d, text, int(luaL_optinteger(L, 3, 0)));
		return 0;
	}

	// hold(id, model, tag, radius, colour): what a character holds in
	// sight, a model at its tag (tag_rhand by default; nil or "" for
	// nothing), and the light it gives (radius, 0 none; colour 0xRRGGBB)
	static int api_hold(lua_State *L)
	{
		rpgent *d = checkent(L, 1);
		const char *mdl = luaL_optstring(L, 2, ""), *tag = luaL_optstring(L, 3, "tag_rhand");
		float radius = float(luaL_optnumber(L, 4, 0));
		int colour = int(luaL_optinteger(L, 5, 0xFFC080));
		if(d && d->type() == ENT_CHAR)
		{
			rpgchar *c = (rpgchar *) d;
			copystring(c->holdmdl, mdl);
			copystring(c->holdtag, tag);
			c->holdlight = vec4(((colour >> 16) & 0xFF) / 255.0f, ((colour >> 8) & 0xFF) / 255.0f, (colour & 0xFF) / 255.0f, mdl[0] ? max(radius, 0.0f) : 0);
			if(c->holdlight.w <= 0) c->holdpos = vec(0, 0, -1e9f);
		}
		return 0;
	}

	// save(id, record): keeps the actor's record in its locals, which are saved
	static int api_save(lua_State *L)
	{
		rpgent *d = checkent(L, 1);
		const char *rec = luaL_checkstring(L, 2);
		if(d) setlocal(d, "__actor", rec);
		return 0;
	}

	// define_node(type, node): a dialogue node whose text and replies come
	// from the type's dialogue table, so the game's chat window shows it
	static int api_define_node(lua_State *L)
	{
		const char *type = luaL_checkstring(L, 1), *name = luaL_checkstring(L, 2);
		script *s = game::scripts.access(type);
		if(!s) return luaL_error(L, "no actor type \"%s\"", type);
		dialogue *node = s->chat.access(name);
		if(!node)
		{
			const char *key = game::queryhashpool(name);
			node = &s->chat[key];
			node->node = key;
		}
		defformatstring(text, "luacall __actors_dialogue_text %s", escapestring(type));
		concformatstring(text, " %s", escapestring(name));
		defformatstring(open, "luacall __actors_dialogue_open %s", escapestring(type));
		concformatstring(open, " %s", escapestring(name));
		freecode(node->text); node->text = compilecode(text);
		freecode(node->script); node->script = compilecode(open);
		return 0;
	}

	/// more reads

	// inventory(id) -> { {base, name, quantity, value, category, charges}, ... }
	static int api_inventory(lua_State *L)
	{
		rpgent *d = checkent(L, 1);
		lua_newtable(L);
		::inventory *inv = d ? d->getinventory() : NULL;
		if(!inv) return 1;
		int n = 0;
		enumerate(inv->stacks, vector<item *>, stack,
			loopv(stack) if(stack[i]->quantity > 0)
			{
				item *it = stack[i];
				lua_createtable(L, 0, 6);
				lua_pushstring(L, it->base ? it->base : ""); lua_setfield(L, -2, "base");
				lua_pushstring(L, it->name ? it->name : ""); lua_setfield(L, -2, "name");
				lua_pushinteger(L, it->quantity); lua_setfield(L, -2, "quantity");
				lua_pushinteger(L, it->value); lua_setfield(L, -2, "value");
				lua_pushinteger(L, it->category); lua_setfield(L, -2, "category");
				lua_pushinteger(L, it->charges); lua_setfield(L, -2, "charges");
				lua_rawseti(L, -2, ++n);
			}
		);
		return 1;
	}

	// find(type) -> the ids of the entities on this map whose script is type
	static int api_find(lua_State *L)
	{
		const char *type = luaL_checkstring(L, 1);
		lua_newtable(L);
		if(!game::curmap) return 1;
		int n = 0;
		loopv(game::curmap->objs)
		{
			script *s = game::curmap->objs[i]->getscript();
			if(s && s->key && !strcmp(s->key, type)) { lua_pushinteger(L, game::curmap->objs[i]->uid); lua_rawseti(L, -2, ++n); }
		}
		return 1;
	}

	// here(kind) -> the ids of what is on this map, of a kind if given
	static int api_here(lua_State *L)
	{
		const char *kind = luaL_optstring(L, 1, NULL);
		lua_newtable(L);
		if(!game::curmap) return 1;
		int n = 0;
		loopv(game::curmap->objs)
		{
			rpgent *d = game::curmap->objs[i];
			if(kind && strcmp(kindname(d), kind)) continue;
			lua_pushinteger(L, d->uid); lua_rawseti(L, -2, ++n);
		}
		return 1;
	}

	// locals(id) -> its locals as a table (its definition's config locals)
	static int api_locals(lua_State *L)
	{
		rpgent *d = checkent(L, 1);
		lua_newtable(L);
		if(!d || !rpgscript::locals.inrange(d->locals) || !rpgscript::locals[d->locals]) return 1;
		enumerate(rpgscript::locals[d->locals]->variables, rpgvar, var,
			if(!var.name || !var.value || !strncmp(var.name, "__", 2)) continue;
			lua_pushstring(L, var.value);
			lua_setfield(L, -2, var.name);
		);
		return 1;
	}

	// ref(name) -> the id of the entity a reference names ("player"...)
	static int api_ref(lua_State *L)
	{
		reference *r = rpgscript::searchstack(luaL_checkstring(L, 1));
		rpgent *d = r ? r->getent(0) : NULL;
		if(!d) return 0;
		lua_pushinteger(L, d->uid);
		return 1;
	}

	/// the game's changes, natively: the host's game table (and the actors'
	/// requests, applied through it). Main state only.

	// give(id, item, n, equip) -> how many it got
	static int api_give(lua_State *L)
	{
		rpgent *d = checkent(L, 1);
		const char *base = luaL_checkstring(L, 2);
		int n = int(luaL_optinteger(L, 3, 1));
		bool equip = lua_toboolean(L, 4);
		::inventory *inv = d ? d->getinventory() : NULL;
		if(!inv) return refuse(L, d ? "carries nothing" : "gone");
		item *it = inv->add(base, max(0, n));
		if(it && equip && d->type() == ENT_CHAR) ((rpgchar *) d)->equip(it, 0);
		lua_pushinteger(L, it ? n : 0);
		return 1;
	}

	// take(id, item, n) -> how many it lost
	static int api_take(lua_State *L)
	{
		rpgent *d = checkent(L, 1);
		const char *base = luaL_checkstring(L, 2);
		int n = int(luaL_optinteger(L, 3, 1));
		::inventory *inv = d ? d->getinventory() : NULL;
		if(!inv) return refuse(L, d ? "carries nothing" : "gone");
		lua_pushinteger(L, inv->drop(base, max(0, n), false));
		return 1;
	}

	// pickup(by, itemid) -> how many it took (the item goes when it's all taken)
	static int api_pickup(lua_State *L)
	{
		rpgchar *c = tochar(checkent(L, 1));
		rpgent *d = checkent(L, 2);
		if(!c) return refuse(L, "only characters pick things up");
		if(!d || d->type() != ENT_ITEM) return refuse(L, "not an item");
		rpgitem *it = (rpgitem *) d;
		int before = it->quantity;
		c->pickup(it);
		if(!it->quantity) rpgscript::obits.add(it);
		lua_pushinteger(L, before - it->quantity);
		return 1;
	}

	// loot(id), trade(id): the windows, for the player
	static int api_loot(lua_State *L)
	{
		rpgent *d = checkent(L, 1);
		if(!d || !d->getinventory()) return refuse(L, "carries nothing");
		rpgscript::looter->setref(d, true);
		execute("showloot");
		lua_pushboolean(L, 1);
		return 1;
	}

	static int api_trade(lua_State *L)
	{
		rpgent *d = checkent(L, 1);
		if(!d) return refuse(L, "gone");
		if(d->type() == ENT_CHAR ? !((rpgchar *) d)->merchant : d->type() == ENT_CONTAINER ? !((rpgcontainer *) d)->merchant : true)
			return refuse(L, "doesn't trade");
		rpgscript::trader->setref(d, true);
		lua_pushboolean(L, 1);
		return 1;
	}

	// fire(id): sets a trigger off, as r_trigger
	static int api_fire(lua_State *L)
	{
		rpgent *d = checkent(L, 1);
		if(!d || d->type() != ENT_TRIGGER) return refuse(L, "not a trigger");
		rpgtrigger *t = (rpgtrigger *) d;
		t->lasttrigger = lastmillis;
		t->flags ^= rpgtrigger::F_TRIGGERED;
		lua_pushboolean(L, 1);
		return 1;
	}

	// chat(id, node): opens its dialogue at node, "" closes it
	static int api_chat(lua_State *L)
	{
		rpgent *d = checkent(L, 1);
		if(!d) return refuse(L, "gone");
		rpgscript::chat(d, luaL_optstring(L, 2, "main"));
		lua_pushboolean(L, 1);
		return 1;
	}

	// hurt(id, amount, by): a character loses health (a trap, a fall); it
	// hears of it as a hit, and dies at 0
	static int api_hurt(lua_State *L)
	{
		rpgchar *c = tochar(checkent(L, 1));
		float amount = float(luaL_checknumber(L, 2));
		rpgent *by = lua_isnoneornil(L, 3) ? NULL : checkent(L, 3);
		if(!c) return refuse(L, "not a character");
		if(c->state == CS_DEAD) return refuse(L, "dead");
		c->health -= amount;
		hit_friendly = amount < 0 ? 1 : 0;
		hit_total = int(amount);
		c->getsignal("hit", false, by);
		if(c->health <= 0) c->die(by);
		lua_pushboolean(L, 1);
		return 1;
	}

	// place(id, x, y, z): puts it there, standing (a teleporter, a scene)
	static int api_place(lua_State *L)
	{
		rpgent *d = checkent(L, 1);
		vec to = checkvec(L, 2);
		if(!d) return refuse(L, "gone");
		d->o = to;
		d->o.z += d->eyeheight;
		d->vel = vec(0, 0, 0);
		d->falling = vec(0, 0, 0);
		d->resetinterp();
		lua_pushboolean(L, 1);
		return 1;
	}

	// signal(id, name, sender, prop): a signal of its own
	static int api_signal(lua_State *L)
	{
		rpgent *d = checkent(L, 1);
		const char *name = luaL_checkstring(L, 2);
		rpgent *sender = lua_isnoneornil(L, 3) ? NULL : checkent(L, 3);
		if(d) d->getsignal(name, lua_isnoneornil(L, 4) ? true : lua_toboolean(L, 4), sender);
		return 0;
	}

	// var(id, name[, value]): one of its locals, as the definitions set them
	static int api_var(lua_State *L)
	{
		rpgent *d = checkent(L, 1);
		const char *name = luaL_checkstring(L, 2);
		if(!d) return 0;
		if(lua_gettop(L) >= 3)
		{
			const char *v = luaL_tolstring(L, 3, NULL);
			setlocal(d, name, v);
			return 0;
		}
		const char *v = getlocal(d, name);
		if(!v) return 0;
		lua_pushstring(L, v);
		return 1;
	}

	// field(id, name[, value]): a field of what the entity is made of, by the
	// command of its definition (field(id, "scale") is r_trigger_scale for a
	// trigger), read or changed
	static int api_field(lua_State *L)
	{
		rpgent *d = checkent(L, 1);
		const char *field = luaL_checkstring(L, 2);
		if(!d) return 0;
		const char *kind = kindname(d);
		defformatstring(cmd, "r_%s_%s", kind, field);
		ident *id = getident(cmd);
		if(!id || id->type != ID_COMMAND) return luaL_error(L, "a %s has no field %s", kind, field);

		// the definitions' commands work on what is being loaded: this one
		rpgchar *oldc = game::loadingrpgchar; item *oldi = game::loadingitem;
		rpgobstacle *oldo = game::loadingrpgobstacle; rpgcontainer *oldn = game::loadingrpgcontainer;
		rpgplatform *oldp = game::loadingrpgplatform; rpgtrigger *oldt = game::loadingrpgtrigger;
		switch(d->type())
		{
			case ENT_CHAR: game::loadingrpgchar = (rpgchar *) d; break;
			case ENT_ITEM: game::loadingitem = (rpgitem *) d; break;
			case ENT_OBSTACLE: game::loadingrpgobstacle = (rpgobstacle *) d; break;
			case ENT_CONTAINER: game::loadingrpgcontainer = (rpgcontainer *) d; break;
			case ENT_PLATFORM: game::loadingrpgplatform = (rpgplatform *) d; break;
			case ENT_TRIGGER: game::loadingrpgtrigger = (rpgtrigger *) d; break;
		}
		tagval result;
		result.setnull();
		int nargs = lua_gettop(L) - 2;
		if(nargs > 0)
		{
			tagval args[4];
			nargs = min(nargs, 4);
			loopi(nargs)
			{
				int at = 3 + i;
				if(lua_type(L, at) == LUA_TBOOLEAN) args[i].setint(lua_toboolean(L, at));
				else if(lua_isinteger(L, at)) args[i].setint(int(lua_tointeger(L, at)));
				else if(lua_type(L, at) == LUA_TNUMBER) args[i].setfloat(float(lua_tonumber(L, at)));
				else args[i].setstr(newstring(luaL_checkstring(L, at)));
			}
			executeret(id, args, nargs, false, result);
		}
		else executeret(id, NULL, 0, true, result);
		game::loadingrpgchar = oldc; game::loadingitem = oldi;
		game::loadingrpgobstacle = oldo; game::loadingrpgcontainer = oldn;
		game::loadingrpgplatform = oldp; game::loadingrpgtrigger = oldt;

		int pushed = 1;
		switch(result.type)
		{
			case VAL_INT: lua_pushinteger(L, result.i); break;
			case VAL_FLOAT: lua_pushnumber(L, result.f); break;
			case VAL_STR: case VAL_CSTR: case VAL_MACRO: lua_pushstring(L, result.getstr()); break;
			default: pushed = 0; break;
		}
		result.cleanup();
		return pushed;
	}

	/// the meter (src/engine/meter.cpp): the host times its own phases

	static int api_metering(lua_State *L) { lua_pushboolean(L, metering()); return 1; }

	// clock() -> microseconds, for measuring
	static int api_clock(lua_State *L)
	{
		using namespace std::chrono;
		lua_pushnumber(L, duration<double, std::micro>(steady_clock::now().time_since_epoch()).count());
		return 1;
	}

	// meter(path, us, calls)
	static int api_meter(lua_State *L)
	{
		meteradd(luaL_checkstring(L, 1), luaL_checknumber(L, 2), int(luaL_optinteger(L, 3, 1)));
		return 0;
	}

	static bool runfile(lua_State *L, const char *file, bool quiet);

	// import(path) -> what the game's file PATH.lua returns (includes/...)
	static int api_import(lua_State *L)
	{
		const char *name = luaL_checkstring(L, 1);
		defformatstring(file, "%s.lua", game::datapath(name));
		if(!runfile(L, file, false)) return luaL_error(L, "can't import \"%s\"", name);
		return 1;
	}

	/// the instruction budget

	static void budgethook(lua_State *L, lua_Debug *)
	{
		luaL_error(L, "ran out of its instruction budget (actorbudget %d)", actorbudget);
	}

	// budget(co, n): co may run n instructions until it next yields; 0 lifts it
	static int api_budget(lua_State *L)
	{
		lua_State *co = lua_tothread(L, 1);
		luaL_argcheck(L, co, 1, "coroutine expected");
		int n = int(luaL_optinteger(L, 2, actorbudget));
		if(n > 0) lua_sethook(co, budgethook, LUA_MASKCOUNT, n);
		else lua_sethook(co, NULL, 0, 0);
		return 0;
	}

	static void registerapi(lua_State *L)
	{
		static const luaL_Reg api[] =
		{
			{ "info", api_info }, { "pos", api_pos }, { "yaw", api_yaw }, { "size", api_size }, { "kind", api_kind }, { "state", api_state },
			{ "player", api_player }, { "relation", api_relation }, { "faction", api_faction },
			{ "intent", api_intent }, { "sees", api_sees }, { "near", api_near }, { "location", api_location },
			{ "nearest_location", api_nearest_location }, { "talker", api_talker },
			{ "apply", api_apply }, { "change_relation", api_change_relation }, { "say", api_say }, { "hold", api_hold },
			{ "save", api_save }, { "define_node", api_define_node },
			{ "budget", api_budget }, { "inventory", api_inventory },
			{ "find", api_find }, { "locals", api_locals }, { "import", api_import }, { "ref", api_ref }, { "here", api_here },
			{ "give", api_give }, { "take", api_take }, { "pickup", api_pickup }, { "loot", api_loot },
			{ "trade", api_trade }, { "fire", api_fire }, { "chat", api_chat }, { "signal", api_signal },
			{ "var", api_var }, { "field", api_field }, { "hurt", api_hurt }, { "place", api_place },
			{ "metering", api_metering }, { "clock", api_clock }, { "meter", api_meter },
			{ NULL, NULL }
		};
		luaL_newlib(L, api);
		lua_setglobal(L, "__actorapi");
	}

	/// calling the host

	static bool gethost(lua_State *L, const char *fn)
	{
		if(lua_getglobal(L, fn) == LUA_TFUNCTION) return true;
		lua_pop(L, 1);
		return false;
	}

	static void callhost(lua_State *L, int nargs, const char *what)
	{
		if(luacallprotected(L, nargs, what)) lua_pop(L, 1);
	}

	// loads a Lua file and leaves what it returns on the stack
	static bool runfile(lua_State *L, const char *file, bool quiet)
	{
		size_t len;
		char *buf = loadfile(path(file, true), &len, false);
		if(!buf)
		{
			if(!quiet) conoutf(CON_ERROR, "could not read Lua file \"%s\"", file);
			return false;
		}
		defformatstring(chunkname, "@%s", file);
		bool ok = !luaL_loadbufferx(L, buf, len, chunkname, "t");
		delete[] buf;
		if(!ok)
		{
			conoutf(CON_ERROR, "Lua: %s", lua_tostring(L, -1));
			lua_pop(L, 1);
			return false;
		}
		return luacallprotected(L, 0, file);
	}

	bool gamefileexists(const char *file)
	{
		string name;
		copystring(name, file);
		path(name);
		return fileexists(findfile(name, "r"), "r");
	}

	// first thing as the game's files are loaded (rpg.cpp's loadassets): the host
	void init()
	{
		lua_State *L = luastate();
		registerapi(L);
		if(runfile(L, HOST, false)) lua_pop(L, 1);
	}

	// last thing as they're loaded: the game's rules (DIR/rules.lua), then
	// what the host does once every type is known (dialogue)
	void loaded(const char *dir)
	{
		lua_State *L = luastate();
		// the game's Lua libraries (experience, calendar...)
		vector<char *> files;
		defformatstring(tools, "%s/tools", dir);
		listfiles(tools, "lua", files);
		files.sort();
		loopv(files)
		{
			defformatstring(file, "%s/%s.lua", tools, files[i]);
			if(runfile(L, file, false)) lua_pop(L, 1);
		}
		files.deletearrays();
		// what the game is: its maps, first map, version (gameinfo {...})
		defformatstring(info, "%s/game.lua", dir);
		if(gamefileexists(info)) runfile(info, true);
		// its rules, and its own parts of the HUD
		static const char *const last[] = { "rules", "hud" };
		loopi(sizeof(last) / sizeof(last[0]))
		{
			defformatstring(file, "%s/%s.lua", dir, last[i]);
			if(gamefileexists(file) && runfile(L, file, false)) lua_pop(L, 1);
		}
		if(gethost(L, "__actors_loaded")) callhost(L, 0, "actors loaded");
	}

	// a game file in Lua, in place of a .cfg. What it returns, if anything,
	// goes to the host with what is being loaded: an actor type (scripts), a
	// map's script (mapscripts), or a definition (an item, a character...),
	// whose fields are the r_* commands of what is being loaded
	bool runfile(const char *file, bool msg)
	{
		lua_State *L = luastate();
		if(!gethost(L, "__defs_apply")) return false;
		if(!runfile(L, file, !msg)) { lua_pop(L, 1); return false; }

		const char *context = "", *key = "";
		if(game::loadingscript) { context = "script"; key = game::loadingscript->key; game::loadingscript->lua = true; }
		else if(game::loadingmapscript) { context = "mapscript"; key = game::loadingmapscript->key; game::loadingmapscript->lua = true; }
		// the file's name, without folder or extension, names a definition
		string name;
		const char *base = strrchr(file, '/');
		copystring(name, base ? base + 1 : file);
		char *ext = strrchr(name, '.');
		if(ext) *ext = '\0';
		lua_pushstring(L, context);
		lua_pushstring(L, *key ? key : name);
		lua_pushstring(L, file);
		callhost(L, 4, file);
		return true;
	}

	// a map's signal, for its script in Lua: in the main state, at once
	void mapsignal(mapinfo *m, const char *sig, rpgent *sender)
	{
		lua_State *L = luastate();
		if(!gethost(L, "__maps_event")) return;
		lua_pushstring(L, m->script->key);
		lua_pushstring(L, sig);
		if(sender) lua_pushinteger(L, sender->uid); else lua_pushnil(L);
		lua_pushstring(L, m->name ? m->name : "");
		callhost(L, 4, "map event");
	}

	// a signal of an item in an inventory (used, equipped...): it belongs to
	// its owner, so it's answered in the main state, at once
	void itemsignal(item *it, const char *sig, rpgent *sender, int use)
	{
		static const char *const skip[] = { "attacksound", "update" };
		loopi(sizeof(skip) / sizeof(skip[0])) if(!strcmp(sig, skip[i])) return;
		script *s = it->getscript(use);
		if(!s->lua) s = it->getscript();
		lua_State *L = luastate();
		if(!gethost(L, "__items_event")) return;
		lua_pushstring(L, s->key);
		lua_pushstring(L, it->base ? it->base : "");
		lua_pushstring(L, sig);
		if(sender) lua_pushinteger(L, sender->uid); else lua_pushnil(L);
		lua_pushinteger(L, use);
		lua_pushinteger(L, it->charges);
		lua_pushinteger(L, it->quantity);
		callhost(L, 7, "item event");
	}

	static int simtick = 0, simacc = 0;

	void reset()
	{
		simtick = simacc = 0;
		goneuids().setsize(0);
		lua_State *L = luastate();
		if(gethost(L, "__actors_reset")) callhost(L, 0, "actors reset");
	}

	// one simulation tick: the host gets the actors on this map, by id, with
	// their distance to the player (to think more slowly far away)
	static void tick(int step)
	{
		lua_State *L = luastate();
		if(!gethost(L, "__actors_tick")) return;
		lua_pushinteger(L, ++simtick);
		lua_pushinteger(L, step);
		lua_newtable(L);
		lua_newtable(L);
		int n = 0;
		vec p = game::player1->feetpos();
		loopv(game::curmap->objs)
		{
			rpgent *d = game::curmap->objs[i];
			script *s = d->getscript();
			if(!s || !s->lua) continue;
			n++;
			lua_pushinteger(L, d->uid); lua_rawseti(L, -3, n);
			lua_pushnumber(L, d->feetpos().dist(p)); lua_rawseti(L, -2, n);
		}
		lua_newtable(L);
		loopv(goneuids()) { lua_pushinteger(L, goneuids()[i]); lua_rawseti(L, -2, i + 1); }
		goneuids().setsize(0);
		callhost(L, 5, "actors tick");
	}

	// from the game's update: as many fixed ticks as the time that went by
	// holds, a few at most so a long frame doesn't snowball
	void update()
	{
		if(!game::curmap) return;
		int step = max(1, 1000 / simrate);
		simacc += curtime;
		int ticks = 0;
		while(simacc >= step)
		{
			simacc -= step;
			if(++ticks > 4) { simacc = 0; break; }
			tick(step);
		}
	}

	// a signal of an actor's entity, as an event for its mailbox
	void signal(rpgent *d, const char *sig, rpgent *sender)
	{
		// these are the engine's business, not the actor's
		static const char *const skip[] = { "ai update", "attacksound", "update", "use", "equip", "dequip" };
		loopi(sizeof(skip) / sizeof(skip[0])) if(!strcmp(sig, skip[i])) return;

		lua_State *L = luastate();
		if(!gethost(L, "__actors_event")) return;
		lua_pushinteger(L, d->uid);
		lua_pushstring(L, sig);
		if(sender) lua_pushinteger(L, sender->uid); else lua_pushnil(L);
		int nargs = 3;
		if(!strcmp(sig, "hit"))
		{
			lua_pushinteger(L, hit_total);
			lua_pushboolean(L, hit_friendly);
			nargs += 2;
		}
		callhost(L, nargs, "actor event");
	}

	// before writing a saved game: each actor's memory into its locals
	void save()
	{
		lua_State *L = luastate();
		if(gethost(L, "__actors_save")) callhost(L, 0, "actors save");
	}
}

bool rpgexecfile(const char *cfgfile, bool msg)
{
	int lastflags = identflags;
	identflags &= ~IDF_PERSIST;
	bool ret;
	size_t len = strlen(cfgfile);
	string lua;
	if(len > 4 && len < sizeof(lua) && !strcmp(cfgfile + len - 4, ".cfg"))
	{
		copystring(lua, cfgfile);
		strcpy(&lua[len - 4], ".lua");
	}
	else lua[0] = '\0';
	// NAME.lua is used in place of NAME.cfg
	if(lua[0] && actors::gamefileexists(lua)) ret = actors::runfile(lua, msg);
	else ret = execfile(cfgfile, msg);
	identflags = lastflags;
	return ret;
}
