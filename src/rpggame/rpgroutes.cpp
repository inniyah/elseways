#include "rpggame.h"

#include <condition_variable>
#include <memory>
#include <mutex>
#include <queue>
#include <thread>
#include <vector>

// Routes over the waypoints, found off the main thread (docs/architecture.md):
// a character asks for one (request), a worker finds it with A* over a copy
// of the waypoints as they were then, and the main thread gives it to the
// character at one point of the frame (apply), if it still wants it. While
// it waits, the character goes on as before (on its old route, or straight
// to where it is going). With asyncroutes 0, it is found there and then.

namespace ai
{
	// the waypoints as a route sees them: where each is, and its links
	struct routegraph
	{
		std::vector<vec> o;
		std::vector<std::vector<ushort> > links;
		int version;
	};

	static int graphversion = 0;
	static std::shared_ptr<const routegraph> graph; // the latest copy, main thread only

	void waypointschanged() { graphversion++; }

	static std::shared_ptr<const routegraph> currentgraph()
	{
		if(!graph || graph->version != graphversion)
		{
			routegraph *g = new routegraph;
			g->version = graphversion;
			g->o.resize(waypoints.length());
			g->links.resize(waypoints.length());
			loopv(waypoints)
			{
				g->o[i] = waypoints[i].o;
				loopvj(waypoints[i].links) g->links[i].push_back(waypoints[i].links[j]);
			}
			graph.reset(g);
		}
		return graph;
	}

	// A*: the shortest way along the links from one waypoint to another, as
	// the characters keep it, reversed (to first, from last); empty if there
	// is none
	static void astar(const routegraph &g, int from, int to, std::vector<ushort> &out)
	{
		out.clear();
		int n = int(g.o.size());
		if(from < 0 || to < 0 || from >= n || to >= n || from == to) return;
		std::vector<float> cost(n, 1e30f);
		std::vector<int> parent(n, -1);
		std::vector<char> done(n, 0);
		typedef std::pair<float, int> item; // (cost so far + straight distance left, waypoint)
		std::priority_queue<item, std::vector<item>, std::greater<item> > open;
		cost[from] = 0;
		open.push(item(g.o[from].dist(g.o[to]), from));
		while(!open.empty())
		{
			int cur = open.top().second;
			open.pop();
			if(done[cur]) continue;
			done[cur] = 1;
			if(cur == to) break;
			for(ushort next : g.links[cur])
			{
				if(next >= n || done[next]) continue;
				float c = cost[cur] + g.o[cur].dist(g.o[next]);
				if(c < cost[next])
				{
					cost[next] = c;
					parent[next] = cur;
					open.push(item(c + g.o[next].dist(g.o[to]), next));
				}
			}
		}
		if(!done[to]) return;
		for(int cur = to; cur >= 0; cur = parent[cur]) out.push_back(ushort(cur));
	}

	// a route now, on this thread, appended to route (reversed, as above)
	void findroute(int from, int to, vector<ushort> &route)
	{
		std::vector<ushort> got;
		astar(*currentgraph(), from, to, got);
		for(ushort w : got) route.add(w);
	}

	// --- the worker ---------------------------------------------------------

	struct routejob
	{
		int uid, from, to;
		std::shared_ptr<const routegraph> graph;
		std::vector<ushort> route;
	};

	struct routeworker
	{
		std::mutex lock;
		std::condition_variable wake;
		std::deque<routejob> todo, done;
		bool started = false;

		void run()
		{
			for(;;)
			{
				routejob job;
				{
					std::unique_lock<std::mutex> l(lock);
					wake.wait(l, [this] { return !todo.empty(); });
					job = std::move(todo.front());
					todo.pop_front();
				}
				astar(*job.graph, job.from, job.to, job.route);
				std::lock_guard<std::mutex> l(lock);
				done.push_back(std::move(job));
			}
		}
	};

	// never freed, its thread never joined: it waits for work until the
	// process ends, and nothing of it is destroyed under it at exit
	static routeworker *worker = NULL;
	static int pending = 0; // asked for and not given yet
	static int found = 0, used = 0; // found since the start, and of them given to their character

	VAR(asyncroutes, 0, 1, 1);

	// the route d needs from one waypoint to another, now (asyncroutes 0) or
	// at the next apply
	void requestroute(rpgchar *d, int from, int to)
	{
		d->routewant = to;
		if(!asyncroutes)
		{
			std::vector<ushort> got;
			astar(*currentgraph(), from, to, got);
			d->route.setsize(0);
			for(ushort w : got) d->route.add(w);
			return;
		}
		if(!worker)
		{
			worker = new routeworker;
			std::thread([] { worker->run(); }).detach();
		}
		routejob job;
		job.uid = d->uid;
		job.from = from;
		job.to = to;
		job.graph = currentgraph();
		{
			std::lock_guard<std::mutex> l(worker->lock);
			worker->todo.push_back(std::move(job));
		}
		pending++;
		worker->wake.notify_one();
	}

	// at one point of the frame, on the main thread: each route found to the
	// character that asked for it, if it is still there, still wants it, and
	// the waypoints are still the ones it was found over
	void applyroutes()
	{
		if(!worker || !pending) return;
		std::deque<routejob> got;
		{
			std::lock_guard<std::mutex> l(worker->lock);
			got.swap(worker->done);
		}
		for(routejob &job : got)
		{
			pending--;
			found++;
			rpgent *e = actors::find(job.uid);
			if(!e || e->type() != ENT_CHAR) continue;
			rpgchar *d = (rpgchar *) e;
			if(d->routewant != job.to || job.graph->version != graphversion) continue;
			d->route.setsize(0);
			for(ushort w : job.route) d->route.add(w);
			used++;
		}
	}

	// a new map: what was asked for over the one before is dropped when it
	// comes (its characters are gone, or its waypoints changed)
	void clearroutes() { waypointschanged(); }

	// routespending: how many routes are being found; routesfound: how many
	// were found off the main thread since the start, and given ("found used")
	ICOMMAND(routespending, "", (), intret(pending));
	ICOMMAND(routesfound, "", (), { defformatstring(s, "%d %d", found, used); result(s); });
}
