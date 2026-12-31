In Lua (docs/actors.md), each NAME.lua here returns a definition:

	return effect { mdl = "legacy/hirato/dagger", spin = { 0, 50, 4 } }

Its fields are the ones below, r_effect_FIELD in CubeScript: a list gives
the arguments of a field that takes several, a field named add... or a
list of lists is called once for each entry, true and false are 1 and 0,
and C.NAME is one of the constants of config/rpg/enums.cfg.

---- the fields

//slots
// flags[i]
// decal[i]
// mdl[s]
// particle[i]
// colour[i]
// fade[i]
// gravity[i]
// size[f]
// lightflags[i]
// lightfade[i]
// lightradius[i]
// lightinitradius[i]
// lightcol[v]
// lightinitcol[v]
//commands
// - none