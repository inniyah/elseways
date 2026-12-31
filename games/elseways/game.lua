-- What this game is: its maps and the script of each (mapscripts/), the
-- first one, its version, and the utilities of config/rpg/utilities it uses.
-- games/elseways.cfg sets the engine up for it (HUD, materials, keys).
return gameinfo {
	maps = {
		side = "side",
		villagehills = "village",
		pathrun = "pathlevel",
		pathgraph = "pathlevel",
		cavecastle = "pathlevel",
		street = "pathlevel",
		world = "pathlevel",
		materials = "pathlevel",
		-- the examples of tools/tiled (tiled_side.py, tiled_building.py):
		-- add the maps they make here, if they aren't
		lane = "pathlevel",
		house = "pathlevel",
		square = "pathlevel",
		castle = "pathlevel",
		cottage = "pathlevel",
		inn = "pathlevel",
		town = "pathlevel",
		county = "pathlevel",
		-- tools/make_big_county.py's
		bigcounty8 = "pathlevel",
		bigcounty16 = "pathlevel",
	},
	firstmap = "side",
	version = 1,
	compat = 1,
	friendlyfire = 1,
	-- day and night (mapscripts/village.lua), and what floors do
	utilities = { "daynight", "surfaces", "held" },
}
