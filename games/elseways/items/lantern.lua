-- The lantern in the old barrel (scripts/old barrel.lua): held, and used,
-- lit or put out (scripts/lantern.lua).
return item {
	name = "Lantern",
	description = "An old oil lantern, still with some oil in it.",
	mdl = "elseways/lantern",
	-- seen carried, hanging from the hand; used, lit (scripts/lantern.lua)
	hold = { mdl = "elseways/hand_lantern_dark",
		lit = { mdl = "elseways/hand_lantern", light = { radius = 96, colour = 0xFFB060 } } },
	script = "lantern",
}
