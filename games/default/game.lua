-- What this game is: its maps and the script of each (mapscripts/), the
-- first one and its version. games/default.cfg sets the engine up for it.
return gameinfo {
	maps = { village = "null" },
	firstmap = "village",
	version = 1,                 -- integers only
	compat = 1,                  -- the oldest version whose saved games still load
	-- friendly fire: 0 no protection, 1 the attacker is protected from
	-- himself, 2 the critters of a faction from each other, 3 all friendly
	-- critters (like > 50) from each other
	friendlyfire = 1,
}
