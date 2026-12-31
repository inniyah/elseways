local eat = import "includes/edible food"

return item {
	name = "Tomato",
	icon = "items/tomato",
	description = "A tomato with deep red skin",
	mdl = "legacy/hirato/box/standard",
	scale = 0.5,
	category = "food",
	weight = 0.5,
	value = 1,
	uses = { eat("Tomato") },
	data = { consume = true }, -- used up (scripts/default item.lua)
}
