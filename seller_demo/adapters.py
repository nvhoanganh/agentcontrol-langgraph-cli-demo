"""Deterministic offline mode and the LaunchDarkly + Amazon Bedrock live adapter."""

import json
import logging
import re

from .tools import TOOL_BY_ROLE, run_tool
from .workflow import Role, Route, SpecialistAnswer

# These stable keys match the four resources created by terraform/main.tf.
KEYS = {
    "router": "seller-demo-router",
    "shipment": "seller-demo-shipment",
    "orders": "seller-demo-orders",
    "brand": "seller-demo-brand",
}
RESOLVED_EVENT = "seller_support_resolved"


class Offline:
    """Local deterministic fixtures. No network or credentials."""

    def __init__(self):
        self.events: list[tuple[str, Route]] = []

    def generate(self, role: Role, payload: dict) -> str:
        if role == "brand":
            return json.dumps({"approved": True, "answer": payload["draft"]})
        q = payload["question"].lower()
        if any(term in q for term in ("order", "return", "how many", "analytics")):
            return "orders"
        if any(term in q for term in ("shipment", "track", "demo-", "parcel", "delivery")):
            return "shipment"
        history = payload["history"]
        return "orders" if history and "orders" in history[-1][1] else "shipment"

    def specialize(self, role: Route, payload: dict) -> SpecialistAnswer:
        question = payload["question"]
        if role == "shipment":
            match = re.search(r"\bDEMO-[0-9]{4}\b", question, re.IGNORECASE)
            if not match:
                for earlier, _ in reversed(payload["history"]):
                    match = re.search(r"\bDEMO-[0-9]{4}\b", earlier, re.IGNORECASE)
                    if match:
                        break
            args = {"shipment_id": match.group().upper() if match else ""}
        else:
            month = any(term in question.lower() for term in ("30 days", "thirty days", "month"))
            args = {"period": "last_30_days" if month else "last_7_days"}
        evidence = run_tool(role, TOOL_BY_ROLE[role], args)
        if not evidence["found"]:
            return SpecialistAnswer(evidence["reason"], evidence)
        f = evidence["data"]
        if role == "shipment":
            answer = f"{f['shipment_id']}: {f['status']}. Latest scan: {f['last_scan']}."
            if f["status"] != "Delivered" and not f["delivery_estimate"]:
                answer += " No delivery date is confirmed yet."
        else:
            answer = (f"In the {f['period']} you had {f['orders']} orders: "
                      f"{f['delivered']} delivered, {f['in_transit']} in transit and {f['returned']} returned.")
        return SpecialistAnswer(answer, evidence)

    def resolved(self, route: Route) -> None:
        self.events.append((RESOLVED_EVENT, route))
        print("Demo event recorded locally (nothing sent to LaunchDarkly).")

    def close(self) -> None:
        pass


def message_text(result) -> str:
    content = result.content
    if isinstance(content, str):
        return content
    return "".join(
        block if isinstance(block, str) else block.get("text", "")
        for block in content if isinstance(block, (str, dict))
    )


class Live:
    def __init__(self, sdk_key: str, region: str, seller: str, cohort: str, trace: bool):
        from ldai.client import LDAIClient
        from ldclient.client import LDClient
        from ldclient.config import Config
        from ldclient.context import Context

        # One SDK client per CLI session. Reuse the same context for
        # config targeting and the seller outcome event.
        self.ld = LDClient(Config(sdk_key), start_wait=8)
        if not self.ld.is_initialized():
            self.ld.close()
            raise RuntimeError("LaunchDarkly did not initialise. Check the test SDK key and network.")
        self.ai = LDAIClient(self.ld)
        self.context = Context.builder(seller).kind("user").set("cohort", cohort).build()
        self.region = region
        self.trace = trace

    def _prepare(self, role: Role, payload: dict):
        from langchain_aws import ChatBedrockConverse
        from langchain_core.messages import HumanMessage, SystemMessage

        # Evaluate inside the node, not at CLI startup, so a switchback can
        # affect the very next turn without a restart.
        config = self.ai.agent_config(KEYS[role], self.context)
        if not config.enabled or not config.instructions:
            raise RuntimeError(f"AgentControl configuration unavailable: {KEYS[role]}")
        if config.provider is None or config.provider.name != "bedrock":
            raise RuntimeError("This example only supports the Bedrock provider.")
        if config.model is None or not config.model.name:
            raise RuntimeError("Missing Bedrock model configuration.")
        params = config.model.to_dict().get("parameters") or {}
        model = ChatBedrockConverse(
            model_id=config.model.name,
            region_name=self.region,
            temperature=float(params.get("temperature", 0)),
            max_tokens=int(params.get("maxTokens", params.get("max_tokens", 600))),
        )
        if self.trace:
            logging.info("%s: config=%s, model=%s", role, KEYS[role], config.model.name)
        messages = [
            SystemMessage(content=config.instructions),
            HumanMessage(content=json.dumps(payload, ensure_ascii=False)),
        ]
        return config, model, messages

    def generate(self, role: Role, payload: dict) -> str:
        if role in TOOL_BY_ROLE:
            raise ValueError("Specialist must use the tool-aware path")
        _, model, messages = self._prepare(role, payload)
        return message_text(model.invoke(messages))

    def specialize(self, role: Route, payload: dict) -> SpecialistAnswer:
        from langchain_core.messages import ToolMessage

        config, model, messages = self._prepare(role, payload)
        allowed = TOOL_BY_ROLE[role]
        # The active LaunchDarkly variation opts in to a definition. Application
        # code still owns dispatch and cannot be made to run an unknown tool.
        tools = config.tools or {}
        definition = next((t for t in tools.values() if t.name == allowed), None)
        if definition is None or not isinstance(definition.parameters, dict):
            raise RuntimeError(f"Missing AgentControl tool attachment: {allowed}")
        tool_schema = {"type": "function", "function": {
            "name": definition.name, "description": definition.description or allowed,
            "parameters": definition.parameters,
        }}

        # First model call: choose arguments for the one attached tool.
        # The application validates the call before running the local handler.
        tool_selection_model = model.bind_tools([tool_schema], tool_choice=allowed)
        tool_request = tool_selection_model.invoke(messages)
        if len(tool_request.tool_calls) != 1 or tool_request.invalid_tool_calls:
            raise RuntimeError("Expected exactly one valid specialist tool call")
        call = tool_request.tool_calls[0]
        if call["name"] != allowed or not call.get("id"):
            raise RuntimeError("Unexpected specialist tool call")
        evidence = run_tool(role, call["name"], call["args"])
        if self.trace:
            logging.info("tool=%s found=%s", allowed, evidence["found"])
        # Keep the same config and tool schema for the second model call,
        # but return the final answer rather than forcing another tool call.
        # Second model call: reply using the JSON returned by that tool. The
        # tool call ID connects the result message to the original request.
        tool_result = ToolMessage(
            name=allowed, tool_call_id=call["id"], content=json.dumps(evidence),
        )
        draft_model = model.bind_tools([tool_schema], tool_choice="auto")
        draft = draft_model.invoke([*messages, tool_request, tool_result])
        if draft.tool_calls or draft.invalid_tool_calls:
            raise RuntimeError("Unexpected follow-up tool call")
        return SpecialistAnswer(message_text(draft), evidence)

    def resolved(self, route: Route) -> None:
        # This is a seller-confirmed business outcome, not a model quality
        # score. Do not put the prompt, answer, or tool result in the event.
        self.ld.track(RESOLVED_EVENT, self.context, {"specialist": route})

    def close(self) -> None:
        try:
            self.ld.flush()
        finally:
            self.ld.close()
