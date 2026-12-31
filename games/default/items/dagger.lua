return item {
	name = "Dagger",
	description = "It's a tiny stabby thing",
	icon = "items/dagger",
	mdl = "legacy/hirato/dagger",
	value = 20,
	weight = 1,
	category = "weapon",
	recovery = 1, -- perfect odds of recovery

	uses = {
		weapon {
			name = "Throw",
			description = "Toss the dagger at distant squishie bits",
			cooldown = 750,
			chargeflags = C.CHARGE_SPEED | C.CHARGE_MAG,
			statuses = { { "minor damage", C.ATTACK_SLASH, 1 } },
			-- as armour
			slots = C.SLOT_LHAND,
			skill = C.SKILL_MELEE,
			-- as a weapon
			projeffect = "dagger",
			ammo = "throwables",
			angle = 5,
			gravity = 100,
			cost = 1,
			pflags = C.P_RICOCHET,
			target = C.T_SINGLE,
			kickback = 10,
			elasticity = 0.2,
			speed = 2,
		},
	},
}
