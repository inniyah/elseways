local eat = import "includes/edible food"

return item {
	name = "Cabbage",
	icon = "items/cabbage",
	description = "A crisp head of cabbage",
	mdl = "legacy/hirato/box/standard",
	scale = 0.5,
	category = "food",
	weight = 0.5,
	value = 1,
	uses = { eat("Cabbage") },
	data = { consume = true }, -- used up (scripts/default item.lua)
}
