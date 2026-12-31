-- The village on the hills (tools/examples/village_hills.py): a day of ten
-- minutes goes by, from eight in the morning, and the lights of the houses
-- (light group 1) are on from half past six in the evening until half past
-- six in the morning. See daynight.lua in config/rpg/utilities;
-- luacall daynight_set 19 jumps to the evening.

return mapscript {
	on = {
		-- its own view, whatever the level before was: from the side
		-- (profiles.cfg), as the game starts
		enter = function() engine.profile_side() end,
		load = function()
			engine.profile_side()
			daynight_lights(1, 96, 0xFFC070, 18.5, 6.5)
			daynight_glow("lit_window", 1.6, 1.15, 0.6, 18.5, 6.5)
			daynight_start(600000, 8)
		end,
	},
}
