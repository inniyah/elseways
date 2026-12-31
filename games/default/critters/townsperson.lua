-- Each townsperson is made anew: a colour of its own, a man or a woman.
local man = math.random(2) == 1
return char {
	name = man and "Townsman" or "Townswoman",
	mdl = man and "legacy/xonotic/ignis" or "legacy/xonotic/pyria",
	faction = "village",
	colour = { math.random(0, 255) / 255, math.random(0, 255) / 255, math.random(0, 255) / 255 },
}
