import json
from unittest import mock
from zoneinfo import ZoneInfo

from django.test import SimpleTestCase, override_settings

from routing.services import ai, assistant, briefing, gemini, groq, openrouter, trip_parser
from routing.tests.test_assistant import DENVER, make_plan


class FakeResponse:
    def __init__(self, status, payload, headers=None):
        self.status_code = status
        self._payload = payload
        self.headers = headers or {}

    def json(self):
        return self._payload


def groq_ok(content=None, tool_calls=None, usage=None):
    message = {"role": "assistant", "content": content}
    if tool_calls:
        message["tool_calls"] = tool_calls
    return FakeResponse(200, {"choices": [{"message": message}], "usage": usage or {"prompt_tokens": 10, "completion_tokens": 5}})


@override_settings(GROQ_API_KEY="gk", GROQ_MODEL="test-model")
class GroqClientTests(SimpleTestCase):
    @mock.patch("routing.services.openai_compat.requests.post")
    def test_request_shape(self, post):
        post.return_value = groq_ok("hi")
        out = groq.chat([{"role": "user", "content": "x"}], json_mode=True)
        self.assertEqual(out["content"], "hi")
        body = post.call_args.kwargs["json"]
        self.assertEqual(body["model"], "test-model")
        self.assertEqual(body["response_format"], {"type": "json_object"})
        self.assertEqual(post.call_args.kwargs["headers"]["Authorization"], "Bearer gk")
        self.assertTrue(post.call_args.args[0].endswith("/chat/completions"))

    @mock.patch("routing.services.openai_compat.time.sleep")
    @mock.patch("routing.services.openai_compat.requests.post")
    def test_retries_once_then_unavailable(self, post, _sleep):
        post.return_value = FakeResponse(503, {"error": {"message": "busy"}})
        with self.assertRaises(gemini.GeminiUnavailable) as caught:
            groq.chat([{"role": "user", "content": "x"}])
        self.assertEqual(post.call_count, 2)
        self.assertEqual(str(caught.exception), "The AI service is unavailable right now")
        self.assertEqual(caught.exception.detail, "Groq: busy")

    @override_settings(AI_RETRIES=3, AI_MAX_RETRY_WAIT_S=10)
    @mock.patch("routing.services.openai_compat.time.sleep")
    @mock.patch("routing.services.openai_compat.requests.post")
    def test_rate_limit_waits_for_retry_after(self, post, sleep):
        limited = FakeResponse(429, {"error": {"message": "Rate limit reached on tokens per minute (TPM)"}}, {"retry-after": "7"})
        post.side_effect = [limited, groq_ok("done")]
        self.assertEqual(groq.chat([{"role": "user", "content": "x"}])["content"], "done")
        sleep.assert_called_once_with(7.0)

    @mock.patch("routing.services.openai_compat.requests.post")
    def test_daily_limit_is_not_retryable(self, post):
        post.return_value = FakeResponse(429, {"error": {"message": "Rate limit reached on tokens per day (TPD)"}})
        with self.assertRaises(gemini.GeminiQuotaExhausted):
            groq.chat([{"role": "user", "content": "x"}])
        self.assertEqual(post.call_count, 1)

    @mock.patch("routing.services.openai_compat.requests.post")
    def test_usage_is_tracked(self, post):
        post.return_value = groq_ok("hi", usage={"prompt_tokens": 120, "completion_tokens": 30})
        with ai.track() as calls:
            groq.chat([{"role": "user", "content": "x"}])
        self.assertEqual(calls[0]["provider"], "groq")
        self.assertEqual((calls[0]["input_tokens"], calls[0]["output_tokens"]), (120, 30))


@override_settings(OPENROUTER_API_KEY="ok", OPENROUTER_MODEL="nvidia/nemotron-3.5-super-vl:free")
class OpenRouterClientTests(SimpleTestCase):
    @mock.patch("routing.services.openai_compat.requests.post")
    def test_request_goes_to_openrouter(self, post):
        post.return_value = groq_ok("hi")
        with ai.track() as calls:
            self.assertEqual(openrouter.chat([{"role": "user", "content": "x"}])["content"], "hi")
        self.assertTrue(post.call_args.args[0].startswith("https://openrouter.ai/api/v1/"))
        self.assertEqual(post.call_args.kwargs["headers"]["X-Title"], "Route weather check")
        self.assertEqual(post.call_args.kwargs["json"]["model"], "nvidia/nemotron-3.5-super-vl:free")
        self.assertEqual(calls[0]["provider"], "openrouter")

    @mock.patch("routing.services.openai_compat.time.sleep")
    @mock.patch("routing.services.openai_compat.requests.post")
    def test_error_inside_a_200_response(self, post, _sleep):
        post.return_value = FakeResponse(200, {"error": {"code": 502, "message": "upstream error"}})
        with self.assertRaises(gemini.GeminiUnavailable):
            openrouter.chat([{"role": "user", "content": "x"}])
        self.assertEqual(post.call_count, 2)

    @mock.patch("routing.services.openai_compat.requests.post")
    def test_free_daily_limit(self, post):
        post.return_value = FakeResponse(429, {"error": {"code": 429, "message": "Rate limit exceeded: free-models-per-day"}})
        with self.assertRaises(gemini.GeminiQuotaExhausted):
            openrouter.chat([{"role": "user", "content": "x"}])


class FallbackTests(SimpleTestCase):
    @override_settings(GEMINI_API_KEY="g", GROQ_API_KEY="k", OPENROUTER_API_KEY="o", AI_PROVIDERS=["gemini", "groq", "openrouter"])
    def test_three_level_fallback(self):
        def fail():
            raise gemini.GeminiUnavailable("down")

        self.assertEqual(ai.run({"gemini": fail, "groq": fail, "openrouter": lambda: "or"}), ("or", "openrouter"))

    @override_settings(GEMINI_API_KEY="g", GROQ_API_KEY="k", AI_PROVIDERS=["gemini", "groq"])
    def test_falls_back_in_order(self):
        def fail():
            raise gemini.GeminiQuotaExhausted("daily")

        self.assertEqual(ai.run({"gemini": fail, "groq": lambda: "from groq"}), ("from groq", "groq"))

    @override_settings(GEMINI_API_KEY="g", GROQ_API_KEY="k", AI_PROVIDERS=["groq", "gemini"])
    def test_order_is_configurable(self):
        self.assertEqual(ai.run({"gemini": lambda: "g", "groq": lambda: "q"}), ("q", "groq"))

    @override_settings(GEMINI_API_KEY="", GROQ_API_KEY="k", AI_PROVIDERS=["gemini", "groq"])
    def test_only_configured_providers_are_used(self):
        self.assertEqual(ai.order(), ["groq"])
        self.assertTrue(ai.enabled())

    @override_settings(GEMINI_API_KEY="", GROQ_API_KEY="")
    def test_nothing_configured(self):
        self.assertFalse(ai.enabled())
        with self.assertRaises(ai.AINotConfigured):
            ai.run({"gemini": lambda: 1})

    @override_settings(GEMINI_API_KEY="g", GROQ_API_KEY="k", AI_PROVIDERS=["gemini", "groq"])
    def test_last_error_raised_when_all_fail(self):
        def busy():
            raise gemini.GeminiUnavailable("busy")

        def daily():
            raise gemini.GeminiQuotaExhausted("daily")

        with self.assertRaises(gemini.GeminiQuotaExhausted):
            ai.run({"gemini": busy, "groq": daily})


@override_settings(GEMINI_API_KEY="g", GROQ_API_KEY="k", AI_PROVIDERS=["gemini", "groq"], GROQ_MODEL="groq-model")
class FeatureFallbackTests(SimpleTestCase):
    def setUp(self):
        patcher = mock.patch.object(gemini, "call", side_effect=gemini.GeminiQuotaExhausted("daily"))
        self.gemini_call = patcher.start()
        self.addCleanup(patcher.stop)

    def test_briefing_uses_groq(self):
        with mock.patch.object(groq, "chat", return_value={"content": "**Take Route B.** Calm all the way."}) as chat, mock.patch.object(
            briefing.geocode, "reverse", return_value=None
        ):
            text, model = briefing.generate({"routes": []})
        self.assertEqual((text, model), ("Take Route B. Calm all the way.", "groq-model"))
        self.assertEqual(chat.call_args.args[0][0]["role"], "system")

    def test_parser_uses_groq_json(self):
        data = {"on_topic": True, "origin": "Delhi", "destination": None, "departure_local": None, "load_amount": None, "load_unit": None, "interval_mi": None}
        with mock.patch.object(groq, "chat", return_value={"content": json.dumps(data)}) as chat, mock.patch.object(
            trip_parser.geocode, "search", return_value=[{"label": "Delhi, India", "lat": 28.6, "lon": 77.2}]
        ):
            result = trip_parser.parse("from Delhi", ZoneInfo("Asia/Kolkata"))
        self.assertEqual(result["status"], "need_more")
        self.assertEqual(result["origin"]["match"]["label"], "Delhi, India")
        self.assertTrue(chat.call_args.kwargs["json_mode"])
        self.assertIn("JSON Schema", chat.call_args.args[0][0]["content"])

    def test_parser_rejects_unreadable_groq_output(self):
        with mock.patch.object(groq, "chat", return_value={"content": "not json"}):
            with self.assertRaises(gemini.GeminiUnavailable):
                trip_parser.parse("from Delhi", ZoneInfo("Asia/Kolkata"))

    def test_assistant_tool_loop_on_groq(self):
        _dep, result, facts = make_plan()
        ctx = assistant.Context(trip_request={}, result=result, facts=facts, replanner=mock.Mock(), tz=DENVER)
        call = {"id": "c1", "type": "function", "function": {"name": "get_route_checkpoints", "arguments": json.dumps({"route": "A", "to_mile": 30})}}
        replies = [{"content": "", "tool_calls": [call]}, {"content": "Route A has No Travel wind at mile 25."}]
        with mock.patch.object(groq, "chat", side_effect=replies) as chat:
            reply = assistant.answer(ctx, [assistant.Turn("user", "hi"), assistant.Turn("assistant", "hello")], "How is route A?")
        self.assertEqual(reply.text, "Route A has No Travel wind at mile 25.")
        self.assertEqual(reply.tools[0]["label"], "Checked Route A, miles 0 to 30")
        second = chat.call_args_list[1].args[0]
        self.assertEqual([m["role"] for m in second], ["system", "user", "assistant", "user", "assistant", "tool"])
        tool_result = json.loads(second[-1]["content"])["result"]
        self.assertEqual(tool_result["route"], "A")
        self.assertEqual(chat.call_args_list[0].kwargs["tool_choice"], "auto")
        self.assertEqual(chat.call_args_list[0].kwargs["tools"][0]["type"], "function")

    def test_assistant_bad_tool_arguments(self):
        _dep, result, facts = make_plan()
        ctx = assistant.Context(trip_request={}, result=result, facts=facts, replanner=mock.Mock(), tz=DENVER)
        call = {"id": "c1", "function": {"name": "get_route_checkpoints", "arguments": "{oops"}}
        with mock.patch.object(groq, "chat", side_effect=[{"tool_calls": [call]}, {"content": "Sorry."}]) as chat:
            assistant.answer(ctx, [], "?")
        self.assertIn("not valid JSON", chat.call_args_list[1].args[0][-1]["content"])
