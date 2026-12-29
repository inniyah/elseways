-- Fireworks: a weapon that fires one of the random effects, differently each time it's made.
local function rnd(hi, lo) lo = lo or 0 return math.random(lo, hi - 1) end
return item {
	name = "Fireworks!",
	uses = {
		weapon {
			cost = 0,
			slots = C.SLOT_LHAND | C.SLOT_RHAND,
			cooldown = rnd(5000, 1000),
			target = C.T_MULTI,
			pflags = C.P_TIME | C.P_DIST | C.P_VOLATILE,
			projeffect = tostring(rnd(61)),
			traileffect = tostring(rnd(62) - 1),
			deatheffect = tostring(rnd(61)),
			kickback = 0,
			recoil = 0,
			statuses = { { "1", C.ATTACK_NONE, 1 } },
			speed = rnd(250, 50) / 100,
			range = rnd(1024, 128),
			lifetime = rnd(5000, 350),
		},
	},
}
