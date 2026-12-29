-- The fireworks critter: it carries fireworks, and keeps shooting at
-- someone on the map, chosen at random every half second.
return actor {
	think = function(self)
		while true do
			local others = {}
			for _, id in ipairs(world.here("char")) do if id ~= self.id then others[#others + 1] = id end end
			if #others > 0 then
				self:stop()
				self:attack(others[self:rand(#others)])
			end
			wait(0.5)
		end
	end,
	on = {
		spawn = function(self) self:give("0", 1, self.id, true) end,
	},
}
