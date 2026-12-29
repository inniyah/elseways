-- What this game is: its maps and the script of each (mapscripts/), the
-- first one, its version, and the utilities of config/rpg/utilities it
-- uses. base.cfg (games/NAME.cfg once copied) sets the engine up for it.
-- A saved game or a map chosen right after newgame comes before firstmap.
return gameinfo {
	maps = { map = "null" },     -- map = "script", or map = { "script", flags = n }
	firstmap = "map",
	version = 1,                 -- integers only
	compat = 1,                  -- the oldest version whose saved games still load
	-- friendly fire: 0 no protection, 1 the attacker is protected from
	-- himself, 2 the critters of a faction from each other, 3 all friendly
	-- critters (like > 50) from each other
	friendlyfire = 1,
	utilities = {},              -- "daynight", "surfaces"
}
