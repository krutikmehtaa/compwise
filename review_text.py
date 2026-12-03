"""Plain-language summaries that agree with the recorded review actions."""

import compwise_runtime as cw


def should_follow_up(previous, message, subject_id, requested=False):
    """Link a reply only when the homeowner chooses to continue the prior review."""
    if not previous or previous.get("changed"):
        return False
    needs_reply = any(action.get("action") == "ask_followup"
                      for action in previous.get("actions", []))
    return bool(needs_reply and (requested or cw.confirms_selected_property(message, subject_id)))


def reconcile_review(record, subject):
    """Withdraw a prior session review that used another home's recorded area."""
    if not record.get("changed") or record.get("followup_context") or record.get("invalidated_previous_result"):
        return record
    mismatch = cw.mismatched_area_reference(subject, record.get("message", ""))
    if not mismatch:
        return record
    stated, actual = mismatch
    subject_id = int(record["subject_prop_id"])
    note = (f"An earlier review changed this comparison, but your message cited {stated:,} sq ft "
            f"as the recorded area. TCAD lists property {subject_id} at {actual:,} sq ft. "
            "I withdrew that change. Please confirm this is your property before I use your measurement.")
    repaired = dict(record)
    repaired["revised"] = record["original"]
    repaired["changed"] = False
    repaired["actions"] = [{"action": "ask_followup", "question": note}]
    repaired["message_to_homeowner"] = note
    repaired["approval"] = {"status": "pending"}
    repaired["invalidated_previous_result"] = True
    repaired["trace"] = list(record.get("trace", [])) + [
        {"event": "prior_review_withdrawn", "field": "living_area", "stated": stated, "actual": actual}]
    return repaired


def review_message(record):
    note = str(record.get("message_to_homeowner") or "").strip()
    if (record.get("changed") and record.get("system") == "intake_agent"
            and not cw.intake_finished(record)):
        return ("The record check stopped before it finished. A provisional comparison "
                "is shown below, but it is not ready for approval.")
    if record.get("changed"):
        contradictory = ("no change was made", "result has not been changed",
                         "comparison is unchanged")
        if not note or any(phrase in note.lower() for phrase in contradictory):
            return ("CompWise recorded the homeowner-claimed change and recalculated the "
                    "comparison. Review the figures and source details below.")
        return note
    # A failed model call never checked the records. Show the real reason instead of
    # presenting the generic fallback as a completed review.
    if (note.startswith("I could not complete the record check")
            and not record.get("actions")
            and any(item.get("event") == "model_error"
                    and item.get("error") == "RateLimitError"
                    for item in record.get("trace", []))):
        if any(item.get("code") == "project_spend_limit_exceeded"
               for item in record.get("trace", [])):
            return ("The model project's spending limit has been reached, so I could "
                    "not check the records. Your comparison is unchanged. The project "
                    "owner needs to restore its available budget before live reviews can resume.")
        return ("The course model service is rate-limiting this request, so I could not "
                "check the records. Your comparison is unchanged. Please try again "
                "later; if it keeps happening, ask the course team to check the model limit.")
    if note:
        return note
    for action in record.get("actions", []):
        if action.get("action") == "ask_followup":
            return action.get("question") or "Please clarify the concern before any change is made."
    return "No change was made."
