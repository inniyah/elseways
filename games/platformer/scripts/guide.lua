-- The guide: stands where it is and tells the player how to play.

return actor {
	base = "default critter",

	dialogue = {
		main = {
			text = "Hi! Up on the high ledge at the end of the street, that's where you're going. Mind the water.",
			replies = { { "How do I get up there?", "jump" }, { "Bye" } },
		},
		jump = {
			text = "Space jumps. Press it again in the air for a second jump: the high platforms need it.",
			replies = { { "Thanks" } },
		},
	},
}
