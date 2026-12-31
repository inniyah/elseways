local drink = import "includes/drinkable drink"

return item {
	name = "Wine",
	description = "Extra dry",
	mdl = "legacy/hirato/box/standard",
	scale = 0.5,
	category = "food",
	weight = 0.2,
	value = 10,
	uses = { drink("Wine") },
	data = { consume = true }, -- used up (scripts/default item.lua)
}
