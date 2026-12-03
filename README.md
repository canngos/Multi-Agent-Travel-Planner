# Multi-Agent Travel Planner

Tell it where and when you want to travel. Ten AI agents then work together to produce a day-by-day trip
guide:

- they compare flights, ferries and trains, and Airbnb against hotels;
- they find sights with their history, local dishes and restaurants for your budget;
- they fit everything into a schedule that respects opening hours and the weather;
- a critic checks the result, and you approve the reviewed plan before the guide is written;
- when you ask for a change ("a cheaper hotel", "a slower pace"), the concierge decides which research to redo
  and the rest is reused.

The planner never books anything. Every option comes with a link, and every price says where it came from.

Built with [Google ADK](https://google.github.io/adk-docs/) on Qwen3.8-27B (University of Oulu Lehmus API) for the
AI Engineering course. See [PROJECT.md](PROJECT.md) for the specification and [PLAN.md](PLAN.md) for the build log
and decisions.

![The web UI: ten agents drawn as a transit map, with the research branches working in parallel](docs/images/ui-route-map.jpg)

**Example request:** *"Plan 5 days in Lisbon for two, mid budget, we love history and street food."* About 20
minutes later you get `output/lisbon-2027-05-10-to-2027-05-14.md` and `.html` with:

- the chosen flights and their alternatives;
- stays compared by neighbourhood;
- five planned days with short histories and food stops;
- the dishes to try;
- a cost table against your budget, with sources marked as *live* or *web estimate*;
- warnings where something needs your attention, such as a cheap flight that costs you most of the last day.

---

## Quick start: the offline demo (no keys needed)

A complete Lisbon run is recorded in `cache/demo/`: every tool result and every model answer. With `DEMO=1`
the planner replays it exactly, so you can see the whole system without any accounts. After installing, it needs
no network either.

You need Python 3.11 or newer (developed on 3.13) and Git.

```bash
git clone <this repository> && cd Multi-Agent-Travel-Planner
python -m venv .venv
.venv/Scripts/pip install -r requirements.txt     # macOS/Linux: .venv/bin/pip
```

Then pick one of three ways to watch it:

| How | Command | What you see |
|---|---|---|
| Terminal | `.venv/Scripts/python scripts/run_trip.py --demo` | The conversation, every tool call, an agent timeline and the quality checks, in about 3 s |
| ADK web | `DEMO=1 .venv/Scripts/adk web`, then pick `travel_planner` | ADK's chat UI with the full event trace |
| Web UI | `.venv/Scripts/python scripts/serve.py --demo`, then open http://localhost:8000 (needs Node.js 18+ for the first build) | The animated agent map, inspector, timeline and guide |

In `adk web` and the web UI, type (or click) exactly these seven messages, because the replay only knows the
recorded conversation (they are listed in `travel_planner/demo_script.py`):

1. `Plan 5 days in Lisbon for two, mid budget, we love history and street food.`
2. `We fly from Helsinki, 10-14 May. Total budget about 2500 euros.`
3. `Yes, that's right, go ahead.` (planning starts; the reviewed plan is shown for approval)
4. `Looks good, please write the guide.`
5. `Thanks! Which day do we visit Belém, and what does the tower cost?`
6. `Could we take it a bit slower, with a relaxed pace, and stay somewhere cheaper?` (the concierge re-plans:
   only the stay is researched again)
7. `Looks good, please write the guide.`

Any other message gets `LLM_CACHE_MISS`: the replay has no model to answer it.

In PowerShell, set variables first: `$env:DEMO="1"; .venv\Scripts\adk web`. Add `DEMO_PACE=0.2` to replay the
model answers at a realistic speed (about 3.5 minutes for the whole conversation) instead of instantly.

## The web UI

A React front end in [`travel-planner-ui/`](travel-planner-ui/README.md):

- **Chat** with the concierge.
- **Route map:** the agent tree drawn as a transit map. Stations light up while agents think, tool calls rise
  out of them as chips, and the review loop counts its rounds.
- **Inspector:** click any agent or tool call for its arguments, results and reasoning.
- **Activity:** a Gantt chart of who worked when.
- **Approval:** the reviewed plan appears in the chat with "Approve and write the guide" and "Request changes".
- **Cost and time:** model answers, tokens, tool calls and working time per agent, and which research a re-plan
  reused.
- **Guide:** the rendered guide, with downloads: Markdown, HTML, the calendar (`.ics`) and the map (`.geojson`).
- **Replay:** recorded runs, with play, pause and speed controls.

One command starts the planner and the UI together. It builds the UI on first start, which needs Node.js 18+:

```bash
.venv/Scripts/python scripts/serve.py --demo     # the recorded demo -> http://localhost:8000
.venv/Scripts/python scripts/serve.py            # live planning (see the next section)
```

"Watch a recorded run" in the UI needs no API server at all. For UI development with hot reload, see
[travel-planner-ui/README.md](travel-planner-ui/README.md).

![Activity tab: the six research agents run in parallel, then the itinerary writer and plan critic in three review rounds, the guide writer, and the change that reran only the stay search](docs/images/ui-activity.jpg)

---

## Plan your own trip (live)

This is how to run the planner for real on your own computer and ask for any trip: any city, your dates, your
budget. Setup takes about 15 minutes; each plan then takes about 20 minutes.

### 1. Install

- Python 3.11+ and Git; Node.js 18+ (for the web UI and Airbnb search). Then, in the project folder:

  ```bash
  python -m venv .venv
  .venv/Scripts/pip install -r requirements.txt        # macOS/Linux: .venv/bin/pip
  ```

### 2. Configure `.env`

Copy `.env.example` to `.env` and fill it in. Only the first two rows are required; every missing key has a
fallback, so the planner still finishes, with less detail.

| Setting | Needed | Without it |
|---|---|---|
| `LEHMUS_API_BASE`, `LEHMUS_API_KEY` (Qwen3.8-27B; the model id is preset) | **required** | No planning. Lehmus works only on the University of Oulu network or VPN. Off the VPN, set `LLM_MODEL` and `LLM_API_KEY` for another provider, e.g. `openai/gpt-4.1-mini` through LiteLLM. Untested: the prompts were tuned on Qwen3.8-27B |
| `CONTACT_EMAIL` | **required in practice** | Wikipedia, Wikivoyage and Nominatim block clients without a contact address (HTTP 403), so sights, dishes and geocoding get weaker |
| `TAVILY_API_KEY` ([tavily.com](https://tavily.com), free 1,000/month) | recommended | No opening hours or ticket prices from the web; ferry and bus fares stay unknown |
| `OPENTRIPMAP_API_KEY` ([dev.opentripmap.org](https://dev.opentripmap.org), free) | recommended | Sights come from Wikivoyage only |
| `LITEAPI_KEY` ([liteapi.travel](https://www.liteapi.travel), free sandbox) | optional | Hotels from SerpApi only, or Booking.com search links without prices |
| `SERPAPI_KEY` ([serpapi.com](https://serpapi.com), free ~250/month) | optional | Hotels from liteAPI only; flight fallback uses the fast-flights library |

Flights (Kiwi.com MCP), Airbnb (MCP), weather, trains and ferries, maps and Wikipedia need no key.

### 3. Check the setup

```bash
.venv/Scripts/python scripts/check_setup.py
```

It makes one tiny LLM request, checks every key and service, and says what each missing piece costs. It ends with
"Ready" or "Not ready" (exit code 1), for example:

```
[ok  ] LLM                          openai/Qwen3.8-27B answered in 0.6 s ('OK')
[warn] TAVILY_API_KEY               not set: no opening hours or ticket prices from the web, ...
[ok  ] Kiwi.com MCP (flights)       reachable (HTTP 200)
Ready, with 1 warning(s): the planner works, and the features above fall back as described.
```

### 4. Start it

```bash
.venv/Scripts/python scripts/serve.py              # opens http://localhost:8000
```

Options:
- `--port 8080`;
- `--host 0.0.0.0` to reach it from other devices on your network. It has no login, so only do this on a
  network you trust;
- `--no-browser`;
- `--rebuild-ui` after changing the UI.

Stop it with Ctrl+C. Without Node.js, use ADK's own chat UI instead: `.venv/Scripts/adk web`, then pick
`travel_planner`.

### 5. Ask for a trip

Write your request in your own words. The concierge asks for anything missing, then shows a summary. Planning
starts only after you confirm it. You can add hard requirements such as "we don't fly", "travelling with a
4-year-old" or "vegetarian". If you need no accommodation ("we stay in our own apartment"), no stay is searched,
planned or costed. If you drive your own car ("I will use my car"), no flights, trains or buses are searched; a
car ferry is planned when the route crosses the sea, and the guide gives a rough road distance and time. Fuel or
charging, tolls and parking are not estimated (they depend on the car). The planner handles one city for up to 21 days. For example:

> 4 days in Barcelona for two from Helsinki, 2-5 June 2027, mid budget, about 1800 euros. We like Gaudí
> architecture, art museums and tapas.

Then:
- Watch the agents work on the map; it takes about 20 minutes.
- The reviewed plan appears in the chat. Approve it, or say what to change.
- The guide opens in the **Guide** tab, and is saved as Markdown and HTML in `output/`, with a calendar file
  (`.ics`, one event per planned item) and a map file (`.geojson`, the planned places in order).
- Ask follow-up questions in the same chat. They are answered from the guide.
- To change the plan, say so. The concierge decides which research the change needs: "a cheaper hotel" redoes
  only the stay search, "start the days at 8" or "a slower pace" skips the research and only re-plans the days
  (research is only a few minutes of a plan; the itinerary writer and the review, which take most of it, always run again). A new city, new dates, another origin or another group size is a new trip and is
  researched from scratch.
- **New conversation** starts over.

Without the UI, a scripted trip runs in the terminal: `.venv/Scripts/python scripts/run_trip.py --trip tallinn`
(trips: `lisbon`, `tallinn`, `rome`, `krakow`).

### How it behaves

- **It never books.** Every flight, stay and sight comes with a link. Prices are marked *live* (quoted by the
  booking source) or *web estimate*.
- **Warnings:** the guide opens with an **Important** note when your travel times cost most of a day, and names
  the option that would keep it. Anything the final check could not fix is listed under "Still to check".
- **Prices in other currencies** (Kraków, Prague, London) are converted to euro.
- **Caching:** API answers are saved under `cache/` (live prices for a day at most), so a second plan for the same city
  is faster and uses less free-tier quota. Delete `cache/` (but not `cache/demo/`) to fetch everything fresh.
- **Failures:** a failing source does not stop the plan. Each agent has fallbacks, and the guide's
  "Good to know" section lists what was missing.
- **Waiting:** a plan takes about 20 minutes (30 to 45 when several plans run at once). The map shows what is
  happening.

### Troubleshooting

| Symptom | Fix |
|---|---|
| `check_setup.py`: LLM FAIL, timeout or connection error | Connect to the University of Oulu VPN (Lehmus), or set `LLM_MODEL` / `LLM_API_KEY` |
| The UI says "Planner server not running" | Start `scripts/serve.py` (or `adk api_server .` for the dev UI) and click "Try again" |
| `npm was not found` when starting | Install Node.js 18+, or use `.venv/Scripts/adk web` |
| Port 8000 already in use | `scripts/serve.py --port 8080` |
| Sights or dishes are thin; HTTP 403 in the setup check | Set `CONTACT_EMAIL` in `.env` |
| No Airbnb listings | Node.js/npx is missing, or Airbnb blocked the request; hotels still work |
| Ferry or train times say "TYPICAL TIMETABLE" | The trip is beyond the published timetables; times come from the same weekday on a nearer date. Check them before booking |

---

## Architecture

```mermaid
flowchart LR
    U([You]) <--> C["concierge<br/><i>geocode_place, save_trip_brief,<br/>request_replan, approve_plan</i>"]
    C -- "brief confirmed, or a re-plan<br/>with the concierge's scope" --> P
    P -- "reviewed plan<br/>shown for approval" --> U
    C -- "plan approved:<br/>approve_plan" --> GW["guide_writer<br/><i>save_guide, export_calendar,<br/>export_map_stops</i>"]

    subgraph P["planning_pipeline (sequential)"]
        direction LR
        subgraph R["research_team (parallel; a re-plan skips the branches out of scope)"]
            direction TB
            subgraph T["transport_team (parallel; code then writes transport_summary)"]
                F["flight_searcher<br/><i>Kiwi MCP, Google Flights</i>"]
                G["ground_searcher<br/><i>Transitous, web search</i>"]
            end
            subgraph S["stay_team (parallel; code then writes stay_summary)"]
                A["airbnb_searcher<br/><i>Airbnb MCP</i>"]
                H["hotel_searcher<br/><i>liteAPI, Google Hotels</i>"]
            end
            CU["culture_agent<br/><i>OpenTripMap, OSM hours,<br/>Wikipedia, Wikivoyage</i>"]
            FO["food_agent<br/><i>Wikidata dishes, Overpass,<br/>Wikivoyage</i>"]
        end
        subgraph L["review_loop (loop, max 4 rounds; ends when the critic approves)"]
            direction LR
            IW["itinerary_writer<br/><i>drafts: weather, clustering, cost<br/>revises: extra_sights_researcher (agent as tool)</i>"] --> BC["plan_critic<br/><i>check_itinerary, cost</i>"]
            BC -. "REVISE" .-> IW
        end
        R --> L
    end
    GW --> O[("output/*.md, *.html,<br/>*.ics, *.geojson")]
```

The agents share their results through ADK session state. Each one writes one key that later agents read in
their instructions:

| Agent | Writes | Reads |
|---|---|---|
| concierge | `trip_brief` (via `save_trip_brief`), `replan_scope` (via `request_replan`) | the chat; the reviewed plan or the finished guide |
| flight / ground / airbnb / hotel searcher | `flight_options`, `ground_options`, `airbnb_options`, `hotel_options` | `trip_brief` |
| transport / stay team (code, no LLM) | `transport_summary`, `stay_summary` | the two searchers' options |
| culture / food agent | `culture_findings`, `food_findings` | `trip_brief` |
| itinerary_writer | `itinerary` (drafted in round 1, revised later); new sights into `culture_findings` | the summaries and findings; when revising also `critique` and the code check |
| plan_critic | `critique` (ends with `VERDICT: APPROVED` or `REVISE`) | `itinerary`, summaries |
| extra_sights_researcher (a tool of the writer) | `extra_sights_findings` | the area the writer asks about, `culture_findings` |
| guide_writer | `final_guide` (via `save_guide`), `guide_reply`, calendar and map files | everything above |

**Orchestration patterns:**
- *Coordinator with delegation:* the concierge collects the brief and transfers to the pipeline, and after your
  approval to the guide writer.
- *Sequential:* the pipeline: research, then the review loop.
- *Parallel:* four research branches, two of which nest a parallel search; code compares their options.
- *Loop:* the writer drafts, the critic reviews, the writer revises, until the critic approves (at most four
  rounds). Every plan, the last one included, is reviewed.
- *Agent as tool:* the writer calls `extra_sights_researcher`, a second culture researcher wrapped in an ADK
  `AgentTool`, when a day is thin and nothing researched is left nearby.
- *Human in the loop:* the pipeline stops after the review; you approve the plan or ask for a change.

### Who decides what

The agents make the choices; code checks objective facts, may refuse an unsafe action with a reason, and logs
every time it overrides an agent (`review_log`, `revision_log`, `replan_log`, `extra_sights_log`), so
`scripts/evaluate.py` can count how often that happens.

| Decision | Made by | Code's part |
|---|---|---|
| Search parameters, tools, fallbacks | each research agent | tool budgets; links must come from tool results |
| Ranking the options (cheapest, fastest, best value, recommended) | code (`summaries.py`) | price plus travel time and lost trip time, valued by the budget tier |
| Which research a change needs (re-plan scope) | **concierge** (`request_replan`) | refuses a new destination, dates, origin or group, a changed "no flights" without transport, or no finished plan to reuse; without a request, everything is researched again |
| Whether the guide is written | **you**, read by the concierge (`approve_plan`) | refuses when no reviewed plan is waiting |
| The day-by-day schedule | itinerary writer | recomputes travel times, tickets and the cost from the plan |
| Whether to research a thin day further | **itinerary writer** (`extra_sights_researcher`) | at most 2 calls per round; new sights are grounded and merged into the research |
| How to fix a review | itinerary writer | undoes a broken revision; without approval the loop ends with the best plan it reviewed |
| Taste: interests, rainy days, order within a day | critic | none |
| Day shape: an empty morning, two meals close together, a placeholder meal, an empty afternoon | **critic**: fixes each one, or declines it under DECLINED with a reason about this trip | reports them ("decide"); a finding the critic leaves out, or declines with a stock phrase ("fine", "minor"), must be fixed; obvious cases stay must-fix (a late start although that day's own sights open in the morning, two meals under 2 hours apart); every decline is logged |
| Verdict (and so the end of the loop) | critic | overrules the critic on facts (closed hours, invented places or prices, over budget with a cheaper option, wrong day count, a refused transport mode, items outside the hours the travellers stated) and stops rounds that cannot help; every override is logged with what the critic said |
| Last chat message (rhythm offer) | code (`finish_guide`), a fixed sentence | |

**Code guards around the model.** Live runs showed the LLM breaking prompt rules: it copied the wrong flight's
times, changed URLs, turned unknown prices into "free", and approved plans with closed museums. The rules that
matter are therefore enforced in code, each with a regression test:

| Guard | Module | What it guarantees |
|---|---|---|
| Confirmation | `agents/concierge.py` | The brief is checked, saved only after you confirm what you saw, and only then does planning start |
| Re-plan scope | `agents/replan.py` | The concierge's scope is only used when it is safe for the brief that was saved; skipped branches keep their results unchanged |
| Approval | `agents/approval.py` | The guide is written only after you approved a reviewed plan |
| Hard requirements | `tools/trip.py`, `agents/transport.py`, `agents/stay.py` | An excluded transport mode is never searched or chosen; with no accommodation needed the stay team does not run and a planned stay is removed; with their own car no flight is searched, a planned flight, train or bus is removed, and a car ferry the routing tool found is kept (driving over the sea is must-fix); other requirements reach every agent |
| Grounded links | `agents/grounding.py` | Every link shown comes from a tool result; altered links are restored, invented ones removed |
| Itinerary tidy | `agents/itinerary_tidy.py`, `agents/enrich.py` | Travel times come from the chosen transport, tickets and hours from the research; the cost is recomputed from the plan |
| Review checks | `agents/review_checks.py`, `agents/plan_critic.py` | Code checks the budget, opening hours, grounding, day count and pacing; facts are must-fix, day-shape matters of taste go to the critic, who must decide each one |
| Guide check | `agents/guide_writer.py` | Before saving, the guide is compared with the checked plan; travel-time warnings and open problems are added |
| Revision guards | `agents/itinerary_writer.py`, `agents/review_loop.py`, `agents/extra_sights.py` | only an approval (enforced in code) ends the loop; a broken revision is undone; without approval the best reviewed plan is kept; on-demand research is budgeted and grounded |
| Retries and budgets | `agents/retry.py`, `agents/limits.py` | A tool call with invalid JSON gets two more tries; tool budgets are enforced so free quotas last |

## Tools and data sources

Twenty-four function tools, one agent used as a tool, and two MCP servers. Every tool returns `{"status": "ok", "results": [...]}` or
`{"status": "error", "reason": ...}`; tools never raise to the agent, and each research agent has fallbacks.

| Tool | Source | Agent |
|---|---|---|
| Kiwi `search-flight` (MCP, remote HTTP) | Kiwi.com | flight_searcher |
| `search_google_flights`, `search_serpapi_flights` | Google Flights (fast-flights, SerpApi) | flight_searcher (fallbacks) |
| `plan_public_transport` | Transitous (MOTIS); a typical timetable for dates beyond the published ones | ground_searcher |
| Airbnb `airbnb_search` (MCP, local `npx`) | Airbnb | airbnb_searcher |
| `search_hotel_rates`, `search_google_hotels`, `stay_deep_links` | liteAPI, SerpApi Google Hotels, Booking/Airbnb search links | hotel_searcher |
| `find_sights`, `find_sight_hours`, `wiki_summary`, `wikivoyage_section` | OpenTripMap, OpenStreetMap, Wikipedia, Wikivoyage | culture_agent |
| `local_dishes`, `find_restaurants` | Wikivoyage + Wikidata, OpenStreetMap (Overpass) | food_agent |
| `web_search` | Tavily | culture, food, ground agents |
| `geocode_place` | Nominatim, with Open-Meteo geocoding as fallback | concierge, research agents |
| `get_forecast` | Open-Meteo (forecast, or the same dates last year) | itinerary_writer |
| `cluster_by_distance`, `calculate_trip_cost`, `check_itinerary` | own code | itinerary_writer, critic |
| `save_trip_brief`, `request_replan`, `approve_plan` | own code | concierge |
| `save_guide`, `export_calendar`, `export_map_stops` | own code | guide_writer |
| `extra_sights_researcher` (an `AgentTool` around a culture researcher) | OpenTripMap, OpenStreetMap, Wikipedia | itinerary_writer |

## Requirements checklist

| Requirement (PROJECT.md §7) | Where it is met |
|---|---|
| At least 3 different agents | 10 LLM agents with distinct roles and prompts in `travel_planner/agents/`, plus a culture researcher the itinerary writer uses as a tool, and 5 workflow agents; `tests/test_agents.py::test_root_agent_tree` checks the tree |
| Multi-agent orchestration pattern | Delegation (`concierge.py`), sequential, parallel, nested parallel (`teams.py`, `pipeline.py`), loop (`review_loop.py`), agent as tool (`extra_sights.py`) and human in the loop (`approval.py`) |
| At least one tool call | 24 function tools in `travel_planner/tools/`, `agents/review_checks.py`, `agents/replan.py` and `agents/approval.py`, an agent used as a tool (`agents/extra_sights.py`) and 2 MCP servers (`tools/mcp.py`); the demo makes 76 tool calls |
| Fully agentic | Agents make the choices between steps too: the concierge decides which research a change needs (`request_replan`) and when you approved the plan (`approve_plan`); the itinerary writer decides when to research more (`extra_sights_researcher`). Code checks facts, refuses unsafe actions with a reason and logs every override; see "Who decides what" and the evaluation below |
| No code from assignments 2 and 3 | New repository written from scratch (see the git history) |
| Executable, no errors | 508 offline tests (`pytest`, including an end-to-end replay of the demo that must have no cache miss) and 21 UI tests (`npm test`). Four test trips pass live (PLAN.md, Phase 9), plus a custom trip through `scripts/serve.py` and a trip with no data-source keys (Phase 10b). `scripts/check_setup.py` checks a new machine. The recorded demo replays offline with `scripts/run_trip.py --demo` |

## Tests

```bash
.venv/Scripts/python -m pytest            # 508 offline tests, ~10 s: tools on recorded responses, agents, guards, the demo replay
.venv/Scripts/python -m pytest -m live    # hits the real APIs and re-records tests/fixtures/cache
cd travel-planner-ui && npm test          # UI layout and event reducer, checked against the recorded demo
```

The offline tests also run the review loop, the retry, the concierge's hand-overs, the change router, the approval
step and research on demand on scripted models, so no LLM is needed. `tests/test_demo_replay.py` replays the
recorded demo end to end in a temporary output folder and fails on any LLM cache miss.

## Evaluation

`scripts/evaluate.py` measures finished runs offline from the saved session state and metrics
(`output/runs/<trip>-state.json` and `-metrics.json`, written by `scripts/run_trip.py`):

```bash
.venv/Scripts/python scripts/evaluate.py                    # every run in output/runs
.venv/Scripts/python scripts/evaluate.py --agents           # + tokens, tool calls and seconds per agent
.venv/Scripts/python scripts/evaluate.py --judge            # + LLM-as-judge scores 1-5 (live LLM)
CRITIC_MODE=code_only RUN_LABEL=code_only .venv/Scripts/python scripts/run_trip.py --trip krakow   # ablation
```

The demo column is the recorded Lisbon demo replayed (recorded on Qwen3.8-27B, 3 Dec 2026): its times are replay
times, and the state is the second plan's. The other columns are live runs of 3 Dec 2026 on Qwen3.8-27B, made while
the 33-conversation stress test and three more trips used the same Lehmus server (up to eleven conversations at
once), which is why they took 27 to 39 minutes. "code only" is the ablation: the critic's verdict and findings
come from the code check alone, without the LLM critic.

| Measure | lisbon (demo, 2nd plan) | tallinn | rome | krakow | tallinn (code only) | krakow (code only) |
|---|---|---|---|---|---|---|
| Review rounds | 2 | 3 | 4 | 4 | 4 | 4 |
| Final verdict | APPROVED | APPROVED | APPROVED | REVISE | REVISE | APPROVED |
| Critic mode | llm | llm | llm | llm | code_only | code_only |
| Critic = code verdict (rounds) | 1/2 | 3/3 | 4/4 | 4/4 | 4/4 | 4/4 |
| Code overrides | r2: critic REVISE -> APPROVED | none | none | none | none | none |
| Must/should per round | 8/5 → 0/8 | 3/3 → 1/0 → 0/0 | 2/5 → 1/4 → 0/4 → 0/5 | 3/1 → 4/1 → 1/1 → 1/1 | 6/1 → 1/3 → 1/0 → 3/5 | 1/1 → 5/1 → 4/1 → 0/1 |
| Day-shape findings to decide per round | 0 → 0 | 0 → 1 → 0 | 4 → 2 → 2 → 0 | 0 → 1 → 1 → 1 | 1 → 0 → 0 → 0 | 1 → 0 → 1 → 0 |
| Declined by the critic (with a reason) | 0 | 0 | 2 | 1 | 0 | 0 |
| Declines refused by code (stock reason) | 0 | 0 | 0 | 0 | 0 | 0 |
| A decline, as written | - | - | day 5 empty_afternoon: the only listed alternative is Palatine Hill (1.1 km), but t | day 1 empty_afternoon: St Mary's runs 13:30–18:00 (open Monday 12:00–18:00), so the | - | - |
| Final plan must/should (code check) | 0/8 | 0/0 | 0/5 | 1/1 | 1/0 | 0/1 |
| Revisions undone by code | 0 | 0 | 0 | 0 | 1 | 0 |
| Planned places found in research | 17/17 | 12/12 | 30/30 | 14/14 | 10/10 | 13/13 |
| Links removed (invented) | 1 | 0 | 2 | 2 | 2 | 0 |
| Budget EUR | 2500.0 | 450.0 | - | 900.0 | 450.0 | 900.0 |
| Computed total EUR | 1687.0 | 430.0 | 7004.5 | 932.72 | 443.4 | 888.04 |
| Sights researched on demand | 0 | 0 | 0 | 0 | 0 | 0 |
| Re-plans (agent's scope) | rerun ['stay'] | none | none | none | none | none |
| Re-plan requests refused | 0 | 0 | 0 | 0 | 0 | 0 |
| Seconds (whole chat) | 0.8 | 1627.5 | 2108.6 | 1990.0 | 2004.3 | 2347.4 |
| Seconds saved by reusing research | 0.4 | - | - | - | - | - |
| Tool calls | 76 | 47 | 51 | 65 | 40 | 42 |
| Tokens (prompt + output) | 1600478 | 847988 | 1203697 | 1526779 | 735184 | 672238 |
| LLM cache misses | 0 | 0 | 0 | 0 | 0 | 0 |

The logs, state and metrics of these runs are in `reports/live-2026-12-03/` (the guide files there are from the
code-only runs of Tallinn and Kraków, which ran last; each state file holds its own run's guide).

What the numbers say:
- **Grounding holds:** every planned place in every run is in the research, and code removed the few links the
  model invented (0 to 2 per run).
- **Must-fix problems:** Tallinn and Rome end with none. Kraków ends €32.72 over its €900 budget: the critic told
  the writer to count three churches as free visits, which code does not allow (ticket prices never change), and
  the writer never dropped a paid sight instead. The guide lists the overrun under "Still to check".
- **Who decides the verdict:** in the live runs the critic agreed with the code verdict in every round. In the demo
  code overrode it once, to approve in round 2 when the critic asked for another round but no must-fix problem was
  left. Code never had to turn an approval into REVISE.
- **Day shape is the critic's call:** in Rome the check gave the critic 4 day-shape findings to decide; it fixed
  most and declined 2 with a reason about this trip (the only nearby alternative did not fit), and code refused
  none. Every Rome day before the departure day has two to four sights.
- **Research on demand:** the itinerary writer did not call `extra_sights_researcher` in these runs. The tool works
  (tests cover it) but the model rarely chooses it.
- **Change router:** in the demo the concierge scoped "a relaxed pace and a cheaper stay" to `rerun: ["stay"]`, so
  only the stay research ran again; the itinerary writer and the review run again on every re-plan.
- **Ablation:** with `CRITIC_MODE=code_only` Tallinn used all four rounds and ended with a must-fix problem (a
  castle visit at closing time; code undid one revision that made the plan worse), while the LLM critic got the
  same trip approved in three rounds. Kraków went the other way: code only approved it in round 4 at €888, while the
  LLM critic's advice about free church visits kept it over budget. The code check lists the problems; the
  critic's advice usually helps the writer fix them, but advice that goes against a code rule does not.
- **Variance:** the same script can take another turn live. In a live Lisbon run the concierge asked for a nightly
  price cap before re-planning, which the scripted replies never gave, so no re-plan happened.

**Compared with GPT OSS 120B.** The project was built on GPT OSS 120B, which the university retired in December
2026; the same trips and the stress test were run again on Qwen3.8-27B. Grounding and the code checks held on both
models: in the 33-conversation stress test every full plan was grounded, had the right number of days and all four
files, and Qwen handled all ten conversations that should not lead to a plan (GPT OSS 9 of 10; Qwen asks which
"Springfield" is meant). But Qwen's itinerary writer fixed fewer problems in four rounds: 8 of 22 stress plans kept
a must-fix problem (GPT OSS 2 of 23), and for Monaco it searched the wrong airports and found no flights. Details:
`reports/stress-test-2026-11-19/QWEN.md`. Qwen used more tool calls (47 to 65 against 35 to 40) and 1.4 to 2.8 times the tokens, and its plans were
fuller: Rome has no thin days now, where GPT OSS left one sight on each of days 4 to 7. It was also slower: 19 minutes
for Tallinn alone (GPT OSS: 7), and 27 to 39 minutes per conversation with up to eleven running at once (GPT OSS:
11 to 16 with six at once). For "high budget
without a limit" it chose a much dearer hotel (Rome €7,004 against €3,093). Two Qwen habits needed code changes:
it wrote its own trip summary and then asked to confirm it again (the confirmation step now accepts a summary the
user already answered), and once it wrapped a research answer inside one of its own fields (code now unwraps it).
The stress test also found a code bug that GPT OSS never triggered: a transport "option" with no arrival time looked
like the best one (code now ignores such options).
It also acts on a clear change request at once instead of asking first, so the demo has seven messages instead of
eight.

## Project layout

```
travel_planner/           the ADK app (adk web lists it as "travel_planner")
  agent.py                root_agent
  config.py               model, cache, demo mode
  llm_cache.py            LLM answer cache for the demo
  models.py               shared Pydantic models (TripBrief, TransportOption, StayOption, Place)
  agents/                 agent builders, prompts and the code guards
  tools/                  function tools, HTTP cache, MCP toolsets
travel-planner-ui/        React web UI (see its README)
scripts/                  serve.py (start everything), check_setup.py, run_trip.py, demo and replay tools
tests/                    pytest suite and recorded fixtures
cache/demo/               the recorded Lisbon demo (committed); other cache/ folders are local only
output/                   generated guides (not committed)
docs/                     DEMO.md (presentation script) and screenshots
```

## Limitations

- **Speed:** on Qwen3.8-27B a live run took 19 minutes on its own (Tallinn, four review rounds) and 27 to 47 minutes
  when up to eleven ran at once (3 Dec 2026); on GPT OSS 120B it was about 7 and 9 to 16. The review loop is most
  of it (about 12 of the 19 minutes): the writer and the critic re-read the whole plan and research every round.
  A change to a finished plan is faster when the concierge reuses research, but only as fast as the slowest
  branch it reruns.
- **Thin days:** long trips can get thin days (the live Rome run on GPT OSS: one sight on each of days 4 to 7). The itinerary
  writer can research an area on demand (at most twice per review round), but in the live runs it did not choose
  to; thin days are should-fix points, so they do not block approval. A 21-day trip (Porto, stress test) ended
  with six days without a sight (five on GPT OSS).
- **Ambiguous places:** the concierge shows the place it found and asks for confirmation. On Qwen it asked which
  "Springfield" was meant; on GPT OSS it took Springfield, Illinois without asking.
- **Cities without an airport:** nothing tells the flight searcher which airport serves such a city. For Monaco
  Qwen searched Orlando (MCO, rejected by code as far away) and the Monaco heliport instead of Nice, found no
  flights, and planned a 53-hour bus (stress test, 3 Dec 2026).
- **Fixing every point:** on Qwen the itinerary writer often leaves a must-fix problem after four rounds (8 of 22
  stress plans: a sight before opening time, a restaurant on its closed day, a small budget overrun). The guide
  lists each one under "Still to check".
- **Change scope is the concierge's judgement:** code refuses unsafe scopes (a new city, dates, origin or group;
  a new "no flights" without transport), but a scope that is too narrow for a matter of taste (e.g. new interests
  without culture) is not caught.
- **Prices:** prices are quotes or estimates, never bookings. *Web estimate* fares come from web pages and can be
  out of date. Hotel sandbox rates can differ from public prices.
- **Typical timetables:** for trips months ahead, ferry and train times come from a "typical timetable" (the same
  weekday on a nearer date) and are labelled so in the guide.
- **Demo is fixed:** the demo replays only the recorded conversation. Re-record it after changing any prompt,
  tool output or check (needs the Lehmus LLM): `scripts/record_demo.py`, then `scripts/prune_demo_cache.py
  --delete`, `scripts/record_ui_replay.py` and the facts pinned in `travel-planner-ui/src/lib/run.test.ts`.
- **Rate limits:** Nominatim rate-limits busy IPs; geocoding then falls back to Open-Meteo.
- **One city, up to 21 days:** for a region ("Tuscany") or several cities, the concierge asks you to pick one city.
- **Hard requirements:** "no flights" is enforced in code; needs such as diet or children are followed by the
  agents but not checked.

## Data and licences

Map and place data © OpenStreetMap contributors (ODbL). Weather and geocoding by Open-Meteo (CC BY 4.0). Routing by
[Transitous](https://transitous.org/sources/). Sights © OpenTripMap. Texts from Wikipedia and Wikivoyage
(CC BY-SA 4.0). Dishes from Wikidata (CC0). Flight data from Kiwi.com, stays from Airbnb, liteAPI and Booking.com
links. Exchange rates from the European Central Bank via [Frankfurter](https://frankfurter.dev). Every guide ends
with this attribution.

Code: MIT licence, see [LICENSE](LICENSE).
