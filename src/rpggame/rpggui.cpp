#include "rpggame.h"

using namespace rpgscript;
using namespace game;

namespace rpggui
{
	struct tradestack
	{
		rpgent *owner;
		vector<item *> items;

		item *add(item *it, int q)
		{
// 			conoutf("attempting to add item %p", it);
			vector<item *> *stack = &owner->getinventory()->stack(it->base);

			if(stack->find(it) == -1) return NULL;
// 			conoutf("found item in owner inventory");

			item *cmp = NULL;
			loopv(items) if(items[i]->compare(it))
				cmp = items[i];
			if(!cmp)
			{
				cmp = items.add(new item());
				it->transfer(*cmp);
				cmp->quantity = 0;
			}

			int diff = clamp(q, -cmp->quantity, it->quantity);

			cmp->quantity += diff;
			it->quantity -= diff;

// 			conoutf("successfully added item %p as %p", it, cmp);
			return cmp;
		}

		void remove(item *it, int q)
		{
			if(items.find(it) == -1) return;

			q = clamp(q, 0, it->quantity);
			int amnt = it->quantity;

			it->quantity = q;
			entadditem(owner, it);
			it->quantity = amnt - q;
		}

		float value(const merchant &mer, bool buy) const
		{
			float val = 0;
			loopv(items)
			{
				item *it = items[i];
				if(mer.currency == it->base)
					val += it->quantity * it->value;
				else
				{
					merchant::rate exch = mer.getrate(*player1, items[i]->category);
					val += items[i]->value * items[i]->quantity * (buy ? exch.buy : exch.sell);
				}
			}
			return ceil(val);
		}

		void give(rpgent *t)
		{
			loopv(items)
			{
				entadditem(t, items[i]);
				rpgscript::removeminorrefs(items[i]);
			}

			items.deletecontents();
		}
		inline void refund() { give(owner); }

		tradestack(rpgent *owner) : owner(owner) {}
		~tradestack() { refund(); }
	};

	tradestack *sellstack = NULL, *buystack = NULL;

	ICOMMAND(r_buystack_get, "s", (const char *ref),
		if(!*ref) return;
		reference *stack = searchstack(ref, true);
		stack->setnull();
		if(buystack) stack->pushref(&buystack->items);
	)

	ICOMMAND(r_buystack_value, "", (),
		if(!sellstack || !buystack) { intret(0); return; }
		merchant *mer = NULL;
		if(buystack->owner->type() == ENT_CHAR)
			mer = ((rpgchar *) buystack->owner)->merchant;
		else
			mer = ((rpgcontainer *) buystack->owner)->merchant;

		intret(buystack->value(*mer, true));
	)

	ICOMMAND(r_buystack_add, "si", (const char *ref, int *q),
		if(!buystack) return;

		reference *items = searchstack(ref, false);
		if(!items) return;

		const char *sep = strchr(ref, ':');
		int idx = sep ? parseint(++sep) : 0;

		if(sep)
		{
			if(items->getinv(idx)) buystack->add(items->getinv(idx), *q);
		}
		else loopv(items->list)
		{
			if(items->getinv(i)) buystack->add(items->getinv(idx), *q);
		}
	)

	ICOMMAND(r_buystack_remove, "si", (const char *ref, int *q),
		if(!buystack) return;

		reference *items = searchstack(ref, false);
		if(!items) return;

		const char *sep = strchr(ref, ':');
		int idx = sep ? parseint(++sep) : 0;

		if(sep)
		{
			if(items->getinv(idx)) buystack->remove(items->getinv(idx), *q);
		}
		else loopv(items->list)
		{
			if(items->getinv(i)) buystack->remove(items->getinv(idx), *q);
		}
	)

	ICOMMAND(r_sellstack_get, "s", (const char *ref),
		if(!*ref) return;
		reference *stack = searchstack(ref, true);
		stack->setnull();
		if(sellstack) stack->pushref(&sellstack->items);
	)

	ICOMMAND(r_sellstack_value, "", (),
		if(!sellstack || !buystack) { intret(0); return; }
		merchant *mer = NULL;
		if(buystack->owner->type() == ENT_CHAR)
			mer = ((rpgchar *) buystack->owner)->merchant;
		else
			mer = ((rpgcontainer *) buystack->owner)->merchant;

		intret(sellstack->value(*mer, false));
	)

	ICOMMAND(r_sellstack_add, "si", (const char *ref, int *q),
		if(!sellstack) return;

		reference *items = searchstack(ref, false);
		if(!items) return;

		const char *sep = strchr(ref, ':');
		int idx = sep ? parseint(++sep) : 0;

		if(sep)
		{
			if(items->getinv(idx)) sellstack->add(items->getinv(idx), *q);
		}
		else loopv(items->list)
		{
			if(items->getinv(i)) sellstack->add(items->getinv(idx), *q);
		}
	)

	ICOMMAND(r_sellstack_remove, "si", (const char *ref, int *q),
		if(!sellstack) return;

		reference *items = searchstack(ref, false);
		if(!items) return;

		const char *sep = strchr(ref, ':');
		int idx = sep ? parseint(++sep) : 0;

		if(sep)
		{
			if(items->getinv(idx)) sellstack->remove(items->getinv(idx), *q);
		}
		else loopv(items->list)
		{
			if(items->getinv(i)) sellstack->remove(items->getinv(idx), *q);
		}
	)

	ICOMMAND(r_dotrade, "", (),
		if(!sellstack || !buystack) { intret(0); return; }
		merchant *merch = NULL;
		if(buystack->owner->type() == ENT_CHAR)
			merch = ((rpgchar *) buystack->owner)->merchant;
		else
			merch = ((rpgcontainer *) buystack->owner)->merchant;

		int buy = buystack->value(*merch, true);
		int sell = sellstack->value(*merch, false);

		//make me a better offer
		if(buy > sell + merch->credit) { intret(0); return; }

		merch->credit += sell - buy;
		buystack->give(sellstack->owner);
		sellstack->give(buystack->owner);

		intret(1);
	)

	bool open()
	{
		return !editmode && connected && curmap && UI::numui() && UI::hascursor(false);
	}

	// The conversation: a band at the bottom of the screen (config/rpg/ui.cfg,
	// "chat") that takes no input, so that the world goes on and the player
	// may walk on: going further than chatleave from who it is with ends it.
	// Its text comes out chatspeed letters a second (0: at once); the reply
	// chosen is chatchoice, moved by chatmove (the wheel), taken by chatpick
	// (E, the gamepad's B: the first press shows all the text, if it is still
	// coming out) or a number key (hotkey).
	VARP(chatspeed, 0, 60, 1000);
	VARP(chatleave, 16, 112, 1024);
	static int chatchoice = 0, chatmillis = 0;

	void chatopened()
	{
		chatchoice = 0;
		chatmillis = lastmillis;
	}

	// how many letters of the node's text are out (\f colours don't count)
	static int chatshown(const char *str)
	{
		if(chatspeed <= 0 || chatmillis < 0) return INT_MAX;
		return (lastmillis - chatmillis) * chatspeed / 1000;
	}

	static bool chatfull(const char *str)
	{
		int shown = chatshown(str), n = 0;
		for(const char *c = str; *c; c++)
		{
			if(*c == '\f' && c[1]) { c++; continue; }
			n++;
		}
		return shown >= n;
	}

	static script *chatscript()
	{
		rpgent *t = talker ? talker->getent(0) : NULL;
		script *scr = t ? t->getscript() : NULL;
		return scr && scr->curnode ? scr : NULL;
	}

	static void chatend()
	{
		script *scr = chatscript();
		if(scr) { scr->curnode->close(); scr->curnode = NULL; }
		if(talker) talker->setnull(true);
		UI::hideui("chat");
	}

	void chattrigger(int n);

	bool chatpick()
	{
		script *scr = chatscript();
		if(!scr) return false;
		if(!chatfull(scr->curnode->str)) { chatmillis = -1; return true; } // all of it, at once
		if(scr->curnode->choices.length()) chattrigger(clamp(chatchoice, 0, scr->curnode->choices.length() - 1));
		else chatend();
		return true;
	}

	bool chattingwith(rpgent *who)
	{
		return who && chatscript() && talker->getent(0) == who;
	}

	ICOMMAND(chatpick, "", (), chatpick());
	// chatstop: the conversation left (the gamepad's B)
	ICOMMAND(chatstop, "", (), { if(chatscript()) chatend(); });
	ICOMMAND(chatmove, "i", (int *d),
	{
		script *scr = chatscript();
		if(!scr || scr->curnode->choices.empty()) return;
		int n = scr->curnode->choices.length();
		chatchoice = ((chatchoice + *d) % n + n) % n;
	});
	// in a conversation; the reply chosen; whether the text is all out
	ICOMMAND(r_chatting, "", (), intret(chatscript() ? 1 : 0));
	ICOMMAND(r_chat_choice, "", (), intret(chatchoice));
	ICOMMAND(r_chat_full, "", (), { script *scr = chatscript(); intret(!scr || chatfull(scr->curnode->str) ? 1 : 0); });
	// the talker's name
	ICOMMAND(r_chat_name, "", (), { rpgent *t = talker ? talker->getent(0) : NULL; result(t && t->getname() ? t->getname() : ""); });

	// Lines said in passing (a node with nothing to answer, say in Lua): over
	// the speaker's head, as long as it takes to read them, a few words to a
	// line
	struct bubble
	{
		rpgent *who;
		char *text;
		int until;
	};
	static vector<bubble> bubbles;
	VARP(bubblewidth, 8, 28, 200);   // letters to a line
	VARP(bubbletime, 0, 70, 1000);   // ms a letter, at least 2.5 s and at most 10 s

	void clearbubbles()
	{
		loopv(bubbles) delete[] bubbles[i].text;
		bubbles.setsize(0);
	}

	void say(rpgent *who, const char *text, int ms)
	{
		if(!who || !text || !*text) return;
		loopv(bubbles) if(bubbles[i].who == who) { delete[] bubbles[i].text; bubbles.remove(i--); }
		if(ms <= 0) ms = clamp(int(strlen(text)) * bubbletime, 2500, 10000);
		bubble &b = bubbles.add();
		b.who = who;
		b.text = newstring(text);
		b.until = lastmillis + ms;
	}

	void drawbubbles()
	{
		loopv(bubbles)
		{
			bubble &b = bubbles[i];
			if(lastmillis >= b.until || !curmap || curmap->objs.find(b.who) < 0)
			{
				delete[] b.text;
				bubbles.remove(i--);
				continue;
			}
			// cut into lines at the spaces; the last line lowest, just over
			// the head (higher than the name of what the player would use)
			vector<char *> lines;
			const char *c = b.text;
			while(*c)
			{
				while(*c == ' ') c++;
				if(!*c) break;
				int len = strlen(c), cut = len;
				if(len > bubblewidth)
				{
					cut = bubblewidth;
					while(cut > 0 && c[cut] != ' ') cut--;
					if(cut <= 0) cut = bubblewidth;
				}
				lines.add(newstring(c, cut));
				c += cut;
			}
			vec top(b.who->o.x, b.who->o.y, b.who->o.z + b.who->aboveeye + 8);
			float size = clamp(camera1->o.dist(top) / 34, 1.5f, 9.0f), step = size * 0.9f;
			loopvrev(lines)
			{
				particle_textcopy(top, lines[i], PART_TEXT, 1, 0xFFFFFF, size);
				top.z += step;
				delete[] lines[i];
			}
		}
	}

	void forcegui()
	{
		if(editmode || !connected)
		{
			UI::hideui("chat");
			UI::hideui("trade");
			return;
		}

		// gone too far from who the player was talking with, or they are
		// gone: the conversation is over
		if(chatscript())
		{
			rpgent *t = talker->getent(0);
			if(curmap && (curmap->objs.find(t) < 0 || t->o.dist(player1->o) > chatleave)) chatend();
		}

		// (a menu open, as trading opens: closed)
		if(UI::numui() > 1 && UI::hascursor(false) && (talker->getent(0) || trader->getent(0)))
			UI::hideallui();

		if((!buystack && trader->getent(0)) || (buystack && buystack->owner != trader->getent(0)))
		{
			DELETEP(sellstack);
			DELETEP(buystack); //set to NULL

			if(trader->getchar(0) || trader->getcontainer(0))
			{
				buystack = new tradestack(trader->getent(0));
				sellstack = new tradestack(player1);
				rpgexecute("showtrade");
				rpgexecute("refreshtrade");
			}
		}

		// built anew each frame: its text comes out as it goes
		if(talker->getent(0)) rpgexecute("showchat");
		if(trader->getent(0) && !UI::uivisible("trade"))
			trader->setnull(true);
	}

	void refreshgui()
	{
		if(UI::uivisible("chat"))
			rpgexecute("refreshchat");
		else if(UI::uivisible("trade"))
			rpgexecute("refreshtrade");
	}

	ICOMMAND(r_get_dialogue, "", (),
		if(!talker || !talker->getent(0)) return;
		script *scr = talker->getent(0)->getscript();
		if(scr->curnode) result(scr->curnode->str);
	)

	// the node's text as far as it has come out (chatspeed)
	ICOMMAND(r_chat_text, "", (),
	{
		script *scr = chatscript();
		if(!scr) { result(""); return; }
		const char *str = scr->curnode->str;
		int shown = chatshown(str);
		int n = 0;
		const char *c = str;
		for(; *c && n < shown; c++)
		{
			if(*c == '\f' && c[1]) { c++; continue; }
			n++;
		}
		stringret(newstring(str, c - str));
	});

	ICOMMAND(r_num_response, "", (),
		if(!talker || !talker->getent(0)) {intret(0); return;}
		script *scr = talker->getent(0)->getscript();
		if(scr->curnode) intret(scr->curnode->choices.length());
		else intret(0);
	)

	ICOMMAND(r_get_response, "i", (int *n),
		if(!talker || !talker->getent(0)) {result(""); return;}
		script *scr = talker->getent(0)->getscript();
		if(scr->curnode && scr->curnode->choices.inrange(*n))
			result(scr->curnode->choices[*n]->talk);
		else
			result("");
	)

	void chattrigger(int n)
	{
		if(!talker || !talker->getent(0)) return;
		script *scr = talker->getent(0)->getscript();

		if(scr->curnode && scr->curnode->choices.inrange(n))
		{
			dialogue *cur = scr->curnode;
			scr->curnode = NULL;

			if(cur->choices[n]->dest[0])
			{
				scr->curnode = scr->chat.access(cur->choices[n]->dest);
				if(!scr->curnode)
					ERRORF("no such dialogue node: %s", cur->choices[n]->dest);
			}

			uint *code = cur->choices[n]->script;
			keepcode(code);
			rpgexecute(code);
			freecode(code);

			cur->close();

			if(!talker || !talker->getent(0))
				scr->curnode = NULL;
			else
				scr = talker->getent(0)->getscript();

			if(scr->curnode)
			{
				//flush it, just in case...
				//this is probably taken care of in r_response...
				scr->curnode->close();
				scr->curnode->open();

				if(!scr->curnode->choices.length())
				{
					// nothing to answer: the last word, over the speaker's head
					say(talker->getent(0), scr->curnode->str);
					scr->curnode->close();
					scr->curnode = NULL;
				}
				else chatopened();
			}
			if(!scr->curnode)
			{
				talker->setnull(true);
				UI::hideui("chat");
				forcegui();
			}
			else
				refreshgui();
		}
	}

	ICOMMAND(r_trigger_response, "i", (int *n),
		chattrigger(*n);
	)

	bool hotkey(int n)
	{
		if(talker->getent(0))
		{
			chattrigger(n);
			return true;
		}
		return false;
	}
}
