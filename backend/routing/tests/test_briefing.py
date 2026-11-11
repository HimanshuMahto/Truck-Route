from types import SimpleNamespace
from unittest import mock

from django.test import SimpleTestCase, override_settings
from google.genai import errors

from routing.services import briefing, gemini

FACTS = {
    "recommended_route": "A",
    "routes": [
        {
            "name": "A",
            "risky_stretches": [{"level": "High", "from_mile": 10, "to_mile": 40, "lat": 41.3, "lon": -105.6}],
        }
    ],
}


def api_error(code, message="busy", cls=errors.ServerError):
    return cls(code, {"error": {"code": code, "message": message, "status": "UNAVAILABLE"}})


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
        if isinstance(outcome, str):
            return SimpleNamespace(text=outcome, function_calls=None)
        return outcome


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
@mock.patch.object(gemini.time, "sleep")
class GenerateTests(SimpleTestCase):
    def run_with(self, outcomes):
        client = FakeClient(outcomes)
        with mock.patch.object(gemini, "_client", return_value=client):
            return client, briefing.generate(FACTS)

    def test_success(self, *_):
        client, (text, model) = self.run_with(["Take **Route A**."])
        self.assertEqual((text, model), ("Take Route A.", "test-model"))
        self.assertEqual(client.calls[0]["model"], "test-model")
        self.assertIn('"recommended_route": "A"', client.calls[0]["contents"])

    def test_retries_once_when_busy(self, *_):
        client, (text, _model) = self.run_with([api_error(503), "Take Route A."])
        self.assertEqual(text, "Take Route A.")
        self.assertEqual(len(client.calls), 2)

    def test_gives_up_after_second_failure(self, *_):
        with self.assertRaises(briefing.BriefingUnavailable) as ctx:
            self.run_with([api_error(503), api_error(503)])
        self.assertTrue(ctx.exception.retryable)

    def test_daily_quota_is_not_retried(self, *_):
        quota = api_error(429, "Quota exceeded: requests per day limit exceeded on Free Tier.", errors.ClientError)
        client = FakeClient([quota, "never used"])
        with mock.patch.object(gemini, "_client", return_value=client), self.assertRaises(gemini.GeminiQuotaExhausted) as ctx:
            briefing.generate(FACTS)
        self.assertEqual(len(client.calls), 1)
        self.assertFalse(ctx.exception.retryable)

    def test_bad_request_is_not_retried(self, *_):
        client = FakeClient([api_error(400, "bad", errors.ClientError), "never used"])
        with mock.patch.object(gemini, "_client", return_value=client), self.assertRaises(briefing.BriefingUnavailable):
            briefing.generate(FACTS)
        self.assertEqual(len(client.calls), 1)

    def test_empty_text_is_unavailable(self, *_):
        with self.assertRaises(briefing.BriefingUnavailable):
            self.run_with(["   "])

    @override_settings(GEMINI_API_KEY="")
    def test_not_configured(self, *_):
        with self.assertRaises(briefing.BriefingNotConfigured):
            briefing.generate(FACTS)
