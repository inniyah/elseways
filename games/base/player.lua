-- The player. Its locals are for the experience system (tools/experience.lua).
return char {
	script = "player",
	locals = { experience = 0, level = 1, statpoints = 0, skillpoints = 0 },
}
