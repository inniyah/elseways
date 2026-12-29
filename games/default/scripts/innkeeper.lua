-- The innkeeper: sells food and drink, and the yeast for the keg.
local farewells = { "Farewell", "Good day to you", "Goodbye" }

return actor {
	base = "default critter",
	on = {
		spawn = function(self)
			self:give("money", 250)
			self:give("yeast", 30)
			self:give("apple", 10)
			self:give("wine", 15)
		end,
	},
	dialogue = {
		main = {
			text = "Well met, welcome to the inn",
			replies = {
				{ "Let's trade", action = function(self) game.trade(self.id) end },
				{ "Goodbye", "bye" },
			},
		},
		bye = { text = function(self) return farewells[self:rand(#farewells)] end },
	},
}
