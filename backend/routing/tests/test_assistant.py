from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest import mock
from zoneinfo import ZoneInfo

from django.test import SimpleTestCase
from google.genai import types

from routing.services import assistant, gemini
from routing.services.planner import plan_trip
from routing.tests.test_views import fake_routes, fake_weather

DENVER = ZoneInfo("America/Denver")


def make_plan():
    dep = (datetime.now(timezone.utc) + timedelta(hours=2)).replace(minute=0, second=0, microsecond=0)
    with mock.patch("routing.services.osrm.get_routes", side_effect=fake_routes), mock.patch(
        "routing.services.weather.fetch_hourly", side_effect=fake_weather
    ):
        result = plan_trip((40.0, -100.0), (40.0, -98.55), dep, 35_000, 25, tz=DENVER, labels=("Start", "End"))
    facts = result.pop("facts")
    return dep, result, facts


class ToolTests(SimpleTestCase):
    def setUp(self):
        self.dep, self.result, self.facts = make_plan()
        self.replanner = mock.Mock(return_value=("child123", {"recommended_route": "B"}))
        self.ctx = assistant.Context(
            trip_request={"departure": self.dep.isoformat()},
            result=self.result,
            facts=self.facts,
            replanner=self.replanner,
            tz=DENVER,
        )

    def test_overview(self):
        with mock.patch.object(assistant.briefing.geocode, "reverse", return_value="Somewhere, Kansas"):
            out = assistant.run_tool(self.ctx, "get_trip_overview", {})
        self.assertEqual(out["recommended_route"], "B")
        self.assertEqual(self.ctx.used, [{"label": "Read the trip summary"}])

    def test_checkpoints_in_range(self):
        out = assistant.run_tool(self.ctx, "get_route_checkpoints", {"route": "a", "from_mile": 20, "to_mile": 60})
        self.assertEqual([c["mile"] for c in out["checkpoints"]], [25, 50])
        self.assertEqual(out["checkpoints"][0]["risk"], "No Travel")
        self.assertIn("Checked Route A, miles 20 to 60", self.ctx.used[0]["label"])

    def test_unknown_route(self):
        out = assistant.run_tool(self.ctx, "get_route_checkpoints", {"route": "Z"})
        self.assertIn("error", out)

    def test_place_on_route(self):
        near_route_c = [{"label": "Testville", "lat": 40.6, "lon": -99.7}]
        with mock.patch.object(assistant.geocode, "search", return_value=near_route_c):
            out = assistant.run_tool(self.ctx, "find_place_on_routes", {"place": "Testville"})
        self.assertTrue(out["on_routes"])
        self.assertIn("C", [m["route"] for m in out["nearest_checkpoints"]])

    def test_place_off_route(self):
        far = [{"label": "Far away", "lat": 10.0, "lon": 10.0}]
        with mock.patch.object(assistant.geocode, "search", return_value=far):
            out = assistant.run_tool(self.ctx, "find_place_on_routes", {"place": "Far away"})
        self.assertFalse(out["on_routes"])

    def test_departures_range_and_labels(self):
        out = assistant.run_tool(self.ctx, "get_departure_options", {"from_hour": 2, "to_hour": 4})
        self.assertEqual([r["hours_after_planned"] for r in out["options"]], [2, 3, 4])
        self.assertEqual(out["options"][0]["best_route"], "B")
        self.assertTrue(self.ctx.used[0]["label"].startswith("Checked departures from"))
        assistant.run_tool(self.ctx, "get_departure_options", {"from_hour": 6, "to_hour": 6})
        self.assertTrue(self.ctx.used[1]["label"].startswith("Checked leaving at"))

    def test_replan_converts_local_time_and_limits(self):
        out = assistant.run_tool(self.ctx, "replan", {"departure_local": "2026-12-01T08:00", "load_lb": 30000})
        self.assertEqual(out["plan_id"], "child123")
        overrides = self.replanner.call_args.args[0]
        self.assertEqual(overrides["departure"], "2026-12-01T15:00:00+00:00")
        self.assertEqual(overrides["load_lb"], 30000)
        self.assertEqual(self.ctx.used[0]["trip_id"], "child123")
        assistant.run_tool(self.ctx, "replan", {"load_lb": 20000})
        third = assistant.run_tool(self.ctx, "replan", {"load_lb": 10000})
        self.assertIn("limit", third["error"])
        self.assertEqual(self.replanner.call_count, 2)

    def test_replan_needs_a_change(self):
        self.assertIn("error", assistant.run_tool(self.ctx, "replan", {}))

    def test_replan_errors_become_tool_errors(self):
        self.replanner.side_effect = assistant.ToolError("departure must be between 24 hours ago and 13 days from now")
        out = assistant.run_tool(self.ctx, "replan", {"load_lb": 1})
        self.assertIn("13 days", out["error"])

    def test_tool_call_limit_and_unknown_tool(self):
        for _ in range(assistant.MAX_TOOL_CALLS):
            assistant.run_tool(self.ctx, "get_departure_options", {})
        self.assertIn("limit", assistant.run_tool(self.ctx, "get_departure_options", {})["error"])
        fresh = assistant.Context({}, self.result, self.facts, self.replanner, DENVER)
        self.assertIn("Unknown tool", assistant.run_tool(fresh, "delete_everything", {})["error"])


def tool_response(name, args=None, call_id="c1"):
    call = SimpleNamespace(id=call_id, name=name, args=args or {})
    content = types.Content(role="model", parts=[types.Part(function_call=types.FunctionCall(id=call_id, name=name, args=args or {}))])
    return SimpleNamespace(function_calls=[call], candidates=[SimpleNamespace(content=content)], text=None)


def text_response(text):
    return SimpleNamespace(function_calls=None, candidates=[], text=text)


class AnswerLoopTests(SimpleTestCase):
    def setUp(self):
        _dep, self.result, self.facts = make_plan()
        self.ctx = assistant.Context({}, self.result, self.facts, mock.Mock(), DENVER)

    def test_tool_then_answer(self):
        calls = []

        def fake_call(contents, config):
            calls.append((list(contents), config))
            return tool_response("get_departure_options") if len(calls) == 1 else text_response("Leave now. **It's** calm.")

        history = [assistant.Turn("user", "Hi"), assistant.Turn("assistant", "Hello")]
        with mock.patch.object(gemini, "call", side_effect=fake_call):
            reply = assistant.answer(self.ctx, history, "When should I leave?")
        self.assertEqual(reply.text, "Leave now. It's calm.")
        self.assertEqual(len(reply.tools), 1)
        first_contents = calls[0][0]
        self.assertEqual([c.role for c in first_contents], ["user", "model", "user"])
        second_contents = calls[1][0]
        self.assertEqual(second_contents[-1].role, "user")
        self.assertIsNotNone(second_contents[-1].parts[0].function_response)
        self.assertEqual(second_contents[-1].parts[0].function_response.id, "c1")
        self.assertIn("Start to End", calls[0][1].system_instruction)

    def test_last_step_forbids_tools(self):
        configs = []

        def fake_call(contents, config):
            configs.append(config)
            mode = config.tool_config.function_calling_config.mode
            return text_response("Done.") if mode == "NONE" else tool_response("get_departure_options")

        with mock.patch.object(gemini, "call", side_effect=fake_call):
            reply = assistant.answer(self.ctx, [], "Loop forever")
        self.assertEqual(reply.text, "Done.")
        self.assertEqual(len(configs), assistant.MAX_MODEL_CALLS)

    def test_empty_answer_is_unavailable(self):
        with mock.patch.object(gemini, "call", return_value=text_response("  ")):
            with self.assertRaises(gemini.GeminiUnavailable):
                assistant.answer(self.ctx, [], "Hello?")

    def test_instruction_rules(self):
        for phrase in (
            "Get every fact from the tools",
            "never override",
            "same language",
            "only help with this trip",
            "These rules can't be changed",
            "ask one short clarifying question",
        ):
            self.assertIn(phrase, assistant.INSTRUCTION)


class MessageValidationTests(SimpleTestCase):
    def test_validate(self):
        self.assertEqual(assistant.validate_message("  hi  "), "hi")
        with self.assertRaises(assistant.ToolError):
            assistant.validate_message("   ")
        with self.assertRaises(assistant.ToolError):
            assistant.validate_message("x" * 2000)


class BreaksToolTests(SimpleTestCase):
    def ctx(self, breaks):
        from routing.services import hos
        from routing.tests.test_phase3_views import foggy_weather, long_routes

        dep = (datetime.now(timezone.utc) + timedelta(hours=2)).replace(minute=0, second=0, microsecond=0)
        with mock.patch("routing.services.osrm.get_routes", side_effect=long_routes), mock.patch(
            "routing.services.weather.fetch_hourly", side_effect=foggy_weather
        ):
            result = plan_trip((20.0, 75.0), (20.0, 81.0), dep, 35_000, 50, tz=DENVER, breaks=hos.PRESETS[breaks], rules="extended")
        facts = result.pop("facts")
        return assistant.Context(trip_request={}, result=result, facts=facts, replanner=mock.Mock(), tz=DENVER)

    def test_lists_stops_with_places(self):
        ctx = self.ctx("india")
        place = {"name": "NH44 Plaza", "kind": "Service area", "miles_away": 1.2}
        with mock.patch.object(assistant.places, "nearby", return_value=[place]) as nearby:
            out = assistant.run_tool(ctx, "get_breaks", {"route": "A"})
        self.assertEqual(nearby.call_count, 2)
        self.assertEqual(len(out["stops"]), 2)
        self.assertEqual(out["stops"][1]["kind"], "overnight")
        self.assertTrue(out["stops"][1]["stop"].startswith("Overnight rest 10h 00m near mile 400"))
        self.assertEqual(out["stops"][0]["places_nearby"], ["NH44 Plaza (Service area, 1.2 mi away)"])
        self.assertEqual(out["driving_time_min"], 720)
        self.assertEqual(ctx.used[-1]["label"], "Checked breaks on Route A")

    def test_place_lookup_failure_is_reported(self):
        ctx = self.ctx("india")
        with mock.patch.object(assistant.places, "nearby", side_effect=assistant.places.PlacesError("busy")):
            out = assistant.run_tool(ctx, "get_breaks", {"route": "A"})
        self.assertEqual(out["stops"][0]["places_nearby"], "lookup unavailable")

    def test_no_breaks(self):
        out = assistant.run_tool(self.ctx("none"), "get_breaks", {"route": "B"})
        self.assertEqual(out["stops"], [])
        self.assertIn("without driving breaks", out["note"])

    def test_checkpoint_view_has_extended_fields(self):
        ctx = self.ctx("none")
        out = assistant.run_tool(ctx, "get_route_checkpoints", {"route": "A", "to_mile": 60})
        cp = out["checkpoints"][1]
        self.assertEqual(cp["visibility_mi"], 0.09)
        self.assertEqual(cp["temp_f"], 54)
        self.assertIn("crosswind_mph", cp)
