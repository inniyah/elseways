local drink = import "includes/drinkable drink"

return item {
	name = "Apple juice",
	description = "Freshly squeezed apple juice",
	mdl = "legacy/hirato/box/standard",
	scale = 0.5,
	category = "food",
	weight = 0.1,
	value = 5,
	uses = { drink("Apple juice") },
	data = { consume = true }, -- used up (scripts/default item.lua)
}
