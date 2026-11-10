from types import SimpleNamespace
from unittest import mock

from django.test import SimpleTestCase, override_settings
from google.genai import errors

from routing.services import briefing

FACTS = {
    "recommended_route": "A",
    "routes": [
        {
            "name": "A",
            "risky_stretches": [{"level": "High", "from_mile": 10, "to_mile": 40, "lat": 41.3, "lon": -105.6}],
        }
    ],
}


def busy():
    return errors.ServerError(503, {"error": {"code": 503, "message": "busy", "status": "UNAVAILABLE"}})


class FakeClient:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls = []
        self.models = SimpleNamespace(generate_content=self._generate)

    def _generate(self, **kwargs):
        self.calls.append(kwargs)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return SimpleNamespace(text=outcome)


class PromptTests(SimpleTestCase):
    def test_prompt_facts_add_place_and_drop_coordinates(self):
        with mock.patch.object(briefing.geocode, "reverse", return_value="Laramie, Wyoming"):
            out = briefing.prompt_facts(FACTS)
        stretch = out["routes"][0]["risky_stretches"][0]
        self.assertEqual(stretch["near"], "Laramie, Wyoming")
        self.assertNotIn("lat", stretch)
        self.assertIn("lat", FACTS["routes"][0]["risky_stretches"][0])

    def test_clean_strips_markdown(self):
        self.assertEqual(briefing.clean("**Take** Route A.\n- Leave at 7 AM."), "Take Route A. Leave at 7 AM.")

    def test_instruction_keeps_engine_authoritative(self):
        self.assertIn("do not change, question or re-rank them", briefing.SYSTEM_INSTRUCTION)
        self.assertIn("Use only the facts provided", briefing.SYSTEM_INSTRUCTION)


@override_settings(GEMINI_API_KEY="test-key", GEMINI_MODEL="test-model")
@mock.patch.object(briefing.geocode, "reverse", return_value=None)
@mock.patch.object(briefing.time, "sleep")
class GenerateTests(SimpleTestCase):
    def run_with(self, outcomes):
        client = FakeClient(outcomes)
        with mock.patch.object(briefing, "_client", return_value=client):
            return client, briefing.generate(FACTS)

    def test_success(self, *_):
        client, (text, model) = self.run_with(["Take **Route A**."])
        self.assertEqual((text, model), ("Take Route A.", "test-model"))
        self.assertEqual(client.calls[0]["model"], "test-model")
        self.assertIn('"recommended_route": "A"', client.calls[0]["contents"])

    def test_retries_once_when_busy(self, *_):
        client, (text, _model) = self.run_with([busy(), "Take Route A."])
        self.assertEqual(text, "Take Route A.")
        self.assertEqual(len(client.calls), 2)

    def test_gives_up_after_second_failure(self, *_):
        with self.assertRaises(briefing.BriefingUnavailable):
            self.run_with([busy(), busy()])

    def test_empty_text_is_unavailable(self, *_):
        with self.assertRaises(briefing.BriefingUnavailable):
            self.run_with(["   "])

    @override_settings(GEMINI_API_KEY="")
    def test_not_configured(self, *_):
        with self.assertRaises(briefing.BriefingNotConfigured):
            briefing.generate(FACTS)
