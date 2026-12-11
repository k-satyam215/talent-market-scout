import os
import unittest
from datetime import date
from unittest.mock import patch
from uuid import uuid4

import httpx
from langgraph.types import Command

from scout.demo import FixtureJobs, FixtureModel
from scout.graph import build_graph
from scout.jobs import Adzuna, JobsUnavailable
from scout.models import Batch, Finding, Plan, Posting, Request
from scout.report import markdown, midpoint


def config():
    return {"configurable": {"thread_id": str(uuid4())}}


class GraphTests(unittest.TestCase):
    def setUp(self):
        self.graph = build_graph(FixtureJobs(), FixtureModel(), clock=lambda: date(2026, 12, 11))

    def test_clear(self):
        result = self.graph.invoke({"request": Request(role="Data Analyst", location="Bangalore",
                                                       country="in")}, config())
        brief = result["brief"]
        self.assertFalse(result.get("__interrupt__"))
        self.assertEqual(brief["run_notes"]["postings_analysed"], 36)
        self.assertEqual(brief["run_notes"]["broadenings"], 0)
        self.assertIn("postgresql", brief["recommendations"]["skills"])
        self.assertEqual(brief["recommendations"]["salary_band"]["currency"], "INR")
        self.assertEqual(brief["run_notes"]["clarifications"], [])

    def test_resume_and_reprompt(self):
        thread = config()
        first = self.graph.invoke({"request": Request(role="Engineer", location="Texas",
                                                      country="us")}, thread)
        self.assertEqual(set(first["__interrupt__"][0].value["questions"]), {"role", "location"})
        second = self.graph.invoke(Command(resume={"role": "Engineer", "location": "Austin, TX"}), thread)
        self.assertEqual(set(second["__interrupt__"][0].value["questions"]), {"role"})
        final = self.graph.invoke(Command(resume={"role": "Mechanical Engineer"}), thread)
        self.assertEqual(final["request"].location, "Austin, TX")
        self.assertEqual(final["brief"]["run_notes"]["broadenings"], 2)
        self.assertEqual(final["brief"]["run_notes"]["postings_analysed"], 8)
        self.assertTrue(final["brief"]["run_notes"]["below_target"])
        self.assertEqual(len(final["brief"]["run_notes"]["clarifications"]), 3)

    def test_large_sample(self):
        batch_sizes = []

        class ManyJobs(FixtureJobs):
            def search(self, request, title, days, page):
                rows = super().search(request, title, days, 1)
                return [p.model_copy(update={"id": f"{page}-{p.id}-{i}",
                                             "description": p.description + f" Slot {page}-{i}."})
                        for i in range(3) for p in rows]

        class ManyModel(FixtureModel):
            def plan(self, request):
                return Plan(titles=[request.role], target=240)

            def choose(self, request, plan, stage, used, tool):
                return [{"title": request.role, "page": 1}, {"title": request.role, "page": 2}]

            def analyse(self, request, postings):
                batch_sizes.append(len(postings))
                return Batch(findings=[Finding(id=p.id, relevant=True, skills=["Postgres", "PostgreSQL"])
                                       for p in postings])

        result = build_graph(ManyJobs(), ManyModel()).invoke(
            {"request": Request(role="Data Analyst", location="London", country="gb")}, config()
        )["brief"]
        self.assertEqual(result["run_notes"]["postings_analysed"], 216)
        self.assertLessEqual(max(batch_sizes), 20)
        skill = next(i for i in result["insights"] if i["finding"].startswith("postgresql"))
        self.assertEqual(skill["postings"], 216)

    def test_malformed_analysis_excludes_unverified_postings(self):
        class BadModel(FixtureModel):
            def analyse(self, request, postings):
                return Batch(findings=[Finding(id="invented", relevant=True, skills=["invented"])])

        result = build_graph(FixtureJobs(), BadModel()).invoke(
            {"request": Request(role="Data Analyst", location="London", country="gb")}, config()
        )["brief"]
        self.assertEqual(result["run_notes"]["unclassified"], 36)
        self.assertEqual(result["run_notes"]["postings_analysed"], 0)
        self.assertEqual(result["evidence"], [])

    def test_empty_source(self):
        result = self.graph.invoke({"request": Request(role="Optical Engineer", location="Bath",
                                                       country="gb")}, config())["brief"]
        self.assertEqual(result["run_notes"]["broadenings"], 2)
        self.assertIsNone(result["recommendations"]["salary_band"])

    def test_report_markdown_preserves_evidence(self):
        from scout.models import Brief
        output = self.graph.invoke({"request": Request(role="Data Analyst", location="London",
                                                       country="gb")}, config())
        rendered = markdown(Brief.model_validate(output["brief"]))
        self.assertIn("fixture-001", rendered)
        self.assertIn("Synthetic fixtures", rendered)


class SourceTests(unittest.TestCase):
    @patch.dict(os.environ, {"ADZUNA_APP_ID": "test", "ADZUNA_APP_KEY": "test"})
    def test_rate_limit_timeout_then_success(self):
        calls = []

        def response(request):
            self.assertEqual(request.url.params["where"], "Austin, TX")
            calls.append(request.url.path)
            if len(calls) == 1:
                return httpx.Response(429, headers={"Retry-After": "1"})
            if len(calls) == 2:
                raise httpx.ReadTimeout("mock timeout")
            return httpx.Response(200, json={"results": [{"id": "1", "title": "Engineer",
                                                          "salary_min": "oops",
                                                          "salary_max": 100000}]})

        with httpx.Client(transport=httpx.MockTransport(response)) as client:
            delay = []
            items = Adzuna(client, delay.append).search(
                Request(role="Mechanical Engineer", location="Austin, TX", country="us"),
                "Mechanical Engineer", 30, 1,
            )
        self.assertEqual(delay, [1, 1])
        self.assertEqual(len(calls), 3)
        self.assertIsNone(items[0].salary_min)
        self.assertTrue(items[0].predicted)

    @patch.dict(os.environ, {"ADZUNA_APP_ID": "test", "ADZUNA_APP_KEY": "test"})
    def test_api_error_excludes_credentials(self):
        with httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(401))) as client:
            with self.assertRaisesRegex(JobsUnavailable, r"^Adzuna search failed \(HTTP 401\)\.$"):
                Adzuna(client).search(Request(role="Data Analyst", location="London", country="gb"),
                                       "Data Analyst", 30, 1)

    def test_salary_normalization(self):
        hourly = Posting(id="1", title="Engineer", salary_min=30, salary_max=50,
                         salary_period="hour", predicted=False, full_time=True)
        self.assertEqual(midpoint(hourly), 83200)
        self.assertIsNone(midpoint(hourly.model_copy(update={"full_time": False})))
        self.assertIsNone(midpoint(hourly.model_copy(update={"predicted": True})))
        self.assertIsNone(midpoint(hourly.model_copy(update={"salary_max": 10})))
        self.assertEqual(midpoint(hourly.model_copy(update={"salary_period": "month"})), 480)
