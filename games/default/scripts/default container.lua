-- Containers: opened when they aren't locked. Going through the things of
-- a faction in front of one of its own sours the faction against you, more
-- the more valuable the things are (the rules tell the player when it
-- turns hostile: container_theft).

return actor {
	on = {
		interact = function(self, ev)
			local by = ev.by
			if not by then return end
			if (self:get("lock") or 0) ~= 0 or (self:get("magelock") or 0) ~= 0 then return end -- unlocking: to do

			local rel, name = world.relation(self.id, by)
			if rel and name ~= "hostile" then
				local bounty = 0
				for _, it in ipairs(world.inventory(self.id)) do bounty = bounty + it.quantity * it.value end
				local faction, seen = world.faction(self.id), false
				for _, other in ipairs(world.here("char")) do
					if other ~= by and world.faction(other) == faction then
						for _, s in ipairs(world.sees(other, "char")) do if s.id == by then seen = true end end
					end
				end
				if seen then
					local delta = math.min(-5, -(bounty // 5))
					world.change_relation(self.id, by, delta)
					if rel + delta <= 0 then self:emit("container_theft", { by = by }) end
				end
			end

			if by == world.player() then self:loot() end
		end,
	},
}
