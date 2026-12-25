# backend/

Python 3.10+, standard library only. Run every command from this folder.

```
message ─▶ ai/ ─▶ tickets.db ─▶ you approve ─▶ git/ ─▶ Codebase / GitLab
```

| Folder | Job | Owner |
| :-- | :-- | :-- |
| `ai/` | Message → tickets with Gemini 3.1 Flash Lite, saved as `pending` | ai ↔ db |
| `ai/intent/` | The rules the AI follows, in plain Markdown. Every `.md` here is sent to the model, in name order. Edit these, not the code | ai ↔ db |
| `db/` | SQLite queue, review commands, the shared `tickets` table | ai ↔ db |
| `git/codebase/` | `approved` rows → Codebase | db ↔ tracker |
| `git/gitlab/` | `approved` rows → GitLab issues | db ↔ tracker |

```bash
export GEMINI_API_KEY=...            # PowerShell: $env:GEMINI_API_KEY="..."
python -m ai "login is broken AGAIN!! rahul can you look, urgent"
python -m db list
python -m db approve all
python test_handoff.py               # offline check, no API call
```

| Env var | Default | What |
| :-- | :-- | :-- |
| `GEMINI_API_KEY` | none | Key from [Google AI Studio](https://aistudio.google.com/apikey) |
| `GEMINI_MODEL` | `gemini-3.1-flash-lite` | Model used by `ai/`. `gemma-4-26b-a4b-it` also works (free only, slower) |
| `GEMINI_THINKING` | `minimal` | How much the model reasons first: `minimal` (fastest), `low`, `medium`, `high`. Empty = model default |
| `TICKETS_DB` | `tickets.db` | SQLite file path |

Hand-off rules for the tracker side: [`git/README.md`](git/README.md).
