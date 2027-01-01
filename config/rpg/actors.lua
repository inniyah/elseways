-- The actor host: actors are the entities whose script is a Lua file,
-- scripts/NAME.lua in the game's folder, which returns its definition:
--
--   return actor {
--   	base = "default critter",              -- optional: what it builds on
--   	think = function(self) ... end,        -- its life: a coroutine
--   	on = { hit = function(self, ev) ... end },  -- answers to events
--   	dialogue = { main = { text = "...", replies = { { "Bye" } } } },
--   	xp = 50,                               -- optional, for the rules
--   }
--
-- The engine (src/rpggame/rpgactors.cpp) loads this file, then the types,
-- then the game's rules.lua, and calls the __actors_* functions below: a
-- fixed tick (simrate, 20 a second), events, saving. The design is in
-- docs/architecture.md: Lua proposes, C++ decides. What an actor asks for is
-- queued and applied once per tick in id order; a refusal comes back as a
-- "failed" event. Each actor runs on an instruction budget (actorbudget).
--
-- self.mem is the actor's memory: data only (numbers, strings, booleans and
-- tables of them), and the only part saved. The coroutine isn't saved: after
-- loading a game, think starts again, so write it to pick up from mem.
--
-- For now everything runs in the main state, on the main thread.

local api = __actorapi

-- what lives on across reloads of this file (r_rehash) lives here
local H = rawget(_G, "__actors_host") or { inst = {}, tick = 0, now = 0, queue = {}, seq = 0 }
__actors_host = H
H.types, H.resolved, H.rules, H.maps, H.imports, H.categories = {}, {}, {}, {}, {}, {}

local function report(fmt, ...) print(string.format("^f3actors: " .. fmt, ...)) end

-- marks a definition; the engine registers it under the file's name
function actor(def)
	if type(def) ~= "table" then error("actor{...} takes a table", 2) end
	return def
end

------------------------------------------------------------------------------
-- data-only text: memory is saved as a Lua table literal, and read back with
-- a parser of its own (never load()), so a saved game can't run code

local function quote(s)
	return '"' .. s:gsub('[%c"\\]', function(c)
		if c == '"' then return '\\"' elseif c == '\\' then return '\\\\' end
		return string.format("\\%03d", c:byte())
	end) .. '"'
end

local function keyless(a, b)
	local ta, tb = type(a), type(b)
	if ta ~= tb then return ta < tb end
	return a < b
end

local function serialize(v, out, path, seen)
	local t = type(v)
	if t == "nil" then out[#out + 1] = "nil"
	elseif t == "boolean" then out[#out + 1] = tostring(v)
	elseif t == "number" then
		if math.type(v) == "integer" then out[#out + 1] = string.format("%d", v)
		elseif v ~= v or v == math.huge or v == -math.huge then error(path .. " is not a finite number")
		else out[#out + 1] = string.format("%.17g", v) end
	elseif t == "string" then out[#out + 1] = quote(v)
	elseif t == "table" then
		if seen[v] then error(path .. " refers to itself") end
		seen[v] = true
		local keys = {}
		for k in pairs(v) do
			local kt = type(k)
			if kt ~= "string" and kt ~= "number" then error(path .. " has a " .. kt .. " key") end
			keys[#keys + 1] = k
		end
		table.sort(keys, keyless)
		out[#out + 1] = "{"
		for i, k in ipairs(keys) do
			if i > 1 then out[#out + 1] = "," end
			out[#out + 1] = "["
			serialize(k, out, path, seen)
			out[#out + 1] = "]="
			serialize(v[k], out, path .. "." .. tostring(k), seen)
		end
		out[#out + 1] = "}"
		seen[v] = nil
	else error(path .. " is a " .. t .. ": memory holds data only") end
end

local function todata(v)
	local out = {}
	serialize(v, out, "mem", {})
	return table.concat(out)
end

local function fromdata(s)
	local pos = 1
	local function fail(what) error(string.format("bad saved data at %d: %s", pos, what), 0) end
	local function space() pos = s:find("[^%s]", pos) or #s + 1 end
	local value
	local function str()
		local buf = {}
		pos = pos + 1
		while true do
			local c = s:sub(pos, pos)
			if c == "" then fail("unfinished string")
			elseif c == '"' then pos = pos + 1 break
			elseif c == "\\" then
				local n = s:sub(pos + 1, pos + 1)
				if n:match("%d") then
					local d = s:match("^%d%d?%d?", pos + 1)
					buf[#buf + 1] = string.char(tonumber(d))
					pos = pos + 1 + #d
				else
					buf[#buf + 1] = n == "n" and "\n" or n == "t" and "\t" or n
					pos = pos + 2
				end
			else buf[#buf + 1] = c pos = pos + 1 end
		end
		return table.concat(buf)
	end
	function value()
		space()
		local c = s:sub(pos, pos)
		if c == "{" then
			pos = pos + 1
			local t, n = {}, 0
			while true do
				space()
				if s:sub(pos, pos) == "}" then pos = pos + 1 return t end
				local k
				if s:sub(pos, pos) == "[" then
					pos = pos + 1
					k = value()
					space()
					if s:sub(pos, pos) ~= "]" then fail("] expected") end
					pos = pos + 1
					space()
					if s:sub(pos, pos) ~= "=" then fail("= expected") end
					pos = pos + 1
				else
					local name = s:match("^[%a_][%w_]*%s*=", pos)
					if name then
						k = name:match("^[%a_][%w_]*")
						pos = pos + #name
					end
				end
				local v = value()
				if k == nil then n = n + 1 k = n end
				t[k] = v
				space()
				local sep = s:sub(pos, pos)
				if sep == "," or sep == ";" then pos = pos + 1
				elseif sep ~= "}" then fail(", or } expected") end
			end
		elseif c == '"' then return str()
		elseif s:find("^true", pos) then pos = pos + 4 return true
		elseif s:find("^false", pos) then pos = pos + 5 return false
		elseif s:find("^nil", pos) then pos = pos + 3 return nil
		else
			local num = s:match("^-?%d+%.?%d*[eE]?[-+]?%d*", pos)
			if not num or num == "" or num == "-" then fail("unexpected " .. (c == "" and "end" or c)) end
			pos = pos + #num
			return math.tointeger(tonumber(num)) or tonumber(num) or fail("bad number " .. num)
		end
	end
	local v = value()
	space()
	if pos <= #s then fail("text after the value") end
	return v
end

actors_data = { serialize = todata, parse = fromdata }

------------------------------------------------------------------------------
-- types

-- a type with what it takes from its base: think, dialogue and xp if it has
-- none of its own, and the answers in on that it doesn't give itself
local function resolve(name, depth)
	local r = H.resolved[name]
	if r then return r end
	local def = H.types[name]
	if not def then return nil end
	depth = depth or 0
	r = { name = name, on = {}, dialogue = {} }
	if def.base then
		local base = depth < 8 and resolve(def.base, depth + 1)
		if not base then report("%s: no base type \"%s\"", name, tostring(def.base))
		else
			for k, v in pairs(base) do r[k] = v end
			r.on, r.dialogue = {}, {}
			for k, v in pairs(base.on) do r.on[k] = v end
			for k, v in pairs(base.dialogue) do r.dialogue[k] = v end
		end
	end
	for k, v in pairs(def) do
		if k ~= "on" and k ~= "dialogue" and k ~= "base" then r[k] = v end
	end
	for k, v in pairs(def.on or {}) do r.on[k] = v end
	for k, v in pairs(def.dialogue or {}) do r.dialogue[k] = v end
	r.name = name
	H.resolved[name] = r
	return r
end

------------------------------------------------------------------------------
-- the game's files in Lua: a file NAME.lua stands in for NAME.cfg, and what
-- it returns is applied as what is being loaded

-- the engine's constants (config/rpg/enums.cfg): C.ATTACK_SLASH, C.SLOT_LHAND...
C = setmetatable({}, { __index = function(t, k)
	local v = tonumber(engine.getalias(k))
	if v == nil then
		local ev = engine[k]
		if type(ev) == "number" then v = ev end
	end
	if v == nil then error("no constant " .. tostring(k), 2) end
	t[k] = v
	return v
end })

-- import("includes/edible food"): what the game's file returns, loaded once
function import(name)
	local v = H.imports[name]
	if v == nil then
		v = api.import(name)
		if v == nil then v = false end
		H.imports[name] = v
	end
	return v or nil
end

-- definitions: each kind is the prefix of its commands, r_item_name and such
local function kind(k)
	return function(t)
		if type(t) ~= "table" then error(k .. "{...} takes a table", 2) end
		t.__kind = k
		return t
	end
end
for _, k in ipairs({ "item", "char", "container", "obstacle", "platform", "trigger",
	"ammo", "status", "effect", "faction", "merchant", "recipe" }) do _G[k] = kind(k) end
-- an item's uses: r_item_use_new_weapon, ..._consumable, ..._armour
for _, k in ipairs({ "weapon", "consumable", "armour" }) do _G[k] = kind(k) end
categories = kind("categories") -- { {"food", "Food"}, ... }: r_cat_new, by key
tips = kind("tips")             -- { "text", ... }: r_tip_new
globals = kind("globals")       -- { name = value, ... }: r_global_new
mapscript = kind("mapscript")   -- { on = { load = function(ev) ... end } }
gameinfo = kind("gameinfo")     -- game.lua: its maps, first map, version

local function category(v)
	if type(v) ~= "string" then return v end
	local c = H.categories[v]
	if not c then error("no category \"" .. v .. "\" (categories.lua)") end
	return c
end

local function arg(v)
	if v == true then return 1 elseif v == false then return 0 end
	return v
end

local function call(cmd, ...)
	local f = engine[cmd]
	if type(f) ~= "function" then error("there's no " .. cmd) end
	local args = table.pack(...)
	for i = 1, args.n do args[i] = arg(args[i]) end
	return f(table.unpack(args, 1, args.n))
end

-- not commands: what the host or the scripts use
-- (hold: an item the player can hold and use on things, config/rpg/utilities/held.lua)
local special = { __kind = true, uses = true, locals = true, data = true, statuses = true, hold = true }

-- each field is a command of the kind: name = "Apple" is r_item_name "Apple";
-- a list gives the arguments (spin = {0, 50, 4}); a field whose name
-- starts with add, or a list of lists, is called once for each entry
local function fields(prefix, def)
	local keys = {}
	for k in pairs(def) do
		if type(k) ~= "string" then error("a field without a name in a definition") end
		if not special[k] then keys[#keys + 1] = k end
	end
	table.sort(keys)
	for _, k in ipairs(keys) do
		local v, cmd = def[k], prefix .. k
		if k == "category" then v = category(v) end
		if type(v) == "table" then
			local each = k:sub(1, 3) == "add" or type(v[1]) == "table"
			if each then
				for _, e in ipairs(v) do
					if type(e) == "table" then
						if k == "setrate" then e = { category(e[1]), table.unpack(e, 2) } end
						call(cmd, table.unpack(e))
					else call(cmd, e) end
				end
			else call(cmd, table.unpack(v)) end
		elseif type(v) == "function" then error(k .. " is a function")
		else call(cmd, v) end
	end
end

local apply_kind = {}
function apply_kind.categories(def)
	for _, c in ipairs(def) do
		local key, name = c[1], c[2] or c[1]
		H.categories[key] = engine.r_cat_new(name)
	end
end
-- game.lua: gameinfo { maps = { side = "side", pathrun = "pathlevel" },
-- firstmap = "side", version = 1, compat = 1, friendlyfire = 1,
-- utilities = { "daynight" } }. A map's script may be { "name", flags = n }.
function apply_kind.gameinfo(def)
	for _, name in ipairs(def.utilities or {}) do engine.luafile("config/rpg/utilities/" .. name .. ".lua") end
	local maps = {}
	for map in pairs(def.maps or {}) do maps[#maps + 1] = map end
	table.sort(maps)
	for _, map in ipairs(maps) do
		local v = def.maps[map]
		if type(v) == "table" then engine.r_preparemap(map, v[1], v.flags or 0)
		else engine.r_preparemap(map, v, 0) end
	end
	if def.firstmap then engine.firstmap = def.firstmap end
	if def.version then engine.gameversion = def.version end
	if def.compat then engine.compatversion = def.compat end
	if def.friendlyfire then engine.friendlyfire = def.friendlyfire end
end
function apply_kind.tips(def) for _, t in ipairs(def) do engine.r_tip_new(t) end end
function apply_kind.globals(def)
	local names = {}
	for k in pairs(def) do if k ~= "__kind" then names[#names + 1] = k end end
	table.sort(names)
	for _, k in ipairs(names) do engine.r_global_new(k, tostring(arg(def[k]))) end
end

local function applydef(def, file)
	local k = def.__kind
	local f = apply_kind[k]
	if f then return f(def) end
	local prefix = "r_" .. k .. "_"
	fields(prefix, def)
	for _, use in ipairs(def.uses or {}) do
		call("r_item_use_new_" .. tostring(use.__kind))
		fields("r_item_use_", use)
		for _, st in ipairs(use.statuses or {}) do call("r_item_use_new_status", table.unpack(st)) end
	end
	for name, v in pairs(def.locals or {}) do engine.r_local_set("config", name, tostring(arg(v))) end
end

-- what a game file in Lua returned (src/rpggame/rpgactors.cpp)
function __defs_apply(v, context, key, file)
	if context == "script" then
		if type(v) ~= "table" then report("%s must return actor { ... }", file) return end
		H.types[key] = v
		H.resolved = {}
	elseif context == "mapscript" then
		if v == nil then return end -- it set its signals itself
		if type(v) ~= "table" or v.__kind ~= "mapscript" then report("%s must return mapscript { ... }", file) return end
		H.maps[key] = v
	elseif v ~= nil then
		if type(v) ~= "table" or not v.__kind then report("%s returned something that isn't a definition", file) return end
		local ok, err = pcall(applydef, v, file)
		if not ok then report("%s: %s", file, tostring(err)) end
	end
end

-- after all the types: their dialogue becomes nodes of the game's chat
function __actors_loaded()
	for name in pairs(H.types) do
		local r = resolve(name)
		if r then for node in pairs(r.dialogue) do api.define_node(name, node) end end
	end
	-- the instances keep their memory but take the new definitions
	for id, a in pairs(H.inst) do
		a.def = resolve(a.type) or a.def
		a.co = nil
	end
end

------------------------------------------------------------------------------
-- actors

local Actor = {}
Actor.__index = Actor

local function seed(id, name)
	local h = 0x2545F4914F6CDD1D
	for i = 1, #name do h = (h ~ name:byte(i)) * 0x100000001B3 end
	h = h ~ (id * 0x9E3779B97F4A7C15)
	return h ~= 0 and h or 1
end

local function ensure(id)
	local a = H.inst[id]
	if a then return a end
	local tname, saved = api.info(id)
	if not tname then return nil end
	local def = resolve(tname)
	if not def then return nil end
	a = setmetatable({ id = id, type = tname, def = def, mem = {}, box = {}, recent = {}, timers = {}, wake = 0 }, Actor)
	if saved then
		local ok, rec = pcall(fromdata, saved)
		if ok and type(rec) == "table" then
			a.mem = type(rec.mem) == "table" and rec.mem or {}
			a.rng = math.tointeger(rec.rng)
			for _, t in ipairs(type(rec.after) == "table" and rec.after or {}) do
				a.timers[#a.timers + 1] = { at = H.now + (tonumber(t[2]) or 0), name = tostring(t[1]) }
			end
		else report("actor %d (%s): its saved memory can't be read: %s", id, tname, tostring(rec)) end
	else
		-- the first time: its definition's locals (locals = {...}) start its memory
		for k, v in pairs(api.locals(id)) do a.mem[k] = math.tointeger(tonumber(v)) or tonumber(v) or v end
	end
	a.rng = a.rng or seed(id, tname)
	H.inst[id] = a
	return a
end

-- runs f(...) as a coroutine on the instruction budget; f may not wait
local function budgeted(a, what, f, ...)
	local co = coroutine.create(f)
	api.budget(co)
	local ok, err = coroutine.resume(co, ...)
	if ok and coroutine.status(co) ~= "dead" then ok, err = false, "can't wait here (only think waits)" end
	if not ok then report("actor %d (%s), %s: %s", a.id, a.type, what, tostring(err)) end
end

-- reads (the world as it is now)
function Actor:pos() return api.pos(self.id) end
function Actor:yaw() return api.yaw(self.id) end
function Actor:name() return select(3, api.info(self.id)) end
function Actor:health() return select(2, api.state(self.id)) end
function Actor:state() return (api.state(self.id)) end
function Actor:alive() return api.state(self.id) == "alive" end
function Actor:intent() return api.intent(self.id) end
-- what it sees: of a kind ("char") if given, within range (sightrange, 1024)
function Actor:sees(kind, range) return api.sees(self.id, kind, range) end
function Actor:relation(other) return select(2, api.relation(self.id, other)) end
function Actor:events() local r = self.recent self.recent = {} return r end

-- its own chance, the same on every run (xorshift64)
function Actor:rand(lo, hi)
	local x = self.rng
	x = x ~ (x << 13); x = x ~ (x >> 7); x = x ~ (x << 17)
	self.rng = x
	if lo == nil then return (x >> 11) * (1.0 / 9007199254740992.0) end
	if hi == nil then lo, hi = 1, lo end
	return lo + (x >> 1) % (hi - lo + 1)
end

-- requests: queued, applied at the end of the tick, in id order
local function ask(id, verb, ...)
	H.seq = H.seq + 1
	H.queue[#H.queue + 1] = { id = id, seq = H.seq, verb = verb, n = select("#", ...), ... }
end

function Actor:go(to) ask(self.id, "go", to) end
function Actor:patrol(places, opts) ask(self.id, "patrol", places, opts and opts.wait or 0) end
function Actor:follow(id, dist) ask(self.id, "follow", id, dist) end
function Actor:wander(center, radius) ask(self.id, "wander", center, radius or 64) end
function Actor:watch(id) ask(self.id, "watch", id) end
function Actor:attack(id) ask(self.id, "attack", id) end
function Actor:stop() ask(self.id, "stop") end
function Actor:flee(from, safe) ask(self.id, "flee", from, safe or 256) end
-- platforms: along their routes, or to a route point where they wait
-- (an arrived event); stop() stops them
function Actor:start() ask(self.id, "start") end
function Actor:move_to(tag) ask(self.id, "move_to", tag) end
-- any entity: turning round, so many degrees a second (0 stops it)
function Actor:spin(rate) ask(self.id, "spin", rate) end
-- a noise, heard by the actors within radius (a noise event)
function Actor:noise(radius, data) ask(self.id, "noise", radius, data) end
-- a character loses health (a trap): it hears of it as a hit
function Actor:hurt(target, amount) ask(self.id, "hurt", target, amount) end
-- puts something somewhere (a teleporter): place(target, pos)
function Actor:place(target, pos) ask(self.id, "place", target, pos) end
function Actor:animate(anim, ms) ask(self.id, "animate", anim, ms) end
-- a line said in passing, over its head for a while (ms: as long as it takes to read)
function Actor:say(text, ms) ask(self.id, "say", tostring(text), ms) end
function Actor:tell(id, data) ask(self.id, "tell", id, data) end
function Actor:emit(name, data) ask(self.id, "emit", name, data) end
-- the game's changes: give(item, n, to), take(item, n, from), pickup(by)
-- (an item in the world), loot() and trade() (their window, for the player),
-- fire() (a trigger), set(field, value), chat(node, with)
function Actor:give(base, n, to, equip) ask(self.id, "give", to or self.id, base, n or 1, equip) end
function Actor:take(base, n, from) ask(self.id, "take", from or self.id, base, n or 1) end
function Actor:pickup(by) ask(self.id, "pickup", by) end
function Actor:loot() ask(self.id, "loot") end
function Actor:trade() ask(self.id, "trade") end
function Actor:fire() ask(self.id, "fire") end
function Actor:set(field, value) ask(self.id, "set", field, value) end
function Actor:get(field) return game.get(self.id, field) end
function Actor:chat(node) ask(self.id, "chat", node) end
function Actor:amount(base) return world.amount(self.id, base) end

function Actor:after(ms, name)
	self.timers[#self.timers + 1] = { at = H.now + ms, name = name or "timer" }
end

-- think's way to wait: wait(seconds), or wait() for the next turn
function wait(seconds) return coroutine.yield(seconds or 0) end

world = {}
function world.pos(id) return api.pos(id) end
function world.yaw(id) return api.yaw(id) end
-- the size of its box: radius on the ground, and height from its feet
function world.size(id) return api.size(id) end
function world.kind(id) return api.kind(id) end
function world.name(id) return select(3, api.info(id)) end
function world.alive(id) return api.state(id) == "alive" end
function world.relation(a, b) return api.relation(a, b) end
function world.faction(id) return api.faction(id) end
function world.location(tag)
	if type(tag) == "string" then tag = world.place(tag) if not tag then return nil end end
	return api.location(tag)
end
-- a place of the map by its name: its location's tag. The tools name them
-- (tools/tiled_world.py: each square, each building and NAME door, the
-- locations), in the map's maplocations ("name=tag;...")
local placecache = { text = nil, tags = {} }
function world.place(name)
	local text = engine.getalias("maplocations") or ""
	if text ~= placecache.text then
		placecache.text, placecache.tags = text, {}
		for pname, tag in string.gmatch(text, "([^;=]+)=(%d+)") do placecache.tags[pname] = tonumber(tag) end
	end
	return placecache.tags[name]
end
function world.nearest_location(pos) return api.nearest_location(pos.x, pos.y, pos.z) end
function world.player() return api.player() end
function world.time() return H.now end
function world.change_relation(a, b, delta) ask(a, "change_relation", b, delta) end
function world.sees(id, kind, range) return api.sees(id, kind, range) end
-- what is within radius of pos, seen or not: world.near(pos, 256, "char")
function world.near(pos, radius, kind) return api.near(pos.x, pos.y, pos.z, radius, kind) end
function world.inventory(id) return api.inventory(id) end
function world.amount(id, base)
	local n = 0
	for _, it in ipairs(api.inventory(id)) do if it.base == base then n = n + it.quantity end end
	return n
end
function world.locals(id) return api.locals(id) end
-- the entity a CubeScript reference names ("player", "talker"...)
function world.ref(name) return api.ref(name) end
-- the entities on this map whose script is type: world.find("blacksmith stash")
function world.find(type) return api.find(type)[1] end
function world.find_all(type) return api.find(type) end
-- what is on this map: world.here("char"), or everything
function world.here(kind) return api.here(kind) end

------------------------------------------------------------------------------
-- game: the game's changes, at once. Only for the main state: the rules,
-- dialogue, map scripts, items in an inventory, and applying what actors
-- ask for. An actor asks for them instead (self:give(...)), and its request
-- is applied in its turn.

game = {}

local function num(v) return math.tointeger(tonumber(v)) or tonumber(v) or v end
local function done(ok, why) if ok == false then return false, why end return true end

-- a field of what an entity is made of, as it is now: game.get(id, "scale");
-- the fields are those of its definition (items/, critters/, triggers/...)
function game.get(id, field)
	local ok, v = pcall(api.field, id, field)
	if not ok then return nil, v end
	return num(v)
end
world.get = game.get

-- changes it: game.set(id, "scale", 0.5)
function game.set(id, field, value)
	local ok, err = pcall(api.field, id, field, arg(value))
	if not ok then return false, err end
	return true
end

function game.give(id, base, n, equip) return done(api.give(id, base, math.floor(n or 1), equip)) end
function game.take(id, base, n) return done(api.take(id, base, math.floor(n or 1))) end
function game.amount(id, base) return world.amount(id, base) end
function game.loot(id) return done(api.loot(id)) end
function game.trade(id) return done(api.trade(id)) end
function game.fire(id) return done(api.fire(id)) end
function game.chat(id, node) return done(api.chat(id, node or "main")) end
function game.hud(text) engine.hudline(tostring(text)) end
-- a line said in passing by id, over its head (ms: as long as it takes to read)
function game.say(id, text, ms) api.say(id, tostring(text), ms) end
-- what a character holds in sight: a model in its hand (tag: tag_rhand by
-- default, tag_lhand, tag_head; nil for nothing), and the light it gives,
-- if any: light = { radius = 96, colour = 0xFFC080 }
function game.hold(id, mdl, tag, light)
	light = type(light) == "table" and light or {}
	api.hold(id, mdl or "", tag, tonumber(light.radius) or 0, tonumber(light.colour) or 0xFFC080)
end
function game.hurt(id, amount, by) return done(api.hurt(id, amount, by)) end
-- puts an entity at a point, standing on it: game.place(id, {x, y, z})
function game.place(id, pos)
	local x, y, z = pos.x or pos[1], pos.y or pos[2], pos.z or pos[3]
	return done(api.place(id, x, y, z))
end
-- an entity's locals, which the definitions' locals = {...} set (the
-- player's experience...); saved with the game
function game.var(id, name) return num(api.var(id, name)) end
function game.setvar(id, name, value) api.var(id, name, tostring(arg(value))) end
-- a signal of its own, to the entity (and what it carries)
function game.signal(id, name, sender) api.signal(id, name, sender, true) end

function game.pickup(by, itemid)
	if not api.pos(itemid) then return false, "gone" end
	local base = select(4, api.info(itemid))
	local got, why = api.pickup(by, itemid)
	if got == false then return false, why end
	if got > 0 then
		local a = H.inst[itemid]
		local f = a and a.def.on.pickup
		if f then local ok, err = pcall(f, a, { name = "pickup", by = by, amount = got }) if not ok then report("actor %d (%s), on.pickup: %s", a.id, a.type, tostring(err)) end end
		H.fire("item_pickup", { by = by, item = base, amount = got })
	end
	return true
end

------------------------------------------------------------------------------
-- events

local function post(a, ev)
	local box = a.box
	-- touching lasts: one collide with each thing a tick is enough
	if ev.name == "collide" or ev.name == "step" then
		local who = ev.with or ev.by
		for _, e in ipairs(box) do if e.name == ev.name and (e.with or e.by) == who then return end end
	end
	if #box >= 64 then table.remove(box, 1) end
	box[#box + 1] = ev
end

-- the main state's rules: rule(name, function(ev) ... end); they hear the
-- actors' emit and the engine's own events (actor_death)
function rule(name, f)
	local list = H.rules[name] or {}
	H.rules[name] = list
	list[#list + 1] = f
end

local function fire(name, ev)
	for _, f in ipairs(H.rules[name] or {}) do
		local ok, err = pcall(f, ev)
		if not ok then report("rule %s: %s", name, tostring(err)) end
	end
end

H.fire = fire

-- a noise at pos: every actor within radius hears it (a noise event, with
-- pos, from, dist and data), on its next tick
function game.noise(pos, radius, from, data)
	for _, e in ipairs(api.near(pos.x, pos.y, pos.z, radius)) do
		if e.id ~= from then
			local a = ensure(e.id)
			if a then post(a, { name = "noise", pos = pos, from = from, dist = e.dist, data = data }) end
		end
	end
end


-- by uses the item base (one it carries) on target (an entity, or nil):
-- target's type answers it, if it has on.use_item (an event with by and
-- item, on its next tick); else the item's own script, if it has on.use_on
-- (at once, with the item for self, as in an inventory, and an event with
-- by and target: true if it did something). False if neither did.
function game.use_on(by, base, target)
	if world.amount(by, base) <= 0 then return false, "not carried" end
	local a = target and ensure(target)
	if a and a.def.on.use_item then
		post(a, { name = "use_item", by = by, item = base })
		return true
	end
	local idef = import("items/" .. base)
	local def = type(idef) == "table" and type(idef.script) == "string" and resolve(idef.script)
	local f = def and def.on.use_on
	if not f then return false end
	local it = { base = base, owner = by, quantity = world.amount(by, base),
		data = idef.data or {}, type = idef.script }
	local ok, did = pcall(f, it, { name = "use_on", by = by, target = target })
	if not ok then report("%s (%s), on.use_on: %s", idef.script, base, tostring(did)) return false end
	return did and true or false
end
-- whether an item can be held and used on things (hold = true in
-- items/BASE.lua, or a table: hold = { mdl = ..., tag = ... }, the model
-- seen in the hand, if not its own, and which hand)
function world.holdable(base)
	local idef = base and import("items/" .. base)
	return type(idef) == "table" and (idef.hold == true or type(idef.hold) == "table")
end
-- the model an item is seen held as, at which tag (tag_rhand...), and the
-- light it gives (hold = { light = { radius, colour, night } }: a table, or
-- nil). lit: as it is when lit (hold.lit = { mdl, light }), if it has that
function world.holdmodel(base, lit)
	local idef = base and import("items/" .. base)
	if type(idef) ~= "table" or not idef.hold then return nil end
	local h = type(idef.hold) == "table" and idef.hold or {}
	if lit and type(h.lit) == "table" then h = setmetatable(h.lit, { __index = h }) end
	return h.mdl or idef.mdl, h.tag or "tag_rhand", type(h.light) == "table" and h.light or nil
end
-- whether an item held can be lit and put out (hold.lit), and if it is lit
function world.lightable(base)
	local idef = base and import("items/" .. base)
	return type(idef) == "table" and type(idef.hold) == "table" and type(idef.hold.lit) == "table"
end
function world.lit(id, base) return (game.var(id, "lit " .. base) or 0) ~= 0 end
-- an item's name, from its definition (its base if it has none)
function world.itemname(base)
	local idef = base and import("items/" .. base)
	return type(idef) == "table" and idef.name or base
end

-- the node its dialogue starts at when the player interacts: talk = false
-- for none, a node's name, or function(self, player) giving one; "main"
-- by default, if there is one
local function dialoguefor(a, player)
	local talk = a.def.talk
	if talk == false then return nil end
	if type(talk) == "function" then
		local ok, node = pcall(talk, a, player)
		if not ok then report("actor %d (%s), talk: %s", a.id, a.type, tostring(node)) return nil end
		return node
	end
	if type(talk) == "string" then return talk end
	return a.def.dialogue.main and "main"
end

-- a signal of an actor's entity; it reaches the actor on its next tick
function __actors_event(id, sig, sender, amount, friendly)
	local a = ensure(id)
	if not a then return end
	local ev = { name = sig }
	if sig == "hit" then ev.from, ev.amount, ev.friendly = sender, amount or 0, friendly or false
	elseif sig == "collide" then ev.with = sender
	elseif sig == "interact" or sig == "step" then ev.by = sender
	elseif sig == "death" then ev.by = sender
	elseif sig == "lost" then ev.id = sender
	else ev.from = sender end
	post(a, ev)

	-- the main state's part: talking, and the rules
	if sig == "interact" and sender == api.player() and a:alive() then
		local _, rel = api.relation(id, sender)
		local node = rel ~= "hostile" and dialoguefor(a, sender)
		if node then game.chat(id, node) end
	elseif sig == "death" then
		a.co = nil
		fire("actor_death", { id = id, by = sender, type = a.type, def = a.def, mem = a.mem })
	end
end

------------------------------------------------------------------------------
-- the tick

local function resolveplace(self, place)
	local t = type(place)
	if t == "string" then
		local tag = world.place(place)
		if not tag then return nil, "no place called " .. place .. " on this map (maplocations)" end
		place, t = tag, "number"
	end
	if t == "number" then
		if place == 0 then local p = api.pos(self) return p and p.x, p and p.y, p and p.z, 8 end
		local p, r = api.location(place)
		if not p then return nil, "no location with tag " .. place end
		return p.x, p.y, p.z, r
	elseif t == "table" then
		if place.id then
			local p = api.pos(place.id)
			if not p then return nil, "no such entity" end
			return p.x, p.y, p.z, 8
		end
		local x, y, z = place.x or place[1], place.y or place[2], place.z or place[3]
		if type(x) == "number" and type(y) == "number" and type(z) == "number" then return x, y, z, place.radius or 8 end
	end
	return nil, "not a place: " .. tostring(place)
end

local apply = {}
function apply.go(id, to)
	local x, y, z = resolveplace(id, to)
	if not x then return false, y end
	return api.apply(id, "go", x, y, z)
end
function apply.patrol(id, places, waitms)
	if type(places) ~= "table" then return false, "places must be a list" end
	local args = {}
	for _, place in ipairs(places) do
		local x, y, z, r = resolveplace(id, place)
		if not x then return false, y end
		args[#args + 1] = x; args[#args + 1] = y; args[#args + 1] = z; args[#args + 1] = r
	end
	return api.apply(id, "patrol", math.tointeger(waitms) or math.floor(waitms), table.unpack(args))
end
function apply.wander(id, center, radius)
	local x, y, z = resolveplace(id, center)
	if not x then return false, y end
	return api.apply(id, "wander", x, y, z, math.floor(radius))
end
function apply.follow(id, target, dist) return api.apply(id, "follow", target, dist) end
function apply.watch(id, target) return api.apply(id, "watch", target) end
function apply.attack(id, target) return api.apply(id, "attack", target) end
function apply.stop(id) return api.apply(id, "stop") end
function apply.animate(id, anim, ms) return api.apply(id, "animate", anim, ms) end
function apply.say(id, text, ms) api.say(id, text, ms) return true end
function apply.tell(id, target, data)
	local t = ensure(target)
	if not t then return false, "no such actor" end
	post(t, { name = "message", from = id, data = data })
	return true
end
function apply.emit(id, name, data)
	fire(name, { from = id, data = data })
	return true
end
function apply.flee(id, from, safe) return api.apply(id, "flee", from, safe) end
function apply.start(id) return api.apply(id, "start") end
function apply.move_to(id, tag) return api.apply(id, "move_to", math.floor(tag)) end
function apply.spin(id, rate) return api.apply(id, "spin", rate) end
function apply.noise(id, radius, data)
	local p = api.pos(id)
	if not p then return false, "gone" end
	game.noise(p, radius, id, data)
	return true
end
function apply.hurt(id, target, amount) return game.hurt(target, amount, id) end
function apply.place(id, target, pos) return game.place(target, pos) end
function apply.give(id, to, base, n, equip) return game.give(to, base, n, equip) end
function apply.take(id, from, base, n) return game.take(from, base, n) end
function apply.pickup(id, by) return game.pickup(by, id) end
function apply.loot(id) return game.loot(id) end
function apply.trade(id) return game.trade(id) end
function apply.fire(id) return game.fire(id) end
function apply.set(id, field, value) return game.set(id, field, value) end
function apply.chat(id, node) return game.chat(id, node) end
function apply.change_relation(id, other, delta)
	api.change_relation(id, other, math.floor(delta))
	return true
end

local function applyall()
	local q = H.queue
	H.queue = {}
	table.sort(q, function(a, b) if a.id ~= b.id then return a.id < b.id end return a.seq < b.seq end)
	for _, r in ipairs(q) do
		local f = apply[r.verb]
		local ok, ok2, why = pcall(f, r.id, table.unpack(r, 1, r.n))
		if not ok then ok2, why = false, ok2 end
		if not ok2 then
			local a = H.inst[r.id]
			if a then post(a, { name = "failed", intent = r.verb, reason = tostring(why or "refused") }) end
		end
	end
end

local function deliver(a)
	local due = {}
	for i = #a.timers, 1, -1 do
		local t = a.timers[i]
		if t.at <= H.now then due[#due + 1] = t table.remove(a.timers, i) end
	end
	table.sort(due, function(x, y) if x.at ~= y.at then return x.at < y.at end return x.name < y.name end)
	for _, t in ipairs(due) do post(a, { name = "timer", timer = t.name }) end

	local box = a.box
	if #box == 0 then return end
	a.box = {}
	for _, ev in ipairs(box) do
		local recent = a.recent
		if #recent >= 64 then table.remove(recent, 1) end
		recent[#recent + 1] = ev
		local f = a.def.on[ev.name]
		if f then
			-- on.timer gets the timer's own name as ev.name
			local arg = ev
			if ev.name == "timer" then arg = { name = ev.timer } end
			budgeted(a, "on." .. ev.name, f, a, arg)
		end
		if ev.name == "arrived" or ev.name == "spawn" then a.wake = 0 end
	end
end

local function rhythm(a, dist)
	if a.def.rhythm then return a.def.rhythm end
	if dist > 1024 then return 10 elseif dist > 512 then return 4 end
	return 2
end

-- resumes its think if it's its turn; true if it did
local function think(a, tick, dist)
	local f = a.def.think
	if not f or a.co == false then return false end
	if (tick + a.id) % rhythm(a, dist) ~= 0 or H.now < a.wake then return false end
	if api.state(a.id) == "dead" then return false end
	if not a.co then
		-- the first time, each starts at its own moment within half a second:
		-- actors made together would otherwise think in the same ticks, and
		-- wait(0.5) would keep them together (a spike of time every few frames)
		if not a.started then
			a.started = true
			a.wake = H.now + (a.id * 7919) % 500
			return false
		end
		a.co = coroutine.create(function(self) f(self) end)
	end
	api.budget(a.co)
	local ok, w = coroutine.resume(a.co, a)
	if not ok then
		report("actor %d (%s), think: %s (it stops thinking)", a.id, a.type, tostring(w))
		a.co = false
	elseif coroutine.status(a.co) == "dead" then
		a.co = false -- think came to its end
	else
		a.wake = H.now + math.floor((tonumber(w) or 0) * 1000)
	end
	return true
end

function __actors_tick(tick, step, ids, dists, gone)
	H.tick, H.now = tick, H.now + step
	for _, id in ipairs(gone) do H.inst[id] = nil end

	local order = {}
	for i, id in ipairs(ids) do order[i] = i end
	table.sort(order, function(x, y) return ids[x] < ids[y] end)
	-- with the meter on, each phase's time, and thinking by type
	local metering = api.metering()
	if not metering then
		for _, i in ipairs(order) do
			local a = ensure(ids[i])
			if a then
				deliver(a)
				think(a, tick, dists[i])
			end
		end
		applyall()
		return
	end

	local clock = api.clock
	local evus, evn, thinkus, thinkn, types = 0, 0, 0, 0, {}
	for _, i in ipairs(order) do
		local a = ensure(ids[i])
		if a then
			local t0 = clock()
			local pending = #a.box
			deliver(a)
			local t1 = clock()
			local thought = think(a, tick, dists[i])
			local t2 = clock()
			evus, evn = evus + (t1 - t0), evn + pending
			if thought then
				thinkus, thinkn = thinkus + (t2 - t1), thinkn + 1
				local t = types[a.type]
				if not t then t = { 0, 0 } types[a.type] = t end
				t[1], t[2] = t[1] + (t2 - t1), t[2] + 1
			end
		end
	end
	local t0 = clock()
	local n = #H.queue
	applyall()
	api.meter("world/actors/events", evus, evn)
	api.meter("world/actors/think", thinkus, thinkn)
	for name, t in pairs(types) do api.meter("world/actors/think/" .. name, t[1], t[2]) end
	api.meter("world/actors/apply", clock() - t0, n)
end

function __actors_reset()
	H.inst, H.queue, H.tick, H.now, H.seq = {}, {}, 0, 0, 0
end

-- before saving: memory, chance and pending timers, as data, into the locals
function __actors_save()
	for id, a in pairs(H.inst) do
		local after = {}
		for _, t in ipairs(a.timers) do after[#after + 1] = { t.name, math.max(0, t.at - H.now) } end
		local ok, text = pcall(todata, { mem = a.mem, rng = a.rng, after = after })
		if ok then api.save(id, text)
		else report("actor %d (%s): its memory can't be saved: %s", id, a.type, tostring(text)) end
	end
end

------------------------------------------------------------------------------
-- dialogue: the game's chat window asks for a node's text and replies;
-- a node is { text = "..." or function(self, player), replies = { reply... } }
-- and a reply { "what the player says", "next node" or nil,
--               when = function(self, player) -> show it?, action = function(self, player) }

local function talking(tname, node)
	tname, node = tostring(tname), tostring(node)
	local id = api.talker()
	local a = id and ensure(id)
	local r = resolve(tname)
	return a, r and r.dialogue[node]
end

function __actors_dialogue_text(tname, node)
	local a, n = talking(tname, node)
	if not n then return "" end
	local text = n.text
	if type(text) == "function" then
		local ok, t = pcall(text, a, api.player())
		if not ok then report("%s dialogue %s: %s", tname, node, tostring(t)) return "" end
		text = t
	end
	return tostring(text or "")
end

function __actors_dialogue_open(tname, node)
	local a, n = talking(tname, node)
	if not n then return end
	local replies = n.replies or {}
	if type(replies) == "function" then
		local ok, r = pcall(replies, a, api.player())
		if not ok then report("%s dialogue %s: %s", tname, node, tostring(r)) r = {} end
		replies = r
		n.__replies = r -- what the player chooses from, for the reply
	end
	for i, reply in ipairs(replies) do
		local show = true
		if reply.when then
			local ok, s = pcall(reply.when, a, api.player())
			show = ok and s
		end
		if show then
			engine.r_response(tostring(reply[1] or reply.text or "..."), tostring(reply[2] or reply.go or ""),
				string.format("luacall __actors_dialogue_reply %s %s %d", engine.escape(tname), engine.escape(node), i))
		end
	end
end

function __actors_dialogue_reply(tname, node, i)
	local a, n = talking(tname, tostring(node))
	local list = n and n.replies
	if type(list) == "function" then
		list = n.__replies
		if not list then local ok, r = pcall(n.replies, a, api.player()) list = ok and r or {} end
	end
	local reply = list and list[tonumber(i)]
	if reply and reply.action then
		local ok, err = pcall(reply.action, a, api.player())
		if not ok then report("%s dialogue %s: %s", tname, tostring(node), tostring(err)) end
	end
end

------------------------------------------------------------------------------
-- maps: mapscripts/NAME.lua returns mapscript { on = { load = function(ev) ... } };
-- ev has name, map (the map's name) and from (who sent it, if anyone).
-- They run in the main state: a map's rules may change the game at once.

function __maps_event(key, sig, sender, mapname)
	local m = H.maps[key]
	local f = m and m.on and m.on[sig]
	if not f then return end
	local ok, err = pcall(f, { name = sig, map = mapname, from = sender })
	if not ok then report("mapscripts/%s.lua, on.%s: %s", key, sig, tostring(err)) end
end

------------------------------------------------------------------------------
-- items in an inventory: their type's on answers too, with an item for self:
-- { base, owner (who carries it, or who uses it), use, charges, quantity,
--   data (the data table of items/BASE.lua) }. In the main state, at once.

function __items_event(key, base, sig, sender, use, charges, quantity)
	local def = resolve(key)
	local f = def and def.on[sig]
	if not f then return end
	local idef = base ~= "" and import("items/" .. base)
	local it = { base = base, owner = sender, use = use, charges = charges, quantity = quantity,
		data = type(idef) == "table" and idef.data or {}, type = key }
	local ok, err = pcall(f, it, { name = sig, by = sender })
	if not ok then report("%s (%s), on.%s: %s", key, base, sig, tostring(err)) end
end

------------------------------------------------------------------------------
-- the view (src/rpggame/rpgview.cpp, the view's modes): which it is, and a
-- script's say in it. The modes are side (a street seen from the side),
-- path (a path of the world, from beside it), area (a square, a yard),
-- interior (a building by storeys), chase (open ground, the camera near
-- and behind the player) and map (the whole world from high up);
-- the map's sites say which each is, and the view follows the player's
-- with a margin. A script can ask for one, at once, for a cut scene or
-- the like:
--   view.mode()                  the mode, and the site the player is on
--   view.force("interior", ms)   that mode, until view.force(nil); ms: how
--                                long the camera takes to go there (left
--                                out: viewblendtime; 0: a cut)
--   view.forced()                what the script asked for, or nil
--   view.map(true or false)      the map's view, or out of it (nil: the other)
--   view.set("side", "dist", 400)  one of a mode's variables (pitch, dist,
--                                height, fov, and the mode's own: sidecut,
--                                interiorstorey...): side, path, area,
--                                yard, chase, interior, map
--   view.get("side", "dist")
-- A new map lets go of what the script asked for.

view = {}

local MODES = { side = true, path = true, area = true, yard = true, chase = true, interior = true, map = true }

function view.mode()
	local site = engine.viewsite
	return engine.viewmode, site ~= "" and site or nil
end

function view.force(mode, ms)
	engine.viewforce(mode or "", ms or -1)
end

function view.forced()
	local f = engine.viewforced()
	return f ~= "" and f or nil
end

function view.map(on)
	if on == nil then engine.viewmap() else engine.viewmap(on and 1 or 0) end
end

local function modevar(mode, name)
	if not MODES[mode] then error("view: no mode '" .. tostring(mode) .. "' (side, path, area, yard, chase, interior, map)", 3) end
	-- sidecut as well as cut
	if string.sub(name, 1, #mode) == mode then return name end
	return mode .. name
end

function view.set(mode, name, value)
	engine[modevar(mode, name)] = value
end

function view.get(mode, name)
	return engine[modevar(mode, name)]
end
