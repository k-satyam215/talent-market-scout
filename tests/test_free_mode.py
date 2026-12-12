import json
import tempfile
from pathlib import Path
from unittest.mock import patch
import unittest
from uuid import uuid4

import httpx

from scout.graph import build_graph
from scout.jobs import Jobicy
from scout.llm import Model
from scout.models import Request


class FreeLivePathTests(unittest.TestCase):
    def test_jobicy_paginates_and_caches(self):
        calls = []

        def respond(request):
            self.assertNotIn("authorization", request.headers)
            self.assertEqual(request.url.params["geo"], "usa,anywhere")
            calls.append(request.url.params.get("cursor"))
            row = {"id": len(calls), "jobTitle": "Software Engineer", "jobGeo": "Anywhere",
                   "jobExcerpt": "<p>Python &amp; SQL</p>", "salaryCurrency": "USD",
                   "salaryMin": 30, "salaryMax": 45, "salaryPeriod": "hourly",
                   "jobTypeSlugs": ["full-time"]}
            return httpx.Response(200, json={"jobs": [row],
                                              "nextCursor": "next" if len(calls) == 1 else None})

        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            source = Jobicy(client)
            request = Request(role="Software Engineer", location="United States", country="us",
                              workplace="remote")
            first = source.search(request, request.role, 7, 1)
            second = source.search(request, request.role, 7, 2)
            self.assertEqual(source.search(request, request.role, 7, 1), first)
            self.assertEqual(source.search(request, request.role, 7, 3), [])
        self.assertEqual(calls, [None, "next"])
        self.assertEqual(second[0].id, "2")
        self.assertEqual(first[0].description, "Remote listing. Python & SQL")
        self.assertEqual(first[0].salary_period, "hour")
        self.assertEqual(first[0].salary_currency, "USD")

    def test_demo_cli_exports_without_groq_key(self):
        from scout.__main__ import run

        with tempfile.TemporaryDirectory() as directory:
            args = ["scout", "--demo", "--role", "Data Analyst", "--location", "Bangalore",
                    "--country", "in", "--out", directory]
            with (patch("sys.argv", args), patch.dict("os.environ", {"GROQ_API_KEY": ""}),
                  patch("scout.__main__.load_dotenv"), patch("builtins.print")):
                self.assertEqual(run(), 0)
            brief = json.loads((Path(directory) / "brief.json").read_text(encoding="utf-8"))
            self.assertIn("Synthetic fixtures", brief["source"])
            self.assertTrue((Path(directory) / "brief.md").is_file())


class GroqBackendTests(unittest.TestCase):
    def test_groq_tool_selection_and_schema_are_separate(self):
        from langchain_core.tools import tool
        from langchain_groq import ChatGroq
        from scout.models import Plan

        payloads = []

        def respond(request):
            payload = json.loads(request.content)
            payloads.append(payload)
            message = {"role": "assistant"}
            if "response_format" in payload:
                message["content"] = '{"fields":[]}'
            else:
                message["tool_calls"] = [{
                    "id": "call-1", "type": "function", "function": {
                        "name": "search_jobs", "arguments": '{"title":"Software Engineer","page":1}'
                    }
                }]
            return httpx.Response(200, json={
                "id": "mock-completion", "object": "chat.completion", "created": 0,
                "model": "openai/gpt-oss-20b",
                "choices": [{"index": 0, "message": message,
                             "finish_reason": "tool_calls" if "tool_calls" in message else "stop"}],
            })

        @tool
        def search_jobs(title: str, page: int) -> int:
            """Select a jobs page."""
            return 0

        request = Request(role="Software Engineer", location="United States", country="us",
                          workplace="remote")
        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            model = Model(ChatGroq(model="openai/gpt-oss-20b", api_key="mock-key",
                                   reasoning_effort="low", http_client=client))
            self.assertEqual(model.intake(request, []).fields, [])
            self.assertEqual(model.choose(request, Plan(titles=[request.role]), 0, [], search_jobs),
                             [{"title": request.role, "page": 1}])
        self.assertEqual(payloads[0]["response_format"]["type"], "json_schema")
        self.assertNotIn("tools", payloads[0])
        self.assertNotIn("response_format", payloads[1])
