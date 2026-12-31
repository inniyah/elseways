return item {
	name = "Shortsword",
	description = "It's a stabby thing",
	icon = "items/sword",
	mdl = "legacy/hirato/shortsword",
	value = 60,
	weight = 3,
	category = "weapon",

	uses = {
		weapon {
			name = "Swing",
			description = "Swing the sword in a horizontal arc",
			cooldown = 500,
			chargeflags = C.CHARGE_MAG,
			statuses = { { "minor damage", C.ATTACK_SLASH, 1 } },
			slots = C.SLOT_LHAND,
			skill = C.SKILL_MELEE,
			range = 10,
			angle = 45,
			target = C.T_HORIZ,
			kickback = 5,
			cost = 0, -- otherwise it wants 10 mana a strike
		},
	},
}
