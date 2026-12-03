"""Plain-language summaries that agree with the recorded review actions."""


def review_message(record):
    note = str(record.get("message_to_homeowner") or "").strip()
    if record.get("changed"):
        contradictory = ("no change was made", "result has not been changed",
                         "comparison is unchanged")
        if not note or any(phrase in note.lower() for phrase in contradictory):
            return ("CompWise recorded the homeowner-claimed change and recalculated the "
                    "comparison. Review the figures and source details below.")
        return note
    if note:
        return note
    for action in record.get("actions", []):
        if action.get("action") == "ask_followup":
            return action.get("question") or "Please clarify the concern before any change is made."
    return "No change was made."
