-- A key the guide gives: it opens the old barrel down the street
-- (scripts/old barrel.lua). Held and used on things (hold: see
-- config/rpg/utilities/held.lua).
return item {
	name = "Rusty key",
	description = "Old and rusty. It still turns, probably.",
	mdl = "legacy/hirato/dagger", -- (no key model yet)
	scale = .5,
	hold = { mdl = "elseways/key" },
	script = "default item",
}
