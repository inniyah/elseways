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

	static faction *getfaction(rpgent *d)
	{
		if(!d) return NULL;
		if(d->type() == ENT_CHAR) return ((rpgchar *) d)->faction;
		if(d->type() == ENT_CONTAINER) return ((rpgcontainer *) d)->faction;
		return NULL;
	}

	// as r_get_relationship in config/rpg/utility.cfg; false when either has no faction
	static bool relation(rpgent *a, rpgent *b, int &rel)
	{
		faction *fa = getfaction(a), *fb = getfaction(b);
		if(!fa || !fb) return false;
		rel = fa == fb ? 100 : min(fa->getrelation(fb->key), fb->getrelation(fa->key));
		return true;
	}

	static const char *relationname(int rel)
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

	// info(id) -> type, saved record, name; nothing when the entity is gone
	static int api_info(lua_State *L)
	{
		rpgent *d = checkent(L, 1);
		if(!d) return 0;
		script *s = d->getscript();
		lua_pushstring(L, s && s->key ? s->key : "");
		const char *saved = getlocal(d, "__actor");
		if(saved) lua_pushstring(L, saved); else lua_pushnil(L);
		lua_pushstring(L, d->getname() ? d->getname() : "");
		return 3;
	}

	static int api_pos(lua_State *L)
	{
		rpgent *d = checkent(L, 1);
		if(!d) return 0;
		pushvec(L, d->feetpos());
		return 1;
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

	// sees(id) -> { {id, kind, pos, dist, relation, alive}, ... }
	// For now a plain loop over the map with the characters' own sight test;
	// how it is answered may change (grid, PVS, caches) without the scripts
	// noticing.
	static int api_sees(lua_State *L)
	{
		rpgent *d = checkent(L, 1);
		lua_newtable(L);
		rpgchar *c = tochar(d);
		if(!c || !game::curmap) return 1;
		vec o = c->feetpos();
		int n = 0;
		loopv(game::curmap->objs)
		{
			rpgent *e = game::curmap->objs[i];
			if(e == d || !c->cansee(e)) continue;
			lua_createtable(L, 0, 6);
			lua_pushinteger(L, e->uid); lua_setfield(L, -2, "id");
			lua_pushstring(L, kindname(e)); lua_setfield(L, -2, "kind");
			pushvec(L, e->feetpos()); lua_setfield(L, -2, "pos");
			lua_pushnumber(L, e->feetpos().dist(o)); lua_setfield(L, -2, "dist");
			int rel;
			if(relation(d, e, rel)) { lua_pushstring(L, relationname(rel)); lua_setfield(L, -2, "relation"); }
			lua_pushboolean(L, e->state != CS_DEAD); lua_setfield(L, -2, "alive");
			lua_rawseti(L, -2, ++n);
		}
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
		if(d) game::hudline("%s: %s", d->getname() ? d->getname() : "?", text);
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

	// run(self, actor, code): CubeScript with self and actor set, as the
	// signals have them; for the main state's rules (experience and such)
	static int api_run(lua_State *L)
	{
		rpgent *self = checkent(L, 1);
		rpgent *other = lua_isnoneornil(L, 2) ? NULL : checkent(L, 2);
		const char *code = luaL_checkstring(L, 3);
		if(!self) return 0;
		uint *compiled = compilecode(code);
		rpgscript::doentscript(self, other, compiled);
		freecode(compiled);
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
			{ "info", api_info }, { "pos", api_pos }, { "kind", api_kind }, { "state", api_state },
			{ "player", api_player }, { "relation", api_relation }, { "faction", api_faction },
			{ "intent", api_intent }, { "sees", api_sees }, { "location", api_location },
			{ "nearest_location", api_nearest_location }, { "talker", api_talker },
			{ "apply", api_apply }, { "change_relation", api_change_relation }, { "say", api_say },
			{ "save", api_save }, { "run", api_run }, { "define_node", api_define_node },
			{ "budget", api_budget },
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
	static bool runfile(lua_State *L, const char *file, bool quiet = false)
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

	// with the game's other assets (rpg.cpp's loadassets): the host, the
	// actor types in DIR/scripts, and the game's rules in DIR/rules.lua
	void loadtypes(const char *dir)
	{
		lua_State *L = luastate();
		registerapi(L);
		if(!runfile(L, HOST)) return;
		lua_pop(L, 1);

		vector<char *> files;
		defformatstring(scriptdir, "%s/scripts", dir);
		listfiles(scriptdir, "lua", files);
		files.sort();
		loopv(files)
		{
			const char *key = game::queryhashpool(files[i]);
			script *s = game::scripts.access(key);
			if(s && !s->lua && (s->listeners.numelems || s->chat.numelems))
			{
				ERRORF("actor type \"%s\": there's both %s.cfg and %s.lua; using the .cfg", files[i], files[i], files[i]);
				continue;
			}
			if(!s) { s = &game::scripts[key]; s->key = key; }
			s->lua = true;

			defformatstring(file, "%s/%s.lua", scriptdir, files[i]);
			if(!gethost(L, "__actors_deftype")) break;
			lua_pushstring(L, key);
			if(!runfile(L, file)) { lua_pop(L, 2); continue; }
			callhost(L, 2, file);
		}
		files.deletearrays();

		defformatstring(rules, "%s/rules.lua", dir);
		if(fileexists(path(rules, true), "r") && runfile(L, rules)) lua_pop(L, 1);

		if(gethost(L, "__actors_loaded")) callhost(L, 0, "actors loaded");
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
