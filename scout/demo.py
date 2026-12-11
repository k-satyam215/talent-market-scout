"""Deterministic fictional provider for rehearsals and tests."""
from datetime import date, timedelta

from .models import Batch, Finding, Intake, Narrative, Plan, Posting


class FixtureJobs:
    name = "Synthetic fixtures (offline demo, no market claims)"

    def search(self, request, title, days, page):
        if page != 1:
            return []
        skill_sets = {
            "Data Analyst": ("SQL", "Excel", "Power BI", "Postgres"),
            "Mechanical Engineer": ("SolidWorks", "AutoCAD", "GD&T", "MATLAB"),
        }
        skills = skill_sets.get(request.role, ())
        count = 36 if request.role == "Data Analyst" else 8 if skills else 0
        salary = 650000 if request.country == "in" else 76000
        return [
            Posting(
                id=f"fixture-{i + 1:03}", title=request.role,
                employer=f"Example Employer {i % 7 + 1}", location=request.location,
                created=(date(2026, 12, 11) - timedelta(days=i % 30)).isoformat(),
                description="Skills: " + ", ".join(skills[:2 + i % 3]) + f". Team reference {i + 1}.",
                salary_min=salary + i * 1000 if i % 3 == 0 else None,
                salary_max=salary + 15000 + i * 1000 if i % 3 == 0 else None,
                salary_period="year", predicted=False, full_time=True,
            )
            for i in range(count)
        ]


class FixtureModel:
    def intake(self, request, obvious):
        return Intake(fields=obvious)

    def plan(self, request):
        return Plan(titles=[request.role], target=30)

    def choose(self, request, plan, stage, used, tool):
        return [{"title": request.role, "page": stage + 1}]

    def analyse(self, request, postings):
        return Batch(findings=[
            Finding(id=p.id, relevant=True, skills=p.description.removeprefix("Skills: ").split(". Team reference ")[0].split(", "))
            for p in postings
        ])

    def narrative(self, stats):
        return Narrative(summary_sentences=[
            "This rehearsal shows how the scout reports demand, skills and pay for the requested market.",
            "The postings are fictional and should only be used to review the workflow.",
        ])

