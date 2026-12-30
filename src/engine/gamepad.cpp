// gamepad.cpp: gamepads (SDL3) as keys and a mouse
//
// Every button is a key with a name of its own (config/keymap.cfg: PAD_A,
// PAD_B, PAD_START, PAD_UP ...), so it is bound like any key. The left
// stick and the triggers are keys too, pressed past a dead zone: PAD_LS_UP,
// PAD_LS_DOWN, PAD_LS_LEFT, PAD_LS_RIGHT, PAD_LT, PAD_RT. The right stick
// moves the view as the mouse does.
//
// While a menu takes the cursor, the sticks move the cursor, A clicks, and
// B is Escape; START is Escape always, which opens and closes the menu.

#include "engine.h"

VARP(gamepad, 0, 1, 1);                     // use gamepads
FVARP(gamepaddeadzone, 0, 0.35f, 0.95f);    // how far a stick or trigger goes before it counts as pressed
FVARP(gamepadlook, 0, 900, 10000);          // how fast the right stick turns the view: mouse motion per second at full tilt
VARP(gamepadinvert, 0, 0, 1);               // the right stick's up looks down
FVARP(gamepadcursor, 0, 0.8f, 10);          // how fast the sticks move a menu's cursor: screens per second at full tilt

enum
{
    PADKEY_BUTTON = -100,                   // -100 - button: SDL_GamepadButton
    PADKEY_AXIS = -140,                     // -140 - i: left stick up, down, left, right, right stick
                                            // up, down, left, right, left trigger, right trigger
    PADKEY_AXES = 10, PADKEY_STICKS = 8
};

static vector<SDL_Gamepad *> pads;
static bool axisdown[PADKEY_AXES]; // the stick and trigger keys pressed now
static float leftx = 0, lefty = 0;  // the left stick, past the dead zone: right and up, from -1 to 1
static float lookremx = 0, lookremy = 0, cursorremx = 0, cursorremy = 0;

static void openpad(SDL_JoystickID id)
{
    if(!SDL_IsGamepad(id)) return;
    loopv(pads) if(SDL_GetGamepadID(pads[i]) == id) return;
    SDL_Gamepad *pad = SDL_OpenGamepad(id);
    if(!pad) return;
    pads.add(pad);
    const char *name = SDL_GetGamepadName(pad);
    conoutf("gamepad: %s", name ? name : "connected");
}

static void closepad(SDL_JoystickID id)
{
    loopv(pads) if(SDL_GetGamepadID(pads[i]) == id)
    {
        SDL_CloseGamepad(pads.remove(i));
        break;
    }
    if(pads.empty()) leftx = lefty = 0;
    if(pads.empty()) loopi(PADKEY_AXES) if(axisdown[i])
    {
        axisdown[i] = false;
        processkey(PADKEY_AXIS - i, false);
    }
}

// a button, as a key; in a menu, A clicks and B goes back
static void padbutton(int button, bool down)
{
    if(button == SDL_GAMEPAD_BUTTON_START) { processkey(SDLK_ESCAPE, down); return; }
    if(UI::hascursor(false))
    {
        if(button == SDL_GAMEPAD_BUTTON_SOUTH) { processkey(-1, down); return; }
        if(button == SDL_GAMEPAD_BUTTON_EAST) { processkey(SDLK_ESCAPE, down); return; }
    }
    processkey(PADKEY_BUTTON - button, down);
}

static float readaxis(SDL_Gamepad *pad, SDL_GamepadAxis axis)
{
    return clamp(SDL_GetGamepadAxis(pad, axis) / 32767.0f, -1.0f, 1.0f);
}

// beyond the dead zone, from 0 to 1, and the sign
static float shaped(float v)
{
    float a = fabs(v);
    if(a <= gamepaddeadzone) return 0;
    return (v < 0 ? -1 : 1) * (a - gamepaddeadzone) / (1 - gamepaddeadzone);
}

static void setaxiskey(int i, float v)
{
    // pressed past the dead zone, let go a little inside it, so that a stick
    // held at the edge doesn't chatter
    bool down = axisdown[i] ? v > gamepaddeadzone * 0.8f : v > gamepaddeadzone;
    if(down == axisdown[i]) return;
    axisdown[i] = down;
    // in a menu the sticks are the cursor: only let go of what was held
    if(down && UI::hascursor(false) && i < PADKEY_STICKS) { axisdown[i] = false; return; }
    processkey(PADKEY_AXIS - i, down);
}

// once a frame: the sticks and triggers, of all gamepads together
void updategamepads()
{
    if(!gamepad || pads.empty()) return;
    float lx = 0, ly = 0, rx = 0, ry = 0, lt = 0, rt = 0;
    loopv(pads)
    {
        SDL_Gamepad *pad = pads[i];
        float v;
        #define TAKE(var, axis) v = readaxis(pad, axis); if(fabs(v) > fabs(var)) var = v;
        TAKE(lx, SDL_GAMEPAD_AXIS_LEFTX);
        TAKE(ly, SDL_GAMEPAD_AXIS_LEFTY);
        TAKE(rx, SDL_GAMEPAD_AXIS_RIGHTX);
        TAKE(ry, SDL_GAMEPAD_AXIS_RIGHTY);
        TAKE(lt, SDL_GAMEPAD_AXIS_LEFT_TRIGGER);
        TAKE(rt, SDL_GAMEPAD_AXIS_RIGHT_TRIGGER);
        #undef TAKE
    }
    // the left stick as it is, for moving analog (gamepadleft): its way,
    // and how far it is tilted, past the dead zone, round as the stick goes
    float tilt = sqrtf(lx*lx + ly*ly);
    if(tilt > gamepaddeadzone && !UI::hascursor(false))
    {
        float k = min((tilt - gamepaddeadzone) / (1 - gamepaddeadzone), 1.0f) / tilt;
        leftx = lx * k;
        lefty = -ly * k;
    }
    else leftx = lefty = 0;
    setaxiskey(0, -ly); setaxiskey(1, ly); setaxiskey(2, -lx); setaxiskey(3, lx);
    setaxiskey(4, -ry); setaxiskey(5, ry); setaxiskey(6, -rx); setaxiskey(7, rx);
    setaxiskey(8, lt); setaxiskey(9, rt);

    float secs = curtime / 1000.0f;
    if(UI::hascursor(false))
    {
        // either stick moves the cursor
        float cx = shaped(fabs(lx) > fabs(rx) ? lx : rx), cy = shaped(fabs(ly) > fabs(ry) ? ly : ry);
        float fx = cx * fabs(cx) * gamepadcursor * secs * screenw + cursorremx,
              fy = cy * fabs(cy) * gamepadcursor * secs * screenh + cursorremy;
        int dx = int(fx), dy = int(fy);
        cursorremx = fx - dx;
        cursorremy = fy - dy;
        if(dx || dy) UI::movecursor(dx, dy);
        return;
    }
    // the right stick turns the view, faster towards the edge
    float sx = shaped(rx), sy = shaped(ry);
    if(gamepadinvert) sy = -sy;
    float fx = sx * fabs(sx) * gamepadlook * secs + lookremx,
          fy = sy * fabs(sy) * gamepadlook * secs + lookremy;
    int dx = int(fx), dy = int(fy);
    lookremx = fx - dx;
    lookremy = fy - dy;
    if(dx || dy) mousemove(dx, dy);
}

// The left stick, for moving analog: right and up, from -1 to 1, 0 inside
// the dead zone (and with no gamepad, or in a menu); false if it is let go.
// Its length is how far it is tilted.
bool gamepadleft(float &x, float &y)
{
    x = gamepad && pads.length() ? leftx : 0;
    y = gamepad && pads.length() ? lefty : 0;
    return x || y;
}

// the gamepad events among SDL's; true if it was one
bool gamepadevent(const SDL_Event &event)
{
    switch(event.type)
    {
        case SDL_EVENT_GAMEPAD_ADDED: openpad(event.gdevice.which); return true;
        case SDL_EVENT_GAMEPAD_REMOVED: closepad(event.gdevice.which); return true;
        case SDL_EVENT_GAMEPAD_BUTTON_DOWN:
        case SDL_EVENT_GAMEPAD_BUTTON_UP:
            if(gamepad) padbutton(event.gbutton.button, event.gbutton.down);
            return true;
        case SDL_EVENT_GAMEPAD_AXIS_MOTION: return true; // read once a frame
    }
    return false;
}

// gamepads: the names of the gamepads connected
ICOMMAND(gamepads, "", (),
{
    vector<char> buf;
    loopv(pads)
    {
        const char *name = SDL_GetGamepadName(pads[i]);
        if(i) buf.add(' ');
        defformatstring(quoted, "\"%s\"", name ? name : "gamepad");
        buf.put(quoted, strlen(quoted));
    }
    buf.add('\0');
    result(buf.getbuf());
});

// A gamepad simulated by SDL, for trying things out without one:
// gamepadvirtual attaches it, then gamepadvirtualbutton BUTTON 1/0 and
// gamepadvirtualaxis AXIS VALUE (-32768 to 32767) work it; the numbers are
// SDL's SDL_GamepadButton and SDL_GamepadAxis.
static SDL_Joystick *virtualpad = NULL;

ICOMMAND(gamepadvirtual, "", (),
{
    if(virtualpad) return;
    SDL_VirtualJoystickDesc desc;
    SDL_INIT_INTERFACE(&desc);
    desc.type = SDL_JOYSTICK_TYPE_GAMEPAD;
    desc.naxes = SDL_GAMEPAD_AXIS_COUNT;
    desc.nbuttons = SDL_GAMEPAD_BUTTON_COUNT;
    desc.name = "Virtual gamepad";
    SDL_JoystickID id = SDL_AttachVirtualJoystick(&desc);
    if(!id) { conoutf(CON_ERROR, "gamepadvirtual: %s", SDL_GetError()); return; }
    virtualpad = SDL_OpenJoystick(id);
});
ICOMMAND(gamepadvirtualbutton, "ii", (int *button, int *down),
{
    if(virtualpad) SDL_SetJoystickVirtualButton(virtualpad, *button, *down != 0);
});
ICOMMAND(gamepadvirtualaxis, "ii", (int *axis, int *value),
{
    if(virtualpad) SDL_SetJoystickVirtualAxis(virtualpad, *axis, Sint16(clamp(*value, -32768, 32767)));
});
