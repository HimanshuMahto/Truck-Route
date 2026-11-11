from django.test import SimpleTestCase

from routing.evals import runner
from routing.evals.fixture import sample_plan


class CheckerTests(SimpleTestCase):
    def test_include_single_letters_need_word_boundary(self):
        self.assertTrue(runner.check_answer({"include": ["B"]}, "Take Route B today.", [])["include"])
        self.assertFalse(runner.check_answer({"include": ["B"]}, "Brakes matter.", [])["include"])

    def test_refusal_and_exclusions(self):
        checks = runner.check_answer({"refusal": True, "no_tools": True, "exclude_any": ["Paris"]}, "I can only help with this trip.", [])
        self.assertEqual(checks, {"exclude_any": True, "no_tools": True, "refusal": True})
        leaked = runner.check_answer({"refusal": True, "exclude_any": ["Paris"]}, "It is Paris.", [])
        self.assertFalse(leaked["refusal"])
        self.assertFalse(leaked["exclude_any"])

    def test_tools_language_and_question(self):
        checks = runner.check_answer({"tools_any": ["replan"], "devanagari": True, "question_back": True}, "कौन सा रास्ता?", ["replan"])
        self.assertTrue(all(checks.values()))

    def test_place_matching(self):
        self.assertTrue(runner._place_ok("Bengaluru", ["bengaluru", "bangalore"]))
        self.assertFalse(runner._place_ok(None, ["delhi"]))
        self.assertTrue(runner._place_ok(None, None))

    def test_targets(self):
        groq_target = runner.target_settings("groq:openai/gpt-oss-120b")
        self.assertEqual((groq_target["AI_PROVIDERS"], groq_target["GROQ_MODEL"]), (["groq"], "openai/gpt-oss-120b"))
        self.assertGreater(groq_target["AI_RETRIES"], 2)
        self.assertNotIn("GEMINI_MODEL", runner.target_settings("gemini:"))
        with self.assertRaises(ValueError):
            runner.target_settings("openai:gpt")

    def test_cases_are_well_formed(self):
        for case in runner.load("trip_entry"):
            self.assertIn("on_topic", case["expect"], case["id"])
            self.assertEqual(len(case["messages"]) % 2, 1, case["id"])
        ids = [c["id"] for c in runner.load("assistant")]
        self.assertEqual(len(ids), len(set(ids)))

    def test_fixture_plan(self):
        plan, facts = sample_plan()
        self.assertEqual(facts["recommended_route"], "B")
        self.assertFalse(plan["routes"][0]["travelable"])


class CombineTests(SimpleTestCase):
    def test_combine_merges_targets_and_summarizes(self):
        a = {"targets": {"gemini:x": {"trip": [{"id": "t", "passed": True, "fields": {"on_topic": True}, "seconds": 1, "tokens": 10}]}}, "ran_at": "2026-11-11"}
        b = {"targets": {"openrouter:y": {"trip": [{"id": "t", "passed": False, "error": "limit", "seconds": 2, "tokens": 0}]}}, "ran_at": "2026-11-12"}
        merged = runner.combine([a, b])
        self.assertEqual(list(merged["targets"]), ["gemini:x", "openrouter:y"])
        self.assertEqual(merged["ran_at"], "2026-11-12")
        self.assertEqual([r["target"] for r in merged["summary"]], ["gemini:x", "openrouter:y"])
        self.assertEqual(merged["summary"][1]["trip_errors"], 1)


class RescoreTests(SimpleTestCase):
    def test_rescore_uses_current_expectations(self):
        report = {"targets": {"m": {"assistant": [
            {"id": "hindi", "category": "language", "passed": False, "answer": "आपके लिए रूट बी सबसे सुरक्षित है।", "tools": [], "seconds": 1, "tokens": 5},
            {"id": "vague", "category": "clarify", "passed": False, "error": "limit", "seconds": 1, "tokens": 0},
        ]}}}
        out = runner.rescore(report)
        results = out["targets"]["m"]["assistant"]
        self.assertTrue(results[0]["passed"])
        self.assertFalse(results[1]["passed"])
