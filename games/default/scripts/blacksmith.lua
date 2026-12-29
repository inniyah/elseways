-- The blacksmith: sells from the chest by the forge (scripts/blacksmith stash.lua).
return actor {
	base = "default critter",
	dialogue = {
		main = {
			text = "Welcome",
			replies = {
				{ "Let's trade", action = function(self) game.trade(world.find("blacksmith stash")) end },
				{ "Goodbye" },
			},
		},
	},
}
