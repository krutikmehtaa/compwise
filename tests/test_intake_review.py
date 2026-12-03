import unittest

import compwise_runtime as cw
from review_text import review_message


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


if __name__ == "__main__":
    unittest.main()
