-- The rules of the level in the top right corner: coins, lives, time and
-- the objectives (- pending, + done, x failed). Only on the level itself:
-- elsewhere its clock is paused (mapscripts/side.lua). Drawn each frame, with
-- the HUD's commands (r_hud_text).

local e = engine
local marks = { [0] = "- ", "+ ", "x " }
local colours = { [0] = 0xC0C0C0, 0x80FF80, 0xFF6060 }

e.r_hud("rules", handler(function()
	if e.r_counter_exists("coins") == 0 or e.r_clock_exists("time") == 0 or e.r_clock_paused("time") ~= 0 then return end
	local x, y = e.hud_right - 560, 16
	e.r_hud_text(x, y, 1, 0xFFE080, string.format("Coins %d/%d", e.r_counter_get("coins"), e.r_counter_max("coins")))
	y = y + 64
	e.r_hud_text(x, y, 1, 0xFF8080, string.format("Lives %d", e.r_counter_get("lives")))
	y = y + 64
	e.r_hud_text(x, y, 1, e.r_clock_get("time") < 20000 and 0xFF4040 or 0xFFFFFF, "Time " .. e.r_clock_text("time"))
	y = y + 80
	for o in string.gmatch(e.r_objectives() or "", "[^%s\"]+") do -- a list, names quoted
		local st = e.r_objective_get(o)
		e.r_hud_text(x, y, 0.6, colours[st] or 0xC0C0C0, (marks[st] or "") .. e.r_objective_text(o))
		y = y + 40
	end
end))
