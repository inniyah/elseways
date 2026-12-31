In Lua (docs/actors.md), each NAME.lua here returns a definition:

	return container { name = "Chest", mdl = "legacy/ahab/trunk", script = "default container" }

Its fields are the ones below, r_container_FIELD in CubeScript: a list gives
the arguments of a field that takes several, a field named add... or a
list of lists is called once for each entry, true and false are 1 and 0,
and C.NAME is one of the constants of config/rpg/enums.cfg.
locals = { name = value } sets its locals.

---- the fields

//slots
// mdl
// name
// script
// faction
// merchant
// colour
// capacity
// lock
// magelock
// scale
//commands
// (none)
