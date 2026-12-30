-- The lantern in the old barrel (scripts/old barrel.lua): held, and used on
-- nothing for now (scripts/lantern.lua).
return item {
	name = "Lantern",
	description = "An old oil lantern, still with some oil in it.",
	mdl = "harmos/lantern",
	hold = { mdl = "harmos/hand_lantern" }, -- (seen carried, hanging from the hand)
	script = "lantern",
}
