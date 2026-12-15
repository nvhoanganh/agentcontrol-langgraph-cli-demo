import contextlib
import io
import unittest
from unittest.mock import patch

from seller_demo.adapters import Offline
from seller_demo.cli import chat
from seller_demo.workflow import SAFE_REPLY, build_graph


class Recording(Offline):
    def __init__(self, fail=None):
        super().__init__()
        self.calls = []
        self.fail = fail

    def specialize(self, role, payload):
        self.calls.append(role)
        return super().specialize(role, payload)

    def generate(self, role, payload):
        self.calls.append(role)
        if role == self.fail:
            return "" if role == "brand" else "invalid"
        return super().generate(role, payload)


class WorkflowTests(unittest.TestCase):
    def test_shipping_invokes_one_specialist_then_reviewer(self):
        model = Recording()
        turn = build_graph(model).invoke({"question": "Track DEMO-1042", "history": []})
        self.assertEqual(model.calls, ["router", "shipment", "brand"])
        self.assertIn("Central hub", turn["answer"])

    def test_analytics_invokes_one_specialist_then_reviewer(self):
        model = Recording()
        turn = build_graph(model).invoke({"question": "How many orders?", "history": []})
        self.assertEqual(model.calls, ["router", "orders", "brand"])
        self.assertIn("23 orders", turn["answer"])

    def test_empty_brand_response_fails(self):
        with self.assertRaises(ValueError):
            build_graph(Recording(fail="brand")).invoke({"question": "Track DEMO-1042", "history": []})

    def test_invalid_route_never_invokes_specialist(self):
        model = Recording(fail="router")
        with self.assertRaises(ValueError):
            build_graph(model).invoke({"question": "hello", "history": []})
        self.assertEqual(model.calls, ["router"])

    def test_brand_rewrite_is_the_final_answer(self):
        class Rewrite(Recording):
            def generate(self, role, payload):
                return "Rewritten response." if role == "brand" else super().generate(role, payload)
        turn = build_graph(Rewrite()).invoke({"question": "Track DEMO-1042", "history": []})
        self.assertEqual(turn["answer"], "Rewritten response.")

    def test_only_explicit_resolution_emits_once_per_answer(self):
        model = Recording()
        with patch("builtins.input", side_effect=[
            "/resolved", "Track DEMO-1042", "/resolved", "/resolved",
            "How many orders?", "/quit",
        ]), contextlib.redirect_stdout(io.StringIO()):
            chat(model)
        self.assertEqual(model.events, [("seller_support_resolved", "shipment")])

    def test_failed_answer_cannot_emit_resolution(self):
        model = Recording(fail="brand")
        buf = io.StringIO()
        with patch("builtins.input", side_effect=["Track DEMO-1042", "/resolved", "/quit"]), contextlib.redirect_stdout(buf):
            chat(model)
        self.assertEqual(model.events, [])
        self.assertNotIn("Central hub", buf.getvalue())
