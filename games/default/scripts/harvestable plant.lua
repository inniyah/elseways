-- A plant to harvest: its crop (the definition's locals) goes to whoever
-- picks it, 1 to 5 of it, and it grows back after ten minutes, at half
-- its size meanwhile.

return actor {
	on = {
		spawn = function(self) self.mem.harvestable = true end,

		interact = function(self, ev)
			if self.mem.harvestable == false or not ev.by then return end
			self:give(self.mem.crop, self:rand(1, 5), ev.by)
			self.mem.harvestable = false
			self:set("scale", (self:get("scale") or 1) * 0.5)
			self:after(600000, "grown")
		end,

		timer = function(self, ev)
			if ev.name == "grown" then
				self.mem.harvestable = true
				self:set("scale", (self:get("scale") or 0.5) * 2)
			end
		end,
	},
}
