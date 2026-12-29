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
H.types, H.resolved, H.rules = {}, {}, {}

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

function __actors_deftype(name, def)
	if type(def) ~= "table" then report("scripts/%s.lua must return actor { ... }", name) return end
	H.types[name] = def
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
function Actor:name() return select(3, api.info(self.id)) end
function Actor:health() return select(2, api.state(self.id)) end
function Actor:state() return (api.state(self.id)) end
function Actor:alive() return api.state(self.id) == "alive" end
function Actor:intent() return api.intent(self.id) end
function Actor:sees() return api.sees(self.id) end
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
function Actor:animate(anim, ms) ask(self.id, "animate", anim, ms) end
function Actor:say(text) ask(self.id, "say", tostring(text)) end
function Actor:tell(id, data) ask(self.id, "tell", id, data) end
function Actor:emit(name, data) ask(self.id, "emit", name, data) end
function Actor:after(ms, name)
	self.timers[#self.timers + 1] = { at = H.now + ms, name = name or "timer" }
end

-- think's way to wait: wait(seconds), or wait() for the next turn
function wait(seconds) return coroutine.yield(seconds or 0) end

world = {}
function world.pos(id) return api.pos(id) end
function world.kind(id) return api.kind(id) end
function world.name(id) return select(3, api.info(id)) end
function world.alive(id) return api.state(id) == "alive" end
function world.relation(a, b) return api.relation(a, b) end
function world.faction(id) return api.faction(id) end
function world.location(tag) return api.location(tag) end
function world.nearest_location(pos) return api.nearest_location(pos.x, pos.y, pos.z) end
function world.player() return api.player() end
function world.time() return H.now end
function world.change_relation(a, b, delta) ask(a, "change_relation", b, delta) end

------------------------------------------------------------------------------
-- events

local function post(a, ev)
	local box = a.box
	-- touching lasts: one collide with each thing a tick is enough
	if ev.name == "collide" then
		for _, e in ipairs(box) do if e.name == "collide" and e.with == ev.with then return end end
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

-- CubeScript with self and actor set, for the rules: run_as(self, actor, code)
function run_as(self, other, code) return api.run(self, other, code) end

local function dialoguefor(a)
	local main = a.def.dialogue.main
	return main and a.def.talk ~= false
end

-- a signal of an actor's entity; it reaches the actor on its next tick
function __actors_event(id, sig, sender, amount, friendly)
	local a = ensure(id)
	if not a then return end
	local ev = { name = sig }
	if sig == "hit" then ev.from, ev.amount, ev.friendly = sender, amount or 0, friendly or false
	elseif sig == "collide" then ev.with = sender
	elseif sig == "interact" then ev.by = sender
	elseif sig == "death" then ev.by = sender
	elseif sig == "lost" then ev.id = sender
	else ev.from = sender end
	post(a, ev)

	-- the main state's part: talking, and the rules
	if sig == "interact" and sender == api.player() and dialoguefor(a) and a:alive() then
		local _, rel = api.relation(id, sender)
		if rel ~= "hostile" then api.run(id, sender, "r_chat self main") end
	elseif sig == "death" then
		a.co = nil
		fire("actor_death", { id = id, by = sender, type = a.type, def = a.def, mem = a.mem })
	end
end

------------------------------------------------------------------------------
-- the tick

local function resolveplace(self, place)
	local t = type(place)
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
function apply.say(id, text) api.say(id, text) return true end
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

local function think(a, tick, dist)
	local f = a.def.think
	if not f or a.co == false then return end
	if (tick + a.id) % rhythm(a, dist) ~= 0 or H.now < a.wake then return end
	if api.state(a.id) == "dead" then return end
	if not a.co then a.co = coroutine.create(function(self) f(self) end) end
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
end

function __actors_tick(tick, step, ids, dists, gone)
	H.tick, H.now = tick, H.now + step
	for _, id in ipairs(gone) do H.inst[id] = nil end

	local order = {}
	for i, id in ipairs(ids) do order[i] = i end
	table.sort(order, function(x, y) return ids[x] < ids[y] end)
	for _, i in ipairs(order) do
		local a = ensure(ids[i])
		if a then
			deliver(a)
			think(a, tick, dists[i])
		end
	end
	applyall()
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
	for i, reply in ipairs(n.replies or {}) do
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
	local reply = n and n.replies and n.replies[tonumber(i)]
	if reply and reply.action then
		local ok, err = pcall(reply.action, a, api.player())
		if not ok then report("%s dialogue %s: %s", tname, tostring(node), tostring(err)) end
	end
end
