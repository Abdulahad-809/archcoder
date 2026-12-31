"""Command-line use, mainly for development and tests. The desktop window is the normal way."""

from __future__ import annotations

import argparse
import os
import signal
import sys
import threading

from . import spec
from .agent.loop import SPENDING_LIMIT, Agent, Event
from .llm.deepseek import BASE_URL, DeepSeekClient


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="archcoder", description="Turn architecture documents into a project.")
    parser.add_argument("--doc", required=True, help="Architecture_Documentation.md")
    parser.add_argument("--view", required=True, help="Architecture_View.md")
    parser.add_argument("--out", help="output folder")
    parser.add_argument("--json", action="store_true", help="only print the structured design and exit")
    parser.add_argument("--allow-commands", action="store_true", help="let the agent run commands without asking")
    parser.add_argument("--limit", type=float, default=SPENDING_LIMIT, help="spending limit in US dollars (default %(default)s)")
    args = parser.parse_args(argv)
    try:
        design = spec.load(args.doc, args.view)
    except spec.DesignError as error:
        print(error, file=sys.stderr)
        return 2
    if args.json:
        print(spec.to_json(design))
        return 0
    key = os.environ.get("DEEPSEEK_API_KEY", "")
    if not key or not args.out:
        parser.error("--out and the environment variable DEEPSEEK_API_KEY are needed")
    cancel = threading.Event()
    signal.signal(signal.SIGINT, lambda *_: cancel.set())

    def show(event: Event) -> None:
        if event.kind in ("status", "retry"):
            print(f"-- {event.text}", flush=True)
        elif event.kind == "usage":
            print(f"   ${event.data['spent']:.3f} spent, {event.data['usage'].completion:,} tokens written", flush=True)
        elif event.kind == "result":
            first = event.text.split("\n")[0][:150]
            print(f"   {'ok ' if event.data['ok'] else 'ERR'} {event.data['name']}: {first}", flush=True)

    client = DeepSeekClient(key, os.environ.get("ARCHCODER_BASE_URL", BASE_URL))
    result = Agent(client, design, args.out, on_event=show, cancel=cancel, allow_command=lambda text: args.allow_commands,
                   commands_enabled=args.allow_commands, limit=args.limit).run()
    print(f"\n{result.status}: {result.message}\nProject: {result.project}\nReport:  {result.log / 'report.md'}")
    return 0 if result.status == "complete" else 1
