-- A villager's day: from home to the middle of the village and back, with a
-- rest at each end. Home is the location entity nearest to where the villager
-- first stands (a house's door), kept in its memory so saved games remember
-- it; the middle of the village is the location with tag 1. Asking for the
-- same round again keeps the villager where it was on it.

return actor {
	base = "default critter",

	think = function(self)
		self.mem.home = self.mem.home or world.nearest_location(self:pos())
		while true do
			self:patrol({ self.mem.home, 1 }, { wait = self:rand(3000, 7000) })
			wait(5)
		end
	end,

	dialogue = {
		main = { text = "Lovely day for a walk to the square, isn't it?",
		         replies = { { "It is." } } },
	},
}
