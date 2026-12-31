-- Plays a short scene and then boots the player to the main menu: a cheap
-- permanent death (see scripts/player.lua). Set the alias
-- _no_abort_on_death to 1 to stay in the game.
--
-- A scene is made of the cs_* commands (cutscenes/README.txt); the code
-- they run when a part ends is CubeScript, which handler() makes from Lua
-- functions. They're made once, the first time the scene plays.

local e = engine
local function num(name) return tonumber(e[name]) or tonumber(e.getalias(name)) or 0 end
local text = "You have perished and your adventure has ended"

local h = __cutscene_permanent_death
if not h then
	h = {}
	local function place()
		local w = tonumber(e.text_width(text)) or 0
		return num("hud_right") / 2 - w / 2, num("hud_bottom") / 2 - 32, w
	end
	local function show(ms, after)
		return handler(function()
			local x, y, w = place()
			if after then e.cs_element_text(x, y, w, 0xFFFFFF, text, ms, after)
			else e.cs_element_text(x, y, w, 0xFFFFFF, text, ms) end
		end)
	end
	local function black(ms, after)
		return handler(function()
			if after then e.cs_element_solid(0, 0, num("hud_right"), num("hud_bottom"), 0, 0, ms, after)
			else e.cs_element_solid(0, 0, num("hud_right"), num("hud_bottom"), 0, 0, ms) end
		end)
	end
	-- the text fades in, stays, fades out; the screen goes black and stays
	local last = show(1000)
	local fadeout = handler(function() e.cs_interp_dlinear(last) end)
	local middle = show(3000, fadeout)
	local stay = handler(function() e.cs_interp_one(middle) end)
	h.text = show(1000, stay)
	local blackend = black(4000)
	local blackstay = handler(function() e.cs_interp_one(blackend) end)
	local blackstart = black(1000, blackstay)
	h.dark = handler(function() e.cs_action_generic(5000, blackstart) end)
	h.post = handler(function()
		local keep = e.getalias("_no_abort_on_death")
		if keep == nil or keep == "" or keep == "0" then e.localdisconnect() end
	end)
	__cutscene_permanent_death = h
end

e.cs_post(h.post)
e.cs_action_follow("player", .4, 15, 0, 10000)
e.cs_container_generic(h.dark)
e.cs_action_generic(5000, h.text)
