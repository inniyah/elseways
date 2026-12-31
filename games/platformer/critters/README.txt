In Lua (docs/actors.md), each NAME.lua here returns a definition:

	return char { name = "Guard", mdl = "legacy/xonotic/gak", script = "default critter", faction = "village" }

Its fields are the ones below, r_char_FIELD in CubeScript: a list gives
the arguments of a field that takes several, a field named add... or a
list of lists is called once for each entry, true and false are 1 and 0,
and C.NAME is one of the constants of config/rpg/enums.cfg.
locals = { name = value } sets its locals, which start the memory of a
Lua actor.

---- the fields

//slots
// name[s]
// mdl[s]
// script[i]
// faction[i]
// base_level[i]
// base_experience[i]
// base_points[i]
// base_strength[i]
// base_endurance[i]
// base_agility[i]
// base_charisma[i]
// base_wisdom[i]
// base_intelligence[i]
// base_luck[i]
// base_armour[i]
// base_diplomacy[i]
// base_magic[i]
// base_marksman[i]
// base_melee[i]
// base_stealth[i]
// base_craft[i]
// base_fire_thresh[i]
// base_water_thresh[i]
// base_air_thresh[i]
// base_earth_thresh[i]
// base_magic_thresh[i]
// base_slash_thresh[i]
// base_blunt_thresh[i]
// base_pierce_thresh[i]
// base_fire_resist[i]
// base_water_resist[i]
// base_air_resist[i]
// base_earth_resist[i]
// base_magic_resist[i]
// base_slash_resist[i]
// base_blunt_resist[i]
// base_pierce_resist[i]
// base_maxspeed[i]
// base_jumpvel[i]
// base_maxhealth[i]
// base_maxmana[i]
// base_crit[i]
// base_healthregen[f]
// base_manaregen[f]
//commands
// - none
