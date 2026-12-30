-- The lantern in the old barrel (scripts/old barrel.lua): held, and used on
-- nothing for now (scripts/lantern.lua).
return item {
	name = "Lantern",
	description = "An old oil lantern, still with some oil in it.",
	mdl = "harmos/lantern",
	-- seen carried, hanging from the hand; and at night, lit
	hold = { mdl = "harmos/hand_lantern", light = { radius = 96, colour = 0xFFB060, night = true } },
	script = "lantern",
}
