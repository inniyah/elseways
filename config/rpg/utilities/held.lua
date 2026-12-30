-- What the player holds: one of the items they carry that can be used on
-- things (hold = true in items/BASE.lua: a key, a letter, a tool), chosen
-- with the cross (left and right) and used with its button on what is in
-- front of them (the same thing the interact button would talk to, take or
-- open), or on nothing.
--
-- Using it (game.use_on, config/rpg/actors.lua): the thing's type answers,
-- if it has on.use_item (an event with by and item: see
-- games/platformer/scripts/old barrel.lua); else the item's own script, if it
-- has on.use_on; else the player says that it does nothing.
--
-- A game loads it among its utilities (game.lua: utilities = { "held" });
-- the controls call held.use() and held.cycle(1 or -1)
-- (config/rpg/gamepad.cfg). Which item is held is the player's local
-- "held", so saved games keep it; it is seen in their hand (world.holdmodel:
-- hold = { mdl = ..., tag = ... } in the item, or its own model). A new item to hold is shown for a while
-- and, if nothing is held, taken in hand.

local e = engine

held = held or {}
held.noticetime = held.noticetime or 3000 -- how long "Got: ..." stays (ms)

local seen, seenby = {}, nil -- base -> how many the player had last time; who
local notice, noticeat = nil, 0

-- the items the player can hold, in the order they carry them
function held.list()
	local p = world.player()
	if not p then return {} end
	local out, got = {}, {}
	for _, it in ipairs(world.inventory(p)) do
		if not got[it.base] and it.quantity > 0 and world.holdable(it.base) then
			got[it.base] = true
			out[#out + 1] = it.base
		end
	end
	return out
end

-- the item held (its base), and where it is in the list; nil if none
function held.current()
	local p = world.player()
	if not p then return nil end
	local list = held.list()
	local cur = game.var(p, "held")
	for i, b in ipairs(list) do if b == cur then return b, i, list end end
	-- what was held is gone: the first, or nothing
	if list[1] then game.setvar(p, "held", list[1]) return list[1], 1, list end
	if cur ~= nil and cur ~= "" then game.setvar(p, "held", "") end
	return nil, 0, list
end

function held.cycle(dir)
	local p = world.player()
	local cur, i, list = held.current()
	if not cur or #list < 2 then return end
	i = (i - 1 + (dir or 1)) % #list + 1
	game.setvar(p, "held", list[i])
end

function held.use()
	local p = world.player()
	local cur = held.current()
	if not p or not cur then return end
	local target = world.ref("hover")
	if game.use_on(p, cur, target) then return end
	game.say(p, target and "That does nothing." or "Nothing to use it on here.", 1800)
end

-- what is new to hold, since last time
local function watch()
	local p = world.player()
	if not p then return end
	local now = {}
	for _, it in ipairs(world.inventory(p)) do
		if world.holdable(it.base) then now[it.base] = (now[it.base] or 0) + it.quantity end
	end
	-- (another player, after loading: only what they have now)
	local fresh = p ~= seenby
	seenby = p
	for base, n in pairs(now) do
		if not fresh and n > (seen[base] or 0) then
			notice, noticeat = "Got: " .. world.itemname(base), world.time()
			if (game.var(p, "held") or "") == "" then game.setvar(p, "held", base) end
		end
	end
	seen = now
end

local function label(name, default)
	local v = e.getalias("label_" .. name)
	return (v and v ~= "") and v or default
end

-- whether it is dark out: night, by the day and night script (a light
-- with night = true is lit only then); dark always without it
function held.dark()
	if type(daynight_hour) ~= "function" or type(daynight) ~= "table" then return true end
	local h = daynight_hour()
	return h < (daynight.sunrise or 6) + 0.5 or h > (daynight.sunset or 19.5) - 0.5
end

-- what the player is seen holding: the held item's model in their hand
-- (world.holdmodel), and its light (a lantern's: at night, if it says so),
-- changed only when it changes
local shown, shownby, shownat = nil, nil, 0
local function show()
	local p = world.player()
	if not p then return end
	local cur = held.current()
	local mdl, tag, light = nil, nil, nil
	if cur then mdl, tag, light = world.holdmodel(cur, world.lit(p, cur)) end
	if light and light.night and not held.dark() then light = nil end
	local now = tostring(mdl) .. "|" .. tostring(tag) .. "|" .. (light and tostring(light.radius) or "")
	-- (and again every second: a map or a saved game loaded holds nothing)
	if now == shown and p == shownby and math.abs(world.time() - shownat) < 1000 then return end
	shown, shownby, shownat = now, p, world.time()
	game.hold(p, mdl, tag, light)
end

-- bottom left: the item in hand, how to use it and change it; above it, a
-- new item for a while. Not in a conversation.
e.r_hud("held", handler(function()
	watch()
	show()
	if e.r_chatting() ~= 0 then return end
	local x, y = 40, e.hud_bottom - 150
	if notice and world.time() - noticeat < held.noticetime then
		e.r_hud_text(x, y - 56, 0.8, 0xFFE080, notice)
	end
	local cur, i, list = held.current()
	if not cur then return end
	e.r_hud_solid(x - 16, y - 12, 480, 118, 0xA0101820)
	e.r_hud_text(x, y, 1, 0xFFFFFF, world.itemname(cur))
	local verb = "Use"
	if world.lightable(cur) then verb = world.lit(world.player(), cur) and "Put out" or "Light" end
	local hint = "[" .. label("use", "Y") .. "] " .. verb
	if #list > 1 then hint = hint .. string.format("    [%s] %d/%d", label("cycle", "Left/Right"), i, #list) end
	e.r_hud_text(x, y + 56, 0.6, 0xC0C0C0, hint)
end))
