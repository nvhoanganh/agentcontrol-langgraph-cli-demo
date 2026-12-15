"""Exercise real SDK config evaluation from TestData, without a network call."""

import importlib.util
import unittest
from unittest.mock import Mock, patch

from seller_demo.adapters import KEYS, Live

HAS_LIVE = all(importlib.util.find_spec(pkg) for pkg in ("ldai", "ldclient", "langchain_aws"))


@unittest.skipUnless(HAS_LIVE, "install the live extra to run SDK adapter tests")
class LiveAdapterTests(unittest.TestCase):
    def setUp(self):
        from ldai.client import LDAIClient
        from ldclient.client import LDClient
        from ldclient.config import Config
        from ldclient.context import Context
        from ldclient.integrations.test_data import TestData

        self.data = TestData.data_source()
        self.ld = LDClient(Config("sdk-test", update_processor_class=self.data, send_events=False))
        self.addCleanup(self.ld.close)
        self.add_variation("baseline instructions", "baseline")
        self.live = Live.__new__(Live)
        self.live.ld = self.ld
        self.live.ai = LDAIClient(self.ld)
        self.live.region = "us-east-1"
        self.live.trace = False
        self.live.context = Context.builder("seller-42").kind("user").set("cohort", "pilot").build()

    def add_variation(self, instructions, key, tool="lookup_shipment"):
        self.data.update(self.data.flag(KEYS["shipment"]).variations({
            "instructions": instructions,
            "model": {"name": "test-profile", "parameters": {"temperature": 0.2, "maxTokens": 120}},
            "provider": {"name": "bedrock"},
            "_ldMeta": {"enabled": True, "variationKey": key},
            "tools": {tool: {"name": tool, "description": "Test tool", "parameters": {
                "type": "object", "properties": {"shipment_id": {"type": "string"}},
                "required": ["shipment_id"],
            }}},
        }).variation_for_all(0))

    def test_sdk_refreshes_prompt_and_binds_attached_tool(self):
        from langchain_core.messages import AIMessage, ToolMessage
        with patch("langchain_aws.ChatBedrockConverse") as bedrock:
            bound = bedrock.return_value.bind_tools.return_value
            first = AIMessage(content="", tool_calls=[{
                "name": "lookup_shipment", "id": "tool-1",
                "args": {"shipment_id": "DEMO-1042"},
            }])
            second = AIMessage(content="In transit.")
            bound.invoke.side_effect = [first, second, first, second]
            result = self.live.specialize("shipment", {"question": "status"})
            self.assertEqual(result.draft, "In transit.")
            self.assertEqual(result.evidence["data"]["shipment_id"], "DEMO-1042")
            self.assertEqual(bound.invoke.call_args_list[0].args[0][0].content, "baseline instructions")
            tool_result = bound.invoke.call_args_list[1].args[0][-1]
            self.assertIsInstance(tool_result, ToolMessage)
            self.assertEqual(tool_result.tool_call_id, "tool-1")
            self.assertIn("Central hub", tool_result.content)
            self.add_variation("pilot instructions", "pilot")
            self.live.specialize("shipment", {"question": "status"})
            self.assertEqual(bound.invoke.call_args_list[2].args[0][0].content, "pilot instructions")
            schema = bedrock.return_value.bind_tools.call_args_list[0].args[0][0]
            self.assertEqual(schema["function"]["name"], "lookup_shipment")
            bedrock.assert_called_with(model_id="test-profile", region_name="us-east-1", temperature=0.2, max_tokens=120)

    def test_unattached_or_wrong_specialist_tool_is_unavailable(self):
        self.add_variation("test", "wrong", tool="get_order_analytics")
        with patch("langchain_aws.ChatBedrockConverse") as bedrock:
            with self.assertRaisesRegex(RuntimeError, "Missing AgentControl tool attachment"):
                self.live.specialize("shipment", {})
            bedrock.return_value.bind_tools.assert_not_called()

    def test_model_cannot_call_other_specialists_tool(self):
        from langchain_core.messages import AIMessage
        with patch("langchain_aws.ChatBedrockConverse") as bedrock:
            bedrock.return_value.bind_tools.return_value.invoke.return_value = AIMessage(
                content="", tool_calls=[{
                    "name": "get_order_analytics", "id": "wrong", "args": {"period": "last_7_days"},
                }],
            )
            with self.assertRaisesRegex(RuntimeError, "Unexpected specialist tool call"):
                self.live.specialize("shipment", {})
    def test_missing_config_fails_closed(self):
        with patch("langchain_aws.ChatBedrockConverse") as bedrock:
            with self.assertRaisesRegex(RuntimeError, "configuration unavailable"):
                self.live.generate("brand", {})
            bedrock.assert_not_called()

    def test_metric_passes_same_context_without_prompt_payload(self):
        self.live.ld = Mock()
        self.live.resolved("shipment")
        self.live.ld.track.assert_called_once_with(
            "seller_support_resolved", self.live.context, {"specialist": "shipment"},
        )
