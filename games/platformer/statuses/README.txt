In Lua (docs/actors.md), each NAME.lua here returns a definition:

	return status { name = "Poison", friendly = false, addgeneric = { { C.STATUS_HEALTH, -5, 5000 } } }

Its fields are the ones below, r_status_FIELD in CubeScript: a list gives
the arguments of a field that takes several, a field named add... or a
list of lists is called once for each entry, true and false are 1 and 0,
and C.NAME is one of the constants of config/rpg/enums.cfg.

---- the fields

//slots
// friendly[i]
// icon[s]
// name[s]
// description[s]
//commands
// - r_status_addgeneric type[i] strength[i] variance[f]
// - r_status_addpolymorph model[s] variance[f]
// - r_status_addlight red[f] green[f] blue[f] radius[i] variance[f]
