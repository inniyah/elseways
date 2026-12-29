-- The generic NPC (was default critter.cfg): it attacks what it sees as
-- hostile, or flees from it when badly hurt; turns to look at noises;
-- answers blows by souring its faction's relation to the attacker's; and
-- talks with the player when it has a dialogue and isn't hostile (the host
-- opens dialogue.main). Other types build on it with base = "default
-- critter". Experience for the kill and the notices about factions are the
-- game's rules (rules.lua), not the critter's.

return actor {
	think = function(self)
		while true do
			local threat
			for _, seen in ipairs(self:sees("char")) do
				if seen.kind == "char" and seen.alive and seen.relation == "hostile" then
					if not threat or seen.dist < threat.dist then threat = seen end
				end
			end
			if threat and (self:health() or 100) < 25 then self:flee(threat.id, 384) -- too hurt to fight
			elseif threat then self:attack(threat.id)
			elseif self:intent() == "attack" then self:stop() end
			wait(0.5)
		end
	end,

	on = {
		hit = function(self, ev)
			if not ev.from then return end
			local before = world.relation(self.id, ev.from)
			if ev.friendly then
				-- most likely healing: thanks
				if before and before > 0 then world.change_relation(self.id, ev.from, 1) end
				return
			end
			if not before then return end
			local after = math.max(0, before - 10 - ev.amount)
			world.change_relation(self.id, ev.from, after - before)
			if after <= 0 then
				if before > 0 then self:emit("enemy", { of = ev.from }) end
				self:attack(ev.from)
			elseif after <= 30 then
				self:emit("warning", { to = ev.from })
			end
		end,

		collide = function(self, ev)
			if ev.with and world.kind(ev.with) == "char" and world.alive(ev.with)
				and select(2, world.relation(self.id, ev.with)) == "hostile" then
				self:attack(ev.with)
			end
		end,

		-- a noise (a trap, a fight): it turns to look, if it's doing nothing
		noise = function(self, ev)
			if ev.from and self:intent() == "" then self:watch(ev.from) end
		end,

		death = function(self, ev)
			if ev.by then world.change_relation(self.id, ev.by, -100) end -- murderer!
		end,
	},

	dialogue = {
		main = { text = "Hi!" },
	},
}
