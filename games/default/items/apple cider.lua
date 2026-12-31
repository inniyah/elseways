local drink = import "includes/drinkable drink"

return item {
	name = "Apple cider",
	description = "Tastes and smells just like carbonated apple juice",
	mdl = "legacy/hirato/box/standard",
	scale = 0.5,
	category = "food",
	weight = 0.2,
	value = 10,
	uses = { drink("Apple cider") },
	data = { consume = true }, -- used up (scripts/default item.lua)
}
