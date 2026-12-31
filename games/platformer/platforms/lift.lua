-- A lift: goes along its way (the route points of its object in Tiled),
-- from the start. Its script may stop it, or send it to a point
-- (scripts/default platform.lua does nothing of its own).
return platform {
	mdl = "legacy/ahab/lift",
	speed = 40,
	flags = 1, -- moving from the start
	script = "default platform",
}
