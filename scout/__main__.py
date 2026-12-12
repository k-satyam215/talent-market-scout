import argparse
from contextlib import ExitStack
from datetime import date
import os
from pathlib import Path
import sys
from uuid import uuid4

from dotenv import load_dotenv
import httpx
from langchain_ollama import ChatOllama
from langgraph.types import Command
from pydantic import ValidationError

from .demo import FixtureJobs, FixtureModel
from .graph import build_graph
from .jobs import Adzuna, Jobicy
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
    parser.add_argument("--llm", default="ollama", choices=["ollama", "groq"])
    parser.add_argument("--source", default="jobicy", choices=["jobicy", "adzuna"])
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
            client = stack.enter_context(httpx.Client())
            try:
                if args.source == "jobicy" and args.workplace != "remote":
                    parser.error("Jobicy covers remote jobs. Set --workplace remote or select --source adzuna.")
                jobs = Jobicy(client) if args.source == "jobicy" else Adzuna(client)
            except ValueError as exc:
                parser.error(str(exc))
            if args.llm == "groq":
                from langchain_groq import ChatGroq

                if not os.getenv("GROQ_API_KEY"):
                    parser.error("Set GROQ_API_KEY in .env to use Groq, or use --llm ollama.")
                chat = ChatGroq(model="openai/gpt-oss-20b", reasoning_effort="low",
                                temperature=0, timeout=35, max_retries=2)
            else:
                model_name = os.getenv("OLLAMA_MODEL", "qwen3:4b-instruct")
                try:
                    installed = client.get("http://127.0.0.1:11434/api/tags", timeout=5)
                    installed.raise_for_status()
                    names = {item.get("name") for item in installed.json().get("models", [])}
                except (httpx.HTTPError, ValueError):
                    parser.error("Start Ollama on localhost port 11434 or use --demo.")
                if model_name not in names and f"{model_name}:latest" not in names:
                    parser.error(f"Install the local model with: ollama pull {model_name}")
                chat = ChatOllama(model=model_name, base_url="http://127.0.0.1:11434",
                                  temperature=0, num_ctx=16384,
                                  client_kwargs={"timeout": 240})
            model = Model(chat, snippet_limit=700 if args.llm == "groq" else 1600)
            graph = build_graph(jobs, model)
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
