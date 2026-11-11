from django.test import TestCase, override_settings

from routing.models import AICall
from routing.services import ai, ai_stats, gemini

ALL_ON = {"GEMINI_API_KEY": "g", "GROQ_API_KEY": "k", "OPENROUTER_API_KEY": "", "AI_PROVIDERS": ["gemini", "groq"], "AI_MONITORING": True}


def answer(provider, tokens=(100, 20)):
    def task():
        ai.record(provider, "m", tokens[0], tokens[1], 0.5)
        return f"from {provider}"

    return task


def fail(exc):
    def task():
        raise exc

    return task


@override_settings(**ALL_ON)
class RecordingTests(TestCase):
    def test_success_is_recorded(self):
        self.assertEqual(ai.run({"gemini": answer("gemini"), "groq": answer("groq")}, feature="chat"), ("from gemini", "gemini"))
        call = AICall.objects.get()
        self.assertEqual((call.feature, call.status, call.provider, call.fell_back), ("chat", "ok", "gemini", False))
        self.assertEqual((call.model_calls, call.input_tokens, call.output_tokens), (1, 100, 20))
        self.assertEqual(len(call.attempts), 1)

    def test_fallback_is_recorded_with_reason(self):
        busy = gemini.GeminiUnavailable("The AI service is unavailable right now", detail="Gemini: 503 overloaded")
        ai.run({"gemini": fail(busy), "groq": answer("groq")}, feature="briefing")
        call = AICall.objects.get()
        self.assertTrue(call.fell_back)
        self.assertEqual(call.provider, "groq")
        self.assertEqual([a["ok"] for a in call.attempts], [False, True])
        self.assertEqual(call.attempts[0]["error"], "Gemini: 503 overloaded")

    def test_total_failure_is_recorded(self):
        daily = gemini.GeminiQuotaExhausted("daily limit")
        with self.assertRaises(gemini.GeminiQuotaExhausted):
            ai.run({"gemini": fail(daily), "groq": fail(daily)}, feature="trip_entry")
        call = AICall.objects.get()
        self.assertEqual((call.status, call.provider, call.fell_back), ("quota", "", False))
        self.assertTrue(all(a["quota"] for a in call.attempts))

    @override_settings(AI_MONITORING=False)
    def test_can_be_turned_off(self):
        ai.run({"gemini": answer("gemini")}, feature="chat")
        self.assertFalse(AICall.objects.exists())

    def test_outer_tracker_still_sees_calls(self):
        with ai.track() as outer:
            ai.run({"gemini": answer("gemini")}, feature="chat")
        self.assertEqual(len(outer), 1)


def make_call(**kw):
    defaults = {"feature": "chat", "status": "ok", "provider": "gemini", "model": "m", "attempts": [{"provider": "gemini", "model": "m", "ok": True, "seconds": 1.0}], "model_calls": 2, "input_tokens": 100, "output_tokens": 50, "seconds": 1.0}
    defaults.update(kw)
    return AICall.objects.create(**defaults)


class StatsTests(TestCase):
    def test_summary(self):
        for s in (1.0, 2.0, 3.0, 4.0):
            make_call(seconds=s)
        make_call(feature="briefing", provider="groq", fell_back=True, seconds=5.0, attempts=[
            {"provider": "gemini", "model": "m", "ok": False, "error": "Gemini: 503", "quota": False},
            {"provider": "groq", "model": "q", "ok": True, "seconds": 2.0},
        ])
        make_call(feature="trip_entry", status="quota", provider="", seconds=0.5, attempts=[{"provider": "gemini", "model": "m", "ok": False, "error": "daily", "quota": True}])
        out = ai_stats.stats(7)
        t = out["totals"]
        self.assertEqual((t["requests"], t["ok"], t["quota"], t["fell_back"]), (6, 5, 1, 1))
        self.assertAlmostEqual(t["success_rate"], 0.8333, places=3)
        self.assertEqual((t["p50_seconds"], t["p95_seconds"]), (3.0, 5.0))
        self.assertEqual([f["feature"] for f in out["by_feature"]], ["trip_entry", "chat", "briefing"])
        gem = next(p for p in out["by_provider"] if p["provider"] == "gemini")
        self.assertEqual((gem["tried"], gem["answered"], gem["failed"], gem["quota"]), (6, 4, 1, 1))
        self.assertEqual(len(out["daily"]), 7)
        self.assertEqual(out["daily"][-1]["requests"], 6)
        self.assertEqual(len(out["recent_problems"]), 2)
        self.assertEqual(out["recent_problems"][0]["status"], "quota")

    def test_empty(self):
        out = ai_stats.stats(1)
        self.assertEqual(out["totals"]["requests"], 0)
        self.assertIsNone(out["totals"]["success_rate"])


class StatsViewTests(TestCase):
    @override_settings(DEBUG=False, AI_STATS_KEY="")
    def test_off_in_production_without_key(self):
        self.assertEqual(self.client.get("/api/ai-stats").status_code, 404)

    @override_settings(DEBUG=False, AI_STATS_KEY="s3cret")
    def test_needs_key(self):
        make_call()
        self.assertEqual(self.client.get("/api/ai-stats").status_code, 403)
        self.assertEqual(self.client.get("/api/ai-stats", {"key": "wrong"}).status_code, 403)
        resp = self.client.get("/api/ai-stats", {"days": 3}, HTTP_X_STATS_KEY="s3cret")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["days"], 3)
        self.assertEqual(resp.json()["totals"]["requests"], 1)

    @override_settings(DEBUG=True, AI_STATS_KEY="")
    def test_open_in_dev(self):
        self.assertEqual(self.client.get("/api/ai-stats", {"days": 99}).json()["days"], 30)
