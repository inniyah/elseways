-- The game's rules, in the main state: they hear the actors' emit and the
-- engine's events (config/rpg/actors.lua). Loaded with the actor types.

-- experience for a kill: the type's xp, or 25 a level
rule("actor_death", function(ev)
	if ev.by and ev.by == world.player() then
		local xp = ev.def.xp or (tonumber(ev.mem.level) or 1) * 25
		run_as(ev.by, ev.id, "r_givexp self " .. math.floor(xp))
	end
end)

rule("enemy", function(ev)
	if ev.data.of == world.player() then
		engine.hudline(string.format("For your antagonistic behaviour, the %s faction have declared you their enemy",
			world.faction(ev.from) or "?"))
	end
end)

rule("warning", function(ev)
	if ev.data.to == world.player() then engine.hudline("^f3Stop, this is your final warning") end
end)
