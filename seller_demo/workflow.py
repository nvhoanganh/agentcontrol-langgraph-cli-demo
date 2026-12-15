"""LangGraph owns routing and review. AgentControl only supplies node configuration."""

from dataclasses import dataclass
from typing import Literal, Protocol, TypedDict
import json

from langgraph.graph import END, START, StateGraph

Role = Literal["router", "shipment", "orders", "brand"]
Route = Literal["shipment", "orders"]
History = list[tuple[str, str]]
SAFE_REPLY = "I couldn’t verify an answer for this request. Please contact seller support."
@dataclass(frozen=True)
class Review:
    approved: bool
    answer: str


@dataclass(frozen=True)
class SpecialistAnswer:
    draft: str
    evidence: dict


class Backend(Protocol):
    def generate(self, role: Role, payload: dict) -> str: ...
    def specialize(self, role: Route, payload: dict) -> SpecialistAnswer: ...
    def resolved(self, route: Route) -> None: ...
    def close(self) -> None: ...


# A turn accepts only the seller question and recent approved history.
# The graph adds route, tool evidence and the final answer to its private state.
class Input(TypedDict):
    question: str
    history: History


class State(Input, total=False):
    route: Route
    draft: str
    evidence: dict
    answer: str
    approved: bool


def parse_review(raw: str) -> Review:
    """Invalid or vetoed review must never expose the specialist draft."""
    try:
        item = json.loads(raw)
    except json.JSONDecodeError:
        return Review(False, SAFE_REPLY)
    if not isinstance(item, dict) or item.get("approved") is not True:
        return Review(False, SAFE_REPLY)
    answer = item.get("answer")
    if not isinstance(answer, str) or not answer.strip() or len(answer) > 2500:
        return Review(False, SAFE_REPLY)
    return Review(True, answer.strip())


def build_graph(backend: Backend):
    """Run exactly one specialist, then review its draft before returning it."""

    def route(state: State) -> dict:
        result = backend.generate("router", {
            "question": state["question"], "history": state["history"],
        }).strip().lower()
        # The model can choose a branch, but it cannot add nodes to the graph.
        if result not in ("shipment", "orders"):
            raise ValueError("Router did not return a supported specialist")
        return {"route": result}

    def specialist(role: Route):
        def run(state: State) -> dict:
            result = backend.specialize(role, {
                "question": state["question"], "history": state["history"],
            })
            if not result.draft.strip():
                raise ValueError("Specialist returned an empty response")
            return {"draft": result.draft.strip(), "evidence": result.evidence}
        return run

    def review(state: State) -> dict:
        # Give the reviewer the same tool evidence the specialist saw. The CLI
        # prints only the reviewer-approved text, never the original draft.
        verdict = parse_review(backend.generate("brand", {
            "question": state["question"], "history": state["history"],
            "tool_result": state["evidence"], "draft": state["draft"],
        }))
        return {"answer": verdict.answer, "approved": verdict.approved}

    graph = StateGraph(State, input_schema=Input)
    graph.add_node("orchestrator", route)
    graph.add_node("shipment", specialist("shipment"))
    graph.add_node("orders", specialist("orders"))
    graph.add_node("brand_voice", review)
    # Shared path: route -> one specialist -> brand review -> exit.
    graph.add_edge(START, "orchestrator")
    graph.add_conditional_edges("orchestrator", lambda s: s["route"], {
        "shipment": "shipment", "orders": "orders",
    })
    graph.add_edge("shipment", "brand_voice")
    graph.add_edge("orders", "brand_voice")
    graph.add_edge("brand_voice", END)
    return graph.compile()
