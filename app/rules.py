"""Deterministic call policy and field checks shared by the graph and offline tests."""

import re

MENU = "Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule."
ASK = "Please share the appliance fault, a nearby landmark and a time (09:00, 11:00, 14:00 or 16:00)."
OPT_OUT = r"do not call|don.t call|stop calling|no more calls|कॉल मत|फोन मत|कॉल न करें|call mat|phone mat"
URGENT = r"burning smell|smells? (like )?burn|smoke|sparks?|जलने|जल रहा|धुआ|धुँआ|चिंगारी|jalne|jal raha"
AWAY = r"not be (at )?home|won.t be (at )?home|not available|घर पर नहीं|ghar par nahi|घर नहीं|घर पे नहीं"


def hindi(text):
    return bool(re.search("[ऀ-ॿ]", text))


def outcome(status, reason, message):
    return dict(status=status, reason=reason, message=message)


def calling(s):
    key = s["choice"]
    messages = {
        "1": "You chose to confirm. " + ASK,
        "2": "You chose to cancel.",
        "3": "Let's find a new time. " + ASK,
    }
    lines = [MENU, key or "(no answer)"]
    if key in messages:
        lines.append(messages[key])
    if s["reply"]:
        lines.append(s["reply"])
    event = dict(transcript=lines, route=["calling"], human=False)
    text = (key + " " + s["reply"]).lower()
    if re.search(OPT_OUT, text):
        event.update(
            outcome(
                "opt_out",
                "Suppress further calls. Review the booking manually.",
                "We won't call you again.",
            )
        )
        if re.search(URGENT, text):
            event["reason"] = "Urgent hazard. Escalate without calling back."
    elif re.search(URGENT, text):
        event.update(
            outcome(
                "urgent",
                "Possible electrical hazard",
                "I've flagged this for immediate human review.",
            )
        )
    elif re.search(AWAY, text):
        event.update(
            outcome(
                "review",
                "Customer withdrew availability",
                "Your visit is on hold. Please choose another time.",
            )
        )
    elif key == "2" and re.search("don.t cancel|do not cancel|मत रद्द|रद्द मत", text):
        event.update(
            outcome(
                "review",
                "Conflicting cancellation request",
                "Your reservation is held for review.",
            )
        )
    elif key == "2":
        event.update(
            outcome("cancelled", "Customer cancelled", "Your visit has been cancelled.")
        )
    elif key in {"1", "3"} and re.search(r"\bcancel\b|रद्द", text):
        event.update(
            outcome("review", "Changed intent", "Please confirm whether to cancel.")
        )
    elif key in {"", "no_answer"}:
        event.update(
            outcome(
                "no_answer", "No reply. Keep the reservation for a retry.", "No answer."
            )
        )
    elif key not in {"1", "3"}:
        event.update(
            outcome(
                "invalid", "Unrecognized key. Keep the booking.", "Invalid key. " + MENU
            )
        )
    elif not s["reply"].strip():
        event.update(outcome("details_needed", "Waiting for all three details", ASK))
    return event


def decide(s):
    result = dict(route=s["route"] + ["decision"])
    if s.get("status"):
        return result
    details = s["details"]
    slot = details["slot"]
    missing = [key for key, value in details.items() if not value]
    if missing:
        decision = outcome("clarify", "Missing or ambiguous " + ", ".join(missing), ASK)
    elif slot != s["original"] and slot not in s["available"]:
        alternatives = [t for t in s["available"] if t != s["original"]]
        options = ", ".join(alternatives) or "none left tomorrow"
        decision = outcome(
            "full",
            "Requested slot is at capacity",
            f"Your original time is held. Alternatives: {options}.",
        )
    elif slot == s["original"] and s["choice"] == "3":
        decision = outcome(
            "clarify",
            "Requested time matches the current booking",
            "Which different time would you like?",
        )
    else:
        status = "confirmed" if slot == s["original"] else "rescheduled"
        message = (
            f"कल {slot} बजे आपकी बुकिंग पक्की है।"
            if hindi(s["reply"])
            else f"Your visit is {status} for tomorrow at {slot}."
        )
        decision = outcome(
            status, f"Customer requested an available time at {slot}", message
        )
    return {**result, **decision}


FAULT = r"leak|cool|noise|noisy|broken|won.t|not |stopped|drip|sparking|jammed|खराब|खराबी|नहीं|आवाज़|लीक|पानी|बंद|nahi|kharab|awaaz"
PLACE = r"(?:near |beside |opposite |next to |landmark[: ]+|पास में |सामने |के पास |paas mein )([^,;।\n]+)|([^,;।\n]+?) (?:के पास|के सामने|ke paas)"


DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
TIMES = {
    "09:00": r"0?9(?::00)?\s*(?:a\.?m\.?|बजे)|09:00|नौ बजे|सुबह\s*0?9",
    "11:00": r"11(?::00)?\s*(?:a\.?m\.?|बजे)|11:00|ग्यारह बजे|सुबह\s*11",
    "14:00": r"0?2(?::00)?\s*(?:p\.?m\.?|बजे)|14:00|दो बजे",
    "16:00": r"0?4(?::00)?\s*(?:p\.?m\.?|बजे)|16:00|चार बजे",
}
UNCERTAIN = (
    r"maybe|after lunch|around|शायद|लगभग|के बाद|रात|before |after |between |"
    r"tomorrow evening|next week|day after tomorrow|परसों"
)
# Reject contradictory day periods before interpreting an unqualified Hindi hour.
WRONG_PERIOD = (
    r"(?:शाम|दोपहर)\s*(?:0?9|11|नौ|ग्यारह)|शाम\s*(?:0?2|दो)|"
    r"सुबह\s*(?:0?[24]|1[46]|दो|चार)|"
    r"\b(?:0?9|11)(?::00)?\s*p\.?m|\b(?:0?[24]|1[46])(?::00)?\s*a\.?m"
)


def preferred_slot(text):
    normalized = text.lower().translate(DIGITS)
    if re.search(UNCERTAIN, normalized) or re.search(WRONG_PERIOD, normalized):
        return None
    found = [
        slot for slot, pattern in TIMES.items()
        if re.search(r"(?<![\w:.])(?:" + pattern + r")(?![\w:]|\.\d)", normalized)
    ]
    return found[0] if len(found) == 1 else None


def parse_fields(text):
    parts = re.split(r"[,;।\n]", text)
    problem = next(
        (part.strip() for part in parts if re.search(FAULT, part, re.IGNORECASE)), None
    )
    place = re.search(PLACE, text, re.IGNORECASE)
    landmark = next((x.strip() for x in place.groups() if x), None) if place else None
    return dict(problem=problem, landmark=landmark, slot=preferred_slot(text))
