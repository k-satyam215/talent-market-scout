import re
from collections import Counter
from datetime import date, timedelta
from statistics import median, quantiles

from .jobs import CURRENCIES
from .models import Brief, Insight

ALIASES = {"postgres": "postgresql", "postgre sql": "postgresql",
           "powerbi": "power bi", "ms excel": "excel", "microsoft excel": "excel",
           "js": "javascript", "ts": "typescript", "k8s": "kubernetes"}


def skill_key(skill):
    key = re.sub(r"\s+", " ", skill.strip().casefold())
    return ALIASES.get(key, key)


def midpoint(posting):
    low, high = posting.salary_min, posting.salary_max
    factors = {"year": 1, "month": 12, "hour": 2080}
    if (posting.predicted or not low or not high or not 0 < low <= high
            or posting.salary_period not in factors
            or (posting.salary_period == "hour" and not posting.full_time)):
        return None
    return (low + high) / 2 * factors[posting.salary_period]


def make_brief(state, model):
    request = state["request"]
    relevant = [(p, state["findings"][p.id]) for p in state["postings"]
                if p.id in state["findings"] and state["findings"][p.id].relevant]
    postings = [p for p, _ in relevant]
    skills, employers = {}, {}
    recently_posted, dates, pay = [], [], {}
    currency = request.currency or CURRENCIES[request.country]
    as_of = date.fromisoformat(state["as_of"])
    for p, finding in relevant:
        for skill in sorted({skill_key(s) for s in finding.skills} - {""}):
            skills.setdefault(skill, []).append(p.id)
        if p.employer.strip():
            employers.setdefault(p.employer.strip().casefold(), []).append(p)
        try:
            day = date.fromisoformat(p.created[:10])
        except ValueError:
            pass
        else:
            if day <= as_of:
                dates.append(p.id)
                if day >= as_of - timedelta(days=6):
                    recently_posted.append(p.id)
        value = midpoint(p)
        if value is not None and (p.salary_currency or CURRENCIES[request.country]) == currency:
            pay[p.id] = value

    ids = [p.id for p in postings]
    total = len(ids)
    insights = []

    def add(finding, evidence, coverage=1.0):
        n = len(evidence)
        confidence = ("High" if n >= 30 and coverage >= 0.6 else
                      "Medium" if n >= 10 and coverage >= 0.25 else "Low")
        if state["unclassified"] or state["errors"]:
            confidence = "Medium" if confidence == "High" else confidence
        insights.append(Insight(finding=finding, confidence=confidence,
                                postings=n, evidence_ids=evidence))

    add(f"{total} relevant unique postings reviewed in this run.", ids)
    add(f"{len(recently_posted)} of {len(dates)} dated postings appeared in the last 7 days.",
        recently_posted, len(dates) / max(1, total))
    for group in sorted(employers.values(), key=lambda g: (-len(g), g[0].employer.casefold()))[:3]:
        add(f"{group[0].employer.strip()} appeared in {len(group)} of {total} postings.",
            [p.id for p in group])
    ranked_skills = sorted(skills, key=lambda s: (-len(skills[s]), s))[:5]
    for skill in ranked_skills:
        add(f"{skill} appeared in {len(skills[skill])} of {total} posting snippets.", skills[skill])


    band = None
    share = len(pay) / max(1, total)
    if total:
        add(f"{len(pay)} of {total} postings ({share:.0%}) had usable disclosed pay.", list(pay), share)
    if len(pay) >= 3:
        q1, _, q3 = quantiles(pay.values(), n=4, method="inclusive")
        center = round(median(pay.values()))
        lower, upper = round(q1), round(q3)
        add(f"Annual posting-pay midpoint median was {currency} {center:,}. "
            f"The middle 50% was {currency} {lower:,} to {upper:,}.", list(pay), share)
        if len(pay) >= 5:
            band = {"currency": currency, "period": "year", "min": lower, "max": upper}

    outlook = "Competitive"
    reason = "Candidate supply is unmeasured. Use competitive as a planning default for a thin sample."
    if total >= state["plan"].target and len(recently_posted) >= 15 and len(employers) >= 10:
        outlook = "Hard to fill"
        reason = "Recent postings across multiple employers suggest hiring pressure; verify candidate supply."
    elif total >= 15:
        reason = "Observed postings indicate employers are hiring in this market; candidate supply is unmeasured."

    summary = (f"The scout found {total} relevant postings in its bounded search for "
               f"{request.role} in {request.location}. "
               "Treat the observed demand, skills and pay as signals from this sample.")
    if total and not state["source"].startswith("Synthetic"):
        try:
            summary = " ".join(model.narrative({
                "role": request.role, "location": request.location, "outlook": outlook,
                "insights": [item.finding for item in insights],
            }).summary_sentences).strip() or summary
        except Exception:
            state = {**state, "errors": [*state["errors"], "Summary model unavailable; rendered fallback."]}
    if state["source"].startswith("Synthetic"):
        summary = "This offline rehearsal uses fictional job postings. Its figures demonstrate the reporting workflow."

    title = request.role
    if postings:
        common = Counter(p.title.strip().casefold() for p in postings).most_common(1)[0][0]
        title = next(p.title.strip() for p in postings if p.title.strip().casefold() == common)

    return Brief(
        role=request.role, location=request.location, source=state["source"], summary=summary,
        insights=insights, recommendations={"title": title, "salary_band": band, "skills": ranked_skills},
        outlook=outlook, outlook_reason=reason, evidence=postings,
        run_notes={
            "as_of": state["as_of"], "clarifications": state["clarifications"],
            "search_plan": state["plan"].model_dump(), "observed_unique": len(state["postings"]),
            "postings_analysed": total, "unclassified": state["unclassified"],
            "broadenings": state["stage"], "searches": state["searches"], "warnings": state["errors"],
            "below_target": total < state["plan"].target,
            "assumptions": [
                "Sample counts reflect the bounded source search. They do not estimate total vacancies.",
                "Salary uses advertised annualized midpoints, excludes predictions and incomplete ranges, "
                "and annualizes confirmed full-time hourly figures at 2,080 hours and monthly figures at 12 months.",
                "Pay disclosure here means a usable disclosed range. Snippets may omit pay and skills.",

                "Pay calculations use only " + currency + " ranges. No currency conversion.",
                *(
                    ["Jobicy covers only recent remote ads. Location refers to work eligibility."]
                    if state["source"].startswith("Jobicy") else []
                ),
                "Hiring outlook reflects observed posting pressure. Candidate supply and time-to-hire are unmeasured.",
            ],
        },
    )


def markdown(brief):
    def safe(value):
        value = str(value).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        return re.sub(r"([\\`*_{}\[\]|])", r"\\\1", value).replace("\n", " ")

    rec = brief.recommendations
    band = rec["salary_band"]
    salary = (f'{band["currency"]} {band["min"]:,} to {band["max"]:,} annually'
              if band else "Insufficient usable disclosures for a recommendation")
    lines = [f"# {safe(brief.role)} · {safe(brief.location)}", "",
             f"**Source:** {safe(brief.source)}", "", safe(brief.summary), "", "## Insights", ""]
    lines.extend(f"- **{i.confidence}** · {i.postings} postings · {safe(i.finding)}"
                 + (" Evidence: " + ", ".join(safe(x) for x in i.evidence_ids) if i.evidence_ids else "")
                 for i in brief.insights)
    lines += ["", "## Recommendations", "", f"- Suggested title: {safe(rec['title'])}",
              f"- Salary band: {salary}",
              "- Lead skills: " + (", ".join(map(safe, rec["skills"])) or "Insufficient evidence"),
              "", "## Hiring outlook", "", f"**{brief.outlook}** · {safe(brief.outlook_reason)}",
              "", "## Run notes", ""]
    notes = brief.run_notes
    lines += [f"- {notes['postings_analysed']} relevant out of {notes['observed_unique']} unique fetched. "
              f"{notes['unclassified']} unclassified. {notes['broadenings']} search broadenings."]
    if notes["below_target"]:
        lines.append("- The search ended below the target sample size.")
    lines += [f"- {safe(item['question'])} Answer: {safe(item['answer'])}"
              for item in notes["clarifications"]]
    lines += [f"- {safe(item)}" for item in notes["warnings"] + notes["assumptions"]]
    lines += ["", "## Evidence index", ""]
    for p in brief.evidence:
        label = f"{safe(p.id)} · {safe(p.title)} · {safe(p.employer or 'Employer undisclosed')}"
        lines.append(f"- {label}" + (f" · {safe(p.url)}" if p.url else ""))
    return "\n".join(lines) + "\n"
