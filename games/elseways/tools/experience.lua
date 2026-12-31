-- A standard experience system: killing things (rules.lua) and quests give
-- experience, and levels grant stat and skill points to spend.
--
-- A character taking part keeps experience, level, statpoints and
-- skillpoints in its locals (the player's are in player.lua). Each level
-- needs level * (level + 1) * 500 experience: 1000 for level 2, 3000 for
-- level 3, 6000 for level 4... Experience isn't scaled by level, nor reset
-- when one goes up, and there's no cap.
--
-- The interface (config/rpg/ui.cfg) calls r_get_neededexp, r_invest_attr and
-- r_invest_skill, with references such as "player": CubeScript aliases that
-- call the functions here.

function xp_needed(level) return level * (level + 1) * 500 end

-- gives xp experience to the character id, and the levels it reaches
function xp_give(id, xp)
	if world.kind(id) ~= "char" then return end
	local exp = (tonumber(game.var(id, "experience")) or 0) + xp
	local level = tonumber(game.var(id, "level")) or 1
	local start = level
	local stat, skill = tonumber(game.var(id, "statpoints")) or 0, tonumber(game.var(id, "skillpoints")) or 0
	while exp >= xp_needed(level) do
		level, stat, skill = level + 1, stat + 1, skill + 10
	end
	game.setvar(id, "experience", exp)
	if level ~= start then
		game.setvar(id, "level", level)
		game.setvar(id, "statpoints", stat)
		game.setvar(id, "skillpoints", skill)
		if id == world.player() then
			game.hud("^f0You have reached level " .. level)
			game.hud(string.format("^f0You have %d stat points and %d skill points to spend", stat, skill))
		end
	end
end

-- raises one of the character's stats or skills by 1, for a point
local function invest(ref, i, names, points)
	local id = world.ref(ref)
	if not id then return end
	local field = engine.at(engine.getalias(names), i)
	if field == "" or tonumber(game.var(id, points) or 0) <= 0 then return end
	local now = tonumber(game.get(id, "base_" .. field)) or 0
	if now >= 100 then return end
	game.set(id, "base_" .. field, now + 1)
	game.setvar(id, points, tonumber(game.var(id, points)) - 1)
end

function xp_invest_attr(ref, i) invest(ref, i, "lstats", "statpoints") end
function xp_invest_skill(ref, i) invest(ref, i, "lskills", "skillpoints") end
function xp_needed_ref(ref)
	local id = world.ref(ref)
	return id and xp_needed(tonumber(game.var(id, "level")) or 1) or 0
end

engine.r_get_neededexp = "luacall xp_needed_ref $arg1"
engine.r_invest_attr = "luacall xp_invest_attr $arg1 $arg2"
engine.r_invest_skill = "luacall xp_invest_skill $arg1 $arg2"
-- for CubeScript that still gives experience by reference
engine.r_givexp = "luacall xp_give_ref $arg1 $arg2"
function xp_give_ref(ref, xp) local id = world.ref(ref) if id then xp_give(id, tonumber(xp) or 0) end end
