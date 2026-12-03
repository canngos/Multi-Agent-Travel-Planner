# Implementation Plan: Multi-Agent Travel Planner

Spec: [PROJECT.md](PROJECT.md). This file says **in what order** we build it and **how we know each phase is done**. Tick boxes as we go. Each phase ends with something runnable.

> Phases are a build log: each one describes the system as it was built then. The submitted system has 10 LLM agents (see [Phase 13](#phase-13--fewer-agents--2026-11-25) and the README's Architecture section): the comparer agents of Phase 6 became code, and the planner and reviser of Phases 7–8 became one `itinerary_writer`.

## Conventions (apply in every phase)

- **Layout:** repo root is the ADK "agents dir"; `travel_planner/` is the agent package (`__init__.py` does `from . import agent`; `agent.py` exposes `root_agent`). Run `adk web` from the repo root.
- **Config:** `travel_planner/config.py` loads `.env` (python-dotenv), builds the shared `MODEL = LiteLlm(...)` and exposes paths and the User-Agent. No keys in code.
- **Tool wrapper contract:** returns a dict matching the shared Pydantic schema (`model_dump()`) wrapped as `{"status": "ok", "results": [...]}`, or `{"status": "error", "reason": ...}`. It never raises to the agent and never returns raw API JSON. Every price carries `price_source`.
- **HTTP + cache:** all REST calls go through one helper (`tools/_http.py`). It uses an async httpx client, sets the User-Agent, keeps per-host rate limits, and caches each response on disk under a SHA-256 of (method, url, params, body). Setting `OFFLINE=1` turns a cache miss into an error instead of a network call. The same switch drives offline tests and the replayable demo.
- **State:** each agent has a unique `output_key`. Instructions read state with `{key}`, or `{key?}` when the key may be missing. Agents never read another parallel branch's key.
- **Grounding rule in every research and planning prompt:** every place and every price must come from a tool result and carry its source URL.
- **Encoding:** every file read and write uses `encoding="utf-8"`; the model's output contains characters that Windows cp1252 cannot encode.
- **Tests:** `pytest` runs offline against fixtures in `tests/fixtures/cache/`. `pytest -m live` hits the real APIs and re-records fixtures.

---

## Phase 0 — Skeleton and model smoke test  *(spec step 1)*
**Goal:** prove the university endpoint does tool calling through ADK, and prove the orchestration features we rely on before we build on them.

Files: `requirements.txt`, `.gitignore`, `.env.example`, `travel_planner/{__init__,agent,config}.py`, `scratch/` (spike agents, deleted later)

- [x] `requirements.txt`: `google-adk[mcp]`, `litellm`, `httpx`, `pydantic`, `python-dotenv`, `tzdata` (Windows needs it for zoneinfo), `markdown` (added in Phase 3), `fast-flights`, `pytest`, `pytest-asyncio`
- [x] `.gitignore`: `.env`, `.venv/`, `__pycache__/`, `cache/*` (except `cache/demo/`), `output/`, `.idea/workspace.xml`
- [x] `.env.example` with `LEHMUS_*` variables (the university API is Lehmus AI); local `.env` created
- [x] `config.py` with `MODEL`; if you get *Not Found*, check that `api_base` ends in `/v1`
- [x] Spike 1: one `LlmAgent` with a dummy `get_time(city)` tool. Confirm in `adk web` that the tool is called and its result is used.
- [x] Spike 2: root `LlmAgent` → `transfer_to_agent` → a `SequentialAgent` of two dummy agents. Confirm the handover works; otherwise switch to the `AgentTool` fallback.
- [x] Spike 3: a `ParallelAgent` of two LiteLlm agents with different `output_key`s, plus a `LoopAgent` that ends through `exit_loop` (`tool_context.actions.escalate = True`)
- [x] Tool calls work natively on the Lehmus model (Qwen3.8-27B since 2026-12-03, see Decisions log)

**Done when:** all three spikes run in `adk web` and the event trace shows tool calls, the transfer, the parallel branches and the loop exit.

**Status: done (2026-11-17).** `scratch/run_spikes.py` checks all of this headlessly: 7/7 checks passed on 3 runs with the Lehmus model (~10 s per toy pipeline run; Gemma4 26B was ~3 s). Spikes 2 + 3 are combined in `scratch/spike_pipeline/` (concierge → Sequential[Parallel, writer, Loop]), the same shape as the real planner.

## Phase 1 — Accounts and environment  *(spec step 2; your actions, can overlap Phase 0)*
- [x] Install Node.js 18+ and check that `node -v` and `npx -v` work in PowerShell
- [x] Sign up for Tavily, OpenTripMap and the liteAPI **sandbox** key, and fill `.env`
- [x] Optional: SerpApi (flight fallback and hotel prices; free plan, no card, ~250 searches/month; ~6 used while building). Foursquare key added but not used (see Decisions log)
- [x] Set `CONTACT_EMAIL` in `.env` (`APP_USER_AGENT` defaults to `TripPlannerCourseProject/0.1`)
- [x] Check whether liteAPI sandbox prices look real (compare 2–3 hotels to a public site). If not, make SerpApi Google Hotels the main hotel price source. *Result (2026-11-17): plausible but consistently too low, so Google Hotels becomes the price source for the budget. May 2027 (10–14 May, 2 adults), checked by hand on Booking.com: Dorma Saldanha liteAPI €383 (+€33 city tax) vs €523; Rossio Plaza €438 (+€33) vs €614; HF Fénix Urban €443 (+€32 fee) vs €550, i.e. 14–29% below Booking.com. Dec 2026 (7–11 Dec) vs Google Hotels: Dorma €279 incl. tax vs Booking.com €288; HF Fénix Urban €314 vs €362, i.e. 3–13% below. liteAPI's rates are mostly non-refundable wholesale rates, and the gap grows for dates further ahead.*
- [ ] Note OpenTripMap's daily limit here (shown in your OpenTripMap dashboard): `____`

**Done when:** `.env` holds every required key and both checks are written down above.

## Phase 2 — Shared foundation
Files: `travel_planner/models.py`, `travel_planner/tools/{_result,_cache,_http}.py`, `pytest.ini`, `tests/{conftest,test_models,test_result,test_http_cache}.py`

- [x] `models.py`: `TripBrief`, `TransportOption`, `StayOption`, `Place` as in PROJECT.md §6
- [x] `_result.py`: `ok(results)` and `error(reason)` helpers, plus a decorator that catches exceptions and returns `error(...)`
- [x] `_http.py` + `_cache.py`: async httpx (one client per request, see Decisions log), User-Agent, retries, disk cache, `OFFLINE` switch, per-host rate limiter (Nominatim at most 1 request/s)
- [x] `pytest.ini`: register the `live` marker and skip it by default (`addopts = -m "not live"`). `conftest.py` sets `OFFLINE=1` and points the cache at `tests/fixtures/cache/` for offline runs.
- [x] Unit tests: cache hit/miss, offline miss → error, the error decorator, model validation

**Done when:** `pytest` passes offline.

**Status: done (2026-11-17).** 35 tests pass offline in under 1 s; `pytest -m live` is opt-in. How to use it in Phase 3:
- HTTP tools call `await _http.get_json(url, namespace="<api>", params=...)` / `post_json(...)`. Retries, User-Agent, rate limits and caching are handled there. Put new per-host limits in `_http.MIN_INTERVAL_S`.
- Non-HTTP sources (fast-flights, MCP results) use `await _cache.cached(namespace, request_dict, produce)`.
- Decorate every tool with `@safe_tool` and return `ok([...models])`. Raise `ToolError("reason")` for expected failures.
- Switches: `OFFLINE=1` (cache only), `REFRESH_CACHE=1` (re-record), `CACHE_DIR=...`.


## Phase 3 — Function tool wrappers  *(spec step 3)*
Files: `travel_planner/tools/{geo,weather,wiki,search,sights,food,transit,flights,hotels,trip}.py`, `tests/{test_tools_logic,test_tools_recorded}.py`, `tests/fixtures/cache/`

Each tool gets its own module in `travel_planner/tools/`, an offline test plus a `@pytest.mark.live` test, and recorded fixtures. Keep the signatures **small and flat** (strings, numbers, short lists), which makes tool calling more reliable.

**3a. Geo and weather**
- [x] `geocode_place` (Nominatim): name → lat/lon/country, cached, rate-limited
- [x] `get_forecast` (Open-Meteo): daily rain/temperature; beyond ~2 weeks it uses the same dates last year (archive API), labelled "typical"
- [x] `cluster_by_distance` (own code): haversine grouping of places into N day clusters

**3b. Culture**
- [x] `find_sights` (OpenTripMap): radius search filtered by interests → `Place`
- [x] `wiki_summary` (Wikipedia query API, with search fallback)
- [x] `wikivoyage_section(page, section)`: "See", "Eat" and so on; parses listing templates into `Place`s and returns `district_pages`
- [x] `web_search` (Tavily): returns the top results with URLs; used for hours, tickets and prices

**3c. Food**
- [x] `find_restaurants` (Overpass): restaurants/cafés near given coordinates, with cuisine tags → `Place`
- [x] ~~Optional: `foursquare_search` (ratings)~~ Skipped: ratings are paid Premium fields (see Decisions log)

**3d. Transport**
- [x] `plan_public_transport` (Transitous MOTIS `/plan`) → `TransportOption` with `price_eur=None`
- [x] `search_google_flights` (fast-flights), used as a fallback. From EU networks it gets Google's consent page, so it returns an error plus a Google Flights search link
- [x] Optional: `search_serpapi_flights`, the second fallback (SerpApi Google Flights; not blocked by the consent page; prices are the total for all adults)

**3e. Stay**
- [x] `search_hotel_rates` (liteAPI sandbox) → `StayOption`
- [x] Optional: `search_google_hotels` (SerpApi): Google Hotels prices, rating 0–5, `sort_by` and `min_rating` filters
- [x] `stay_deep_links`: Airbnb and Booking.com search URLs for the city and dates (the last-resort fallback)

**3f. Own code**
- [x] `save_trip_brief(...)`: validates with `TripBrief` and writes `tool_context.state["trip_brief"]`
- [x] `calculate_trip_cost(...)`: totals per category vs budget, per person and overall
- [x] `save_guide(markdown, slug)`: writes `output/<slug>.md` plus an `.html` version and appends the attribution footer (OSM, Open-Meteo, Transitous)

**Done when:** `pytest` (offline) and `pytest -m live` both pass for every tool.

**Status: done (2026-11-17), including the optional SerpApi tools (17 tools).** 89 tests pass offline in under 1 s; the 14 live tests pass against the real APIs (~1 min, mostly waiting on Overpass). Recorded fixtures: 356 KB, with no keys or email inside.
- Tools live in `travel_planner/tools/` and are exported as `ALL_TOOLS` from `tools/__init__.py`. A test checks that every tool's declaration documents all of its parameters.
- `fetch(..., slim=fn)` shrinks big replies before caching (liteAPI went from 19 MB to 40 KB). Use it for any new verbose API.
- Re-recording: `tests/test_tools_recorded.py` pins dates (`TRIP_*`, `FERRY_DAY`). Move them forward once they are in the past.
- SerpApi has ~250 free searches a month: run `pytest -m live -k serpapi` only when needed (2 searches per run); replies are cached 12 h (flights) / 24 h (hotels).
- Overpass is slow (17–37 s) and sometimes refuses requests. The food agent should fall back to Wikivoyage "Eat" listings (the tool's error message says so).


## Phase 4 — MCP connections  *(spec step 4)*
Files: `travel_planner/tools/mcp.py`, `scripts/list_mcp_tools.py`, `tests/test_mcp.py`, `scratch/mcp_spike/` + `scratch/run_mcp_spike.py` (spike, deleted in Phase 10)

- [x] Kiwi `McpToolset` (`StreamableHTTPConnectionParams("https://mcp.kiwi.com")`, `tool_filter=["search-flight"]`)
- [x] Airbnb `McpToolset` over stdio: `npx.cmd` on Windows, `npx` elsewhere; package pinned to `@openbnb/mcp-server-airbnb@0.3.0`; started with `--ignore-robots-txt` (see Decisions log; `AIRBNB_IGNORE_ROBOTS_TXT=0` turns it off)
- [x] Check import paths and parameter names against the installed ADK version (ADK 2.14.1, mcp 2.3.0: `McpToolset`, `StdioConnectionParams(server_params=..., timeout=...)`; the tool spec field is `input_schema`)
- [x] `scripts/list_mcp_tools.py` prints each server's tools (`--schema` for the input schemas); works offline from the cache
- [x] MCP caching: `CachedMcpToolset` caches each server's **tool list** on disk; the agent callbacks `mcp_cache_before` / `mcp_cache_after` cache **tool results** and replay them when `OFFLINE=1`
- [x] Extra: the after-callback turns raw MCP results into our shared models (`TransportOption` for Kiwi, `StayOption` for Airbnb), so MCP and function tools look the same to the agents

**Done when:** the script lists the tools of both servers, and a tiny test agent returns real flights and listings in `adk web`.

**Status: done (2026-11-17).** `scratch/run_mcp_spike.py` (Lehmus model + both servers + callbacks) passes 4/4 live (~20 s) and 4/4 replayed with `OFFLINE=1` (no MCP server started). The same agent runs in the browser with `adk web scratch` → `mcp_spike`. 104 offline tests pass; the 2 new live tests record one real call per server. Fixtures: 440 KB.
- **Every agent that uses an MCP toolset must register** `before_tool_callback=mcp_cache_before, after_tool_callback=mcp_cache_after`. Without them, results are raw (60 KB for Kiwi) and nothing is cached.
- Kiwi results: 60 KB → 5 KB after normalising. `price_eur` is the total for all passengers. `details` flags **airport changes during layovers** (e.g. STN→LTN overnight), likely self-transfers and missing cabin bags. The flight agent's prompt must say these warnings have to be shown.
- Airbnb searches a whole region (Lisbon district reaches 50 km out). Listings more than 15 km from `trip_brief.destination_lat/lon` are dropped, and `details` gives the distance. Search a neighbourhood ("Alfama, Lisbon") to compare areas.
- Our own tool descriptions replace the servers' ones (`DESCRIPTIONS` in `mcp.py`). Kiwi's original told the model how to lay out the raw results and to "end with a fun fact", which the model obeyed.
- The model sometimes passes made-up arguments (e.g. `tripType`); Kiwi ignores them.

## Phase 5 — Research agents, one at a time  *(spec step 5)*
Files: `travel_planner/agents/{__init__,_common,prompts,output,culture,food,transport,stay}.py`, `tests/test_agents.py`, `scratch/dev_agent.py` (harness)

Each agent reads `{trip_brief}` and writes its own key (PROJECT.md §6). Its output is a JSON object in the shared schema, plus short notes. Agents that call tools do **not** use `output_schema`; the format is enforced in the instruction and checked by `agents/output.py`.

- [x] `culture_agent` → `culture_findings` (OpenTripMap + Wikivoyage "See" incl. district pages + Wikipedia + Tavily; falls back to Wikivoyage alone)
- [x] `food_agent` → `food_findings` (Tavily for dishes + Wikivoyage "Eat" + Overpass; budget tiers; falls back to Wikivoyage/web)
- [x] `flight_searcher` → `flight_options` (Kiwi, then fast-flights, then SerpApi; MCP cache callbacks registered; warnings kept in `details`)
- [x] `ground_searcher` → `ground_options` (Transitous + Tavily for prices, tagged `web_estimate`; Tavily only as fallback; says when ground travel is impractical)
- [x] `airbnb_searcher` → `airbnb_options` (Airbnb MCP city + 1–2 neighbourhoods, then deep link; MCP cache callbacks registered)
- [x] `hotel_searcher` → `hotel_options` (Google Hotels via SerpApi + liteAPI with a "may be below public prices" note; liteAPI alone if SerpApi fails; then deep link)
- [x] A dev harness (`scratch/dev_agent.py <agent|all> [--fail tool,...] [--brief lisbon|tallinn]`) runs any single agent as root with a pre-filled `trip_brief`, forces tools to fail, validates the output against the shared models and checks that every URL came from a tool result

**Done when:** each agent, run alone on the Lisbon brief, returns grounded results with URLs, and still returns something when its main tool is forced to fail.

**Status: done (2026-11-17).** All 6 agents pass the harness on the Lisbon brief (valid schema, items, every URL found in a tool result), and all 6 pass with their main source forced to fail (culture without OpenTripMap, food without Overpass, flights without Kiwi → SerpApi, ground without Transitous → Tavily, Airbnb → deep links, hotels without Google Hotels → liteAPI, and with both down → deep links). The ground searcher also passes on the Tallinn brief (tram → Tallink ferry → bus, fares as web estimates). 121 offline tests pass.
- Agents are built by **factories** (`RESEARCH_AGENTS` in `agents/__init__.py`): an ADK agent can only have one parent, and the harness and the pipeline need separate instances.
- `include_contents="none"`: each agent sees only its instruction (with the brief) and its own tool calls, not the chat or the other branches.
- Output shape: `{"results"|"outbound"/"return": [...], "fallback_links": [...], "notes": "..."}`. `fallback_links` exists because the model left search links out of free-text notes.
- Typical run times (live model, warm cache): flights 30–45 s, hotels 20–30 s, Airbnb 50 s, ground 20–30 s, food 40–70 s, culture 65–125 s. In the parallel research team the slowest branch (culture) sets the pace.
- The model sometimes exceeds the stated tool budget (culture made 10–15 calls for a budget of 12, and more web searches than allowed). Harmless now; if runs get slow, enforce the budget with a before-tool callback (Phase 9).
- The model once called the Kiwi tool `search_flight` instead of `search-flight` (ADK answered "tool not found" and it corrected itself); the instruction now names it exactly.

### Phase 5b — Fewer web searches (2026-11-17)
Research on free alternatives to Tavily: `reports/Travel data APIs beyond web search.md` (notes in `research_notes/`). Free, no-card sources replace web search for dishes and museum hours; fares, ticket prices and restaurant ratings still need web search as the fallback.
- [x] `local_dishes(country)` (`tools/dishes.py`): Wikivoyage country "Eat" text + its highlighted dish names, plus Wikidata dishes via SPARQL (QLever mirror first, official WDQS as fallback), drinks/brands/restaurants filtered out
- [x] `find_sight_hours(lat, lon, radius_km)` (`tools/sight_hours.py`): OpenStreetMap `opening_hours` / `fee` / `charge` for museums, attractions and historic sights; QLever's OSM SPARQL endpoint first (~20 s), Overpass as fallback (Overpass was down for hours during the build)
- [x] Food agent reads Wikivoyage district "Eat" pages (budget tiers, coordinates) before anything else; `wikivoyage_section` now returns the city's district pages even when the requested section does not link them
- Result: the food agent makes 0 web searches on the Lisbon brief (was 2–4); the culture agent fills hours/tickets from OSM and searches the web at most twice. 132 offline tests, 18 live tests.

## Phase 6 — Comparers and teams  *(spec step 6)*
*Replaced in Phase 13: the comparisons are now code (`agents/summaries.py`), the teams plain parallel agents.*

Files: `travel_planner/agents/{comparers,teams}.py`; `agents/output.py` (nested schemas); tests in `tests/test_agents.py`; harness runs teams

- [x] `transport_comparer` → `transport_summary`: per direction `cheapest`, `fastest` and up to 5 `ranked` options (copied unchanged), plus `recommendation` and `total_cheapest_eur`
- [x] `stay_comparer` → `stay_summary`: `by_area` (best Airbnb and best hotel per neighbourhood, min price per night), `cheapest`, `best_value`, `top_rated` (ratings normalised to /5), `recommendation`
- [x] `transport_team` = Sequential[Parallel[flight, ground], transport_comparer]
- [x] `stay_team` = Sequential[Parallel[airbnb, hotel], stay_comparer]
- [x] `research_team` = Parallel[transport_team, stay_team, culture_agent, food_agent]

**Done when:** running `research_team` on a pre-filled brief fills all eight research keys, and the trace shows the branches running in parallel.

**Status: done (2026-11-17).** `scratch/dev_agent.py research_team` (Lisbon) fills all 8 keys with valid, grounded output in 136 s; the six searchers all start within 4–6 s of each other (timeline printed by the harness). On the Tallinn brief, `transport_team` picks the ferry as cheapest (Tallink €34 out, Viking Line €60 back, web estimates) and the Finnair flight as fastest (30 min, €163 live). 132 offline tests pass.
- Comparers have no tools and read only their own team's searchers (`{flight_options?}`; `?` = empty if missing), so parallel branches never read each other.
- The slowest branch is the culture agent (~130 s). The comparers take 30–70 s each because they copy whole option objects; if Phase 7/9 needs speed, let them reference options by index or merge them into the searchers (PROJECT.md design note).
- ADK 2.x deprecates `SequentialAgent`/`ParallelAgent` in favour of `Workflow`, which cannot yet be an LlmAgent sub-agent; we keep them (Decisions log).

## Phase 7 — End-to-end pipeline without the loop  *(spec step 7)*
*Later: the planner became the drafting step of `itinerary_writer` (Phase 13), and the guide writer became the concierge's second sub-agent, run after the user's approval (2026-11-19).*

Files: `travel_planner/agents/{concierge,planner,guide_writer,pipeline,grounding,itinerary_tidy}.py`, `travel_planner/agent.py`

- [x] `concierge` (root): asks for missing fields, geocodes origin and destination, confirms with the user, calls `save_trip_brief`, transfers to `planning_pipeline` (or uses the Phase 0 fallback)
- [x] `itinerary_planner` → `itinerary`: uses `get_forecast` and `cluster_by_distance`; puts nearby places on the same day and indoor sights on rainy days; supports 3, 5 or 7 days
- [x] `guide_writer` → `final_guide`: transport, stay comparison, daily plan with history snippets and food stops, cost table, links and price-source markers; calls `save_guide`
- [x] `planning_pipeline` = Sequential[research_team, itinerary_planner, guide_writer]

**Done when:** the demo request in `adk web` produces `output/lisbon-<dates>.md` and `.html`.

**Status: done.** `scratch/dev_pipeline.py full` plays the demo chat against the real root agent. It sends four user turns: request, dates and origin, "yes", and a follow-up question. It passes all checks in 316 s (about 3 min of research, then planner and writer) and writes `output/lisbon-2027-05-10-to-2027-05-14.md` and `.html`. `adk web` lists and loads `travel_planner`. `scratch/dev_pipeline.py tail` runs only the planner and writer on saved research, for quick prompt work (~100 s).

- **Concierge:**
  - Its instruction is built per turn, with today's date (to resolve "10–14 May") and the finished guide (for follow-up questions).
  - `hide_pipeline_events` removes the pipeline's tool traffic from its prompt.
  - Confirmation is enforced in code: the first `save_trip_brief` call only answers `needs_confirmation`. The same details save only in a later turn, after the user has replied. In the first full run the model had saved and transferred without asking.
- **Planner:** calls `get_forecast` (now with weekdays, for opening hours), `cluster_by_distance` (sights plus `food_places`, giving `food_nearby` per day) and `calculate_trip_cost`.
- **Planner tools changed:**
  - `cluster_by_distance` is now agglomerative. k-means with farthest-point seeds put Belém Tower and Jerónimos, 1 km apart, on different days.
  - `calculate_trip_cost` fills food and local transport with labelled tier assumptions (low/mid/high: €30/50/90 food, €5/8/15 transport per person per day) unless a sourced figure is given.
- **Code fixes after the planner** (after-agent callbacks, so they don't depend on the model):
  - `grounding.ground_itinerary` restores mangled links (http→https, added `www.`, trailing slash) to the researched spelling and removes links that no tool returned.
  - `itinerary_tidy` rebuilds the arrival and departure items from the chosen transport. The model once used the cheapest flight's times while SAS was chosen.
  - It also drops items before arrival or after departure, sorts items by time, and adds a display-ready `ticket` text. The writer had turned null (unknown) into "Free entry".
- **Writer:** `save_guide` stores the guide in `state["final_guide"]` and the file paths in `guide_paths`.
  - A before-tool callback grounds every link in the guide, including repairing `[x]('url')` targets.
  - If the model replies with the guide instead of calling `save_guide` (it did in the last run), an after-agent callback grounds and saves the reply.
- **Weak spots for Phase 8/9:**
  - Some days are thin (an empty arrival evening, a free morning) and some meal picks are far from the day's area. The critic and reviser should catch this.
  - The planner may call `calculate_trip_cost` several times.
  - The concierge sees one other agent's final reply because of `include_contents="none"` slicing; harmless.

## Phase 8 — Review loop  *(spec step 8)*
*Replaced in Phase 13: the loop is now `itinerary_writer` → `plan_critic` (renamed from `budget_critic` on 2026-11-19), at most 4 rounds, ended by the critic's approval; `exit_loop` is gone.*

Files: `travel_planner/agents/{budget_critic,itinerary_reviser,review_checks,retry}.py`; update `pipeline.py`, `itinerary_tidy.py`

- [x] `budget_critic` → `critique`: calls `calculate_trip_cost`, flags over-budget totals, packed days, long walks and **ungrounded places or prices**. Ends with the literal verdict `APPROVED` or `REVISE`.
- [x] `itinerary_reviser` → `itinerary`: if the critique says `APPROVED`, calls `exit_loop`; otherwise rewrites the plan
- [x] `review_loop` = Loop[budget_critic, itinerary_reviser], `max_iterations=3`, inserted between the planner and the writer
- [x] Test that a deliberately over-budget brief triggers at least one revision, and that the loop never runs more than 3 rounds

**Done when:** the trace shows critique → revise → approve, and the guide reflects the revised plan.

**Status: done.**
- **Offline tests:** `tests/test_review.py`, 18 tests. Two run the real loop on a scripted model:
  - an over-budget plan (critic "approves", code forces REVISE) is revised, then approved via `exit_loop`;
  - a reviser that never fixes anything stops after exactly 3 rounds.
- **Live, saved research, tighter budget** (`scratch/dev_pipeline.py tail --budget 1300`): REVISE, then APPROVED.
  - The cheaper hostel and return flight and dropping a paid sight cut the total from €1,488 to €1,323.
  - The guide's cost table says "over by €23", with no claims beyond the plan's figures.
- **Live, full demo chat** (`full`): PASS in 339 s, REVISE → REVISE → APPROVED with the model calling `exit_loop`.
  - Round 1 replaced a flight arriving a day late and a lunch before opening time.
  - Round 2 removed a museum booked on its closed day and filled empty afternoons.

- **`review_checks.check_itinerary`:** a code check, used both as the critic's tool and by the verdict guard.
  - **must_fix:** over budget while a cheaper option exists; closed day or outside opening hours (parser for the OSM and English hour formats in the research); a place or ticket not in the research; transport or stay not in the summaries; a sight planned twice; wrong dates; a flight that loses a trip day while a same-day option exists.
  - **should_fix:** thin days or empty gaps, missing meals, packed days, long walks, far meals, repeated restaurants.
  - Thin days and far meals list unused researched places nearby as alternatives.
- **Critic:** `enforce_verdict` has the last word.
  - Must-fix problems always mean REVISE; missed ones are appended to the critique.
  - With only should-fix problems, REVISE stands only if a researched fix exists and the last round made progress, and never in round 3. In the first live run the reviser added, removed and re-added the same museum until the round limit.
- **Reviser guards:**
  - `exit_loop` is refused while the verdict is REVISE.
  - An approved plan cannot change, and a missing `exit_loop` call is replaced by an escalation.
  - A broken reply restores the previous plan.
  - Links, tickets and travel times are grounded again after each revision.
  - `keep_best_plan` undoes a last-round revision that scores worse, since nothing reviews it. A live last round had added three places that were not in the research.
- **`itinerary_tidy`** recomputes `cost` and `walk_km` from the plan and resets ticket prices to the research values.
  - The planner had counted tickets for one traveller.
  - A reviser had set real ticket prices to €0 to fit the budget.
- **`retry.py`:** a malformed tool call gets up to 2 retries (planner, critic, reviser, writer, research agents). The model once wrote invalid JSON arguments for `calculate_trip_cost`; ADK dropped the call and the planner ended without a plan.
- **Weak spots for Phase 9:**
  - The loop adds 1.5–2 min.
  - A repeated restaurant can survive an approval in round 3 (should_fix only).
  - The critic sometimes suggests levers that are not real (e.g. a lower food allowance). Code ignores them, but they cost a round.

## Phase 9 — Hardening  *(spec step 9)*
- [x] Run 4 different trips:
  - Lisbon, 5 days, mid budget (the demo)
  - Tallinn from Helsinki, 3 days, low budget (ferry, which exercises the ground transport path)
  - Rome, 7 days, high budget
  - Kraków from Tampere, 3 days
- [x] Fix failures: malformed tool calls, empty results, missing state keys, slow runs (merge comparers into searchers if needed)
- [x] Check the guide: no place or price without a source, and `web_estimate` prices clearly marked
- [x] Record the demo: run Lisbon live with the cache dir set to `cache/demo/`, commit it, then confirm that `OFFLINE=1 adk web` replays the whole demo
  - [x] LLM responses are cached too in demo mode (`DEMO=1`), and "today" is pinned, so the replay needs no network and no LLM key

**Done when:** all 4 trips finish without errors and the offline demo replay works.

**Status: done.** `scratch/dev_pipeline.py full --trip {lisbon,tallinn,rome,krakow}` plays a scripted chat for each trip.
All four pass every check: valid itinerary, right number of days, every link grounded, guide saved, review loop
finished, no must-fix problems. Each takes 5–7 min live.

| Trip | Result |
|---|---|
| Lisbon (demo) | Recorded and replayed. REVISE → APPROVED (the reviser fixed a late flight and opening hours) |
| Tallinn, low budget | Tallink out, Viking Line back (typical timetable, web-estimate fares), €368 of €450 |
| Rome, 7 days, high | Finnair direct, Airbnb, 2 review rounds; days are thin (the research finds ~15 sights for 7 days) |
| Kraków from Tampere | Finnair (live prices), hostel, approved in round 2 with no remaining issues |

- **Demo mode:**
  - `DEMO=1` replays the recorded Lisbon demo from `cache/demo/` (105 files, 2.6 MB, no secrets). Tool results
    and LLM answers come from `llm_cache.py`, and "today" is pinned to the recording day.
  - Replaying the four demo lines takes about 2 s, works with the LLM endpoint unreachable, and gives a guide
    identical to the recording. Checked through the harness and through `adk api_server` (the API `adk web` uses).
  - `DEMO=1 DEMO_RECORD=1` re-records. **Any prompt change makes the recording miss: re-record after prompt edits.**
    `scratch/prune_demo_cache.py` removes entries the replay does not use.
- **Fixes from the trips** (each with a regression test):
  - **Guide not saved:** the writer printed its `save_guide` call as JSON text (Tallinn, Rome). The safety net
    now saves `markdown_text` from such a reply.
  - **Planning restarted:** a follow-up question made the concierge restart the pipeline, and the research agents
    overwrote the research with empty results (Rome). Now a saved brief starts the pipeline in code (the model had
    also once said "planning starts" without transferring), and `transfer_to_agent` is refused otherwise.
  - **Geocoding:** Nominatim answered HTTP 429 during parallel runs and the concierge used coordinates from
    memory. Open-Meteo geocoding is now the fallback.
  - **No ferries:** Transitous had no ferry timetables for May 2027. For trips more than 60 days away the tool
    also queries the same weekday about two weeks ahead and adds those connections, labelled "TYPICAL TIMETABLE".
  - **Chosen options:** tidy restores the chosen transport and stay from the summaries (the model mistyped a
    Kiwi link, leaving the return flight without a URL).
  - **Smaller fixes:**
    - doubled schemes (`https://https://`) are repaired;
    - "(web estimate)" is spelled out in guides;
    - a repeated restaurant is must-fix while unused food places exist;
    - the LLM cache writes each answer before ADK may stop reading (a transfer ended the first recording's
      concierge turn early).
- **Weak spots for 9b/10:**
  - Runs take 5–7 min live, mostly research (the comparers wait for the slowest searcher).
  - Long trips get thin days.
  - Nominatim often rate-limits our IP (the fallback covers it).

## Phase 9b — Web UI with live agent animation
Goal: anyone can use the planner from a browser and *see* how it works: which agent is running, which tools it
calls with which arguments, what comes back, how state flows between agents, and how the review loop decides.

Files: `travel-planner-ui/` (Vite + React + TypeScript), `scripts/export_agent_graph.py`, `scripts/record_ui_replay.py`,
`travel_planner/llm_cache.py` (`DEMO_PACE`)

- [x] **Backend:** ADK's built-in API server (`adk api_server .`) gives sessions, `/run_sse` event streaming and
  session state. No own backend is needed: the Vite dev server forwards `/adk/*` to it and drops the browser's
  `Origin` header (the API server answers 403 to origins it was not told about)
- [x] **Chat panel:** talk to the concierge, with the confirmation step and the demo's next message as a one-click
  suggestion (works with `DEMO=1`, no network)
- [x] **Agent graph:** the real agent tree, drawn the way it runs:
  - concierge → planning_pipeline → research_team (4 parallel branches) → planner → review_loop
    (critic ⇄ reviser, with a round counter) → guide_writer (since Phase 13: research_team → review_loop
    with itinerary_writer ⇄ plan_critic; the graph is exported from the agent tree, so it follows);
  - the active agent is highlighted;
  - tool calls fly out of an agent as chips (spinner, then ok or error);
  - state keys (`flight_options`, `itinerary`, …) light up as agents write them;
  - transfers, parallel branches and loop rounds are animated
- [x] **Inspector:** click any agent, tool call or event to see its arguments, the result JSON, state changes,
  timing, and the agent's instruction summary and tools
- [x] **Timeline:** events in order, with durations per agent (a small Gantt view shows the parallel research)
- [x] **Results:** the rendered guide (Markdown with links and price markers), cost table, review rounds
  (critique, verdict, changes), and download of `.md` and `.html`
- [x] **Replay mode:** save a run's event log as JSON and play it back with play, pause and speed controls,
  so the animation can be shown without waiting for, or calling, the LLM
- [x] **Tests:** unit tests (Vitest) for the event → graph-state reducer; a scripted check in Chrome that the
  demo runs end to end in the UI

**Done when:** with `DEMO=1`, a user can plan the Lisbon demo in the browser, watch the agents and tool calls
animate, open any tool call's details, and read and download the guide.

**Status: done.** Checked in Chrome against `DEMO=1 DEMO_PACE=0.2 adk api_server`:
- all four demo turns ran;
- the pipeline animated for 2 min 24 s, with all six research agents starting together and two review rounds;
- the guide opened by itself;
- the follow-up question was answered from the guide.

The Review and Details tabs, the Gantt chart and replay mode (4×, seek, play again) all worked. The download
buttons were not clicked in the browser check, to avoid writing files to the Downloads folder; the files are
built from the same Markdown the Guide tab shows.

- **Map from code:**
  - The map is computed from `src/generated/agent-graph.json`, exported from the real agent tree, so it cannot
    drift from the Python code.
  - Layout rules: sequential = one line, parallel = forking lines, loop = return track.
  - Each research branch has its own line colour.
- **Event model** (`src/lib/run.ts`):
  - ADK sends an event only after a model answer, so start times come from the tree: a finished step starts
    the next, a parallel agent starts all branches, and a loop restarts until escalation or the round limit.
  - An escalation from an after-agent callback (the code guard) rolls back a round that was started but sent
    no event.
  - Tested on the recorded demo: 34 tool calls paired, research starts at the hand-over, the planner starts
    when both comparers finish, two loop rounds.
- **Replays:**
  - `public/replays/lisbon-demo.json` was recorded through `/run_sse` from a paced demo server, with the
    original timestamps.
  - "Save this run" writes the same format from a live session.
- **Demo pacing:** `DEMO_PACE` makes a replayed LLM answer wait `pace` × an estimated real latency from its
  recorded token counts, so the demo looks like a live run. 0, the default, keeps tests and the harness
  instant.
- **Design:**
  - A transit-map look: cool white paper, navy ink, one colour per line.
  - Overpass, a typeface modelled on highway signage, is bundled through `@fontsource`, so the offline demo
    needs no CDN.
  - The only automatic motion is the map reacting to real events.
  - Reduced motion is respected and keyboard focus is visible.

## Phase 10 — Report and demo  *(spec step 10)*
- [x] `README.md`: what it does, setup (Python, Node, `.env`, sign-ups), how to run (`adk web`, the web UI, offline demo mode), tests
- [x] Architecture diagram (Mermaid in the README): agent tree, state keys, tools per agent
- [x] Requirements checklist mapped to the code (PROJECT.md §7)
- [x] Demo video or live-run script following the PROJECT.md demo scenario
- [x] Delete `scratch/` and do a final `pytest` run

**Done when:** a fresh clone, following the README, runs the offline demo without errors.

**Status: done.**

- **README:** a quick start for the offline demo (no keys), the web UI, full live setup with the sign-up
  table, a Mermaid architecture diagram, the state-key table, the code guards, the tools and data sources, the
  requirements checklist mapped to files and tests, the project layout, limitations and attribution.
  Screenshots are in `docs/images/`.
- **Demo script:** `docs/DEMO.md` is an 8-minute live-run script that follows the PROJECT.md scenario on the
  recorded run: what to click, what to point out, fallbacks, and expected questions. There is no video.
- **Scripts:** the dev harness from `scratch/` became `scripts/run_trip.py`, which plays a scripted trip, live or
  offline with `--demo`, and runs the quality checks. Alongside it are `scripts/prune_demo_cache.py` and
  `scripts/check_demo_api.py`. Earlier phases mention `scratch/dev_pipeline.py`; that is now
  `scripts/run_trip.py`. `scratch/` is deleted.
- **Fresh-clone check:** the files git would include were copied into an empty folder, with no `.env` and no
  shell variables. Following the README there:
  - `pip install -r requirements.txt`, then `pytest`: 185 passed;
  - `scripts/run_trip.py --demo`: PASS (34 tool calls, REVISE → APPROVED, guide saved, follow-up answered);
  - `DEMO=1 adk api_server`, played over HTTP: PASS with 0 cache misses;
  - the UI: `npm ci`, `npm test` (8 passed) and `npm run build`.
- **Fixed on the way:**
  - Tools refused to run without API keys even offline. Now a missing key is allowed in offline mode, where
    keys are never sent and never part of a cache key.
  - `.env.example` named a different model id from the one the demo was recorded with. Demo mode now pins the
    recorded model id.
  - The LLM cache key contained the project's absolute path, from `save_guide`'s result and the concierge's
    view of the guide. A clone in another folder missed the last two answers. The path is now normalised to
    `<repo>`, and the 2 affected entries were re-keyed. The UI replay file no longer contains the local path.
  - Replay seek-to-end and JSON answers in the activity list (web UI).

## Phase 10b — Running it on someone else's computer
Goal: a lecturer can run the planner on their own PC and ask for a trip of their own, not only watch the demo.

- [x] One command for planner and UI: `scripts/serve.py` starts ADK's API server under `/adk` and the built UI at
  `/` on one port. It builds the UI on first start (`npm ci`, `npm run build`); `--demo` replays the recording
- [x] Setup check: `scripts/check_setup.py` checks Python and the packages, sends one tiny LLM request, checks
  every key and keyless service, and says what each missing piece costs. Exit code 1 if no LLM works
- [x] Another LLM when Lehmus is out of reach (no VPN): `LLM_MODEL`, `LLM_API_BASE`, `LLM_API_KEY` (any LiteLLM
  model). Untested: the prompts were tuned on Qwen3.8-27B
- [x] README "Plan your own trip (live)": install, `.env` (required, recommended and optional keys, with what is
  lost without each), the setup check, starting, asking, how it behaves, troubleshooting

**Done when:** on a fresh clone, the setup check, `serve.py` and a live trip that was never scripted work.

**Status: done.**
- **Barcelona, live through `serve.py`:** a request never seen before, sent over `/run_sse` like the UI:
  - the concierge confirmed, then all agents ran;
  - approved in round 1, guide saved, follow-up answered from the guide;
  - 394 s.
- **Kraków, live with no data-source keys** (only the LLM and `CONTACT_EMAIL`):
  - each keyed tool failed with a clear "not set" error and the agents used their fallbacks;
  - stays came from the keyless Airbnb MCP, and the guide said no hotel results were found;
  - every check passed in 344 s.
- **Fresh copy:**
  - without `.env`, the setup check names the missing LLM key and exits 1;
  - `serve.py --demo` built the UI, served it, and the demo passed over HTTP.
- **Found on the way:** without `CONTACT_EMAIL`, Wikivoyage answers HTTP 403 (Wikimedia blocks clients without a
  contact address). It is marked "required in practice" in `.env.example` and the README, and the setup check
  explains a 403.
- **Tests:** `tests/test_serve.py` covers the `/adk` routing, lifespan forwarding and the LLM settings (193 offline
  tests in total).

## Phase 11 — Edge-case review and fixes  *(2026-11-18)*
Goal: find the cases the four test trips never hit, fix them in code, and confirm the fixes with live runs.

- [x] Review the code for edge cases. Each suspected bug was reproduced by calling the project's own functions
  offline before it counted as a finding
- [x] Compare the system with the constraints of the TravelPlanner benchmark (Hugging Face `osunlp/TravelPlanner`).
  Covered: no invented places, no repeated places, meals, day count, budget. Missing: hard constraints such as
  "no flights", children, pets, diet and room type
- [x] Fix every finding with a failing test first (`tests/test_edge_cases.py`), keeping the demo's prompts unchanged
- [x] Live runs to find what offline tests cannot: concierge edge cases, Tallinn (no flights, vegetarian, 1–3 Dec),
  Kraków (five adults, prices in złoty)
- [x] Fix the live findings, then run Tallinn and Kraków again to confirm
- [x] Re-record the changed part of the demo, prune the demo cache, regenerate the UI replay

**Done when:** every finding has a regression test, the demo replays offline, and a second live run shows the fixes.

**Status: done.** 357 offline tests and 8 UI tests pass; the demo replays offline with every check passing.

- **Opening hours** (`review_checks.parse_hours`):
  - "Tuesday to Sunday", "except Monday", 12-hour times ("9:30 AM–6:00 PM") and month ranges in brackets
    are now understood;
  - "closed" and "Temporarily closed" (both in the Lisbon research) count as closed;
  - the word "we" is no longer read as Wednesday;
  - as in OSM, a later rule overrides an earlier one.
- **Review checks** (`review_checks.check_plan`):
  - a budget that cannot be met is a should-fix; before, the loop stripped every paid sight;
  - a whole empty afternoon with researched sights nearby is a must-fix (2.5 h or more of idle time between
    12:00 and 18:00, counted from the end of the previous activity);
  - new should-fixes: a stay far from the sights while a central one costs a little more, and a placeholder meal
    next to an unused restaurant;
  - research JSON with trailing commas is repaired, and research that cannot be read no longer marks every place
    as invented;
  - an excluded transport mode is a must-fix and is never offered as a cheaper option.
- **Brief and concierge:**
  - the brief is validated before the user confirms it;
  - confirmation compares the whole brief (coordinates within 5 km, country, interests), so a
    Paris, France → Paris, Texas swap asks again;
  - refused: a start date in the past, more than 21 days, several cities;
  - the geocoder warns when a place is a region (Tuscany);
  - new brief fields `avoid_modes` and `requirements`. They reach every agent through `{trip_requirements?}`,
    and a searcher whose modes are all excluded does not run;
  - follow-up answers: a date next to "Day N", "Outbound" or "Return" is corrected to the trip's date.
- **Grounding:**
  - research outputs are checked against the raw tool results in the session;
  - links with parentheses are kept, invented bare URLs removed, link paths compared case-sensitively,
    `httpshttps://` repaired.
- **Guide** (`guide_writer.finalise_guide`, before saving):
  - an **Important** box when the travel times cost most of the first or last day, naming the cheapest option that
    keeps the day (a warning, not an error);
  - the cost table is rebuilt from the plan when the guide's figures differ;
  - "Still to check" lists open must-fix problems and anything the guide changed from the checked plan.
- **Prices:**
  - the adult price of a price list becomes the ticket ("€6 (adults), €3 …", "Adult 10 zł …");
  - prices in other currencies are converted with ECB rates (`tools/currency.py`);
  - tickets and hours the culture and food agents left out are filled from their tool results (`agents/enrich.py`).
- **Tools:**
  - Kiwi searches are always one-way, so a round-trip price is not counted as one leg;
  - the forecast is used up to 14 days ahead, and a day without data is "unknown";
  - Transitous answers expire after 7 days, empty ones after 1 day;
  - the typical-weather window always matches the trip (29 February);
  - transit endpoints far from both trip places are snapped to the brief;
  - `wiki_summary` accepts only a language code; Wikivoyage titles are URL-decoded;
  - group hotel searches use several rooms;
  - Google Flights durations include layovers.
- **Pipeline:**
  - a new plan in the same chat starts without the previous plan's research and guide;
  - retries are counted per review round, and the concierge gets them too;
  - tool names with `_` for `-` still run (`search_flight`);
  - tool budgets are enforced in code (`agents/limits.py`);
  - the saved HTML guide has no raw HTML or script links.
- **Live runs:**
  - The first Tallinn run showed the critic rightly asking for a central hostel, the code overriding it to
    APPROVED, and the guide writer then swapping the hostel and adding a dinner in the guide only, so the plan the
    code checked was not the plan the user read. The second run chose the central hostel through the review loop,
    and the guide matched the plan.
  - Kraków: the second run's guide had the early-return warning ("… Finnair at 18:55 costs €225 more for the
    group …"), converted złoty tickets, and no empty afternoon.
  - Concierge-only runs: a region, two cities, a past date and a 30-day trip were all handled by asking the user.
- **Demo:**
  - The ticket fix changed the culture agent's input, so the demo was re-recorded from the culture agent on.
    Every tool result was reused whatever its age, and Nominatim was kept failing as in the recording (it fell back
    to Open-Meteo); otherwise new coordinates force a full re-record.
  - Flights, stays and food are unchanged. 22 superseded cache files were pruned.
  - The demo now shows the Important box and real ticket prices, and still goes REVISE → APPROVED in 38 tool calls.
  - `docs/DEMO.md`, the README and the UI replay are updated to match.
- **Still open:**
  - follow-up answers are free LLM text (only their dates are checked);
  - the planner may leave out a top sight (the Belém Tower is not in the new demo plan);
  - many Kraków sights have no ticket price in any source.

## Phase 12 — Fixes from the live stress test  *(2026-11-19/20)*
Goal: fix every finding of `reports/stress-test-2026-11-19/REPORT.md` (33 live conversations).

- [x] Robustness: agent JSON is repaired (`json-repair`) and rewritten clean; an unreadable transport summary no
  longer silently skips the transport checks (it falls back to the searchers' options). Regression tests replay the
  final states of 16 stress runs (`tests/fixtures/stress/`, `tests/test_stress_fixtures.py`)
- [x] Feasibility checks: arrival airport far from the destination (`far_airport`, airports from `airportsdata`),
  no time to reach the airport/station (`no_time_to_leave`), a return after the trip (`night_without_stay`), stay
  nights from the actual travel times, an empty full day (`empty_day`; a day trip out of town fills a day), filler
  items removed by tidy, rushed visits, fuzzy names (typos, "St." = "Saint"), and ungrounded places dropped after
  the last review round
- [x] Stay tier: Google Hotels filters by tier in code (class 3-5 and no hostels for mid, 4-5★ for high), rooms
  for groups, `stay_tier` check; hostel prices get a dorm-bed note (Google's price for 2 guests covers both beds)
- [x] Transport: `leg_cost` = price + (travel time + lost trip time) x value per hour by tier; the comparer gets a
  code-picked "recommended" option; `poor_transport_choice` and `unsuitable_transport` (long or overnight bus for
  wheelchair users or children); unknown fares are listed as not included, never as €0; groups over 9 are searched
  for one passenger and priced x N
- [x] Research and guide: research and plan size scale with the trip length (day trips from Wikivoyage "Go next"
  over a week), `interest_missing`, `food_tier` and splurge meal costs, polar night / short days, events on the
  dates, "not verified" lines for accessibility, children, diet and pets, travel-advice line, `[source](null)` links
- [x] Concierge: 1-day trips, reply in the user's language, off-topic answer, the summary is the confirmation
  question, days and nights computed in code, a too-small budget and big groups flagged before planning, card
  numbers removed before the model sees them, Tokyo/Singapore/Monaco geocoded as cities and small-place matches
  confirmed, re-plans keep the previous transport and stay when the change does not concern them
- [x] Guide writer: one chat message built in code (file names, transport, stay, total), no local paths
- [x] Demo re-recorded (still REVISE -> APPROVED, 55 tool calls, UI replay and `run.test.ts` updated); 19 stress
  scenarios re-run live (`reports/stress-test-2026-11-19/AFTER.md`, `runs-after/`). The second run found 11 more
  problems (arrival day counted as full, comma-separated opening hours, the recommendation and the Important box
  picking off-day options, "cheaper hotel" giving a dearer one, the card warning, the language rule); all fixed
- [x] (2026-11-24) Web fares priced in code: a live Tallinn-Riga run for two stored the €24 per-person bus fare as
  the total. The ground searcher now copies `fare_per_person_eur` (its own output shape) and `price_web_fares`
  sets `price_eur` = fare x travellers (`tests/test_web_fares.py`). Demo re-recorded (52 tool calls, both review
  loops approved in round 2), UI replay, `run.test.ts` and `docs/DEMO.md` updated

## Phase 13 — Fewer agents  *(2026-11-25)*
Goal: drop agents whose work is code, or that duplicate another agent (14 LLM agents -> 10, plus the culture
researcher used as a tool; 7 workflow agents -> 5).

- [x] Comparers replaced by code (`agents/summaries.py`). The two comparer agents called no tools and only
  sorted and copied options; code already overrode their main pick (`recommended`) and the review measured the
  plan against the code's choice. `transport_team` and `stay_team` are now plain parallel teams whose after-agent
  callbacks write `transport_summary` and `stay_summary`: cheapest, fastest and ranked by `leg_cost`; best value
  = cheapest stay rated 4/5 or better that is not a hostel; liteAPI ratings halved to the 0-5 scale. No option is
  dropped any more (the comparer had left unpriced ferries out of the Åland run)
- [x] Planner and reviser merged into `itinerary_writer` (`agents/itinerary_writer.py`). Both had the same inputs,
  rules, output shape and output key. The writer drafts when no plan has been reviewed yet and revises after a
  critique; the task picks the instruction and the tools (`WriterTools`: forecast, clustering and cost for a
  draft, `extra_sights_researcher` for a revision; with all four, a draft researched more sights in the first
  recording attempt)
- [x] Loop order is now writer -> critic (`agents/review_loop.py`), so every plan is reviewed, the last one too.
  The critic's code-enforced APPROVED verdict ends the loop (`escalate`), which removed `exit_loop`, its gate and
  the "forced by code" exit. The critic scores each round's plan (`remember_best_plan`); without approval the loop
  ends with the best reviewed plan, then drops unfixed ungrounded places and items too late to leave. Max 4
  rounds: the draft and up to three revisions, all reviewed (at most 8 LLM calls; before: 7, with the last of
  three revisions never reviewed). With 3 rounds only two revisions were left, and the first re-recording ended
  with a closed-at-lunch restaurant that round 3 found but nothing could fix any more
- [x] Tests, `scripts/evaluate.py`, the UI agent graph and review panel updated; demo re-recorded

---

## Decisions log
Record choices made during the build (model switch, transfer vs AgentTool, hotel price source, …).

| Date | Decision | Why |
| --- | --- | --- |
| 2026-12-03 | LLM is **Qwen3.8-27B** on Lehmus AI (model id `Qwen3.8-27B`); the course's earlier Lehmus model is being retired | Required by the lecturer. Native `tool_calls` work through LiteLLM. Other models on the same key: Gemma4 26B MoE (`wnofibsjlomanbprgbdp`, ~3× faster, passed all spikes), Gemma4 31B, Qwen3.6-35B-A3B. The demo's recorded LLM answers (`cache/demo/llm`) were deleted; the demo is re-recorded with Qwen |
| 2026-11-17 | Env vars are `LEHMUS_API_BASE/KEY/MODEL_ID` instead of the spec's `UNI_*` | Matches the provider's name; `config.py` reads them |
| 2026-11-17 | Concierge → pipeline uses plain `transfer_to_agent` with the `SequentialAgent` as a sub-agent | Works in ADK 2.14.1; no `AgentTool` fallback needed |
| 2026-11-17 | Use ADK's built-in `google.adk.tools.exit_loop` (replaced 2026-11-25: the critic's code-enforced verdict escalates) | It sets `escalate` and `skip_summarization`, so the reviser's previous `itinerary` output is kept |
| 2026-11-17 | Always use UTF-8 for text I/O (`encoding="utf-8"` on every file write; `sys.stdout.reconfigure(encoding="utf-8")` in scripts) | The LLM emits typographic Unicode (‑,  , —). Windows defaults to cp1252 and crashes on it |
| 2026-11-17 | `TripBrief` dates are `datetime.date` (ISO strings in and out); added optional `origin_lat/lon`, `destination_lat/lon`, `destination_country`; models reject unknown fields | Validates dates early (end after start); the concierge stores the geocoded coordinates once so research tools need no extra lookups; unknown fields catch model typos |
| 2026-11-17 | The cache lives in its own module (`_cache.py`), apart from `_http.py`; secrets (`apikey`, `key`, `token`, …) are left out of cache keys and files; headers are never stored | MCP and fast-flights reuse the same cache; fixtures are safe to commit and work with anyone's key |
| 2026-11-17 | No shared `httpx.AsyncClient` or `asyncio.Lock`; one client per request, and a rate limiter built on a thread lock plus `asyncio.sleep` | Both would be tied to one event loop, and pytest creates a loop per test. At our request volume, a client per request costs nothing noticeable |
| 2026-11-17 | `config.py` warns (instead of failing) when `LEHMUS_*` is missing; the cache settings are read at call time | Offline tests run on a fresh clone with no `.env`; tests can switch `OFFLINE` and `CACHE_DIR` per test |
| 2026-11-17 | Model tweaks: `Place.lat/lon` optional; `TransportOption.price_source` required only when there is a price; `details` text field on `TransportOption` and `StayOption` | Wikivoyage and web results often lack coordinates; Transitous gives schedules without prices; leg summaries, stars, board and city-tax notes need a place to go |
| 2026-11-17 | User-Agent includes `CONTACT_EMAIL` (set in `.env`) | Wikimedia answers 403 to clients without contact info; the Transitous and Nominatim policies ask for it too |
| 2026-11-17 | **Foursquare skipped** | Ratings and prices are paid "Premium" fields (the free account gets 429 "no API credits"); basic search adds little over Overpass |
| 2026-11-17 | Google Flights (fast-flights) **reports the EU cookie-consent page** and returns a search link instead of results | From EU networks Google serves a consent wall; getting around it was blocked by the permission system and is not something to automate. Kiwi MCP stays the main flight source; SerpApi (optional, free 250/month) is the real second fallback |
| 2026-11-17 | Overpass: 60 s timeout, no retry on timeout, then the maps.mail.ru mirror; results cached 30 days | overpass-api.de takes 17–35 s per query from here and answers 406 after bursts |
| 2026-11-17 | Weather beyond ~2 weeks = the same dates in an earlier year (Open-Meteo archive), labelled "typical" | The forecast API only reaches 16 days ahead; trips are usually planned months before |
| 2026-11-17 | Wikivoyage tool parses `{{see}}`/`{{eat}}` listing templates; budget tier from Budget/Mid-range/Splurge headings, else from the price (<€15 low, ≤€35 mid) | Gives structured, coordinate-tagged places with hours and prices; big cities point to district pages (`district_pages`) |
| 2026-11-17 | liteAPI rates are searched by coordinates + radius; neighbourhood from Nominatim reverse geocoding; booking link = Booking.com search for the hotel name | liteAPI has no neighbourhood field or public booking link. Sandbox prices look realistic (e.g. 3★ Rossio Plaza €109/night in May) but are flagged `liteapi (sandbox)` |
| 2026-11-17 | SerpApi tools live in `tools/serpapi.py`; flight price = total for all adults (per-person in `details`); hotel link = Booking.com search for the hotel name; `lowest_price` should be combined with `min_rating` | Checked live: 2 adults cost €357 vs €169 for 1. Google Hotels has no booking link. Sorting by price alone returns hostels and camping rated 2.5/5 |
| 2026-11-17 | **Google Hotels (SerpApi) is the hotel price source for the budget**; liteAPI gives the wider hotel list, the fallback when SerpApi fails, and a "may be cheaper" hint. liteAPI prices are shown with their excluded city tax and marked as possibly lower than public sites | Manual check: liteAPI is 3–13% below Booking.com in December and 14–29% below in May 2027; budgeting on it would understate the trip cost. One Google Hotels search per trip fits the free 250/month |
| 2026-11-17 | **Airbnb MCP runs with `--ignore-robots-txt`** (project owner's decision) | Airbnb's robots.txt disallows all search pages (`Disallow: /s/*/*`), so the server returns nothing otherwise. Low volume and cached; configurable with `AIRBNB_IGNORE_ROBOTS_TXT`. The alternative checked was Google holiday rentals via SerpApi |
| 2026-11-17 | MCP results are cached and normalised by agent callbacks; tool lists are cached by a `McpToolset` subclass that fills ADK's in-memory tool-list cache from our disk cache | Offline replay must work without reaching Kiwi or starting npx; normalising gives the comparers one schema and cuts tokens ~10×. ADK runs after-callbacks even when a before-callback answered, so the after-callback skips results already in our shape |
| 2026-11-17 | Our own descriptions for `search-flight` and `airbnb_search`; Airbnb package pinned to 0.3.0 | The server descriptions describe the raw result format and contain display instructions; a scraping server can change behaviour between versions |
| 2026-11-17 | Research agents: factories, `include_contents="none"`, temperature 0.2, JSON object output checked by `agents/output.py` (schema + URL grounding) | One agent instance per parent; no cross-talk between parallel branches; parse-and-validate makes "grounded" testable instead of eyeballed |
| 2026-11-17 | Dishes from Wikivoyage + Wikidata (`local_dishes`); sight hours/fees from OSM via QLever (`find_sight_hours`); web search stays the fallback for fares, ticket prices and ratings | Deep research found no free, card-less, ToS-clean API for ferry/rail fares (Tallink, Viking Line, VR, CP have none; Ferryhopper MCP has no Baltic results; Virail answered 2 of 9 test searches) or restaurant ratings (Google needs billing; Tripadvisor's free API closed 31 Aug 2026; Yelp and Foursquare are paid) |
| 2026-11-17 | Keep `SequentialAgent` / `ParallelAgent` (deprecated in ADK 2.x in favour of `Workflow`) | ADK: "Workflow cannot yet be used as an LlmAgent sub-agent", and the concierge transfers to the pipeline as its sub-agent. The warning is filtered in `pytest.ini` |
| 2026-11-17 | Concierge confirmation and the plan's travel times / ticket texts / links are enforced by callbacks, not only by prompts | The LLM skipped the confirmation, copied a different flight's times, turned unknown tickets into "free" and rewrote URLs despite explicit rules. Code that checks or rebuilds these is reliable and testable offline |
| 2026-11-17 | `cluster_by_distance` uses agglomerative (centroid-linkage) clustering with a size cap instead of k-means | Farthest-point seeding makes every outlying sight its own day; merging the closest groups keeps neighbours like Belém Tower and Jerónimos together and splits the dense centre instead |
| 2026-11-17 | Food and local transport costs are typical per-tier figures inside `calculate_trip_cost`, listed as assumptions | No free source gives daily food costs; keeping the numbers in one tool (not in model output) makes them consistent and visible in the guide |
| 2026-11-17 | The guide reaches the concierge through its instruction; the pipeline's events are removed from its prompt | ADK shows every agent's tool calls and results to the root agent in later turns (tens of KB); the guide text is what follow-up questions need |
| 2026-11-17 | The review loop's verdict, cost, ticket prices and stopping rule are decided in code; the critic LLM explains and proposes fixes | Live runs showed the critic approving plans with problems, asking for endless minor changes, and the reviser "saving money" by zeroing ticket prices or using a lower food allowance. Checks in code (`review_checks`) are deterministic and tested offline |
| 2026-11-17 | Malformed tool calls get a hidden retry tool via per-agent callbacks (like ADK's `ReflectAndRetryModelPlugin`) | ADK drops tool calls whose arguments are not valid JSON and ends the agent's turn; plugins attach to the runner, but callbacks work the same in `adk web` and in the dev harness |
| 2026-11-17 | Demo mode caches LLM answers (key = instruction + contents without call ids, other agents' "For context" messages and thoughts) and pins "today" | Tool caching alone cannot replay a demo: a new model answer means new tool arguments and cache misses. With both cached, the demo replays exactly in ~2 s without network or LLM key |
| 2026-11-17 | The concierge's transfer to the pipeline happens in code when `save_trip_brief` succeeds; other transfers are refused | The model once ended its turn without transferring and once restarted the pipeline on a follow-up question |
| 2026-11-17 | Far-future ground trips use a "typical timetable" from a near date, labelled in the details | Ferry timetables are published only months ahead; this mirrors the weather tool's typical-weather fallback |
| 2026-11-18 | The web UI uses ADK's own API server (`/run_sse`) through the Vite proxy instead of a custom backend | Sessions, streaming and state already exist there; the proxy removes CORS setup and the browser's Origin header |
| 2026-11-18 | The UI's map is drawn from an agent-graph JSON exported from the Python tree; start times are inferred from the tree | The picture cannot drift from the code, and agents light up when they start rather than after their first model answer |
| 2026-11-18 | Production start is one process: ADK's FastAPI app (prefix `/adk` stripped by a small ASGI wrapper) plus the built UI as static files | One command and one port for someone else's PC; same-origin requests pass ADK's origin check without configuration; ADK's own lifespan still runs |
| 2026-11-18 | The LLM can be swapped with `LLM_MODEL` / `LLM_API_KEY`; Lehmus stays the default and the demo pins its model | Lehmus needs the university VPN; LiteLLM already supports other providers, so the override is a few lines (documented as untested) |
| 2026-11-18 | Hard requirements are brief fields (`avoid_modes`, `requirements`) and reach the agents through a `{trip_requirements?}` placeholder that renders as "" for an ordinary trip | The brief had nowhere to put "no flights", children, pets or diet (TravelPlanner tests exactly these). An empty placeholder leaves every recorded demo prompt unchanged |
| 2026-11-18 | Only excluded transport modes are enforced in code; children, pets, diet and room needs are followed by the agents | Free-text needs cannot be checked reliably in code; a mode can |
| 2026-11-18 | A whole empty afternoon is a must-fix; a travel time that costs most of the first or last day is a warning in the guide, not an error | Project owner's decisions: 1–2 free hours are fine but an empty afternoon is wrong; a cheaper early flight is a fair choice if the travellers know what it costs |
| 2026-11-18 | Link grounding trusts the raw tool results in the session; a research link that differs only in spelling is not rewritten | Before, the "known links" were whatever the research agents wrote. Respelled links name the same page, and rewriting them would change the demo's recorded prompts |
| 2026-11-18 | The guide is checked against the plan before saving: the cost table is rebuilt when its figures differ, drift is listed under "Still to check" | A live guide swapped the hostel and added a dinner that the code never checked |
| 2026-11-18 | Prices in other currencies are converted with ECB reference rates (Frankfurter, free, no key, cached a week), fetched only when a foreign price appears | Kraków tickets were all unknown and costed at €0; fetching only for foreign prices keeps euro trips and the demo free of extra calls |
| 2026-11-18 | Tool budgets are enforced in code at the prompt's budget plus 2 | A looping model could use up the free SerpApi and Tavily quotas; the slack leaves room for a retried call |
| 2026-11-18 | Tests pin "today" with `TODAY=2026-11-17` (honoured by `config.today()`) | Past dates are now refused, and the 2027 trips in the fixtures would fall into the past next year |
| 2026-11-18 | Demo changes are re-recorded partly: cached tool results are reused whatever their age, Nominatim keeps failing as in the recording, and only changed LLM requests go live | A plain `DEMO_RECORD=1` run reached Nominatim, got different coordinates and re-recorded everything, giving a different demo |
| 2026-11-17 | Python 3.13 venv in `.venv/` | 3.14 is too new for some wheels; 3.13 meets the 3.11+ requirement |
| 2026-11-19 | Some prompt text and checks run only outside demo mode (`config.demo()`): the concierge's limits and day-rhythm sections, the planner's day-shape rules, and the `empty_morning`, `double_meal`, day-hours and must-fix `placeholder_meal` checks | They change the recorded prompts, and re-recording needs the university VPN. The demo replays the old behaviour until it is re-recorded |
| 2026-11-19 | The concierge says plainly what the planners cannot do (choose the destination, end the trip somewhere else, pick days within a window, split budgets) and offers the closest option | A live chat asked for "the cheapest city to fly to", and the concierge asked for a city three times without saying why |
| 2026-11-19 | Optional brief fields `day_start`, `day_end` and `pace` (relaxed / balanced / packed), never asked for; defaults 09:30, 22:00 and balanced. The guide and the last chat message say how the days run and offer to change it | Project owner's decision: people start their days at different times and like fuller or emptier days, but this should not be one more required question |
| 2026-11-19 | The pace sets the checks' limits (sights per day, longest gap, empty afternoon, time between sights); "balanced" holds the old values. A packed trip asks the culture agent for more sights through `{trip_pace_research?}` | One table drives the checks, so a brief without these fields is checked exactly as before |
| 2026-11-19 | A new brief that differs only in `day_start`, `day_end` or `pace` keeps the previous plan's research and skips the research team (not when switching to packed, after a failed plan, or for the same brief) | Changing when the days start does not change flights, stays, sights or food, and re-researching takes most of a run |
| 2026-11-19 | REVIEW.md work plan: "agents decide, code guards facts". Every choice between steps goes to an agent; code only validates objective facts, refuses unsafe actions with a reason, and logs every override | The lecturer's likely question "if code decides the verdict, what does the critic add?"; the guard code had grown larger than the agents |
| 2026-11-19 | Change router as a concierge tool, `request_replan(rerun, change_note, reason)` (agents/replan.py), not a separate router agent | The concierge already knows what the user asked for; no extra agent or LLM call. Project owner's choice |
| 2026-11-19 | No code fallback for reusing research: without `request_replan` everything is researched again; `research_reusable` (the brief diff) is removed | The agent alone decides what to reuse; a forgotten call costs time, never correctness. Project owner's choice |
| 2026-11-19 | The scope is checked against the brief of the finished plan (`planned_brief`) and used when the pipeline starts if the saved brief is the one it was checked for (not tied to one invocation) | The concierge may ask for the scope in the turn before the user confirms; checking against the brief catches a scope that no longer fits, in either order |
| 2026-11-19 | A skipped research LlmAgent returns its kept output as its content | In ADK 2.14 a before-agent callback's content is written to the agent's output_key; a status sentence would overwrite the research |
| 2026-11-19 | The user's change request reaches every planning agent through `{plan_change_note?}` (appended to prompts.REQUIREMENTS) | "A cheaper hotel" is not a brief field; the stay team, planner and critic must see it |
| 2026-11-19 | Research on demand: `extra_sights_researcher` (a second culture researcher) as an ADK AgentTool of the reviser, at most 2 calls per round, strict link grounding, new sights merged into culture_findings | Adds the agent-as-tool pattern; the reviser decides when a thin day needs more research instead of code over-researching up front |
| 2026-11-19 | `limit_tool_calls` can count only named tools (`only=`) with its own slack | The reviser's research budget must not count exit_loop, and must be exact (no slack) |
| 2026-11-19 | Human in the loop: the pipeline ends after the review with the plan in the chat (`present_plan`); the concierge reads the user's answer and calls `approve_plan` (then the guide writer runs, a second sub-agent of the concierge) or `request_replan` | The user, not the pipeline, decides when the plan is good enough; a change before the guide reuses research like any other change |
| 2026-11-19 | `guide_writer` has `disallow_transfer_to_parent/peers` | Otherwise ADK sends the next user message to the guide writer, the last agent that answered |
| 2026-11-19 | Calendar (.ics, floating local times) and GeoJSON exports as guide-writer tools reading the plan from state | Useful outputs now that the brief has day hours; reading state keeps every time and place the plan's own |
| 2026-11-19 | `scripts/evaluate.py` measures recorded runs offline (critic/code agreement, overrides, grounding, links removed, budget, tokens, seconds, reuse saved; optional LLM judge); `CRITIC_MODE=code_only` replaces the critic's LLM with the code check for an ablation | Evidence for the "fully agentic" claim and numbers for the report; A4 (moving taste checks to the critic) waits for the owner's decision on these numbers |
| 2026-11-19 | The demo was recorded again (scripts/record_demo.py) with 8 messages: approval, a follow-up question, a scoped change and a second approval. Every `config.demo()` behaviour branch is removed; demo mode now only switches caching, today's date and the model id | The demo the grader runs shows the system as it is, including the fixes for days that started with lunch. The VPN was available |
| 2026-11-19 | `budget_critic` renamed `plan_critic` | It checks hours, pacing and grounding as well as the budget; renamed together with the re-record, since the name is part of the demo keys and the UI graph |
| 2026-11-19 | The gap check's default day start is `config.DEFAULT_DAY_START` (09:30), as in the prompts | Check and prompts disagreed (09:00 vs 09:30); safe to change with the re-record |
| 2026-11-19 | The pace limits in the check stay one wider than the prompts (comment at review_checks.PACES) | The prompts aim at the target, the check flags only a clear miss |
| 2026-11-19 | The demo messages live in `travel_planner/demo_script.py`; a test keeps the UI's suggested lines equal | Four scripts and the UI listed them separately |
| 2026-11-19 | `OUTPUT_DIR` env setting; the LLM cache key maps it back to `<repo>/output` | The demo-replay test runs in a temp folder without touching output/ and still matches the recording |
| 2026-11-19 | `request_replan` never starts the plan itself: the concierge always saves the brief next; in the turn of an accepted scope, a brief that keeps the trip (pace, hours, budget, interests) needs no second confirmation | In the first re-recording the concierge confirmed "a relaxed pace" only in words, then called request_replan, which started planning at once and lost the pace |
| 2026-11-19 | The pipeline's "reviewed plan" message is kept in the concierge's prompt as its own turn (`hide_pipeline_events`) | Twice the concierge answered "looks good" with "the revised plan will be ready shortly": with its last turn being the save, it could not tell that the plan had been shown |
| 2026-11-19 | A workflow agent's own final message finishes everything below it in the UI reducer | A skipped research team posts one message; its searchers, already drawn as started, stayed "thinking" |
| 2026-11-19 | A4: day-shape findings that are a matter of taste (empty morning, two meals close together, placeholder meal, empty afternoon) move from must_fix to a "decide" list; the plan critic fixes or declines each one (DECLINED, "Day <n> <issue>: <reason>") | Project owner's decision after the evaluation: code kept the last word on taste, so "what does the critic add?" had no good answer |
| 2026-11-19 | Guards so the critic cannot make an obvious fault: a finding it leaves out, or declines with a stock phrase (under 6 words, "fine", "minor", ...), must be fixed; obvious cases stay must_fix with an "obvious" reason (a late start although that day's own planned sights open in the morning; two meals under 2 hours apart); every decline and refused decline is logged in review_log | Live runs showed the LLM approving lunch-first days without a word; making silence count as "fix it" and keeping the reorder-only case in code removes that fault while leaving real choices to the critic |
| 2026-11-19 | `before_day_start` / `after_day_end` stay must_fix (REVIEW.md listed them as taste) | They enforce hours the travellers stated, a hard requirement like "no flights", not a matter of taste |
| 2026-11-19 | Declined findings do not count in keep_best_plan's score or in the guide's "Still to check"; the code-only ablation declines nothing | The critic's decision stands everywhere; the ablation stays the strict pre-A4 baseline |
| 2026-11-19 | The UI reducer clears a loop's escalation when the loop starts again | In a session with two plans, the first loop's exit_loop stopped the second loop's rounds in the UI |
| 2026-11-19 | The export tools also keep the file text in state (`guide_exports`), and the UI's Guide tab offers the calendar and map for download; `finish_guide` writes an export the guide writer skipped (logged in `exports_by_code`) | The files were only on disk, so the UI (and a replay without a server) could not offer them; the demo's second guide writer skipped the map. They are conversions of the plan, not a choice |
| 2026-11-19 | Brief field `own_accommodation` (left out of the saved brief unless true): the stay team is skipped, every agent is told "stay": null, tidy removes a stay planned anyway, and changing it needs the stay research on a re-plan. The concierge's confirmation points to the field when a requirement says no accommodation is needed | A tester's "staying in own apartment (no accommodation needed)" went into free-text requirements: the hotel and Airbnb searchers still ran and the guide still offered a hotel. Verified live (Kraków): no stay agent ran, no stay planned or costed |
| 2026-11-19 | Briefs are compared with unset flags (False) treated as empty | The brief shown to the user lists own_accommodation false; the saved brief leaves it out. Without this every re-plan looked like an accommodation change |
| 2026-11-19 | Brief field `own_car`: the travellers drive there and back and use the car at the destination. The flight search is skipped; the ground searcher calls the routing tool only to see whether the route crosses the sea (then the car ferry is planned); tidy removes a flight, train or bus planned anyway; changing it needs the transport research on a re-plan; the concierge's confirmation points to the field | Same gap as accommodation ("I will use my car"). Project owner's choice: own car means driving there and back |
| 2026-11-19 | No fuel cost for a car trip: the cost counts nothing for the drive and no local public transport, and says fuel or charging, tolls and parking are not included; only a rough road distance and time (straight line x 1.25 at 80 km/h) are given, and only for a road-only route | Project owner: the car may be electric, so a fuel figure would be wrong |
| 2026-11-19 | Own-car guard: if the routing tool found a ferry but the ground searcher reported none, code adds the tool's ferry (car fare unknown); a car trip whose research has a ferry but whose plan has none is must-fix (`car_ferry_missing`) | A live Helsinki-Tallinn car trip "drove" 100 km across the Gulf of Finland from the distance estimate. After the fix the agent itself planned Tallink out and Viking Line back |
| 2026-11-20 | Same-day trips are allowed (end_date = start_date): no stay is searched, day 1 is arrival and departure | A stress-test user asked for a day trip; the concierge faked an overnight trip with nowhere to sleep |
| 2026-11-20 | Groups over 9 are priced as the per-person fare x N, marked as an estimate with a group-desk note | Kiwi, Google Flights and SerpApi all refuse more than 9 passengers; splitting searches doubles quota and rarely returns the same flights |
| 2026-11-20 | Transport choice by `leg_cost` (price + hours x €5/15/40 per traveller for low/mid/high), computed in code, also used by the review | Ranking by price chose a 31 h bus for a wheelchair user and early flights that lost the last day for €5 |
| 2026-11-20 | Hostel prices are not multiplied for 2+ guests | Checked in Google Hotels: the price for 2 guests is the nightly total for both beds; a note says it may be dorm beds |
| 2026-11-20 | The concierge chats in the user's language; the guide and code-built messages stay English | Smallest change that fixes the Finnish run; translating the code-built guide parts is out of scope |
| 2026-11-20 | The guide writer's own final text is held back; one message built in code is shown | Its text leaked absolute local paths and raw JSON in most stress runs |
| 2026-11-25 | Transport and stay summaries are built in code; the two comparer agents are gone | Sorting and filtering options needs no LLM; code was already overriding the comparer's pick, and code cannot alter or drop an option |
| 2026-11-25 | One `itinerary_writer` drafts and revises; the loop runs writer -> critic and ends on the critic's approval | Planner and reviser shared inputs, rules and output; the new order reviews every plan, and the loop exit no longer depends on the model calling `exit_loop` |
| 2026-12-03 | `save_trip_brief` also saves on its first call when the concierge's previous message, which the user answered, showed the destination, origin, both dates, the travellers and the budget (`_summary_shows`) | Qwen3.8-27B writes the summary itself and calls the tool only after the user's yes, so every user confirmed twice and the scripted runs went one message out of step. A detail missing from that message still asks for confirmation, so nothing unseen is saved |
| 2026-12-03 | A research agent's answer wrapped in one of its own fields is unwrapped first (`_common.unwrap_output`) | A live Qwen Riga run wrote `{"outbound": [{"outbound": [...], "return": [...]}]}`: no bus fare was priced or ranked and `fare_per_person_eur` reached the plan, which failed the schema |
| 2026-12-03 | The demo was recorded again with Qwen3.8-27B and has 7 messages ("Yes, please do that." removed) | Qwen acts on a clear change request at once (`request_replan` + save in the same turn) instead of asking first, so the old message 7 became the approval and message 8 had nothing to do |
| 2026-12-03 | A transport option without an arrival time is not usable (`review_checks.usable_options`) | A live Qwen Tokyo run (stress 05b): the ground searcher wrote a Trans-Siberian "option" with no arrival and 0 minutes that it called impractical itself; with no arrival it lost no trip time, so code recommended it over every flight and kept a must-fix on the (correct) flight for four rounds. Test: `test_an_option_without_an_arrival_time_is_never_recommended` |
