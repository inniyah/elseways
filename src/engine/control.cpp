// control.cpp: the control channel, for tools outside the game (a console,
// panels): they connect by TCP and talk in lines of JSON, one message a
// line. Protocol version 0: docs/control-protocol.md.
//
// Started with --control[=PORT] on the command line (PORT 28790 by
// default), or /controllisten PORT; it listens on 127.0.0.1 only. Requests
// are run on the main thread, between frames, as typed into the console:
//
//   {"id": 1, "op": "exec", "code": "map county"}
//   -> {"id": 1, "ok": true, "result": "", "output": ["..."]}
//   {"id": 2, "op": "get", "name": "camsmooth"}
//   -> {"id": 2, "ok": true, "ident": {"name": "camsmooth", "type": "int",
//       "min": 0, "max": 10000, "persist": true, "value": 300}}
//   {"id": 3, "op": "subscribe", "events": ["console", "var", "map"]}
//   -> {"event": "console", "kind": "info", "text": "..."} for each line
//
// The game goes on as it is with no tools connected, and with tools that
// hang or go: a client that doesn't read what it is sent is dropped.

#include "engine.h"

extern char *version;
extern void keysrunning(const char *name, vector<char *> &keys);

// Debug actions: what a developer does to the game while making it (load
// the map again, a screenshot, the hour of the day...), each a command of
// its own, dev_NAME, so that the keys, the panel outside the game and the
// one in it run the same thing:
//
//     devaction dev_NAME GROUP LABEL CODE
//
// defines the alias dev_NAME (CODE) and lists it, for the tools (dev.list,
// dev.run) to show and run. config/dev.cfg has the engine's, a game adds its
// own (games/platformer.cfg); the keys are binds to them.
namespace dev
{
    struct action { char *name, *group, *label; };
    static vector<action> actions;

    static action *find(const char *name)
    {
        loopv(actions) if(!strcmp(actions[i].name, name)) return &actions[i];
        return NULL;
    }

    static void define(const char *name, const char *group, const char *label, const char *code)
    {
#if !HARMOS_DEV
        return; // a build for players has no debug actions
#endif
        if(strncmp(name, "dev_", 4) || !name[4]) { conoutf(CON_ERROR, "devaction: %s: a debug action's name starts with dev_", name); return; }
        action *a = find(name);
        if(!a)
        {
            a = &actions.add();
            a->name = newstring(name);
        }
        else { delete[] a->group; delete[] a->label; }
        a->group = newstring(group);
        a->label = newstring(label[0] ? label : name + 4);
        alias(name, code);
    }
}

ICOMMAND(devaction, "ssss", (char *name, char *group, char *label, char *code), dev::define(name, group, label, code));
ICOMMAND(devactions, "", (),
{
    vector<char> buf;
    loopv(dev::actions) { if(i) buf.add(' '); buf.put(dev::actions[i].name, strlen(dev::actions[i].name)); }
    buf.add('\0');
    result(buf.getbuf());
});

namespace control
{
    static const int PROTOCOL = 0;
    static const int DEFAULTPORT = 28790;
    static const int MAXIN = 1<<20;      // a request is at most this long
    static const int MAXOUT = 8<<20;     // what a client hasn't read yet, at most
    static const int MAXTOOLS = 8;

    enum { EV_CONSOLE = 1<<0, EV_VAR = 1<<1, EV_MAP = 1<<2, EV_METER = 1<<3 };

    struct client
    {
        ENetSocket sock;
        vector<char> in, out;
        int events;
        bool dead;
        client() : sock(ENET_SOCKET_NULL), events(0), dead(false) {}
    };

    static ENetSocket listener = ENET_SOCKET_NULL;
    static int listenport = 0;
    static vector<client *> clients;

    // the console lines an exec writes, for its answer
    static vector<char *> *capture = NULL;
    static bool capturederror = false;

    // ---- JSON: what the protocol needs of it ----

    struct jvalue
    {
        enum { NUL, BOOL, NUM, STR, ARR, OBJ } type;
        double num;
        bool b;
        vector<char> str;
        vector<jvalue *> items;          // ARR, OBJ
        vector<char *> keys;             // OBJ
        jvalue() : type(NUL), num(0), b(false) {}
        ~jvalue() { items.deletecontents(); keys.deletearrays(); }

        jvalue *get(const char *key) const
        {
            if(type != OBJ) return NULL;
            loopv(keys) if(!strcmp(keys[i], key)) return items[i];
            return NULL;
        }
        const char *s() const { return type == STR ? str.getbuf() : NULL; }
    };

    struct jparser
    {
        const char *p, *end;
        const char *err;
        jparser(const char *s, int len) : p(s), end(s + len), err(NULL) {}

        void ws() { while(p < end && (*p == ' ' || *p == '\t' || *p == '\r' || *p == '\n')) p++; }
        bool fail(const char *e) { if(!err) err = e; return false; }

        static void utf8(vector<char> &out, uint c)
        {
            if(c < 0x80) out.add(c);
            else if(c < 0x800) { out.add(0xC0 | (c>>6)); out.add(0x80 | (c&0x3F)); }
            else if(c < 0x10000) { out.add(0xE0 | (c>>12)); out.add(0x80 | ((c>>6)&0x3F)); out.add(0x80 | (c&0x3F)); }
            else { out.add(0xF0 | (c>>18)); out.add(0x80 | ((c>>12)&0x3F)); out.add(0x80 | ((c>>6)&0x3F)); out.add(0x80 | (c&0x3F)); }
        }

        bool hex4(uint &c)
        {
            if(end - p < 4) return fail("bad \\u escape");
            c = 0;
            loopi(4)
            {
                char h = *p++;
                c <<= 4;
                if(h >= '0' && h <= '9') c |= h - '0';
                else if(h >= 'a' && h <= 'f') c |= h - 'a' + 10;
                else if(h >= 'A' && h <= 'F') c |= h - 'A' + 10;
                else return fail("bad \\u escape");
            }
            return true;
        }

        bool str(vector<char> &out)
        {
            if(p >= end || *p != '"') return fail("a string expected");
            p++;
            while(p < end && *p != '"')
            {
                char c = *p++;
                if(c != '\\') { out.add(c); continue; }
                if(p >= end) break;
                switch(*p++)
                {
                    case '"': out.add('"'); break;
                    case '\\': out.add('\\'); break;
                    case '/': out.add('/'); break;
                    case 'b': out.add('\b'); break;
                    case 'f': out.add('\f'); break;
                    case 'n': out.add('\n'); break;
                    case 'r': out.add('\r'); break;
                    case 't': out.add('\t'); break;
                    case 'u':
                    {
                        uint c;
                        if(!hex4(c)) return false;
                        if(c >= 0xD800 && c < 0xDC00 && end - p >= 6 && p[0] == '\\' && p[1] == 'u')
                        {
                            p += 2;
                            uint lo;
                            if(!hex4(lo)) return false;
                            c = 0x10000 + ((c - 0xD800) << 10) + (lo - 0xDC00);
                        }
                        utf8(out, c);
                        break;
                    }
                    default: return fail("bad escape in a string");
                }
            }
            if(p >= end) return fail("a string not closed");
            p++;
            out.add('\0');
            return true;
        }

        jvalue *value(int depth = 0)
        {
            if(depth > 32) { fail("nested too deep"); return NULL; }
            ws();
            if(p >= end) { fail("a value expected"); return NULL; }
            jvalue *v = new jvalue;
            if(*p == '"') { v->type = jvalue::STR; if(!str(v->str)) { delete v; return NULL; } }
            else if(*p == '{' || *p == '[')
            {
                bool obj = *p++ == '{';
                v->type = obj ? jvalue::OBJ : jvalue::ARR;
                ws();
                if(p < end && *p == (obj ? '}' : ']')) { p++; return v; }
                for(;;)
                {
                    if(obj)
                    {
                        ws();
                        vector<char> key;
                        if(!str(key)) { delete v; return NULL; }
                        ws();
                        if(p >= end || *p != ':') { fail("':' expected"); delete v; return NULL; }
                        p++;
                        v->keys.add(newstring(key.getbuf()));
                    }
                    jvalue *item = value(depth + 1);
                    if(!item) { delete v; return NULL; }
                    v->items.add(item);
                    ws();
                    if(p < end && *p == ',') { p++; continue; }
                    if(p < end && *p == (obj ? '}' : ']')) { p++; break; }
                    fail(obj ? "',' or '}' expected" : "',' or ']' expected");
                    delete v;
                    return NULL;
                }
            }
            else if(!strncmp(p, "true", min(int(end - p), 4)) && end - p >= 4) { v->type = jvalue::BOOL; v->b = true; p += 4; }
            else if(!strncmp(p, "false", min(int(end - p), 5)) && end - p >= 5) { v->type = jvalue::BOOL; v->b = false; p += 5; }
            else if(!strncmp(p, "null", min(int(end - p), 4)) && end - p >= 4) { p += 4; }
            else if(*p == '-' || (*p >= '0' && *p <= '9'))
            {
                string buf;
                int n = 0;
                while(p < end && n < MAXSTRLEN-1 && strchr("+-0123456789.eE", *p)) buf[n++] = *p++;
                buf[n] = '\0';
                v->type = jvalue::NUM;
                v->num = strtod(buf, NULL);
            }
            else { fail("a value expected"); delete v; return NULL; }
            return v;
        }
    };

    static void jstr(vector<char> &out, const char *s)
    {
        out.add('"');
        for(; *s; s++)
        {
            uchar c = *s;
            switch(c)
            {
                case '"': out.put("\\\"", 2); break;
                case '\\': out.put("\\\\", 2); break;
                case '\n': out.put("\\n", 2); break;
                case '\r': out.put("\\r", 2); break;
                case '\t': out.put("\\t", 2); break;
                default:
                    if(c < 0x20) { defformatstring(u, "\\u%04x", c); out.put(u, strlen(u)); }
                    else out.add(c);
            }
        }
        out.add('"');
    }

    static void jkey(vector<char> &out, const char *key) { if(out.length() > 1) out.add(','); jstr(out, key); out.add(':'); }
    static void jkstr(vector<char> &out, const char *key, const char *val) { jkey(out, key); jstr(out, val); }
    static void jkraw(vector<char> &out, const char *key, const char *raw) { jkey(out, key); out.put(raw, strlen(raw)); }
    static void jkid(vector<char> &out, const jvalue *id)
    {
        if(!id) return;
        if(id->type == jvalue::NUM) { defformatstring(n, "%.17g", id->num); jkraw(out, "id", n); }
        else if(id->type == jvalue::STR) jkstr(out, "id", id->s());
    }

    // the console's text without its colours (\fN, \f[...], \f(...))
    static void plain(vector<char> &out, const char *s)
    {
        for(; *s; s++)
        {
            if(*s != '\f') { out.add(*s); continue; }
            if(!s[1]) break;
            s++;
            if(*s == '[' || *s == '(')
            {
                char close = *s == '[' ? ']' : ')';
                while(s[1] && s[1] != close) s++;
                if(s[1]) s++;
            }
        }
        out.add('\0');
    }

    static const char *kindname(int type)
    {
        if(type&CON_ERROR) return "error";
        if(type&CON_WARN) return "warn";
        if(type&CON_DEBUG) return "debug";
        if(type&CON_ECHO) return "echo";
        return "info";
    }

    // ---- clients ----

    static void send(client &c, vector<char> &msg)
    {
        if(c.dead) return;
        if(c.out.length() + msg.length() + 1 > MAXOUT)
        {
            c.dead = true;    // it doesn't read: let it go, the game goes on
            return;
        }
        c.out.put(msg.getbuf(), msg.length());
        c.out.add('\n');
    }

    static void hello(client &c)
    {
        vector<char> m;
        m.add('{');
        jkstr(m, "event", "hello");
        defformatstring(proto, "%d", PROTOCOL);
        jkraw(m, "protocol", proto);
        jkstr(m, "engine", "Harmos");
        jkstr(m, "version", version);
        jkraw(m, "capabilities", "[\"exec\",\"get\",\"set\",\"list\",\"subscribe\",\"console\",\"var\",\"map\",\"dev\",\"meter\"]");
        m.add('}');
        send(c, m);
    }

    static void error(client &c, const jvalue *id, const char *msg)
    {
        vector<char> m;
        m.add('{');
        jkid(m, id);
        jkraw(m, "ok", "false");
        jkstr(m, "error", msg);
        m.add('}');
        send(c, m);
    }

    static void ok(client &c, const jvalue *id)
    {
        vector<char> m;
        m.add('{');
        jkid(m, id);
        jkraw(m, "ok", "true");
        m.add('}');
        send(c, m);
    }

    static void exec(client &c, const jvalue *id, const char *code)
    {
        vector<char *> lines;
        vector<char *> *was = capture;
        bool waserror = capturederror;
        capture = &lines;
        capturederror = false;
        char *result = executestr(code);
        bool failed = capturederror;
        capture = was;
        capturederror = waserror;

        vector<char> m;
        m.add('{');
        jkid(m, id);
        jkraw(m, "ok", failed ? "false" : "true");
        if(failed)
        {
            const char *first = "";
            loopv(lines) if(lines[i][0] == '!') { first = lines[i] + 1; break; }
            jkstr(m, "error", first);
        }
        jkstr(m, "result", result ? result : "");
        jkey(m, "output");
        m.add('[');
        loopv(lines) { if(i) m.add(','); jstr(m, lines[i] + 1); }
        m.add(']');
        m.add('}');
        send(c, m);
        delete[] result;
        lines.deletearrays();
    }


    // ---- variables, commands and aliases ----

    static const char *identtype(const ident &id)
    {
        switch(id.type)
        {
            case ID_VAR: return "int";
            case ID_FVAR: return "float";
            case ID_SVAR: return "string";
            case ID_ALIAS: return "alias";
            default: return "command";
        }
    }

    static bool listed(const ident &id)
    {
        if(id.flags&IDF_UNKNOWN) return false;
        switch(id.type)
        {
            case ID_VAR: case ID_FVAR: case ID_SVAR: case ID_COMMAND: return true;
            case ID_ALIAS: return !(id.flags&IDF_ARG);
            default: return false;
        }
    }

    static void jnum(vector<char> &out, double d)
    {
        defformatstring(n, "%.9g", d);
        out.put(n, strlen(n));
    }

    static void jkval(vector<char> &out, const ident &id)
    {
        jkey(out, "value");
        switch(id.type)
        {
            case ID_VAR: jnum(out, *id.storage.i); break;
            case ID_FVAR: jnum(out, *id.storage.f); break;
            case ID_SVAR: jstr(out, *id.storage.s); break;
            case ID_ALIAS:
            {
                tagval v;
                v.setnull();
                ((ident &)id).getval(v);
                jstr(out, v.getstr());
                v.cleanup();
                break;
            }
            default: out.put("null", 4); break;
        }
    }

    // what is known of an ident: name, type, and for variables their value,
    // range and flags, for commands their arguments; with its value or not
    static void identinfo(vector<char> &out, const ident &id, bool value)
    {
        vector<char> m;
        m.add('{');
        jkstr(m, "name", id.name);
        jkstr(m, "type", identtype(id));
        switch(id.type)
        {
            case ID_VAR:
                jkey(m, "min"); jnum(m, id.minval);
                jkey(m, "max"); jnum(m, id.maxval);
                if(id.flags&IDF_HEX) jkraw(m, "hex", "true");
                break;
            case ID_FVAR:
                jkey(m, "min"); jnum(m, id.minvalf);
                jkey(m, "max"); jnum(m, id.maxvalf);
                break;
            case ID_COMMAND:
                jkstr(m, "args", id.args ? id.args : "");
                break;
        }
        if(id.type <= ID_SVAR)
        {
            if(id.flags&IDF_PERSIST) jkraw(m, "persist", "true");
            if(id.flags&IDF_READONLY) jkraw(m, "readonly", "true");
            if(id.flags&IDF_OVERRIDE) jkraw(m, "mapvar", "true");
        }
        if(value && id.type != ID_COMMAND) jkval(m, id);
        m.add('}');
        out.put(m.getbuf(), m.length());
    }

    static void answer(client &c, const jvalue *id, vector<char> &body, bool good = true, const char *err = NULL)
    {
        vector<char> m;
        m.add('{');
        jkid(m, id);
        jkraw(m, "ok", good ? "true" : "false");
        if(err) jkstr(m, "error", err);
        if(body.length()) { m.add(','); m.put(body.getbuf(), body.length()); }
        m.add('}');
        send(c, m);
    }

    static void list(client &c, const jvalue *rid, const jvalue *req)
    {
        const char *what = req->get("what") && req->get("what")->s() ? req->get("what")->s() : "all";
        const char *prefix = req->get("prefix") && req->get("prefix")->s() ? req->get("prefix")->s() : "";
        const jvalue *withvals = req->get("values");
        bool values = withvals && withvals->type == jvalue::BOOL && withvals->b;
        int want = 0;
        if(!strcmp(what, "all")) want = ~0;
        else if(!strcmp(what, "vars")) want = (1<<ID_VAR)|(1<<ID_FVAR)|(1<<ID_SVAR);
        else if(!strcmp(what, "commands")) want = 1<<ID_COMMAND;
        else if(!strcmp(what, "aliases")) want = 1<<ID_ALIAS;
        else { defformatstring(e, "list: no %s (vars, commands, aliases, all)", what); error(c, rid, e); return; }
        vector<ident *> found;
        int plen = strlen(prefix);
        enumerate(idents, ident, id,
        {
            if(listed(id) && want&(1<<id.type) && !strncmp(id.name, prefix, plen)) found.add(&id);
        });
        found.sort([](ident *a, ident *b) { return strcmp(a->name, b->name) < 0; });
        vector<char> body;
        jstr(body, "items");
        body.add(':');
        body.add('[');
        loopv(found)
        {
            if(i) body.add(',');
            identinfo(body, *found[i], values);
        }
        body.add(']');
        answer(c, rid, body);
    }

    static void get(client &c, const jvalue *rid, const char *name)
    {
        ident *id = name ? idents.access(name) : NULL;
        if(!id || !listed(*id)) { defformatstring(e, "no %s", name ? name : "name"); error(c, rid, e); return; }
        vector<char> body;
        jstr(body, "ident");
        body.add(':');
        identinfo(body, *id, true);
        answer(c, rid, body);
    }

    static void set(client &c, const jvalue *rid, const char *name, const jvalue *val)
    {
        ident *id = name ? idents.access(name) : NULL;
        if(!id || !listed(*id) || id->type == ID_COMMAND) { defformatstring(e, "no variable %s", name ? name : "name"); error(c, rid, e); return; }
        if(!val || (val->type != jvalue::NUM && val->type != jvalue::STR && val->type != jvalue::BOOL)) { error(c, rid, "set: a value, a number or a string"); return; }
        double num = val->type == jvalue::NUM ? val->num : val->type == jvalue::BOOL ? (val->b ? 1 : 0) : strtod(val->s(), NULL);
        string text;
        if(val->type == jvalue::STR) copystring(text, val->s());
        else if(val->type == jvalue::BOOL) copystring(text, val->b ? "1" : "0");
        else formatstring(text, "%.9g", val->num);

        vector<char *> lines;
        vector<char *> *was = capture;
        bool waserror = capturederror;
        capture = &lines;
        capturederror = false;
        switch(id->type)
        {
            case ID_VAR: setvarchecked(id, int(num)); break;
            case ID_FVAR: setfvarchecked(id, float(num)); break;
            case ID_SVAR: setsvarchecked(id, text); break;
            case ID_ALIAS: alias(id->name, text); break;
        }
        bool failed = capturederror;
        capture = was;
        capturederror = waserror;

        vector<char> body;
        jstr(body, "ident");
        body.add(':');
        identinfo(body, *id, true);
        const char *first = NULL;
        loopv(lines) if(lines[i][0] == '!') { first = lines[i] + 1; break; }
        answer(c, rid, body, !failed, failed ? first : NULL);
        lines.deletearrays();
    }

    // the variables' values as last seen, for the var event: compared a few
    // times a second while a tool listens
    struct seenvar { ident *id; int i; float f; char *s; };
    static vector<seenvar> seen;
    static int seenidents = -1, lastvarcheck = 0;

    static void snapshot()
    {
        loopv(seen) delete[] seen[i].s;
        seen.setsize(0);
        enumerate(idents, ident, id,
        {
            // read-only ones are the engine's figures (lastmillis, stats): they change every frame
            if(id.type > ID_SVAR || !listed(id) || id.flags&IDF_READONLY) continue;
            seenvar &v = seen.add();
            v.id = &id;
            v.i = id.type == ID_VAR ? *id.storage.i : 0;
            v.f = id.type == ID_FVAR ? *id.storage.f : 0;
            v.s = id.type == ID_SVAR ? newstring(*id.storage.s) : NULL;
        });
        seenidents = idents.numelems;
    }

    static void checkvars()
    {
        bool any = false;
        loopv(clients) if(clients[i]->events&EV_VAR && !clients[i]->dead) { any = true; break; }
        if(!any) { if(seenidents >= 0) { loopv(seen) delete[] seen[i].s; seen.setsize(0); seenidents = -1; } return; }
        if(seenidents != idents.numelems) { snapshot(); return; }
        int now = SDL_GetTicks();
        if(now - lastvarcheck < 100) return;
        lastvarcheck = now;
        loopv(seen)
        {
            seenvar &v = seen[i];
            const ident &id = *v.id;
            bool changed = false;
            switch(id.type)
            {
                case ID_VAR: if(*id.storage.i != v.i) { v.i = *id.storage.i; changed = true; } break;
                case ID_FVAR: if(*id.storage.f != v.f) { v.f = *id.storage.f; changed = true; } break;
                case ID_SVAR: if(strcmp(*id.storage.s, v.s)) { delete[] v.s; v.s = newstring(*id.storage.s); changed = true; } break;
            }
            if(!changed) continue;
            vector<char> m;
            m.add('{');
            jkstr(m, "event", "var");
            jkstr(m, "name", id.name);
            jkval(m, id);
            m.add('}');
            loopvj(clients) if(clients[j]->events&EV_VAR) send(*clients[j], m);
        }
    }

    // the meter's phases (meter.cpp), each time it works them out anew: twice
    // a second while someone listens
    static int lastmeter = -1;
    static void checkmeter()
    {
        meterlisteners = 0;
        loopv(clients) if(clients[i]->events&EV_METER && !clients[i]->dead) meterlisteners++;
        if(!meterlisteners || meterwindow == lastmeter) return;
        lastmeter = meterwindow;
        vector<char> m;
        m.add('{');
        jkstr(m, "event", "meter");
        jkey(m, "phases");
        m.add('[');
        const vector<meterline> &lines = meterlines();
        loopv(lines)
        {
            const meterline &l = lines[i];
            if(i) m.add(',');
            // each its own object: the j* helpers put a comma after anything
            vector<char> o;
            o.add('{');
            jkstr(o, "path", l.path);
            defformatstring(n, "%d", l.depth); jkraw(o, "depth", n);
            formatstring(n, "%.3f", l.avgus / 1000); jkraw(o, "avg", n);
            formatstring(n, "%.3f", l.maxus / 1000); jkraw(o, "max", n);
            formatstring(n, "%.2f", l.calls); jkraw(o, "calls", n);
            o.add('}');
            m.put(o.getbuf(), o.length());
        }
        m.add(']');
        m.add('}');
        loopv(clients) if(clients[i]->events&EV_METER) send(*clients[i], m);
    }

    // a map was loaded (worldio.cpp)
    void mapload(const char *name)
    {
        vector<char> m;
        m.add('{');
        jkstr(m, "event", "map");
        jkstr(m, "name", name);
        m.add('}');
        loopv(clients) if(clients[i]->events&EV_MAP) send(*clients[i], m);
    }


    // ---- dev.*: the debug actions ----

    static void devlist(client &c, const jvalue *rid)
    {
        vector<char> body;
        jstr(body, "items");
        body.add(':');
        body.add('[');
        loopv(dev::actions)
        {
            dev::action &a = dev::actions[i];
            if(i) body.add(',');
            vector<char> m;
            m.add('{');
            jkstr(m, "name", a.name);
            jkstr(m, "group", a.group);
            jkstr(m, "label", a.label);
            vector<char *> keys;
            keysrunning(a.name, keys);
            jkey(m, "keys");
            m.add('[');
            loopvj(keys) { if(j) m.add(','); jstr(m, keys[j]); }
            m.add(']');
            keys.deletearrays();
            m.add('}');
            body.put(m.getbuf(), m.length());
        }
        body.add(']');
        answer(c, rid, body);
    }

    static void devrun(client &c, const jvalue *rid, const char *name)
    {
        if(!name || !dev::find(name)) { defformatstring(e, "no debug action %s", name ? name : "name"); error(c, rid, e); return; }
        exec(c, rid, name);
    }

    static void request(client &c, const char *line, int len)
    {
        jparser parser(line, len);
        jvalue *req = parser.value();
        if(req) { parser.ws(); if(parser.p < parser.end) { parser.fail("text after the message"); delete req; req = NULL; } }
        if(!req) { defformatstring(e, "bad JSON: %s", parser.err ? parser.err : "?"); error(c, NULL, e); return; }
        if(req->type != jvalue::OBJ) { error(c, NULL, "a message is an object"); delete req; return; }
        const jvalue *id = req->get("id");
        const char *op = req->get("op") ? req->get("op")->s() : NULL;
        if(!op) error(c, id, "no op");
        else if(!strcmp(op, "hello"))
        {
            const jvalue *proto = req->get("protocol");
            if(proto && proto->type == jvalue::NUM && int(proto->num) != PROTOCOL)
            {
                defformatstring(e, "this engine speaks protocol %d", PROTOCOL);
                error(c, id, e);
            }
            else ok(c, id);
        }
        else if(!strcmp(op, "exec"))
        {
            const jvalue *code = req->get("code");
            if(!code || !code->s()) error(c, id, "exec: no code");
            else exec(c, id, code->s());
        }
        else if(!strcmp(op, "list")) list(c, id, req);
        else if(!strcmp(op, "dev.list")) devlist(c, id);
        else if(!strcmp(op, "dev.run")) devrun(c, id, req->get("name") ? req->get("name")->s() : NULL);
        else if(!strcmp(op, "get")) get(c, id, req->get("name") ? req->get("name")->s() : NULL);
        else if(!strcmp(op, "set")) set(c, id, req->get("name") ? req->get("name")->s() : NULL, req->get("value"));
        else if(!strcmp(op, "subscribe") || !strcmp(op, "unsubscribe"))
        {
            const jvalue *evs = req->get("events");
            int mask = 0;
            const char *bad = NULL;
            if(evs && evs->type == jvalue::ARR) loopv(evs->items)
            {
                const char *e = evs->items[i]->s();
                if(e && !strcmp(e, "console")) mask |= EV_CONSOLE;
                else if(e && !strcmp(e, "var")) mask |= EV_VAR;
                else if(e && !strcmp(e, "map")) mask |= EV_MAP;
                else if(e && !strcmp(e, "meter")) mask |= EV_METER;
                else if(!bad) bad = e ? e : "?";
            }
            if(!evs || evs->type != jvalue::ARR) error(c, id, "events: a list of names");
            else if(bad) { defformatstring(e, "no event %s", bad); error(c, id, e); }
            else
            {
                if(op[0] == 's') c.events |= mask; else c.events &= ~mask;
                ok(c, id);
            }
        }
        else { defformatstring(e, "no op %s", op); error(c, id, e); }
        delete req;
    }

    // a console line: for the exec that wrote it, and to who listens
    void console(int type, const char *text)
    {
        if(capture)
        {
            vector<char> buf;
            buf.add(type&CON_ERROR ? '!' : ' ');
            plain(buf, text);
            capture->add(newstring(buf.getbuf()));
            if(type&CON_ERROR) capturederror = true;
        }
        bool any = false;
        loopv(clients) if(clients[i]->events&EV_CONSOLE && !clients[i]->dead) { any = true; break; }
        if(!any) return;
        vector<char> t;
        plain(t, text);
        vector<char> m;
        m.add('{');
        jkstr(m, "event", "console");
        jkstr(m, "kind", kindname(type));
        jkstr(m, "text", t.getbuf());
        m.add('}');
        loopv(clients) if(clients[i]->events&EV_CONSOLE) send(*clients[i], m);
    }

    static void close()
    {
        loopv(clients) { enet_socket_destroy(clients[i]->sock); delete clients[i]; }
        clients.setsize(0);
        if(listener != ENET_SOCKET_NULL) enet_socket_destroy(listener);
        listener = ENET_SOCKET_NULL;
        listenport = 0;
    }

    bool listen(int port)
    {
        close();
        if(port <= 0) return true;
#if !HARMOS_DEV
        // not in a build for players (HARMOS_DEV): nothing outside drives it
        conoutf(CON_WARN, "control: not in this build (it was made without HARMOS_DEV)");
        return false;
#endif
        ENetAddress addr;
        addr.host = ENET_HOST_ANY;
        enet_address_set_host_ip(&addr, "127.0.0.1");
        addr.port = port;
        listener = enet_socket_create(ENET_SOCKET_TYPE_STREAM);
        if(listener == ENET_SOCKET_NULL) { conoutf(CON_ERROR, "control: no socket"); return false; }
        enet_socket_set_option(listener, ENET_SOCKOPT_REUSEADDR, 1);
        if(enet_socket_bind(listener, &addr) < 0 || enet_socket_listen(listener, 4) < 0)
        {
            conoutf(CON_ERROR, "control: port %d is taken", port);
            enet_socket_destroy(listener);
            listener = ENET_SOCKET_NULL;
            return false;
        }
        enet_socket_set_option(listener, ENET_SOCKOPT_NONBLOCK, 1);
        listenport = port;
        conoutf("control: listening on 127.0.0.1:%d", port);
        return true;
    }

    static void drop(int i)
    {
        enet_socket_destroy(clients[i]->sock);
        delete clients.remove(i);
    }

    // between frames: new clients, what they send, what they are sent; the
    // requests run for budget milliseconds at most, the rest next frame
    static int pendingport = 0;

    void slice()
    {
        if(pendingport) { listen(pendingport); pendingport = 0; }
        if(listener == ENET_SOCKET_NULL) return;
        for(;;)
        {
            ENetAddress addr;
            ENetSocket s = enet_socket_accept(listener, &addr);
            if(s == ENET_SOCKET_NULL) break;
            if(clients.length() >= MAXTOOLS) { enet_socket_destroy(s); continue; }
            enet_socket_set_option(s, ENET_SOCKOPT_NONBLOCK, 1);
            enet_socket_set_option(s, ENET_SOCKOPT_NODELAY, 1);
            client *c = new client;
            c->sock = s;
            clients.add(c);
            hello(*c);
        }
        uint start = SDL_GetTicks();
        loopv(clients)
        {
            client &c = *clients[i];
            char buf[4096];
            // readable and nothing to read: it has gone
            enet_uint32 cond = ENET_SOCKET_WAIT_RECEIVE;
            bool readable = enet_socket_wait(c.sock, &cond, 0) >= 0 && cond&ENET_SOCKET_WAIT_RECEIVE;
            for(bool first = true; readable; first = false)
            {
                ENetBuffer b;
                b.data = buf;
                b.dataLength = sizeof(buf);
                int n = enet_socket_receive(c.sock, NULL, &b, 1);
                if(n < 0 || (n == 0 && first)) { c.dead = true; break; }
                if(n == 0) break;
                c.in.put(buf, n);
                if(c.in.length() > MAXIN && !memchr(c.in.getbuf(), '\n', c.in.length())) { c.dead = true; break; }
            }
            // whole lines, while there is time
            int used = 0;
            while(!c.dead && used < c.in.length() && SDL_GetTicks() - start < 20)
            {
                char *nl = (char *)memchr(c.in.getbuf() + used, '\n', c.in.length() - used);
                if(!nl) break;
                int len = nl - (c.in.getbuf() + used);
                if(len > 0) request(c, c.in.getbuf() + used, len);
                used += len + 1;
                if(listener == ENET_SOCKET_NULL || !clients.inrange(i) || clients[i] != &c) return; // closed by what it ran
            }
            if(used) c.in.remove(0, used);
        }
        checkvars();
        checkmeter();
        loopv(clients)
        {
            client &c = *clients[i];
            while(c.out.length() && !c.dead)
            {
                ENetBuffer b;
                b.data = c.out.getbuf();
                b.dataLength = c.out.length();
                int n = enet_socket_send(c.sock, NULL, &b, 1);
                if(n < 0) c.dead = true;
                if(n <= 0) break;
                c.out.remove(0, n);
            }
            if(c.dead) drop(i--);
        }
    }

    // --control[=PORT] on the command line
    // (opened on the first frame: the network isn't up yet)

    bool option(const char *arg)
    {
        if(strncmp(arg, "--control", 9) || (arg[9] && arg[9] != '=')) return false;
        pendingport = arg[9] ? atoi(arg + 10) : DEFAULTPORT;
        return true;
    }

    void shutdown() { close(); }
}

ICOMMAND(controllisten, "iN", (int *port, int *numargs),
{
    control::listen(*numargs > 0 ? *port : control::DEFAULTPORT);
});
ICOMMAND(controlstop, "", (), control::listen(0));
ICOMMAND(controlport, "", (), intret(control::listenport));
