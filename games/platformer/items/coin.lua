-- Coins: picking them up counts (rules.lua keeps the counter).
return item {
	name = "Coin",
	description = "Shiny. Platformers are full of them.",
	mdl = "hirato/box/standard",
	scale = .3,
	category = "money",
	value = 1,
	script = "default item",
}
