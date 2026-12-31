Actor types: NAME.lua returns actor { think = ..., on = { ... }, dialogue = { ... } },
which any entity whose script is NAME follows (an item's, a character's, a
trigger's...). See docs/actors.md.

default critter, default item, default container, default trigger, default
obstacle and default platform are what the definitions use when they name
no script; null does nothing; player is the player's.
