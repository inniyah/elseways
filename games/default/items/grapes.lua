local eat = import "includes/edible food"

return item {
	name = "Grapes",
	icon = "items/grapes",
	description = "A juicy bunch of fresh grapes.",
	mdl = "legacy/hirato/box/standard",
	scale = 0.5,
	category = "food",
	weight = 0.5,
	value = 1,
	uses = { eat("Grapes") },
	data = { consume = true }, -- used up (scripts/default item.lua)
}
