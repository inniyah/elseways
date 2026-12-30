-- The guide: stands where it is and tells the player how to play.

return actor {
	base = "default critter",

	dialogue = {
		main = {
			text = "Hi! Up on the high ledge at the end of the street, that's where you're going. Mind the water.",
			replies = {
				{ "How do I get up there?", "jump" },
				{ "Anything else around here?", "box", when = function(self, player) return not self.mem.gavekey end },
				{ "Bye" },
			},
		},
		jump = {
			text = "A jumps. Press it again in the air for a second jump: the high platforms need it.",
			replies = { { "Thanks" } },
		},
		box = {
			text = "There's an old barrel down the street with a padlock nobody has opened in years. Here, this key might fit: hold it and use it on the barrel.",
			replies = { { "Thanks, I'll try", action = function(self, player)
				self.mem.gavekey = true
				game.give(player, "rusty key", 1)
			end } },
		},
	},
}
