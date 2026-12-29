In Lua (docs/actors.md), each NAME.lua here returns a definition:

	return faction { name = "Villagers" }

Its fields are the ones below, r_faction_FIELD in CubeScript: a list gives
the arguments of a field that takes several, a field named add... or a
list of lists is called once for each entry, true and false are 1 and 0,
and C.NAME is one of the constants of config/rpg/enums.cfg.

---- the fields

//slots
// name[s]
// logo[s]

//commands general commands
// - r_faction_set_relation self[i] other[i] friendliness[i]
//	note that it only sets the friendliness for one side
