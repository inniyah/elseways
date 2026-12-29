-- The guide: stands where it is and tells the player how to play.

return actor {
	base = "default critter",

	dialogue = {
		main = {
			text = "Hi! There are coins up on the platforms. Walk up to one and press E to take it.",
			replies = { { "How do I get up there?", "jump" }, { "Bye" } },
		},
		jump = {
			text = "Space jumps. Press it again in the air for a second jump: the high platforms need it.",
			replies = { { "Thanks" } },
		},
	},
}
