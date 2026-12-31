-- A waterwheel that turns (scripts/spinning.lua): its locals give the speed.
return obstacle {
	mdl = "legacy/ahab/waterwheel",
	script = "spinning",
	locals = { speed = 30 },
}
