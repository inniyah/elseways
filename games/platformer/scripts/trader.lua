-- Tobias's day: from his house to the market square and back at dusk
-- (scripts/townsfolk.lua).

return actor {
	base = "townsfolk",

	routine = {
		{ 7, "market", 56 },
		{ 19, "trader's house" },
	},
	greeting = "Come, come, have a look!",
	chatter = {
		"Apples! Fresh apples!",
		"Best prices this side of the hill.",
		"Nothing to sell yet. The cart's late again.",
	},

	dialogue = {
		main = {
			text = "Tobias, at your service. The cart from the town is late, so I've little to sell today.",
			replies = { { "Pity." } },
		},
	},
}
