local eat = import "includes/edible food"

return item {
	name = "Strawberry",
	icon = "items/strawberry",
	description = "A plump little strawberry.",
	mdl = "legacy/hirato/box/standard",
	scale = 0.5,
	category = "food",
	weight = 0.1,
	value = 1,
	uses = { eat("Strawberry") },
	data = { consume = true }, -- used up (scripts/default item.lua)
}
