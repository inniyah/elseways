-- A trap: who steps on it is hurt, and those near hear it; it sets itself
-- again ten seconds later.
return actor {
	on = {
		step = function(self, ev)
			if self.mem.armed == false or not ev.by or world.kind(ev.by) ~= "char" then return end
			self:hurt(ev.by, 25)
			self:noise(512, "trap")
			self.mem.armed = false
			self:after(10000, "rearm")
		end,
		timer = function(self, ev)
			if ev.name == "rearm" then self.mem.armed = true end
		end,
	},
}
