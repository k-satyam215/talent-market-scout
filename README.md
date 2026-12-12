# Talent Market Scout

Turn a remote hiring request into a market brief with posting-level evidence. Live runs use **Groq** for model inference and the **Jobicy** public API for job postings. The scout writes a readable Markdown brief and a validated JSON brief.

## Setup

Requires Python 3.11+. From the repository root on Windows PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

On macOS/Linux use `.venv/bin/python` and `cp .env.example .env`. Set `GROQ_API_KEY` in `.env` using a key from the [Groq Console](https://console.groq.com/keys). This is the only credential. A Groq Free account can run within its [usage limits](https://console.groq.com/docs/rate-limits). Keep `.env` private.

## Run a live search

```powershell
.\.venv\Scripts\python.exe -m scout --llm groq --role "Software Engineer" --location "United States" --country us --workplace remote --out runs/test-live
```

Open `runs/test-live/brief.md` and `runs/test-live/brief.json`. The CLI defaults to Groq and uses `openai/gpt-oss-20b`. It sends the request and public posting excerpts to Groq. Jobicy requires no account or key. Its seven-day feed covers remote work eligibility. Country helps select the eligibility region and default pay currency. For India the search uses APAC and worldwide ads, and the relevance step checks eligibility against the request.

The [saved live clear brief](samples/live/clear/brief.md) reviewed 67 relevant postings out of 68 unique fetched. The [saved live clarification brief](samples/live/ambiguous/brief.md) includes the role and location answers for the initial request “Engineer, Texas.” Counts vary with the feed and search. Both briefs include source URLs and run notes.

## Rehearse without an API key

```powershell
.\.venv\Scripts\python.exe -m scout --demo --role "Data Analyst" --location "Bangalore" --country in --out runs/demo-clear
.\.venv\Scripts\python.exe -m scout --demo --role Engineer --location Texas --country us --out runs/demo-clarification
```

For the second command, enter `Engineer` and `Austin, TX`. The agent keeps Austin and asks only for the role again. Enter `Mechanical Engineer` to finish. Demo mode uses fixed fictional postings. Its reproducible briefs are in [samples/clear](samples/clear) and [samples/ambiguous](samples/ambiguous).

## Graph

```mermaid
flowchart LR
    Start([Start]) --> Intake
    Intake -->|ambiguous| Clarify
    Intake -->|clear| Plan
    Clarify -->|unresolved| Clarify
    Clarify -->|resolved| Plan
    Plan --> Fetch --> Analyse
    Analyse -->|below relevant target and retries remain| Broaden --> Fetch
    Analyse -->|target reached or retries exhausted| Report --> End([End])
```

- **Intake and clarify** use ambiguity rules and a model check. The graph asks one or two questions and resumes with `Command(resume=...)` on the same in-memory checkpoint thread.
- **Plan and fetch** keep search terms within the approved plan. The model selects bounded search tool calls. Jobicy broadening explores equivalent titles or available cursor pages within the same seven-day feed. There may be up to two broadenings.
- **Analyse and report** classify groups of at most 20. Structured output and tool selection use separate model calls. Failed classifications are counted as unclassified and excluded from findings. Python computes statistics and Pydantic validates the brief.

## Read the findings

- **Demand** counts unique relevant ads in the bounded sample. Employer and recency counts also describe this sample.
- **Pay** uses the midpoint of each valid disclosed range. The agent shows the median and inclusive quartiles at three usable ranges and recommends a band at five. Monthly figures use 12 months and full-time hourly figures use 2,080 hours. Pay is grouped in the country's default currency or the currency from `--currency`, without currency conversion.
- **Skills** come from posting excerpts. The agent normalizes configured aliases and counts each skill once per ad. Sparse excerpts and unknown aliases can reduce coverage.
- **Confidence** is High with at least 30 supporting ads and 60% coverage, Medium with at least 10 and 25%, and Low otherwise. Fetch or analysis warnings cap High at Medium. The pay denominator is relevant ads.
- **Outlook** measures posting pressure. “Hard to fill” requires reaching the sample target, 15 or more recent postings and at least 10 employers. Otherwise the current heuristic uses “Competitive,” with a caveat for thin samples. Candidate supply and time to fill require separate evidence.

## Verification

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

The 12 tests cover fixture export without keys, direct and interrupted flows, re-prompting, a 216-posting batch case, malformed classifications, salary normalization, Jobicy pagination and transient failures, and mocked Groq tool calling and structured output. The saved live runs include any fallback warnings. See the [engineering write-up](WRITEUP.md) and [video walkthrough outline](DEMO.md).
