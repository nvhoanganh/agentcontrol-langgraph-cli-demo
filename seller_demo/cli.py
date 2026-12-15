"""Interactive seller chat with an explicit, human-confirmed outcome event."""

import argparse
import logging
import os
import sys

from .adapters import Live, Offline, ProviderSetupError
from .workflow import SAFE_REPLY, History, Route, build_graph


def terminal_style(text, code, stream):
    """Keep redirected output plain and respect the standard NO_COLOR setting."""
    if stream.isatty() and "NO_COLOR" not in os.environ:
        return f"\033[{code}m{text}\033[0m"
    return text


class DiagnosticFormatter(logging.Formatter):
    def format(self, record):
        label = record.levelname if record.levelno >= logging.WARNING else "DEBUG"
        text = f"\t[{label}] {record.name} | {record.getMessage()}"
        return terminal_style(text, "90", sys.stderr)


def print_answer(answer):
    label = terminal_style("Assistant:", "1;36", sys.stdout)
    print(f"\n{label} {answer}\n", flush=True)


def chat(backend, trace=False):
    graph = build_graph(backend)
    history: History = []
    # Only the latest completed answer can receive one /resolved confirmation.
    awaiting_confirmation: Route | None = None
    print("Seller assistant | /resolved = this answer solved my issue | /quit = exit")
    while True:
        try:
            question = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not question:
            continue
        if question == "/quit":
            break
        if question == "/resolved":
            if awaiting_confirmation is None:
                print("Nothing to record. This needs a new, completed answer.")
                continue
            try:
                backend.resolved(awaiting_confirmation)
            except Exception as exc:
                # Do not log seller content, tokens or request details.
                print(f"Metric could not be queued ({type(exc).__name__}).", file=sys.stderr)
                continue
            awaiting_confirmation = None
            print("Resolution recorded.")
            continue
        # A new question clears the previous answer's confirmation eligibility.
        awaiting_confirmation = None
        try:
            result = graph.invoke({"question": question, "history": history})
        except ProviderSetupError as exc:
            print(f"Live setup: {exc}", file=sys.stderr)
            continue
        except Exception as exc:
            print(f"Turn failed ({type(exc).__name__}).", file=sys.stderr)
            print_answer(SAFE_REPLY)
            continue
        if trace:
            diagnostic = f"\t[DEBUG] specialist={result['route']} brand=complete"
            print(terminal_style(diagnostic, "90", sys.stderr), file=sys.stderr, flush=True)
        print_answer(result['answer'])
        awaiting_confirmation = result["route"]
        history = (history + [(question, result["answer"])])[-6:]


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--live", action="store_true", help="Use LaunchDarkly and the configured LLM provider")
    p.add_argument("--seller", default="demo-seller-001", help="Stable pseudonymous seller key")
    p.add_argument("--cohort", choices=("baseline", "pilot"), default="baseline")
    p.add_argument("--trace", action="store_true", help="Print routing/brand and config/model identifiers")
    args = p.parse_args(argv)
    if args.trace:
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(DiagnosticFormatter())
        logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)
    sdk = os.environ.get("LAUNCHDARKLY_SDK_KEY")
    region = os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION")
    if args.live and not sdk:
        p.error("--live needs LAUNCHDARKLY_SDK_KEY")
    try:
        if args.live:
            backend = Live(sdk, region, args.seller, args.cohort, args.trace)
        else:
            backend = Offline()
    except (ImportError, RuntimeError) as exc:
        print(f"Live setup failed: {exc}", file=sys.stderr)
        return 1
    print("Live (test environment)." if args.live else "Offline fixtures: no AWS or LaunchDarkly calls.")
    try:
        chat(backend, args.trace)
    finally:
        backend.close()
    return 0
