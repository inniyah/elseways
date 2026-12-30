-- Rules of the demo level, written in Lua on top of the game rules
-- (src/rpggame/rpgrules.cpp): climb onto the high ledge at the far end of
-- the street before the clock runs out.
-- Falling into the water costs a life and sends you back to the last
-- checkpoint you touched; with no lives or no time left the game is lost.
-- The rules are this level's: away from it (in the village, say) its clock
-- stops, the water doesn't count and the hud doesn't show them.
--
-- A map's script returns mapscript { on = { signal = function(ev) ... } }:
-- the map's signals (load, enter, leave, and those of the game rules) are
-- answered in the main state, so they may change the game at once. Every
-- CubeScript command is reachable through the engine table, so the game
-- rules (r_counter_*, r_clock_*...) are called like Lua functions.

local e = engine
local on = {}

-- the level's own view: side-scrolling, left and right only, whatever the
-- level before was (profiles.cfg); the view's mode is side then
function on.load()
	e.profile_side()
	e.r_counter_new("lives", 3, 0, 3)
	e.r_clock_new("time", 120000, -1)
	e.r_objective_new("ledge", "Reach the high ledge")
	e.r_objective_new("time", "Before the clock runs out")
	e.r_objective_new("lives", "Without losing every life")

	-- while the game is on, check every 200 ms whether the player fell in,
	-- or got to the ledge;
	-- saved games keep the timer as text, so it calls a named function
	e.r_timer("water", 200, "luacall side_water", "")
end

-- leaving the level stops its clock, which also hides the rules (hud_rules.cfg)
function on.leave()
	if e.r_clock_exists("time") ~= 0 then e.r_clock_pause("time", 1) end
end

function on.enter()
	e.profile_side()
	if e.r_clock_exists("time") ~= 0 then e.r_clock_pause("time", 0) end
end

function side_water()
	if e.r_gamestate() ~= 0 then return false end -- stops the timer
	if e.r_clock_paused("time") ~= 0 then return true end -- not on this level
	local pos = e.r_get_pos("player")
	local x, z = tonumber(e.at(pos, 0)), tonumber(e.at(pos, 2))
	-- the high ledge (maps/side.py): from 800 along, its top at 192
	if x >= 800 and x <= 928 and z >= 195 then
		for _, name in ipairs({ "ledge", "time", "lives" }) do e.r_objective_set(name, 1) end
		e.r_win()
		return false
	end
	if z < 125 then
		e.r_counter_add("lives", -1)
		if e.r_counter_get("lives") > 0 then
			e.hudline("Splash! Back to the last checkpoint.")
			e.r_checkpoint_return()
		end
	end
	return true
end

function on.clock_time_done()
	e.r_objective_set("time", 2)
	e.r_lose()
end

function on.counter_lives_min()
	e.r_objective_set("lives", 2)
	e.r_lose()
end

function on.win()
	e.hudline("\f0You made it to the ledge with " .. e.r_clock_text("time") .. " to spare!")
end

function on.lose()
	e.hudline("\f3Game over. Type /newgame platformer to try again.")
end

return mapscript { on = on }
