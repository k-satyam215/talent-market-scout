import json
import unittest
from uuid import uuid4

import httpx
from langchain_ollama import ChatOllama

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

    def test_ollama_schema_and_tool_flow(self):
        schemas = []
        choices = []
        requests = []

        def respond_ollama(request):
            payload = json.loads(request.content)
            shape = payload.get("format")
            message = {"role": "assistant", "content": ""}
            if shape:
                fields = shape["properties"]
                schemas.append(set(fields))
                if "fields" in fields:
                    answer = {"fields": []}
                elif "titles" in fields:
                    answer = {"titles": ["Software Engineer"], "days": 7, "target": 10}
                elif "findings" in fields:
                    answer = {"findings": [{"id": "1", "relevant": True, "skills": ["Python"]}]}
                else:
                    answer = {"summary_sentences": ["The feed includes a remote engineering role.",
                                                     "The sample is too small for a market estimate."]}
                message["content"] = json.dumps(answer)
            else:
                name = payload["tools"][0]["function"]["name"]
                choices.append(name)
                message["tool_calls"] = [{"function": {"name": name, "arguments": {
                    "title": "Software Engineer", "page": 1
                }}}]
            return httpx.Response(200, json={"model": "test", "message": message, "done": True})

        def respond_jobs(request):
            requests.append(request)
            return httpx.Response(200, json={"jobs": [{
                "id": 1, "jobTitle": "Software Engineer", "jobGeo": "Anywhere",
                "jobExcerpt": "Python", "url": "https://jobicy.com/jobs/example",
                "salaryMin": 30000, "salaryMax": 45000, "salaryPeriod": "yearly",
                "salaryCurrency": "CAD",
            }]})

        chat = ChatOllama(model="test", base_url="http://127.0.0.1:11434",
                          sync_client_kwargs={"transport": httpx.MockTransport(respond_ollama)})
        with httpx.Client(transport=httpx.MockTransport(respond_jobs)) as client:
            result = build_graph(Jobicy(client), Model(chat)).invoke(
                {"request": Request(role="Software Engineer", location="United States", country="us",
                                    workplace="remote")},
                {"configurable": {"thread_id": str(uuid4())}},
            )
        brief = result["brief"]
        self.assertEqual(brief["run_notes"]["postings_analysed"], 1)
        self.assertEqual(len(requests), 1)
        self.assertEqual(choices, ["search_jobs"] * 3)
        self.assertIn({"findings"}, schemas)
        self.assertIn("Python".lower(), brief["recommendations"]["skills"])
        self.assertIn("0 of 1 postings", next(i["finding"] for i in brief["insights"]
                                              if "usable disclosed pay" in i["finding"]))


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
