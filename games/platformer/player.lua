-- The player: a platformer hero runs and jumps the same whatever its stats
-- or load. Its locals are for the experience system (tools/experience.lua).
return char {
	script = "player",
	mdl = "elseways/characters/male", -- (tools/characters/male: autorig's)
	movestats = 0,
	movespeed = 77.5,
	jumpspeed = 135,
	locals = { experience = 0, level = 1, statpoints = 0, skillpoints = 0 },
}
