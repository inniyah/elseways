local eat = import "includes/edible food"

return item {
	name = "Apple",
	icon = "items/apple",
	description = "Who said apples grow on trees?",
	mdl = "legacy/hirato/box/standard",
	scale = 0.5,
	category = "food",
	weight = 0.5,
	value = 1,
	uses = { eat("Apple") },
	data = { consume = true }, -- used up (scripts/default item.lua)
}
