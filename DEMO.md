# Walkthrough outline · 2 minutes 30 seconds

Run from the repository root. Use your own words while sharing your screen. Leave credentials and private account screens out of view.

| Time | Screen | Explain |
| --- | --- | --- |
| 0:00–0:20 | README graph | The scout turns a hiring request into an auditable market brief. Point to the two routing decisions and explain why retries depend on relevance. |
| 0:20–0:48 | Terminal, direct run | Run the first command below. Show that a specific role and city proceed without a question. Open the Markdown and point to the source label, a finding's supporting IDs, and the corresponding evidence rows. |
| 0:48–1:20 | Terminal, ambiguous run | Run the second command. Enter `Engineer` and `Austin, TX`. The graph keeps Austin and asks for the discipline again. Enter `Mechanical Engineer`. Show the two bounded broadenings and the small sample caveat. |
| 1:20–1:56 | `scout/graph.py` | Find `clarify`, `search_jobs` and `enough`. Explain the thread ID, how `Command(resume=...)` passes answers back, and why tool inputs stay within approved search bounds. |
| 1:56–2:30 | `scout/report.py` and tests | Explain salary midpoint, median and coverage. Mention the 216-posting test, missing data, and how job ads measure hiring activity while candidate supply needs separate evidence. |

```sh
python -m scout --demo --role "Data Analyst" --location "Bangalore" --country in --out runs/clear
python -m scout --demo --role "Engineer" --location "Texas" --country us --out runs/ambiguous
python -m unittest discover -s tests -v
```

The bundled recordings of output in `samples/` use fictional fixtures. The README includes live commands for Groq and Ollama using the public Jobicy remote feed. A submitted walkthrough can show the saved JSON and Markdown under samples/live, including the two clarification answers and any provider warnings. Verify your live source and outputs before sharing them.
