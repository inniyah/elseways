-- A firework: import("includes/random effect")() gives a new effect, made
-- at random (effects/*.lua are all one of these).

local function rnd(hi, lo) lo = lo or 0 return math.random(lo, hi - 1) end
local particles = { "PART_BLOOD", "PART_WATER", "PART_SMOKE", "PART_STEAM", "PART_FLAME",
	"PART_FIREBALL1", "PART_FIREBALL2", "PART_FIREBALL3", "PART_STREAK", "PART_LIGHTNING",
	"PART_EXPLOSION", "PART_EXPLOSION_BLUE", "PART_SPARK", "PART_EDIT", "PART_MUZZLE_FLASH1",
	"PART_MUZZLE_FLASH2", "PART_MUZZLE_FLASH3", "PART_SNOW", "PART_LEAVES" }
local function colour() return { rnd(255) / 255, rnd(255) / 255, rnd(255) / 255 } end

return function()
	local fade = rnd(10000, 100)
	return effect {
		flags = rnd(C.FX_MAX) | C.FX_DYNLIGHT,
		decal = rnd(C.STAIN_MAX + 1) - 1,
		particle = C[particles[rnd(#particles) + 1]],
		colour = rnd(0x1000000) | 0x3F3F3F,
		fade = fade,
		gravity = rnd(501) - 250,
		size = rnd(1000, 50) / 50,
		lightflags = rnd(8),
		lightfade = fade,
		lightradius = rnd(768, 16),
		lightinitradius = rnd(768, 16),
		lightcol = colour(),
		lightinitcol = colour(),
	}
end
