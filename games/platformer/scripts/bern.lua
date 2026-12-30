-- Old Bern's day: the lake in the morning, the village at noon, the lake
-- again, and home before dark (scripts/townsfolk.lua).

return actor {
	base = "townsfolk",

	routine = {
		{ 7, "lake", 32 },
		{ 11, "village", 40 },
		{ 14, "lake", 32 },
		{ 18, "bern's house" },
	},
	chatter = {
		"The fish aren't biting today.",
		"In my day the lake was twice as big.",
		"Hm.",
	},

	dialogue = {
		main = {
			text = "Eh? Oh, a visitor. Mind the water, it's deeper than it looks.",
			replies = { { "Caught anything?", "fish" }, { "Bye." } },
		},
		fish = {
			text = "Not a thing. Not since I lost my good hook. Ah well.",
			replies = { { "Bad luck." } },
		},
	},
}
