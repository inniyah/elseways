# The game's content in Lua

A game's content is written in Lua: its definitions (items, characters,
containers...), its actors' scripts, its map scripts, its rules. Wherever
the game loads `NAME.cfg`, `NAME.lua` is used in its place when there is
one, so a game may still be written in CubeScript; the four games in
`games/` are all in Lua. What stays in CubeScript is what the engine sets up
(docs/architecture.md): the game's manifest (`games/<game>.cfg`: the
standard HUD, materials, keys, the camera) and the interface's menus, which
ask the game what they show (`r_relation`, `r_relationname`, `r_hostile`,
`r_samefaction` for relations).

## The game's own files

As the game is loaded, after its definitions and scripts:
- `tools/*.lua`: its Lua libraries (experience, calendar);
- `game.lua`: what the game is, `gameinfo { maps = { side = "side" },
  firstmap = "side", version = 1, compat = 1, friendlyfire = 1,
  utilities = { "daynight" } }` (each map with its script, and the files of
  `config/rpg/utilities` it uses);
- `rules.lua`: its rules (below);
- `hud.lua`: its own parts of the HUD, drawn each frame
  (`engine.r_hud("rules", handler(function() ... end))` with `r_hud_text`
  and such; see the platformer's).

## Definitions

A file of `items/`, `critters/`, `containers/`, `obstacles/`, `platforms/`,
`triggers/`, `ammo/`, `statuses/`, `effects/`, `factions/`, `merchants/` or
`recipes/` returns a table, whose fields are the `r_KIND_*` commands of what
it defines:

```lua
-- items/apple.lua
local eat = import "includes/edible food"   -- what includes/edible food.lua returns

return item {
	name = "Apple",
	icon = "items/apple",
	mdl = "legacy/hirato/box/standard",
	scale = .5,
	category = "food",                        -- a key of categories.lua
	weight = .5,
	value = 1,
	uses = { eat("Apple") },                  -- weapon {...}, consumable {...}, armour {...}
	data = { consume = true },                -- for its script, not the engine
}
```

- The kinds: `item`, `char`, `container`, `obstacle`, `platform`, `trigger`,
  `ammo`, `status`, `effect`, `faction`, `merchant`, `recipe`. A field `name`
  is `r_item_name`; a list gives the arguments of a command that takes
  several (`spin = { 0, 50, 4 }`); a field named `add...`, or a list of lists,
  is called once for each entry (`add_ingredient = { { "apple", 5 } }`,
  `addgeneric = { { C.STATUS_HEALTH, 5, 5000 } }`); `true` and `false` are 1
  and 0.
- An item's uses: `weapon { }`, `consumable { }`, `armour { }`, with the
  `r_item_use_*` fields and `statuses = { { status, element, strength } }`.
- `locals = { name = value }` sets the entity's locals; for a Lua actor they
  start its memory.
- `C.NAME` is a constant of `config/rpg/enums.cfg` (`C.ATTACK_SLASH`,
  `C.SLOT_LHAND | C.SLOT_RHAND`).
- The files of the game's root: `categories.lua` (`categories { {"food",
  "Food"}, ... }`), `tips.lua` (`tips { "..." }`), `variables.lua`
  (`globals { name = value }`), `player.lua` (`char { ... }`).
- Characters, items and the rest are made anew each time one is spawned, so
  a definition may be random (`math.random`): see `critters/townsperson.lua`.
- `import("includes/NAME")` gives what that file returns, loaded once.

## Map scripts

`mapscripts/NAME.lua` returns `mapscript { on = { load = function(ev) ... end } }`:
the answers to its maps' signals (`load`, `enter`, `leave`, and the game
rules' `counter_NAME_max`, `clock_NAME_done`, `win`, `lose`...). They run in
the main state, at once.

## Cutscenes and tools

A cutscene, `cutscenes/NAME.lua`, calls the `cs_*` commands through the
engine table, with `handler()` for the code they run later. The game's
manifest loads its Lua libraries from `tools/` (experience, calendar); the
interface's CubeScript calls them through aliases (`r_invest_attr`).

# Actors

An actor is an entity whose script is a Lua file, `scripts/NAME.lua`:
characters, but also items, triggers, containers, obstacles and platforms.

The host is `config/rpg/actors.lua`; the engine's side is
`src/rpggame/rpgactors.cpp`. The design behind it, and why it is shaped this
way, is in `docs/architecture.md`: Lua proposes, C++ decides.

## A type

```lua
-- games/platformer/scripts/villager.lua
return actor {
	base = "default critter",            -- takes think, on, dialogue and xp from it

	think = function(self)               -- its life, a coroutine
		self.mem.home = self.mem.home or world.nearest_location(self:pos())
		while true do
			self:patrol({ self.mem.home, 1 }, { wait = self:rand(3000, 7000) })
			wait(5)                      -- seconds; wait() is the next turn
		end
	end,

	on = {                               -- answers to events: short, no waiting
		hit = function(self, ev) ... end,
	},

	dialogue = {
		main = { text = "Lovely day, isn't it?", replies = { { "It is." } } },
	},
}
```

Other fields: `xp` (for the game's rules), `rhythm` (think every N ticks,
instead of by distance), `talk = false` (don't open the dialogue on
interact).

## The tick

The simulation runs at a fixed rate, `simrate` (20 a second). On each tick,
for each actor on the map, in id order: its events are delivered to `on`,
then `think` is resumed if it's its turn. It's its turn every 2 ticks (10 a
second) near the player, every 4 beyond 512 units, every 10 beyond 1024; and
not while it waits or is dead. Then what all of them asked for is applied, in
id order.

Each `think` turn and each `on` answer may run `actorbudget` instructions
(200000). Past that it stops with an error in the console; a `think` that
fails stops for good (until the types are loaded again).

## What an actor reads

- `self.id`, `self.type`, `self.mem` (its memory: data only, and saved)
- `self:pos()` → `{x, y, z}`, `self:yaw()`, `world.size(id)` (radius,
  height), `self:name()`, `self:health()`, `self:state()`
  ("alive", "dead"), `self:alive()`, `self:intent()` (the goal it follows now:
  "go", "patrol", "attack"...), `self:relation(id)` ("hostile", "wary",
  "friendly", "like")
- `self:rand()` (0 to 1), `self:rand(n)` (1 to n), `self:rand(a, b)`: its own
  chance, the same on every run
- `self:sees(kind, range)` → a list of `{ id, kind, pos, dist, relation,
  alive }`: what is in front of it and not hidden, within `range`
  (`sightrange`, 1024 by default), of `kind` if given. Ask for the kind
  (`self:sees("char")`): it spares a ray for each thing of another kind.
  The engine looks only at what is near, by squares of the map (a spatial
  grid), so the cost doesn't grow with the whole map.
- `world.near(pos, radius, kind)`: what is within radius of a point,
  seen or not, with the same entries (without `relation`)
- `self:events()`: the events delivered since it last asked
- `world.pos(id)`, `world.kind(id)` ("char", "item", "obstacle", "container",
  "platform", "trigger"), `world.name(id)`, `world.alive(id)`,
  `world.relation(a, b)` (score 0-100 and its name), `world.faction(id)`,
  `world.location(tag)` (pos and radius), `world.nearest_location(pos)`,
  `world.player()`, `world.time()` (simulation milliseconds)

## What it asks for (characters)

Goals last until another replaces them; asking again for the goal it already
has keeps it as it is. A place is a location tag (0 is where it stands), a
point `{x, y, z}`, or anything with an `id` (an entity, such as an entry of
`sees()`).

- `self:go(place)`, which ends with an `arrived` event
- `self:patrol({place, ...}, { wait = ms })`
- `self:follow(id, dist)`, `self:wander(place, radius)`, `self:watch(id)`
- `self:attack(id)`, which ends with `lost` when the target is gone or dead
- `self:flee(id, safe)`, away from it until `safe` units off (256), which
  ends with `safe`
- `self:stop()`; `self:animate(anim, ms)`, alongside the goal
- `self:say(text, ms)` (a line said in passing, over its head as long as
  it takes to read, or `ms`), `self:tell(id, data)` (a `message` for another actor),
  `self:emit(name, data)` (for the game's rules), `self:after(ms, name)` (a
  `timer` event later), `world.change_relation(a, b, delta)`

Platforms: `self:start()` (along their routes), `self:stop()`,
`self:move_to(tag)` (to the route point with that tag, where it waits: an
`arrived` event). A platform that would come down on someone turns back
to the point it came from instead (a `blocked` event, `ev.from` who was
under it). However thin, it can't be gone through: one in it collides by
the side of it one is on, however deep (`sidedbox`, physics.cpp), and going
up it takes along who stands just over it. Any entity: `self:spin(rate)` (turning round, degrees a
second: a gear, a fan; 0 stops it), `self:noise(radius, data)` (the actors
within radius hear it: a `noise` event), `self:hurt(id, amount)` (a
character loses health, and hears of it as a hit: a trap),
`self:place(id, pos)` (puts something there: a teleporter).

For any actor: `self:give(item, n, to)` (to itself by default),
`self:take(item, n, from)`, `self:pickup(by)` (an item in the world, picked
up by `by`), `self:loot()` and `self:trade()` (their window, for the
player), `self:fire()` (a trigger), `self:set(field, value)` (a field of its
definition: `scale`...), `self:chat(node, with)`. And reads: `self:get(field)`,
`self:amount(item)`, `world.inventory(id)`, `world.amount(id, item)`,
`world.find(type)` (the first entity on the map whose script is `type`),
`world.here(kind)`, `world.sees(id)`, `world.ref(name)` (the entity a
CubeScript reference names).

A request the engine refuses comes back as a `failed` event with the intent
and the reason.

## Items in an inventory

An item's script answers its signals in an inventory too (`use`, `equip`...),
in the main state, at once, with an item for `self`: `{ base, owner, use,
charges, quantity, data }` (`data` is the table of `items/BASE.lua`). See
`scripts/default item.lua`, which uses up consumables.

## People with a day

`scripts/townsfolk.lua` is a base for people who live somewhere: a type
built on it says where it goes from each hour (`routine = { { 6, "inn" },
{ 8, "village", 48 } }`: the hour of `config/rpg/utilities/daynight.lua`,
a place by its name, and a radius to walk about there), what it says when
the player comes near (`greeting`) and now and then (`chatter`). They walk
along the map's waypoints (`tools/tiled_ways.py`), in and out of the doors
of the buildings. A place's name is the map's (`world.place(name)`, its
location's tag; `self:go`, `patrol` and `wander` take names too). In
`county`: Mara of the inn, Tobias of the market and Old Bern of the lake.
A day is ten minutes, so a walk across the county takes hours of it: the
places of a day are near one another.

## Held items

An item with `hold = true` in `items/BASE.lua` is one the player can hold
and use on things: a key, a letter, a tool
(`config/rpg/utilities/held.lua`, which a game loads among its utilities).
The player holds one of those they carry: the cross (left and right) changes
it, Y uses it on what is in front of them (what B would talk to, take or
open), or on nothing. The HUD shows it bottom left, and an item new to hold
for a while ("Got: Lantern"); one is taken in hand if none is. Which is held
is the player's local `held`, so it is saved.

Using it is `game.use_on(by, item, target)`: the target's type answers, if
it has `on.use_item` (an event with `by` and `item`, on its next tick);
else the item's own script, if it has `on.use_on` (at once, with the item
for `self` and an event with `by` and `target`; it returns true if it did
something); else the player says it does nothing. In the platformer's
lane, the guide gives a rusty key that opens a padlocked barrel
(`scripts/old barrel.lua`), with a lantern inside (`scripts/lantern.lua`).

## The main state: game

The rules, dialogue, map scripts and items in an inventory change the game
at once, with the `game` table (done by the engine itself, no CubeScript
in between): `game.give`, `game.take`, `game.amount`, `game.use_on`,
`game.pickup`, `game.loot`, `game.trade`, `game.fire`, `game.chat`,
`game.get`, `game.set`, `game.hurt`, `game.place`, `game.noise(pos,
radius, from, data)`, `game.var` and `game.setvar` (locals, as CubeScript
keeps them), `game.signal`, `game.hud`, `game.say(id, text, ms)`. Actors ask instead, and their
requests are applied in their turn.

## Events

`spawn`, `hit {from, amount, friendly}`, `collide {with}`, `step {by}`
(someone is on top of it: a trap, a pressure plate), `noise {pos, from,
dist, data}`, `safe` (fled far enough), `interact {by}`,
`death {by}`, `arrived`, `lost {id}`, `failed {intent, reason}`,
`message {from, data}`, `timer` (its `ev.name` is the timer's name).

When the player interacts with a living actor that isn't hostile, its
dialogue opens at `main`, or at the node `talk` names (`talk = false` for
none, or `talk = function(self, player)` giving a node).

## Dialogue

A node is `{ text = "..." or function(self, player), replies = { ... } }`; a
reply is `{ "what the player says", "next node" }` (no next node ends the
talk), with optional `when = function(self, player)` (show it?) and
`action = function(self, player)`.

A node with replies is a conversation: a band at the bottom of the screen
(`config/rpg/ui.cfg`, `chat`) that takes no input, so that the world goes
on and the player may walk away, which ends it (`chatleave` units, 112).
Its text comes out `chatspeed` letters a second (60; 0: at once). With the
gamepad (`config/rpg/gamepad.cfg`): A shows it all, then takes the chosen
reply (`chatpick`); the cross chooses (`chatmove`); B leaves (`chatstop`).
A node with no replies (at the start, or as the last word) is a line said
in passing, over the speaker's head, as `say` is. Over what the player
would use, its name and what the interact button does with it (`[B] Talk`,
take, open, use).

## The game's rules

`games/<game>/rules.lua` runs in the main state, with the types. A rule hears
the actors' `emit` and the engine's own events (`actor_death`, and
`item_pickup` with `by`, `item`, `amount`):

```lua
rule("actor_death", function(ev)          -- ev: id, by, type, def, mem
	if ev.by == world.player() then
		xp_give(ev.by, ev.def.xp or 25)         -- tools/experience.lua
	end
end)
```

## Saving

Before a game is saved, each actor's memory, its chance and its pending
timers are written as data-only text into its locals (`__actor`); loading
reads them back without running code. The coroutine isn't saved: `think`
starts again, so write it to pick up from `mem`.
