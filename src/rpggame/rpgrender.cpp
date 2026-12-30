#include "rpggame.h"

namespace game
{
	VARP(projallowlight, 0, 1, 1);
	VARP(editdrawgame, 0, 0, 1);
	FVAR(holdlightdrop, 0, 5, 100); // how far under the hand a held light is (the lantern's middle)
	void adddynlights()
	{
		if(!curmap || (editmode && !editdrawgame)) return;

		loopv(curmap->objs)
		{
			vec4 &light = curmap->objs[i]->temp.light;
			float radius = light.w;
			vec col = vec(light.x, light.y, light.z);

			if(light.magnitude() > 4)
			{
				rpgent *d = curmap->objs[i];

				vec pos = vec(d->yaw * RAD, d->pitch * RAD).mul(d->radius * 1.75f);
				pos.z = 0;
				pos.add(d->o);

				adddynlight(pos, radius, col);
			}
		}

		// what characters hold that gives light (a lantern, game.hold): from
		// a little under the hand, where the lantern hangs, flickering a
		// little; the world casts its shadows, the characters don't (theirs
		// would be drawn again every frame, and the one holding it would
		// hide it)
		loopv(curmap->objs) if(curmap->objs[i]->type() == ENT_CHAR)
		{
			rpgchar *c = (rpgchar *) curmap->objs[i];
			if(c->holdlight.w <= 0 || c->holdpos.z < -1e8f || c->state != CS_ALIVE) continue;
			float t = lastmillis / 1000.0f + i * 1.7f,
				k = 1 + 0.04f * sinf(t * 7.3f) + 0.03f * sinf(t * 13.1f + 1.3f) + 0.02f * sinf(t * 23.7f);
			vec pos = vec(c->holdpos).sub(vec(0, 0, holdlightdrop * c->getscale()));
			adddynlight(pos, c->holdlight.w * k, vec(c->holdlight.x, c->holdlight.y, c->holdlight.z).mul(k), 0, 0, L_NODYNSHADOW);
		}

		if(!projallowlight)
			return;

		loopv(curmap->projs)
			curmap->projs[i]->dynlight();
		loopv(curmap->aeffects)
			curmap->aeffects[i]->dynlight();
	}

	void rendergame()
	{
		if(!curmap) return;

		if(editmode)
		{
			entities::renderentities();
			player1->render(!isthirdperson() ? MDL_ONLYSHADOW : 0);
		}

		if(!editmode || editdrawgame)
		{
			loopv(curmap->objs)
			{
				if(camera::cutscene ? (curmap->objs[i] != camera::attached ||
					fabs(camera::camera.o.x - curmap->objs[i]->o.x) > curmap->objs[i]->radius ||
					fabs(camera::camera.o.y - curmap->objs[i]->o.y) > curmap->objs[i]->radius
				) : (curmap->objs[i] != player1 || isthirdperson()))
				{
					// by storeys, what reaches above the cut goes whole, as
					// the torches up there: a "?" block hanging in the air,
					// not cut in two; not who walks (they jump through it)
					if(viewcutsection && viewcut > 0 && curmap->objs[i]->type() != ENT_CHAR &&
					   curmap->objs[i]->o.z + curmap->objs[i]->aboveeye > viewcutfloor)
						continue;
					curmap->objs[i]->temp.alpha = clamp(curmap->objs[i]->temp.alpha, 0, 1);
					curmap->objs[i]->render();

					if(DEBUG_ENT)
					{
						defformatstring(ds, "%p", curmap->objs[i]);
						particle_textcopy(curmap->objs[i]->abovehead(), ds, PART_TEXT, 1, 0xFFFFFF, 4);
					}
				}
				else
				{
					curmap->objs[i]->render(MDL_ONLYSHADOW);
				}
			}

			loopv(curmap->projs)
			{
				curmap->projs[i]->render();

				if(DEBUG_PROJ)
				{
					defformatstring(ds, "%p", curmap->projs[i]);
					vec pos = vec(0, 0, 6).add(curmap->projs[i]->o);
					particle_textcopy(pos, ds, PART_TEXT, 1, 0xFFFFFF, 4);
				}
			}

			loopv(curmap->aeffects)
				curmap->aeffects[i]->render();
		}

		if(ai::dropwaypoints || DEBUG_AI)
		{
			ai::renderwaypoints();
		}
	}

	void renderavatar()
	{
		if(editmode) return;
		use_armour *left = NULL, *right = NULL;
		loopv(player1->equipped)
		{
			use_armour *cur = (use_armour *) player1->equipped[i]->it->uses[player1->equipped[i]->use];
			if(cur->slots & SLOT_LHAND)
				left = cur;
			if(cur->slots & SLOT_RHAND)
				right = cur;
		}

		//TODO attach hands
		//TODO place models at correct positions
		//TODO animations
		//TODO tags for particle emissions
		//for now just get it working
		if(left == right)
		{
			if(!left || !left->hudmdl) return;

			rendermodel(left->hudmdl, ANIM_HIDLE|ANIM_LOOP, player1->o, player1->yaw, player1->pitch, player1->roll, MDL_NOBATCH, NULL, NULL, player1->lastaction, 500);
		}
		else
		{
			if(left && left->hudmdl)
			{
				rendermodel(left->hudmdl, ANIM_HIDLE|ANIM_LOOP, player1->o, player1->yaw, player1->pitch, player1->roll, MDL_NOBATCH, NULL, NULL, player1->lastaction, 500);
			}
			if(right && right->hudmdl)
			{
				rendermodel(right->hudmdl, ANIM_HIDLE|ANIM_LOOP, player1->o, player1->yaw, player1->pitch, player1->roll, MDL_NOBATCH, NULL, NULL, player1->lastaction, 500);
			}
		}
	}

	int numanims() {return NUMANIMS;}

	void findanims(const char *pattern, vector<int> &anims)
	{
		loopi(sizeof(animnames)/sizeof(animnames[0])) if(matchanim(animnames[i], pattern)) anims.add(i);
	}
}
