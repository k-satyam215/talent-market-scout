# Walkthrough outline · 2 minutes 35 seconds

Use the saved Groq + Jobicy result and show the clarification pause in offline demo mode. Keep the .env tab closed.

| Time | Screen | Say |
| --- | --- | --- |
| 0:00–0:22 | README graph | The scout turns a hiring request into a brief with posting-level evidence. Point to the clarification and broadening decisions. |
| 0:22–0:49 | `samples/live/clear/brief.md` | The saved live run found 67 relevant postings from 68 unique ads in the Jobicy remote feed. The count describes this sample. |
| 0:49–1:09 | `samples/live/clear/brief.json` | Follow evidence ID `168527` to its job title, employer and source URL. |
| 1:09–1:42 | Terminal | Run the offline command below. Enter `Engineer`, then `Austin, TX`, then `Mechanical Engineer` at the re-prompt. Show that the city survives. |
| 1:42–2:11 | `scout/graph.py` | Show `interrupt`, `search_jobs` and `enough`. Explain checkpoint resume, bounded tool calls, batch analysis and up to two broadenings. |
| 2:11–2:35 | Test result and live Run notes | Mention 12 passing tests, 0 unclassified in the saved clear run, its built-in summary fallback and the remote-feed coverage limit. |

```powershell
.\.venv\Scripts\python.exe -m scout --demo --role Engineer --location Texas --country us --out runs/demo-clarification
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

The terminal walkthrough uses fictional fixtures. The dated saved brief is from a real Groq + Jobicy run. If you show a new live run, use the figures and warnings it actually reports.
