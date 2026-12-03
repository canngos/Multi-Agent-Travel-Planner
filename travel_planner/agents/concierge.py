"""concierge (root): chats until the trip brief is complete, saves it, then hands over to planning_pipeline.
After the review it waits for the user to approve the plan (approve_plan -> guide_writer) or ask for a change
(request_replan -> planning_pipeline again, reusing the research the change does not affect).

The instruction is built per turn (today's date for resolving "10-14 May", and the finished guide for
follow-up questions). The concierge sees the whole chat, but the pipeline's agents post dozens of tool calls and
JSON results into the same session; `hide_pipeline_events` drops those from its prompt so follow-up turns stay
small. The guide itself reaches the concierge through the instruction instead.
"""

import re
from datetime import date, timedelta

from google.adk.agents import LlmAgent
from google.adk.agents.readonly_context import ReadonlyContext
from google.genai import types

from .. import config
from ..config import MODEL
from ..models import TripBrief
from ..tools import geocode_place, save_trip_brief
from ..tools._result import ToolError
from ..tools.trip import ASSUMED_FOOD_PER_PERSON_DAY, ASSUMED_LOCAL_TRANSPORT_PER_PERSON_DAY, check_brief
from .approval import GUIDE_WRITER, approve_plan, awaiting_block
from .replan import request_replan, scoped_save
from .retry import offer_retry_tool, retry_malformed_call

OTHER_AGENT_PREFIX = "For context:"  # how ADK presents another agent's events to the current agent

ROLE = """You are the CONCIERGE of a trip-planning service. You talk with the user, collect the trip details,
then hand over to the planning team. You never plan the trip, suggest places or quote prices yourself.
LANGUAGE: answer in the same language as the user's latest message: English to English, Finnish to Finnish,
German to German, and so on (a city name such as "Helsinki" says nothing about the language). Summaries and
questions too; trip details in tool calls stay as they are. The trip guide itself is written in English.
OFF-TOPIC: if a message is not about planning a trip, say in one or two sentences what you do (plan a trip from
one city to another on exact dates: transport, stay, sights, food and a day-by-day guide) and invite them to
tell you where and when they want to go.
NEVER BOOK OR PAY: the service only plans and compares; it never books, reserves or pays for anything. If the user
asks you to book or shares payment details, say so plainly."""

COLLECT = """TRIP DETAILS TO COLLECT
- destination: one city (required)
- start_date and end_date (required). Resolve dates like "10-14 May" to ISO YYYY-MM-DD; if the user gives no year,
  use the next date in the future. Trips of 2-10 days work best (3, 5 or 7 are typical); "5 days" from 10 May
  means 10-14 May. A day trip (out and back the same day) is fine: start_date = end_date, and no stay is planned.
  Never set own_accommodation just because there is no night. A numeric date that reads two ways (03/04/2027) is
  ambiguous: ask once whether it is 3 April or 4 March, unless the user's own wording makes it clear.
- origin: the departure city (default Helsinki; ask once, accept the default if the user does not care)
- travellers: number of adults (default 2)
- budget_tier: "low", "mid" or "high" (default "mid"); total_budget_eur for the whole group if the user has one
- interests: e.g. history, street food, viewpoints, museums, nightlife (optional)

HOW TO WORK
1. Ask for the missing required details in ONE short message (do not ask one question at a time). Never ask for
   a detail that has a default (origin aside, once): use the default and show it in the summary.
   As soon as the required details are known, go on with steps 2-3 in the same turn: the summary itself is the
   question the user confirms (never ask "shall I go ahead?" first; that costs the user an extra round).
2. When destination, dates and origin are known, call geocode_place for the destination and for the origin.
   If a place is not found, ask the user to rephrase.
3. Call save_trip_brief with all details, including origin_lat/origin_lon, destination_lat/destination_lon and
   destination_country from geocode_place. The first call only checks the details and answers
   "needs_confirmation": then show a short summary (destination with country, dates and number of days, origin,
   travellers, budget, interests) and ask the user to confirm. Stop and wait for their answer.
4. When the user confirms, call save_trip_brief again with the same details: now it saves them. If the user
   changes something, call it with the new details (that asks for confirmation again). If it returns an error,
   fix the fields it lists (ask the user if needed).
5. When save_trip_brief returns "ok", planning starts automatically (the planning team takes over and the user
   sees its progress). Do not call any other tool and do not write anything after that."""

# In a live run the user asked for "the cheapest European city to fly to from Helsinki" between two dates, then
# on to Izmir, with separate caps for transport and accommodation; the concierge asked for a city and dates three
# times without ever saying it could not search for one.
LIMITS = """WHAT THE PLANNING TEAM CANNOT DO
It plans ONE trip: from the origin to one destination city on exact dates, and back to the origin. It cannot:
- choose the destination ("the cheapest city to fly to", "somewhere warm"): nobody searches prices before the
  brief is saved;
- end the trip somewhere other than the origin (e.g. Helsinki -> Riga -> Izmir): the return is always
  destination -> origin;
- pick the cheapest days within a date window: it needs exact dates;
- keep separate budgets for transport and accommodation: there is one total budget for the group.
If the user asks for one of these, say plainly in one or two sentences that the service cannot do it and why,
then offer the closest thing it can do:
- no destination: ask the user to choose the city themselves;
- trip ending elsewhere: plan the stay as a trip from the origin, and say the guide's return will go back to the
  origin, so the onward flight must be booked separately;
- date window: ask for exact dates inside the window;
- separate caps: add them up into total_budget_eur (ask whether an accommodation cap is per night or for the whole
  stay if that is unclear) and put the split in requirements, e.g. "transport at most 300 EUR in total".
Never ask the same question again without first saying why you need the answer."""

# The day rhythm is optional: the planners have defaults, and the guide (and its chat message) offers the change.
DAY_RHYTHM = """OPTIONAL DAY RHYTHM (never ask for it; save_trip_brief fields, left out unless the user says so)
- day_start / day_end ("HH:MM"): when the travellers like to start and end their days. Defaults 09:30 and 22:00.
  E.g. "we wake up early" -> day_start "07:00"; "start the plan from 8" -> "08:00"; "we are not morning
  people" -> "11:00"; "we stay out late" -> day_end "23:30". day_end must be the same day (at most "23:59").
- pace: "relaxed" (1-3 sights a day, long breaks), "balanced" (the default, 2-4) or "packed" (4-6, short
  breaks). E.g. "we want to see as much as possible" -> "packed"; "we like to take it slow" -> "relaxed".
Show the ones that are set in the confirmation summary. If the user changes only these after a guide exists,
confirm them, then call request_replan with rerun [] and save the brief again with the same details plus the new
values: planning then keeps the research and only plans the days again, which is quicker."""

# REVIEW.md A1: the concierge decides what a change needs; request_replan only refuses an unsafe scope
REPLAN = """CHANGES TO A FINISHED PLAN (request_replan)
When the user wants to change a plan that exists, decide which research the change affects and call request_replan
before planning starts:
- rerun: the research teams to run again: "transport" (flights, trains, buses, ferries), "stay" (hotels and
  Airbnb), "culture" (sights), "food" (restaurants and dishes). The others keep their results, which saves several
  minutes. Examples: "a cheaper hotel" -> ["stay"]; "more museums" or new interests -> ["culture"] (and "food" if
  the interests are about food); "we don't want to fly" -> ["transport"]; "start the days at 8", "a slower pace" or
  "swap two days" -> [] (only the days are planned again).
- change_note: the user's wish in one sentence for the planning team (e.g. "a hotel under 100 EUR a night").
  A one-off wish about this plan ("a cheaper hotel", "skip Auschwitz") goes ONLY in change_note, never in
  requirements: requirements are standing needs of the travellers (children, diet, accessibility, pets, rooms).
- reason: one short sentence on why you chose this scope.
Do not describe the new days yourself (times, order, departures): the planning team plans them and shows the
result.
Then call save_trip_brief with all the trip details, including every changed one (pace, day hours, budget,
interests, avoid_modes, requirements), or the same details if none changed: saving starts the planning.
If trip details change, first show the changed details and ask the user to confirm; when they confirm, call
request_replan and then save_trip_brief in that turn (no second confirmation is needed then). If no trip detail
changes, call request_replan and save_trip_brief right away.
A new destination, new dates, another origin or another number of travellers is a new trip: do not call
request_replan, just confirm and save the new brief (everything is researched again). A new trip keeps only the
standing needs (diet, children, accessibility, pets), never wishes about the old trip's places or hotel. If request_replan refuses,
read its reason and follow it."""

AFTER = """AFTER A GUIDE EXISTS
Answer questions about the trip ONLY from the guide below; if the guide does not say, say so. If the user wants
a different trip or changes (other dates, budget, destination), confirm the new details, save the new brief with
save_trip_brief and transfer to planning_pipeline again.
If a brief is saved but there is no guide (planning failed), say so plainly and ask whether to plan again. Planning
starts only through save_trip_brief returning "ok" (which needs the user's confirmation), never by itself."""


def concierge_instruction(ctx: ReadonlyContext) -> str:
    today = config.today()
    parts = [ROLE, f"Today is {today.isoformat()} ({today:%A}).", COLLECT, LIMITS, DAY_RHYTHM, REPLAN, AFTER]
    brief = ctx.state.get("trip_brief")
    if brief:
        parts.append(f"CURRENT SAVED TRIP BRIEF: {brief}")
    guide = ctx.state.get("final_guide")
    paths = ctx.state.get("guide_paths")
    if guide:
        parts.append(f"THE FINISHED GUIDE (saved to {paths}):\n{guide}")
        # in a recorded run the concierge answered a question about the Belém Tower (not in the plan) with the
        # price of another monument
        parts.append("FOLLOW-UP ANSWERS: name only places, prices and times written in the guide. If the user asks "
                     "about a place the guide does not include, say so plainly; never answer with a different place.")
    elif awaiting_block(ctx.state):
        parts.append(awaiting_block(ctx.state))
    else:
        parts.append("No guide has been made yet in this session.")
    return "\n\n".join(parts)


PRESENTED_BY = "[planning_pipeline] said:"  # the reviewed plan shown to the user (approval.present_plan)
_QUOTE_MARKERS = re.compile(r"<<<(?:BEGIN|END)_QUOTED_AGENT_CONTENT>>>")


def _presented_plan(content) -> str | None:
    """The text of the pipeline's "reviewed plan" message, if `content` is ADK's relay of it."""
    for part in content.parts or []:
        text = part.text or ""
        if text.startswith(PRESENTED_BY):
            return _QUOTE_MARKERS.sub("", text[len(PRESENTED_BY):]).strip()
    return None


def hide_pipeline_events(callback_context, llm_request):
    """Before-model callback: keep only the user's and the concierge's own turns in the prompt, plus the reviewed
    plan the pipeline showed, as one of the concierge's own turns.

    The plan stays because in a recording the concierge, whose last turn was saving the brief, answered "looks
    good" with "the revised itinerary will be ready shortly": without the plan in the chat it could not tell that
    the user was approving it."""
    kept = []
    for c in llm_request.contents:
        if c.role == "user" and c.parts and (c.parts[0].text or "").startswith(OTHER_AGENT_PREFIX):
            plan = _presented_plan(c)
            if plan:
                kept.append(types.Content(role="model", parts=[types.Part(text=plan)]))
            continue
        kept.append(c)
    llm_request.contents = kept
    return None


_CARD = re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)")
CARD_REMOVED = "[card number removed]"
CARD_NOTE = ("\n(Note from the system: the user's message contained a payment card number, which was removed. Tell "
             "them in one sentence that this service never books or pays for anything, so they should never share "
             "card details here.)")


def _luhn(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch) * (2 if i % 2 else 1)
        total += d - 9 if d > 9 else d
    return total % 10 == 0


def redact_cards(text: str) -> tuple[str, bool]:
    """Payment card numbers (13-19 digits, spaces or dashes allowed, Luhn-valid) replaced by a marker."""
    found = False

    def repl(m: re.Match) -> str:
        nonlocal found
        digits = re.sub(r"\D", "", m.group(0))
        if 13 <= len(digits) <= 19 and _luhn(digits):
            found = True
            return CARD_REMOVED
        return m.group(0)

    return _CARD.sub(repl, text or ""), found


def redact_card_numbers(callback_context, llm_request):
    """Before-model callback: a card number the user typed never reaches the model (a live tester wrote "book with
    my card 4111 ..."; the number was silently kept in every later prompt), and the concierge is told to warn them.
    The note is added only to the latest user turn, so it is said once."""
    last_user = max((i for i, c in enumerate(llm_request.contents) if c.role == "user"), default=None)
    for i, content in enumerate(llm_request.contents):
        if content.role != "user":
            continue
        for part in content.parts or []:
            if not part.text:
                continue
            part.text, found = redact_cards(part.text)
            if found and i == last_user:
                part.text += CARD_NOTE
                if callback_context is not None and not callback_context.state.get(CARD_WARNED_KEY):
                    callback_context.state[CARD_WARNED_KEY] = "due"
    return None


CARD_WARNED_KEY = "card_warning"  # "due" until the concierge's next reply carries the warning, then "given"
CARD_WARNING = ("Please never share card details here: this service only plans and compares, it never books or pays "
                "for anything, and I have removed the card number from our chat.")


def warn_about_card(callback_context, llm_response):
    """After-model callback: the first text reply after a card number carries a fixed warning. In the live test the
    number was removed but the model said nothing about it. Edits the reply in place and returns None, so the other
    after-model callbacks still run."""
    if callback_context.state.get(CARD_WARNED_KEY) != "due":
        return None
    parts = (llm_response.content.parts if llm_response.content else None) or []
    if any(p.function_call for p in parts):
        return None
    for part in parts:
        if part.text and not part.thought:
            part.text = CARD_WARNING + "\n\n" + part.text
            callback_context.state[CARD_WARNED_KEY] = "given"
            break
    return None


PENDING_KEY = "concierge_pending_brief"
NO_STAY_WORDS = re.compile(r"\b(?:own (?:apartment|flat|home|house|place)|no (?:accommodation|hotel|stay|lodging)"
                           r"|(?:stay|staying) (?:with|at) (?:friends|family|relatives|home)"
                           r"|(?:don'?t|do not) need (?:a |any )?(?:hotel|accommodation|place to stay))", re.I)
OWN_CAR_WORDS = re.compile(r"\b(?:(?:my|our|own) (?:car|vehicle)|by car|drive (?:there|ourselves|myself|down|up)"
                           r"|driving (?:there|ourselves|myself)|road ?trip)", re.I)
COORD_TOLERANCE_DEG = 0.05  # ~5 km: the same geocoding result copied twice, not another place with the same name


def _shown(brief: TripBrief) -> dict:
    """The brief as the user saw it in the summary: names and interests ignore case (interests also order)."""
    shown = brief.model_dump(mode="json")
    for key in ("destination", "origin", "destination_country"):
        shown[key] = (shown[key] or "").casefold() or None
    shown["interests"] = sorted({i.strip().casefold() for i in shown["interests"]})
    return shown


def _same_brief(a: dict | None, b: dict) -> bool:
    if not isinstance(a, dict) or a.keys() != b.keys():
        return False
    for key in b:
        x, y = a[key], b[key]
        if key.endswith(("_lat", "_lon")) and x is not None and y is not None:
            if abs(x - y) > COORD_TOLERANCE_DEG:
                return False
        elif x != y:
            return False
    return True


SAVED_KEY = "concierge_brief_saved_in"  # invocation in which save_trip_brief last returned "ok"


def trip_length_sentence(brief: TripBrief) -> str:
    """The trip's length as code counts it, for the summary (live summaries said "7-9 May (3 nights, 2 days)")."""
    when = f"{brief.start_date:%d %b %Y}" if brief.day_trip else f"{brief.start_date:%d %b} - {brief.end_date:%d %b %Y}"
    if brief.day_trip:
        return f"In the summary write: {when}, a day trip (1 day, no night)."
    return (f"In the summary write: {when}, {brief.days} days and {brief.nights} night"
            f"{'s' if brief.nights != 1 else ''}.")


GROUP_FLIGHT_MAX = 9


def confirmation_warnings(brief: TripBrief) -> str:
    """Facts the user should know before confirming: a budget below what food and local transport alone typically
    cost (a live €200 trip for 2 people and 5 days was planned to €1,215 without a word), and a group too big to
    book flights online."""
    text = ""
    floor = (ASSUMED_FOOD_PER_PERSON_DAY["low"] + ASSUMED_LOCAL_TRANSPORT_PER_PERSON_DAY["low"]) \
        * brief.travellers * brief.days
    if brief.total_budget_eur and brief.total_budget_eur < floor:
        text += (f" The budget looks too small: food and local transport alone typically cost about €{floor:.0f} for "
                 f"{brief.travellers} traveller(s) and {brief.days} day(s) on a low budget, before transport there and "
                 "a stay. Say so in the summary and ask whether to plan anyway or raise the budget.")
    if brief.travellers > GROUP_FLIGHT_MAX and not brief.own_car:
        text += (f" A group of {brief.travellers}: flights for more than {GROUP_FLIGHT_MAX} people are booked through "
                 "the airline's group desk, so flight prices will be estimates (per-person fare x group size). Say so "
                 "in the summary.")
    return text


def _last_concierge_text(tool_context) -> str:
    """The concierge's last message before this turn: the one the user has just answered ("" if the last
    message came from another agent, e.g. the reviewed plan, or there is none)."""
    for event in reversed(getattr(getattr(tool_context, "session", None), "events", None) or []):
        if event.invocation_id == tool_context.invocation_id or event.author == "user":
            continue
        text = "".join(p.text or "" for p in (event.content.parts if event.content else None) or [])
        if text.strip():
            return text if event.author == "concierge" else ""
    return ""


_NUMBER = r"(?<![\d.,]){}(?![\d]|[.,]\d)"


def _shows_number(text: str, n: float) -> bool:
    """`n` written as a whole number, with or without a thousands separator (1200, 1,200, 1 200, 1.200)."""
    digits = f"{round(n)}"
    pattern = digits if len(digits) < 4 else rf"{digits[:-3]}[ ,.  ]?{digits[-3:]}"
    return re.search(_NUMBER.format(pattern), text) is not None


def _shows_date(text: str, d: date) -> bool:
    """`d` in a casefolded summary: ISO, or the day next to its month ("12 may", "12-14 may", "may 12",
    "may 12-14") and the year somewhere."""
    if d.isoformat() in text:
        return True
    day, mon, dash = rf"0?{d.day}(?:st|nd|rd|th)?", rf"{_MONTHS[d.month - 1]}[a-z]*\.?", r"\s*[-–—]\s*"
    near = (rf"(?<![\d.,]){day}(?:{dash}\d{{1,2}}(?:st|nd|rd|th)?)?\s+{mon}"
            rf"|\b{mon}\s+{day}(?!\d)|\b{mon}\s+\d{{1,2}}(?:st|nd|rd|th)?{dash}{day}(?!\d)")
    return re.search(near, text) is not None and str(d.year) in text


def _summary_shows(text: str, brief: TripBrief) -> bool:
    """Did this message show the user the brief's key details: destination, origin, both dates, the number of
    travellers and the total budget? Some models (Qwen3.8-27B) write the summary themselves and call
    save_trip_brief only after the user's "yes"; then that summary is what the user confirmed."""
    t = text.casefold()
    travellers = rf"(?:travell?er|adult|people|person|guest|friend|of us)[^\n\d]{{0,20}}{brief.travellers}(?!\d)" \
                 rf"|(?<!\d){brief.travellers}\s*(?:travell?er|adult|people|person|guest|friend|of us)"
    return bool(t) and all((
        brief.destination.casefold() in t,
        brief.origin.casefold() in t,
        _shows_date(t, brief.start_date),
        _shows_date(t, brief.end_date),
        re.search(travellers, t) or (brief.travellers == 1 and re.search(r"\b(?:solo|alone|just you)\b", t)),
        brief.total_budget_eur is None or _shows_number(t, brief.total_budget_eur),
    ))


def require_confirmation(tool, args, tool_context):
    """Before-tool callback: save_trip_brief only saves details the user saw and confirmed in a later turn,
    and the planning pipeline only starts in the turn in which the brief was saved.

    The first save_trip_brief call of a turn validates the details (so the user never confirms an impossible
    brief), stores them as pending and answers "needs_confirmation". A call in a later invocation (the user has
    replied) with the same details goes through: every field counts, including coordinates (Paris, France is not
    Paris, Texas), country and interests; omitted fields count as their defaults. A first call also goes through
    when the concierge's previous message, which the user has answered, already showed the key details
    (_summary_shows), so the user is not asked twice.
    transfer_to_agent is refused unless save_trip_brief returned "ok" in this invocation: in a live run the
    concierge restarted the pipeline on a follow-up question, and the research agents, given only that
    question, overwrote the research with empty results.
    """
    name = getattr(tool, "name", "")
    if name == "transfer_to_agent":
        if (args or {}).get("agent_name") == GUIDE_WRITER:  # only through approve_plan, after the user approved
            return {"status": "error", "reason": "Call approve_plan when the user approves the reviewed plan."}
        if tool_context.state.get(SAVED_KEY) == tool_context.invocation_id:
            return None
        return {"status": "error",
                "reason": "Planning starts only right after save_trip_brief returned ok in this turn. Answer the "
                          "user from the guide, or if there is no guide, say so and ask whether to plan again."}
    if name != "save_trip_brief":
        return None
    try:
        brief = check_brief(args)
    except ToolError as exc:
        return {"status": "error", "reason": str(exc)}
    shown = _shown(brief)
    if scoped_save(tool_context.state, shown, tool_context.invocation_id):  # a change confirmed this turn
        tool_context.state[PENDING_KEY] = None
        return None
    pending = tool_context.state.get(PENDING_KEY) or {}
    if pending and pending.get("invocation_id") != tool_context.invocation_id and _same_brief(pending.get("brief"), shown):
        tool_context.state[PENDING_KEY] = None
        return None
    if _summary_shows(_last_concierge_text(tool_context), brief):  # the user confirmed the concierge's own summary
        tool_context.state[PENDING_KEY] = None
        return None
    tool_context.state[PENDING_KEY] = {"invocation_id": tool_context.invocation_id, "brief": shown}
    reason = ("Not saved yet. Show the user a short summary of these details and ask them to confirm. "
              "When they confirm in their next message, call save_trip_brief again with exactly the same arguments. "
              + trip_length_sentence(brief))
    reason += confirmation_warnings(brief)
    if shown["avoid_modes"] or shown["requirements"]:
        reason += " Include the hard requirements (avoid_modes, requirements) in the summary."
    if not shown["own_accommodation"] and any(NO_STAY_WORDS.search(r) for r in shown["requirements"]):
        # a tester wrote "staying in own apartment (no accommodation needed)": it went into requirements, and the
        # stay team still searched hotels and the guide still offered one
        reason += (" A requirement says the travellers need no accommodation: if so, set own_accommodation true (and "
                   "drop that requirement), so no stay is searched or planned.")
    if not shown["own_car"] and any(OWN_CAR_WORDS.search(r) for r in shown["requirements"]):
        reason += (" A requirement says the travellers drive their own car: if so, set own_car true (and drop that "
                   "requirement), so no flights, trains or buses are searched or planned.")
    return {"status": "needs_confirmation", "reason": reason}


_MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
_DATE_TEXT = (r"\d{4}-\d{2}-\d{2}"                                       # 2026-12-02
              r"|\d{1,2}(?:st|nd|rd|th)?\s+[A-Za-z]{3,9}\.?,?\s+\d{4}"   # 2 Dec 2026
              r"|[A-Za-z]{3,9}\.?\s+\d{1,2}(?:st|nd|rd|th)?,?\s+\d{4}")  # December 2, 2026
_DAY_DATE = re.compile(rf"(\bDay\s+(\d{{1,2}})\b[^\n\d]{{0,25}}?)({_DATE_TEXT})", re.IGNORECASE)
# "Outbound (12 Dec 2026)" / "Return (14 Dec 2026)" for ferries on 1 and 3 December (second live Tallinn run)
_LEG_DATE = re.compile(rf"(\b(outbound|return)\b[^\n\d]{{0,25}}?)({_DATE_TEXT})", re.IGNORECASE)


def _parse_date(text: str) -> tuple[date, str] | None:
    """(date, style) of a date as the concierge writes it; style is "iso", "%d %b", "%d %B", "%b %d" or "%B %d"."""
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        return date.fromisoformat(text), "iso"
    words = re.findall(r"[A-Za-z]+", re.sub(r"(st|nd|rd|th)\b", "", text))
    nums = [int(n) for n in re.findall(r"\d+", text)]
    if not words or words[0][:3].lower() not in _MONTHS or len(nums) != 2:
        return None
    long_name = len(words[0]) > 3
    try:
        d = date(nums[1], _MONTHS.index(words[0][:3].lower()) + 1, nums[0])
    except ValueError:
        return None
    first_is_day = text.strip()[0].isdigit()
    return d, ("%d %B" if long_name else "%d %b") if first_is_day else ("%B %d" if long_name else "%b %d")


def _date_like(d: date, style: str) -> str:
    if style == "iso":
        return d.isoformat()
    if style.startswith("%d"):
        return f"{d.day} {d.strftime(style[3:])} {d.year}"
    return f"{d.strftime(style[:2])} {d.day}, {d.year}"


def fix_day_dates(callback_context, llm_response):
    """After-model callback: a date written next to "Day N" must be that trip day's date, and an "Outbound" or
    "Return" date outside the trip becomes the trip's first or last day.

    In a live run the concierge answered about "Day 2 (12 Dec 2026)" for a trip on 1-3 December; the guide said
    2026-12-02. Only such day-and-date pairs are corrected; the rest of the answer is left as it is."""
    brief = callback_context.state.get("trip_brief") or {}
    try:
        start, end = date.fromisoformat(brief["start_date"]), date.fromisoformat(brief["end_date"])
    except (KeyError, TypeError, ValueError):
        return None
    changed = False

    def fix(m: re.Match) -> str:
        nonlocal changed
        parsed, n = _parse_date(m.group(3)), int(m.group(2))
        want = start + timedelta(days=n - 1)
        if parsed is None or not 1 <= n <= (end - start).days + 1 or parsed[0] == want:
            return m.group(0)
        changed = True
        return m.group(1) + _date_like(want, parsed[1])

    def fix_leg(m: re.Match) -> str:  # only a date outside the trip is wrong (an overnight trip may arrive later)
        nonlocal changed
        parsed = _parse_date(m.group(3))
        if parsed is None or start <= parsed[0] <= end:
            return m.group(0)
        changed = True
        return m.group(1) + _date_like(start if m.group(2).lower() == "outbound" else end, parsed[1])

    for part in (llm_response.content.parts if llm_response.content else None) or []:
        if part.text and not part.thought:
            part.text = _LEG_DATE.sub(fix_leg, _DAY_DATE.sub(fix, part.text))
    return llm_response if changed else None


PIPELINE_NAME = "planning_pipeline"


def note_saved_brief(tool, args, tool_context, tool_response):
    """After-tool callback: a saved brief starts the planning pipeline (the same action transfer_to_agent sets).

    The transfer is done in code: in a live run the model said "planning will start now" and ended its turn
    without calling transfer_to_agent, so nothing was planned.
    """
    if getattr(tool, "name", "") == "save_trip_brief" and isinstance(tool_response, dict) \
            and tool_response.get("status") == "ok":
        tool_context.state[SAVED_KEY] = tool_context.invocation_id
        tool_context.actions.transfer_to_agent = PIPELINE_NAME
    return None


def build_concierge(planning_pipeline, guide_writer=None) -> LlmAgent:
    """guide_writer: the concierge's second sub-agent, started by approve_plan after the user approved the reviewed
    plan (approval.py). Left out only by tests that give the concierge a stand-in pipeline."""
    tools = [geocode_place, save_trip_brief, request_replan] + ([approve_plan] if guide_writer is not None else [])
    return LlmAgent(
        name="concierge",
        model=MODEL,
        description="Talks with the user, collects and saves the trip brief, then starts the planning pipeline.",
        instruction=concierge_instruction,
        tools=tools,
        sub_agents=[planning_pipeline] + ([guide_writer] if guide_writer is not None else []),
        before_model_callback=[hide_pipeline_events, redact_card_numbers, offer_retry_tool],
        # a tool call with invalid JSON gets another try; "Day N" dates in answers must match the trip
        after_model_callback=[warn_about_card, retry_malformed_call, fix_day_dates],
        before_tool_callback=require_confirmation,
        after_tool_callback=note_saved_brief,
        generate_content_config=types.GenerateContentConfig(temperature=0.3),
    )
