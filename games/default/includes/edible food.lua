-- The use of an item that is eaten: import("includes/edible food")(name).
-- Give the item data = { consume = true } too, so that eating uses it up.
return function(name)
	return consumable {
		name = "Eat",
		description = string.format("Consume the %s for nourishment", name),
		cooldown = 200,
		statuses = { { "minor restore health", C.ATTACK_NONE, 1 } },
	}
end
