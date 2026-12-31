In Lua (docs/actors.md), each NAME.lua here returns a definition:

	return recipe { name = "Apple juice", flags = C.RECIPE_KNOWN, add_ingredient = { { "apple", 5 } }, add_product = { { "apple juice", 1 } } }

Its fields are the ones below, r_recipe_FIELD in CubeScript: a list gives
the arguments of a field that takes several, a field named add... or a
list of lists is called once for each entry, true and false are 1 and 0,
and C.NAME is one of the constants of config/rpg/enums.cfg.

---- the fields

//slots
// flags[i]
// reqs_strength[i]
// reqs_endurance[i]
// reqs_agility[i]
// reqs_charisma[i]
// reqs_wisdom[i]
// reqs_intelligence[i]
// reqs_luck[i]
// reqs_armour[i]
// reqs_diplomacy[i]
// reqs_magic[i]
// reqs_marksman[i]
// reqs_melee[i]
// reqs_stealth[i]
// reqs_craft[i]
//commands
// - r_recipe_add_ingredient base[i] amount[i]
// - r_recipe_add_catalyst base[i] amount[i]
// - r_recipe_add_product base[i] amount[i]
