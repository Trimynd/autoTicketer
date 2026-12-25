# backend/

Python 3.10+, standard library only (except `mcp_server.py`: `pip install mcp`). Run every command from this folder.

```
message ─▶ ai/ ─▶ tickets.db ─▶ you approve ─▶ git/ ─▶ Codebase / GitLab
```

| Folder | Job | Owner |
| :-- | :-- | :-- |
| `api/` | JSON API for the web app: login, draft (not saved), approve (saved as `approved`), list, retry | ai ↔ db |
| `mcp_server.py` | MCP tools for Claude and other AI apps: draft / approve / list tickets, push to Codebase, and Codebase tickets, notes, time and working hours. Writes ask you first | ai ↔ db |
| `ai/` | Message → tickets with Gemini 3.1 Flash Lite | ai ↔ db |
| `ai/intent/` | The rules the AI follows, in plain Markdown. Every `.md` here is sent to the model, in name order. Edit these, not the code | ai ↔ db |
| `db/` | SQLite queue, review commands, the shared `tickets` table | ai ↔ db |
| `git/codebase/` | `approved` rows → Codebase, then `created` (with the Codebase number) or `failed` | db ↔ tracker |
| `git/gitlab/` | `approved` rows → GitLab issues | db ↔ tracker |

```bash
export GEMINI_API_KEY=...            # PowerShell: $env:GEMINI_API_KEY="..."
python -m ai "login is broken AGAIN!! rahul can you look, urgent"
python -m db list
python -m db approve all
python test_handoff.py               # offline check, no API call
python -m db adduser prabal          # one login per person; asks for the password
python -m api                        # API for the web app on http://127.0.0.1:8000
python -m git.codebase --dry-run     # what the sync would send to Codebase
python -m git.codebase               # send approved tickets to Codebase
python test_codebase_sync.py         # offline sync check
claude mcp add autoticketer -e AUTOTICKETER_USER=prabal -- python D:/c_a/backend/mcp_server.py
```

| Env var | Default | What |
| :-- | :-- | :-- |
| `GEMINI_API_KEY` | none | Key from [Google AI Studio](https://aistudio.google.com/apikey) |
| `AUTOTICKETER_USER` | none | MCP server only: whose login approved tickets go under |
| `GEMINI_MODEL` | `gemini-3.1-flash-lite` | Model used by `ai/`. `gemma-4-26b-a4b-it` also works (free only, slower) |
| `GEMINI_THINKING` | `minimal` | How much the model reasons first: `minimal` (fastest), `low`, `medium`, `high`. Empty = model default |
| `TICKETS_DB` | `backend/tickets.db` | SQLite file path (the default works from any folder) |
| `CODEBASE_ACCOUNT` | none | Your Codebase account (the part before `.codebasehq.com`) |
| `CODEBASE_USERNAME` | none | Codebase API username (Settings → My Profile → API credentials) |
| `CODEBASE_API_KEY` | none | Codebase API key, from the same page |
| `CODEBASE_PROJECT` | none | Project permalink tickets are created in |

Hand-off rules for the tracker side: [`git/README.md`](git/README.md).
