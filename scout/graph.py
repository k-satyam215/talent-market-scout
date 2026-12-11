from datetime import date
import re
from typing import TypedDict

from langchain_core.tools import tool
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from .jobs import JobsUnavailable
from .models import Finding, Plan, Posting, Request
from .report import make_brief

QUESTIONS = {"role": "Which exact role or discipline should we search for?",
             "location": "Which city or metro, or should we search the whole region?"}
GENERIC = {"", "unknown", "any", "anything", "not sure", "engineer", "analyst",
           "developer", "manager", "consultant", "designer", "specialist"}
REGIONS = {"texas", "california", "florida", "new york state", "india", "uk",
           "usa", "united states", "canada", "australia", "karnataka", "maharashtra"}
BATCH_SIZE = 20


class State(TypedDict, total=False):
    request: Request
    as_of: str
    source: str
    pending: list[str]
    clarifications: list[dict[str, str]]
    plan: Plan
    stage: int
    searches: list[dict]
    postings: list[Posting]
    findings: dict[str, Finding]
    unclassified: int
    errors: list[str]
    brief: dict


def key(value):
    return " ".join(re.findall(r"\w+", value.casefold()))


def obvious_fields(request):
    fields = []
    if key(request.role) in GENERIC:
        fields.append("role")
    region = key(request.location)
    national_remote = request.workplace == "remote" and region in {
        "india", "uk", "usa", "united states", "canada", "australia"
    }
    if region in GENERIC or (region in REGIONS and not national_remote):
        fields.append("location")
    return fields


def retry(task):
    try:
        return task()
    except Exception:
        return task()


def deduplicate(postings):
    seen_ids = set()
    seen_ads = set()
    unique = []
    for posting in postings:
        fingerprint = tuple(key(field) for field in
                            (posting.title, posting.employer, posting.location, posting.description))
        use_fingerprint = all(fingerprint)
        if posting.id in seen_ids or (use_fingerprint and fingerprint in seen_ads):
            continue
        seen_ids.add(posting.id)
        if use_fingerprint:
            seen_ads.add(fingerprint)
        unique.append(posting)
    return unique


def build_graph(jobs, model, checkpointer=None, clock=date.today):
    def intake(state):
        request = Request.model_validate(state["request"])
        obvious = obvious_fields(request)
        errors = []
        try:
            extra = retry(lambda: model.intake(request, obvious)).fields
        except Exception:
            extra = []
            errors.append("Intake model unavailable; used basic ambiguity checks.")
        return {"request": request, "source": jobs.name, "as_of": clock().isoformat(),
                "pending": list(dict.fromkeys(obvious + extra)), "clarifications": [],
                "stage": 0, "searches": [], "postings": [], "findings": {},
                "unclassified": 0, "errors": errors}

    def clarify(state):
        request = state["request"]
        pending = state["pending"]
        answers = interrupt({"questions": {field: QUESTIONS[field] for field in pending}})
        updates = {}
        transcript = state["clarifications"].copy()
        for field in pending:
            answer = str(answers.get(field, "") if isinstance(answers, dict) else "").strip()
            transcript.append({"question": QUESTIONS[field], "answer": answer})
            if 1 < len(answer) <= 120 and key(answer) not in GENERIC | REGIONS:
                updates[field] = answer
        return {"request": Request.model_validate(request.model_dump() | updates),
                "pending": [field for field in pending if field not in updates],
                "clarifications": transcript}

    def plan_search(state):
        request = state["request"]
        try:
            parsed = retry(lambda: model.plan(request))
            variants = [s.strip() for s in parsed.titles if 1 < len(s.strip()) <= 120]
            titles = list(dict.fromkeys([request.role, *variants]))[:4]
            return {"plan": Plan(titles=titles, days=parsed.days, target=parsed.target)}
        except Exception:
            return {"plan": Plan(titles=[request.role]),
                    "errors": [*state["errors"], "Planning model unavailable; used exact role."]}

    def fetch(state):
        request, plan, stage = state["request"], state["plan"], state["stage"]
        days = min(plan.days + 15 * stage, getattr(jobs, "max_days", 75))
        searches = state["searches"].copy()
        errors = state["errors"].copy()
        used = {(row["title"], row["page"], row["days"]) for row in searches}
        fetched = []

        @tool
        def search_jobs(title: str, page: int) -> int:
            """Fetch a page of postings for an approved title. Returns the number retrieved."""
            if title not in plan.titles or isinstance(page, bool) or not 1 <= page <= 4:
                return 0
            marker = title, page, days
            if marker in used:
                return 0
            used.add(marker)
            record = {"title": title, "page": page, "days": days, "stage": stage}
            try:
                rows = jobs.search(request, title, days, page)
            except JobsUnavailable as exc:
                errors.append(str(exc))
                record["error"] = str(exc)
                rows = []
            record["retrieved"] = len(rows)
            searches.append(record)
            fetched.extend(rows)
            return len(rows)

        previous_count = len(searches)
        try:
            calls = retry(lambda: model.choose(request, plan, stage, searches, search_jobs))
            for arguments in calls[:3]:
                if isinstance(arguments.get("title"), str) and type(arguments.get("page")) is int:
                    search_jobs.invoke(arguments)
        except Exception:
            errors.append("Tool selection unavailable; used a bounded default search.")
        if len(searches) == previous_count:
            options = [(title, page) for title in plan.titles for page in range(1, 5)
                       if (title, page, days) not in used]
            if options:
                title, page = options[0]
                search_jobs.invoke({"title": title, "page": page})
        return {"postings": deduplicate([*state["postings"], *fetched]), "searches": searches,
                "errors": errors}

    def analyse(state):
        request = state["request"]
        findings = state["findings"].copy()
        pending = [p for p in state["postings"] if p.id not in findings]
        errors = state["errors"].copy()
        for offset in range(0, len(pending), BATCH_SIZE):
            batch = pending[offset:offset + BATCH_SIZE]
            expected = {p.id for p in batch}

            def classify():
                result = model.analyse(request, batch)
                accepted = {finding.id: finding for finding in result.findings}
                if accepted.keys() != expected or len(result.findings) != len(batch):
                    raise ValueError("Analysis must cover every posting ID once.")
                return accepted

            try:
                findings.update(retry(classify))
            except Exception:
                errors.append(f"Analysis unavailable for a batch of {len(batch)} postings.")
        return {"findings": findings, "unclassified": len(state["postings"]) - len(findings),
                "errors": errors}

    def enough(state):
        relevant = sum(item.relevant for item in state["findings"].values())
        return "report" if relevant >= state["plan"].target or state["stage"] >= 2 else "broaden"

    graph = StateGraph(State)
    graph.add_node("intake", intake)
    graph.add_node("clarify", clarify)
    graph.add_node("plan", plan_search)
    graph.add_node("fetch", fetch)
    graph.add_node("analyse", analyse)
    graph.add_node("broaden", lambda state: {"stage": state["stage"] + 1})
    graph.add_node("report", lambda state: {"brief": make_brief(state, model).model_dump()})
    graph.add_edge(START, "intake")
    for source in ("intake", "clarify"):
        graph.add_conditional_edges(source, lambda state: "clarify" if state["pending"] else "plan",
                                    {"clarify": "clarify", "plan": "plan"})
    graph.add_edge("plan", "fetch")
    graph.add_edge("fetch", "analyse")
    graph.add_conditional_edges("analyse", enough, {"report": "report", "broaden": "broaden"})
    graph.add_edge("broaden", "fetch")
    graph.add_edge("report", END)
    if checkpointer is None:
        serde = JsonPlusSerializer(allowed_msgpack_modules=[
            (cls.__module__, cls.__name__) for cls in (Request, Plan, Posting, Finding)
        ])
        checkpointer = InMemorySaver(serde=serde)
    return graph.compile(checkpointer=checkpointer)


