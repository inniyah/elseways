-- A calendar for the game: seconds, days, months of 30 days, years of 12
-- months, kept in the game's globals (saved with the game). Nothing starts
-- it; to have time go by, a game's rules can do:
--
--   time_start(8 * 3600, 1, 2, 2013)        -- 8:00, day 1, month 2, 2013
--   engine.r_timer("time", 1000, "luacall time_tick", "")
--
-- time_advance(seconds, days, months, years) moves it on; time_format("%3:%2")
-- gives it as text (%1 seconds to %6 years); time_before and time_after
-- compare a time with it.

local names = { "__time", "__day", "__month", "__year", "__timescale" }

local function get(i) return tonumber(engine.r_global_get(names[i])) or 0 end
local function set(i, v) engine.r_global_set(names[i], v) end

function time_start(seconds, day, month, year, scale)
	local values = { seconds or 0, day or 1, month or 1, year or 1, scale or 1 }
	for i, n in ipairs(names) do
		if engine.r_global_exists(n) ~= 0 then set(i, values[i]) else engine.r_global_new(n, values[i]) end
	end
end

function time_now() return get(1), get(2), get(3), get(4) end

local function normalise()
	local t, d, m, y = time_now()
	d = d + t // 86400; t = t % 86400
	m = m + (d - 1) // 30; d = (d - 1) % 30 + 1
	y = y + (m - 1) // 12; m = (m - 1) % 12 + 1
	set(1, t); set(2, d); set(3, m); set(4, y)
end

function time_advance(seconds, days, months, years)
	set(1, get(1) + (seconds or 0)); set(2, get(2) + (days or 0))
	set(3, get(3) + (months or 0)); set(4, get(4) + (years or 0))
	normalise()
end

-- each second of the game's time, at its scale
function time_tick() time_advance(get(5)) return true end

local function compare(less, seconds, days, months, years)
	local now = { time_now() }
	local given = { seconds, days, months, years }
	for i = 4, 1, -1 do
		if given[i] ~= nil and given[i] ~= now[i] then
			if less then return given[i] < now[i] end
			return given[i] > now[i]
		end
	end
	return false
end
function time_before(...) return compare(true, ...) end
function time_after(...) return compare(false, ...) end

function time_to_millis(seconds, days, months, years)
	return 1000 * ((((years or 0) * 12 + (months or 0)) * 30 + (days or 0)) * 86400 + (seconds or 0))
end

function time_format(fmt)
	local t, d, m, y = time_now()
	local parts = { t % 60, t // 60 % 60, t // 3600, d, m, y }
	return (fmt:gsub("%%(%d)", function(n) return tostring(parts[tonumber(n)] or "") end))
end
