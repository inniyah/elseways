-- The use of an item that is drunk: import("includes/drinkable drink")(name).
-- Give the item data = { consume = true } too, so that drinking uses it up.
return function(name)
	return consumable {
		name = "Drink",
		description = string.format("Consume the %s for nourishment", name),
		cooldown = 200,
		statuses = { { "minor restore mana", C.ATTACK_NONE, 1 } },
	}
end
