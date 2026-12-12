import argparse
from contextlib import ExitStack
from datetime import date
import os
from pathlib import Path
import sys
from uuid import uuid4

from dotenv import load_dotenv
import httpx
from langchain_groq import ChatGroq
from langgraph.types import Command
from pydantic import ValidationError

from .demo import FixtureJobs, FixtureModel
from .graph import build_graph
from .jobs import Jobicy
from .llm import Model
from .models import Brief, Request
from .report import markdown


def run():
    parser = argparse.ArgumentParser(description="Build a traceable talent market brief.")
    parser.add_argument("--role", required=True)
    parser.add_argument("--location", required=True)
    parser.add_argument("--country", required=True, choices=["in", "us", "gb", "au", "ca"])
    parser.add_argument("--seniority", default="")
    parser.add_argument("--workplace", default="any", choices=["any", "remote", "hybrid", "on-site"])
    parser.add_argument("--currency", choices=["INR", "USD", "GBP", "AUD", "CAD"])
    parser.add_argument("--demo", action="store_true", help="Use clearly labelled fictional fixtures.")
    parser.add_argument("--llm", default="groq", choices=["groq"])
    parser.add_argument("--out", type=Path, default=Path("runs/latest"))
    args = parser.parse_args()
    try:
        request = Request.model_validate({key: value.strip() if isinstance(value, str) else value
                                          for key, value in vars(args).items()})
    except ValidationError as exc:
        parser.error(str(exc))
    load_dotenv()
    with ExitStack() as stack:
        if args.demo:
            graph = build_graph(FixtureJobs(), FixtureModel(), clock=lambda: date(2026, 12, 11))
        else:
            if args.workplace != "remote":
                parser.error("The live Jobicy feed covers remote jobs. Set --workplace remote.")
            if not os.getenv("GROQ_API_KEY"):
                parser.error("Set GROQ_API_KEY in .env for live mode, or use --demo.")
            client = stack.enter_context(httpx.Client())
            chat = ChatGroq(model="openai/gpt-oss-20b", reasoning_effort="low",
                            temperature=0, timeout=35, max_retries=2)
            graph = build_graph(Jobicy(client), Model(chat, snippet_limit=700))
        config = {"configurable": {"thread_id": str(uuid4())}, "recursion_limit": 100}
        result = graph.invoke({"request": request}, config)
        try:
            while result.get("__interrupt__"):
                pause = result["__interrupt__"][0].value
                answers = {field: input(f"{question}\n> ") for field, question in pause["questions"].items()}
                result = graph.invoke(Command(resume=answers), config)
        except (EOFError, KeyboardInterrupt):
            print("\nRun cancelled while awaiting clarification.", file=sys.stderr)
            return 130
    brief = Brief.model_validate(result["brief"])
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "brief.json").write_text(brief.model_dump_json(indent=2) + "\n", encoding="utf-8")
    (args.out / "brief.md").write_text(markdown(brief), encoding="utf-8")
    print(f"{brief.source} | {brief.run_notes['postings_analysed']} relevant postings")
    print(f"Brief saved to {args.out.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
