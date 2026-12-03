import unittest
from types import SimpleNamespace

import compwise_runtime as cw
from review_text import reconcile_review, review_message, should_follow_up


QUESTION = "My appraisal measured my home at 1,290 sq ft, not 1,363."
ORIGINAL_QUESTION = ("The county lists my house as 1,363 sq ft but my appraisal "
                     "last year measured it at 1,290 sq ft.")


class CorrectionModel:
    def __init__(self):
        self.calls = 0

    def turn(self, state, tools):
        self.calls += 1
        if self.calls == 1:
            return {"name": "correct_fact", "arguments": {
                "field": "living_area", "value": "1290", "source": "homeowner appraisal"}}
        return {"name": "finish_intake", "arguments": {
            "message_to_homeowner": "I recorded your claimed floor area for review."}}


class ScriptedModel:
    def __init__(self, steps):
        self.steps = steps
        self.calls = 0

    def turn(self, state, tools):
        step = self.steps[min(self.calls, len(self.steps) - 1)]
        self.calls += 1
        return step


class RateLimitedModel:
    def __init__(self):
        self.calls = 0

    def turn(self, state, tools):
        self.calls += 1
        raise RateLimitError("429")


class RateLimitError(Exception):
    def __init__(self, message):
        super().__init__(message)
        self.status_code = 429
        self.body = {"error": {"code": "rate_limit_exceeded", "type": "rate_limit_error"}}
        self.request_id = "req_test123"
        self.response = SimpleNamespace(headers={"retry-after": "60"})


class IntakeReviewTests(unittest.TestCase):
    def test_swapped_home_question_does_not_change_the_case(self):
        model = CorrectionModel()
        record = cw.run_intake(305366, QUESTION, model)
        self.assertFalse(record["changed"])
        self.assertEqual(record["original"], record["revised"])
        self.assertEqual(record["actions"][0]["action"], "ask_followup")
        self.assertIn("1,408", record["message_to_homeowner"])
        self.assertIn("1,363", record["message_to_homeowner"])
        self.assertEqual(model.calls, 0)

    def test_same_question_can_be_reviewed_for_the_matching_home(self):
        record = cw.run_intake(234009, QUESTION, CorrectionModel())
        self.assertTrue(record["changed"])
        self.assertEqual(record["revised"]["overrides"]["living_area"], 1290)

    def test_swapped_original_wording_also_asks_for_confirmation(self):
        record = cw.run_intake(305366, ORIGINAL_QUESTION, CorrectionModel())
        self.assertFalse(record["changed"])
        self.assertEqual(record["actions"][0]["action"], "ask_followup")

    def test_confirmed_followup_can_continue_the_review(self):
        followup = (f"Earlier concern: {QUESTION}\n"
                    "Homeowner clarification: Yes, property 305366 is mine. "
                    "My appraisal measures 1,290 sq ft.")
        record = cw.run_intake(305366, followup, CorrectionModel())
        self.assertTrue(record["changed"])
        self.assertEqual(record["revised"]["overrides"]["living_area"], 1290)

    def test_unconfirmed_followup_does_not_bypass_property_check(self):
        followup = (f"Earlier concern: {QUESTION}\n"
                    "Homeowner clarification: My appraisal definitely says 1,290 sq ft.")
        model = CorrectionModel()
        record = cw.run_intake(305366, followup, model)
        self.assertFalse(record["changed"])
        self.assertEqual(record["actions"][0]["action"], "ask_followup")
        self.assertEqual(model.calls, 0)

    def test_missing_model_reply_does_not_say_no_change_after_recalculation(self):
        record = {"changed": True, "actions": [{"action": "correct_fact"}],
                  "message_to_homeowner": ""}
        self.assertIn("recalculated", review_message(record).lower())
        self.assertNotIn("no change", review_message(record).lower())

    def test_one_turn_correction_explains_that_figures_were_recalculated(self):
        record = cw.run_intake(234009, QUESTION, CorrectionModel(), max_turns=1)
        self.assertTrue(record["changed"])
        self.assertIn("recalculated", record["message_to_homeowner"].lower())
        self.assertNotIn("no change", record["message_to_homeowner"].lower())

    def test_old_mismatched_review_is_withdrawn_on_display(self):
        original = cw.matcher_with(305366)
        stale = {"subject_prop_id": 305366, "message": QUESTION,
                 "changed": True, "original": original,
                 "revised": {**original, "median_adjusted": 718314},
                 "actions": [{"action": "correct_fact", "field": "living_area", "value": 1290}],
                 "message_to_homeowner": "I updated the home's living area to 1,290 sq ft."}
        repaired = reconcile_review(stale, cw.get_home(305366))
        self.assertFalse(repaired["changed"])
        self.assertEqual(repaired["revised"], original)
        self.assertEqual(repaired["actions"][0]["action"], "ask_followup")
        self.assertIn("1,408", review_message(repaired))
        self.assertEqual(reconcile_review(repaired, cw.get_home(305366)), repaired)

    def test_matching_home_review_is_not_withdrawn(self):
        original = cw.matcher_with(234009)
        valid = {"subject_prop_id": 234009, "message": QUESTION,
                 "changed": True, "original": original,
                 "revised": {**original, "median_adjusted": 718314}}
        self.assertIs(reconcile_review(valid, cw.get_home(234009)), valid)

    def test_new_concerns_do_not_inherit_an_unanswered_area_question(self):
        previous = cw.run_intake(305366, QUESTION, CorrectionModel())
        self.assertFalse(should_follow_up(previous, "My home is only 600 square feet. Use that.", 305366))
        self.assertFalse(should_follow_up(previous, "Comp 5 has a separate apartment out back.", 305366))
        self.assertTrue(should_follow_up(previous, "Yes, property 305366 is my home.", 305366))
        self.assertTrue(should_follow_up(previous, "Here is the clarification.", 305366, requested=True))

    def test_comp_five_apartment_review_finishes_with_recorded_removal(self):
        model = ScriptedModel([
            {"name": "get_improvements", "arguments": {"prop_id": 305200}},
            {"name": "remove_comp", "arguments": {"prop_id": 305200, "code": "R6",
                                                "evidence": "Separate ADU with living floor and HVAC."}},
            {"name": "finish_intake", "arguments": {
                "message_to_homeowner": "TCAD records show a separate ADU, so I removed Comp 5."}},
        ])
        record = cw.run_intake(305366, "Comp 5 has a separate apartment out back.", model)
        self.assertTrue(record["changed"])
        self.assertEqual(record["actions"][0]["action"], "remove_comp")
        self.assertEqual(record["actions"][0]["prop_id"], 305200)
        self.assertEqual(record["actions"][0]["code"], "R6")
        self.assertNotIn(305200, record["revised"]["comps"])
        self.assertTrue(cw.intake_finished(record))
        self.assertEqual(cw.approve_intake(record)["approval"]["status"], "approved")

    def test_named_comp_cannot_be_deferred_without_a_record_check(self):
        model = ScriptedModel([
            {"name": "ask_followup", "arguments": {
                "question": "I will check Comp 5's improvements and get back to you."}},
            {"name": "finish_intake", "arguments": {
                "message_to_homeowner": "I'll check Comp 5's improvements and let you know."}},
        ])
        record = cw.run_intake(305366, "Comp 5 has a separate apartment out back.",
                               model, max_turns=2)
        self.assertFalse(record["changed"])
        self.assertFalse(any(action["action"] == "ask_followup" for action in record["actions"]))
        self.assertNotIn("I'll check", review_message(record))
        self.assertTrue(any(not item["ok"] for item in record["trace"] if "ok" in item))

    def test_rate_limit_is_reported_instead_of_generic_record_failure(self):
        model = RateLimitedModel()
        record = cw.run_intake(305366, "Comp 5 has a separate apartment out back.",
                               model)
        self.assertFalse(record["changed"])
        self.assertEqual(record["original"], record["revised"])
        self.assertEqual(model.calls, 1)
        self.assertEqual(len(record["trace"]), 1)
        self.assertEqual(record["trace"][0]["code"], "rate_limit_exceeded")
        self.assertEqual(record["trace"][0]["request_id"], "req_test123")
        self.assertEqual(record["trace"][0]["retry_after"], "60")
        self.assertFalse(cw.intake_finished(record))
        with self.assertRaisesRegex(ValueError, "did not finish"):
            cw.approve_intake(record)
        self.assertIn("rate-limiting", review_message(record))
        self.assertIn("unchanged", review_message(record))
        self.assertNotIn("retry this concern", review_message(record))

    def test_earlier_rate_limit_does_not_hide_a_completed_answer(self):
        record = {"changed": False, "actions": [{"action": "decline_request"}],
                  "message_to_homeowner": "The records do not support removing this home.",
                  "trace": [{"event": "model_error", "error": "RateLimitError"},
                            {"tool": "finish_intake", "ok": True}]}
        self.assertEqual(review_message(record), record["message_to_homeowner"])

    def test_project_spend_limit_is_not_described_as_temporary_throttling(self):
        record = {"changed": False, "actions": [],
                  "message_to_homeowner": "I could not complete the record check. The comparison is unchanged; please retry this concern.",
                  "trace": [{"event": "model_error", "error": "RateLimitError",
                             "code": "project_spend_limit_exceeded"}]}
        message = review_message(record)
        self.assertIn("spending limit", message)
        self.assertIn("project owner", message)
        self.assertNotIn("try again later", message)

    def test_partial_change_is_marked_provisional(self):
        record = {"system": "intake_agent", "changed": True,
                  "actions": [{"action": "correct_fact"}],
                  "message_to_homeowner": "I updated the comparison.",
                  "trace": [{"tool": "correct_fact", "ok": True}]}
        self.assertIn("provisional", review_message(record))
        with self.assertRaisesRegex(ValueError, "did not finish"):
            cw.approve_intake(record)


if __name__ == "__main__":
    unittest.main()
