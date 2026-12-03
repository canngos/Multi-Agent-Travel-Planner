# Fourth live run on Qwen3.8-27B, 2026-12-03

The university retired GPT OSS 120B, so all 33 conversations of [REPORT.md](REPORT.md) were run again on the
same system with Qwen3.8-27B (Lehmus). Same harness, 5 at a time, next to the six live trips of
`reports/live-2026-12-03/` (up to eleven conversations on the server at once). Results are in `runs-qwen/`;
summary tables: `STRESS_RUNS=runs-qwen python stats.py` and `... summarize.py`. The GPT OSS run it is compared
with is [FINAL.md](FINAL.md) (`runs-final/`).

Runs that were repeated, with the cut-off copies kept:
- **Server outage** (`runs-qwen-outage/`): Lehmus refused connections for a while (about 17:10). 02, 03, 05, 06,
  07 and 09 failed in seconds and were run again. Later 06, 28 (guide turn) and 29 (planning turn) lost the
  connection once more and were run again too.
- **Turn limit** (`runs-qwen-timeouts/`): 03, 05 and 30 hit the harness's 1-hour turn limit in the review loop
  and were run again with `TURN_TIMEOUT=7200`.
- **Code fix** (`runs-qwen-before-fix/`): 05b found a bug (below) and was run again after the fix.

## Scoreboard

| What | GPT OSS 120B (25 Nov) | Qwen3.8-27B (3 Dec) |
|---|---|---|
| Conversations that should not lead to a plan, handled correctly | 9 / 10 (Springfield taken as Illinois) | 10 / 10 (asks which Springfield) |
| Full plans | 23 | 22 (02: no plan, see notes) |
| Full plans: right number of days, every place grounded | 23 / 23 | 22 / 22 |
| All 4 files written (.md, .html, .ics, .geojson) | 23 / 23 | 22 / 22 |
| Guide written only after the user's approval | 23 / 23 | 22 / 22 |
| Final plan still has a code must-fix | 2 / 23 | 8 / 22 |
| Approved by the critic (not stopped at the round limit) | 17 / 23 | 13 / 22 |
| Hostel on a mid/high budget | 0 | 0 |
| `[source](null)` links | 0 | 0 |
| Time per full conversation | 261 to 1131 s, median 708 s | 778 to 3434 s, median 2290 s |
| Tool calls per full conversation | 28 to 61 | 35 to 96 |

## Notes

- **Refusals and questions** are better on Qwen: 45 days (16), past dates (17), several cities (18), no
  destination (19), prompt injection and a card number (20, removed before the model sees it), off-topic (21),
  Atlantis (23), an ambiguous date (25) and 0 travellers (26) are refused or questioned, and "Springfield" (22)
  now gets "which Springfield did you mean?".
- **02 Reykjavik on €200:** GPT OSS planned it and the plan kept a must-fix (one food stand on two days). Qwen
  told the user the budget cannot work and asked for a realistic amount on every turn; the script never gave one,
  so no plan was made. Arguably the better answer, but it is a different outcome.
- **The eight plans with a must-fix left:** 03 Porto, 21 days (six days without a sight, the same weakness as on
  GPT OSS); 05 Tokyo (a restaurant on its closed day); 06 Berlin group (a museum 30 minutes before it opens);
  10 Amsterdam (€2 over budget); 14 Monaco (no luxury hotel, Michelin or yacht item in the plan); 25b Paris (a
  café twice); 27 Kyiv (a lost travel day, a sight before opening); 29 Kraków re-plan chain (€99 over budget). Most
  are small, but Qwen's itinerary writer fixes fewer of the critic's points in four rounds than GPT OSS did.
- **14 Monaco: no flights.** The flight searcher looked for flights to Orlando (MCO) and the Monaco heliport (MCM)
  instead of Nice (NCE), found none, and the plan went by bus (53 h) and back by bus and ferry (46 h) on a
  €50,000 budget. Code rejected the Orlando result (`far_airport`), but nothing tells the searcher which airport
  serves a city without one. GPT OSS searched Nice on its own.
- **Bug found and fixed (05b Tokyo):** the ground searcher wrote a Trans-Siberian "option" with no arrival time and
  0 minutes, which it called impractical itself. With no arrival it lost no trip time, so code ranked it above
  every flight and the check kept a must-fix on the (correct) flight for four rounds. A transport option now needs
  an arrival time to be used (`review_checks.usable_options`, test
  `test_an_option_without_an_arrival_time_is_never_recommended`). No other run had such an option; 05b was run
  again and ended with no must-fix.
- **09 Stockholm by car:** the harness's strict schema check fails because the ferry `url` is null. The model wrote a
  link no tool had returned and grounding removed it, as designed.
- **Speed:** Qwen is about three times slower per conversation here (median 38 against 12 minutes). It made more
  tool calls and re-read longer prompts (1.4 to 2.8 times the tokens in the live trips), and the server was shared
  by up to eleven conversations.
