In Lua (docs/actors.md), each NAME.lua here returns a definition:

	return item { name = "Dagger", category = "weapon", uses = { weapon { name = "Throw", statuses = { { "minor damage", C.ATTACK_SLASH, 1 } } } } }

Its fields are the ones below, r_item_FIELD in CubeScript: a list gives
the arguments of a field that takes several, a field named add... or a
list of lists is called once for each entry, true and false are 1 and 0,
and C.NAME is one of the constants of config/rpg/enums.cfg.
An item's uses are weapon { }, consumable { } and armour { }, whose
fields are the r_item_use_FIELD ones, with statuses = { {status, element,
strength}, ... }; category is a key of categories.lua; data = { ... } is
for its script (data.consume uses it up, see scripts/default item.lua).
locals = { ... } sets its locals.
hold = true makes it an item the player can hold and use on things (a
key, a tool: config/rpg/utilities/held.lua, docs/actors.md).

---- the fields

//ITEMS
//slots
// name[s]
// icon[s]
// description[s]
// mdl[s]
// script[i]
// type[i]
// flags[i]
// worth[i]
// weight[i]
// cursebase[i]
//commands
// - r_item_use_new_consumable
// - r_item_use_new_armour
// - r_item_use_new_weapon

//USES
//slots - all
// name[s]
// description[s]
// script[i]
// status[i]
// duration[i]
// cooldown[i]
// mul[f]
// chargeflags[i]
//slots - armour and weapons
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
// slots[i]
// skill[i]
//slots - weapons only
// range[i]
// angle[i]
// lifetime[i]
// gravity[i]
// projeffect[i]
// traileffect[i]
// deatheffect[i]
// cost[i]
// flags[i]
// element[i]
// ammo[i]
// target[i]
// radius[i]
// kickback[i]
// recoil[i]
// charge[i]
// basecharge[f]
// mincharge[f]
// maxcharge[f]
// elasticity[f]
// speed[f]

//commands
// r_item_use_type_get
