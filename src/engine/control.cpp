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
//   {"id": 2, "op": "subscribe", "events": ["console"]}
//   -> {"event": "console", "kind": "info", "text": "..."} for each line
//
// The game goes on as it is with no tools connected, and with tools that
// hang or go: a client that doesn't read what it is sent is dropped.

#include "engine.h"

extern char *version;

namespace control
{
    static const int PROTOCOL = 0;
    static const int DEFAULTPORT = 28790;
    static const int MAXIN = 1<<20;      // a request is at most this long
    static const int MAXOUT = 8<<20;     // what a client hasn't read yet, at most
    static const int MAXTOOLS = 8;

    enum { EV_CONSOLE = 1<<0 };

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
        jkraw(m, "capabilities", "[\"exec\",\"subscribe\",\"console\"]");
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
        else if(!strcmp(op, "subscribe") || !strcmp(op, "unsubscribe"))
        {
            const jvalue *evs = req->get("events");
            int mask = 0;
            const char *bad = NULL;
            if(evs && evs->type == jvalue::ARR) loopv(evs->items)
            {
                const char *e = evs->items[i]->s();
                if(e && !strcmp(e, "console")) mask |= EV_CONSOLE;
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
