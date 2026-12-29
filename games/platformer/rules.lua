-- The game's rules, in the main state: they hear the actors' emit and the
-- engine's events (config/rpg/actors.lua). Loaded with the game's files.

-- experience for a kill: the type's xp, or 25 a level (tools/experience.lua)
rule("actor_death", function(ev)
	if ev.by and ev.by == world.player() then
		xp_give(ev.by, ev.def.xp or (tonumber(ev.mem.level) or 1) * 25)
	end
end)

-- the coins counter, in step with the coins the player carries
rule("item_pickup", function(ev)
	if ev.item == "coin" and ev.by == world.player() and engine.r_counter_exists("coins") ~= 0 then
		engine.r_counter_set("coins", world.amount(ev.by, "coin"))
	end
end)

rule("enemy", function(ev)
	if ev.data.of == world.player() then
		game.hud(string.format("For your antagonistic behaviour, the %s faction have declared you their enemy",
			world.faction(ev.from) or "?"))
	end
end)

rule("warning", function(ev)
	if ev.data.to == world.player() then game.hud("^f3Stop, this is your final warning") end
end)

rule("container_theft", function(ev)
	if ev.data.by == world.player() then
		game.hud(string.format("For your knavery, the %s faction have initiated hostilities!", world.faction(ev.from) or "?"))
	end
end)
