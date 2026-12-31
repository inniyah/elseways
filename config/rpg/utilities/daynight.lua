-- Day and night: the sun crosses the sky, the light turns warm at dawn and
-- dusk, and at night a dim blue moon takes its place.
--
-- A game or map script loads it and starts it:
--
--   luafile config/rpg/utilities/daynight.lua
--   luacall daynight_start 600000 8      (a day of 10 minutes, starting at 8:00)
--
-- The time of day is the game clock "day" (r_clock_*), so saved games keep
-- it; daynight_hour() gives it, daynight_set(hour) moves it, and
-- daynight_lights() names lights that come on at night (see below). The light is
-- applied with mapoverride every quarter of a second, and not while editing,
-- so the map keeps its own values. Change daynight.keys to change the colours:
-- each key is an hour with its sun (or moon) colour, sky light, ambient light
-- and brightness of the sky.

local e = engine

daynight = daynight or {}
daynight.length = daynight.length or 600000
daynight.keys = daynight.keys or {
	{ 0,    0x384458, 0x141A28, 0x0A0C12, 0.25 },
	{ 5,    0x384458, 0x182030, 0x0C0E14, 0.30 },
	{ 6.5,  0xFF9A50, 0x403C48, 0x141414, 0.70 },
	{ 9,    0xF0E0C0, 0x505868, 0x191919, 1.00 },
	{ 15,   0xF0E0C0, 0x505868, 0x191919, 1.00 },
	{ 17.5, 0xFFB070, 0x504850, 0x181616, 0.90 },
	{ 19,   0xFF6030, 0x302838, 0x121014, 0.60 },
	{ 20,   0x384458, 0x141A28, 0x0A0C12, 0.25 },
	{ 24,   0x384458, 0x141A28, 0x0A0C12, 0.25 },
}
-- Lights that come on at night: light entities whose sixth attribute is a
-- group number (harmosmap's house(lightgroup=...) sets it). The engine asks
-- the alias light_<group> for their radius and colour every frame; here it
-- is the light's own size and colour from on until off, fading over half an
-- hour, and nothing (radius 0) by day. Add groups with daynight_lights().
daynight.lights = daynight.lights or {}

-- Materials that glow at night (config/materials.cfg: as lit_window, lit
-- windows): their glow colour, from on until off, fading as the lights do;
-- nothing by day. The map's art config tells their slot (matslot_<name>).
daynight.glows = daynight.glows or {}

function daynight_glow(material, r, g, b, on, off)
	daynight.glows[material] = {
		r = tonumber(r) or 1, g = tonumber(g) or 1, b = tonumber(b) or 1,
		on = tonumber(on) or 19, off = tonumber(off) or 6.5,
	}
end

-- Models that glow at night (as the lit windows of tools/make_models.py):
-- percent of their glow mask, from on until off; nothing by day.
daynight.modelglows = daynight.modelglows or {}

function daynight_modelglow(model, percent, on, off)
	daynight.modelglows[model] = {
		percent = tonumber(percent) or 300,
		on = tonumber(on) or 19, off = tonumber(off) or 6.5,
	}
end

function daynight_lights(group, radius, colour, on, off)
	daynight.lights[tonumber(group)] = {
		radius = tonumber(radius), colour = tonumber(colour) or 0xFFD2A0,
		on = tonumber(on) or 19, off = tonumber(off) or 6.5,
	}
end

-- how much a light is on at an hour, 0 to 1
local function lit(l, hour)
	local fade = 0.5
	local span = (l.off - l.on) % 24
	local t = (hour - l.on) % 24
	if t >= span + fade then return 0 end
	if t < fade then return t / fade end
	if t > span then return 1 - (t - span) / fade end
	return 1
end

-- the sun is up from sunrise to sunset; the moon the rest of the time
daynight.sunrise, daynight.sunset = 6, 19.5

local function mix(a, b, t) return a + (b - a) * t end

local function mixcolour(a, b, t)
	local out = 0
	for shift = 16, 0, -8 do
		local ca, cb = (a >> shift) & 0xFF, (b >> shift) & 0xFF
		out = out | (math.floor(mix(ca, cb, t) + 0.5) << shift)
	end
	return out
end

local function scalecolour(c, k)
	return mixcolour(0, c, k)
end

-- the light at an hour: sun colour, sky light, ambient, sky brightness
function daynight_light(hour)
	local keys = daynight.keys
	for i = 1, #keys - 1 do
		local a, b = keys[i], keys[i + 1]
		if hour >= a[1] and hour <= b[1] then
			local t = (b[1] > a[1]) and (hour - a[1]) / (b[1] - a[1]) or 0
			return mixcolour(a[2], b[2], t), mixcolour(a[3], b[3], t), mixcolour(a[4], b[4], t), mix(a[5], b[5], t)
		end
	end
	local k = keys[#keys]
	return k[2], k[3], k[4], k[5]
end

-- how low the sun (or moon) goes, in degrees: lower, its light comes along
-- the ground, and the shadow map's points, stretched over it, show as
-- steps at the shadows' edges that shift as the camera moves; it fades out
-- as it sets all the same
daynight.lowest = daynight.lowest or 14

-- where the light comes from: yaw and pitch in degrees, and how high above
-- the horizon (0 to 1), to fade it out as it sets
function daynight_sky(hour)
	local rise, set = daynight.sunrise, daynight.sunset
	local t, top
	if hour >= rise and hour <= set then
		t, top = (hour - rise) / (set - rise), 65    -- the sun
	else
		local night = 24 - (set - rise)
		t, top = ((hour - set) % 24) / night, 50     -- the moon
	end
	local height = math.sin(t * math.pi)
	return 90 + t * 180, math.max(daynight.lowest, top * height), math.min(1, height * 6)
end

function daynight_hour()
	if e.r_clock_exists("day") == 0 then return 12 end
	return (e.r_clock_get("day") % daynight.length) / daynight.length * 24
end

function daynight_set(hour)
	if e.r_clock_exists("day") == 0 then e.r_clock_new("day", 0, 1) end
	local now = e.r_clock_get("day")
	local day = now - now % daynight.length
	e.r_clock_set("day", math.floor(day + (tonumber(hour) % 24) / 24 * daynight.length))
	daynight_update()
end

function daynight_apply(hour)
	for group, l in pairs(daynight.lights) do
		local k = lit(l, hour)
		e["light_" .. group] = k > 0
			and string.format('result "%d %d %d %d"', math.floor(l.radius * (0.5 + 0.5 * k)),
				math.floor((l.colour >> 16 & 0xFF) * k), math.floor((l.colour >> 8 & 0xFF) * k),
				math.floor((l.colour & 0xFF) * k))
			or 'result "0"'
	end
	for material, g in pairs(daynight.glows) do
		local slot = tonumber(e.getalias("matslot_" .. material))
		if slot then
			local k = lit(g, hour)
			e.texparam(slot, "glowcolor", g.r * k, g.g * k, g.b * k, 0)
		end
	end
	for model, g in pairs(daynight.modelglows) do
		e.modelglow(model, g.percent * lit(g, hour))
	end
	local sun, sky, ambient, bright = daynight_light(hour)
	local yaw, pitch, up = daynight_sky(hour)
	sun = scalecolour(sun, up)
	local set = string.format("skylight 0x%06X; ambient 0x%06X; atmobright %.3f", sky, ambient, bright)
	-- the sun's colour only when it has changed enough to be seen: each
	-- change makes the engine light the world's bounced light again (its
	-- radiance hints, a frame or several of work); where it is, as it goes
	-- (sunstep 0), its shadows moving a little at a time rather than in
	-- jumps, the engine lighting the bounced light again only every few
	-- degrees (rhsunstep)
	local last = daynight.sunnow
	if not last or daynight_colourdiff(last.sun, sun) >= daynight.suncolourstep
		or math.abs(((last.yaw - yaw + 180) % 360) - 180) >= daynight.sunstep
		or math.abs(last.pitch - pitch) >= daynight.sunstep then
		daynight.sunnow = { sun = sun, yaw = yaw, pitch = pitch }
		last = daynight.sunnow
	end
	e.mapoverride(string.format("%s; sunlight 0x%06X; sunlightyaw %.2f; sunlightpitch %.2f",
		set, last.sun, last.yaw % 360, last.pitch))
end

-- how much the sun's colour (in steps of 255) and place (degrees) change
-- before they are applied (daynight_apply)
daynight.suncolourstep = daynight.suncolourstep or 6
daynight.sunstep = daynight.sunstep or 0

function daynight_colourdiff(a, b)
	local d = 0
	for shift = 0, 16, 8 do
		d = math.max(d, math.abs(((a >> shift) & 255) - ((b >> shift) & 255)))
	end
	return d
end

function daynight_update()
	if e.editing == 0 then daynight_apply(daynight_hour()) end
	return true -- keeps the timer going
end

function daynight_start(length, hour)
	daynight.length = tonumber(length) or daynight.length
	if e.r_clock_exists("day") == 0 then
		e.r_clock_new("day", 0, 1)
		daynight_set(tonumber(hour) or 8)
	end
	-- saved games keep the timer as text, so it calls a named function
	e.r_timer("daynight", 250, "luacall daynight_update", "")
	daynight_update()
end
