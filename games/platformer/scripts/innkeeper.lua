-- Mara's day: the inn, but for a turn round the village square in the
-- morning and the evening, and some air at the door in the afternoon
-- (scripts/townsfolk.lua). (The market is too far for her: a day is ten
-- minutes, and the walk there three.)

return actor {
	base = "townsfolk",

	routine = {
		{ 6, "inn" },
		{ 8, "village", 48 },
		{ 10, "inn" },
		{ 14, "inn door", 24 },
		{ 15, "inn" },
		{ 19, "village", 40 },
		{ 21, "inn" },
	},
	greeting = "Welcome, traveller!",
	chatter = {
		"There's stew on the fire at the inn.",
		"Rooms upstairs, if you need one.",
		"Tobias still owes me for last week's ale.",
	},

	dialogue = {
		main = {
			text = "Mara, of the inn. Hungry? Tired? Both, by the look of you.",
			replies = { { "Who lives around here?", "people" }, { "Just passing through." } },
		},
		people = {
			text = "Tobias sells at the market, east past the hill. Old Bern lives down by the lake; he spends his days fishing, or saying he does.",
			replies = { { "Thanks." } },
		},
	},
}
