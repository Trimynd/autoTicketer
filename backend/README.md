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
python -m api                        # API for the web app on http://127.0.0.1:8000, also syncs to Codebase every minute
python -m git.codebase --dry-run     # what the sync would send to Codebase
python -m git.codebase               # send approved tickets to Codebase now
python -m git.codebase --every 60    # sync loop without the API
python test_codebase_sync.py         # offline sync check
claude mcp add -e AUTOTICKETER_USER=prabal --scope user autoticketer -- python D:/c_a/backend/mcp_server.py  # -e first: PowerShell drops a bare --
```

| Env var | Default | What |
| :-- | :-- | :-- |
| `GEMINI_API_KEY` | none | Key from [Google AI Studio](https://aistudio.google.com/apikey) |
| `AUTOTICKETER_USER` | none | MCP server only: whose login approved tickets go under. Use the same `TICKETS_DB` as the API |
| `GEMINI_MODEL` | `gemini-3.1-flash-lite` | Model used by `ai/`. `gemma-4-26b-a4b-it` also works (free only, slower) |
| `GEMINI_THINKING` | `minimal` | How much the model reasons first: `minimal` (fastest), `low`, `medium`, `high`. Empty = model default |
| `TICKETS_DB` | `backend/tickets.db` | SQLite file path (the default works from any folder) |
| `CODEBASE_ACCOUNT` | none | Your Codebase account (the part before `.codebasehq.com`) |
| `CODEBASE_USERNAME` | none | Codebase API username (Settings → My Profile → API credentials) |
| `CODEBASE_API_KEY` | none | Codebase API key, from the same page |
| `CODEBASE_PROJECT` | none | Project permalink tickets are created in |
| `CODEBASE_SYNC_SECONDS` | `60` | How often `python -m api` sends approved tickets to Codebase. `0` = off. Only one sync runs at a time, so a manual push never doubles a ticket |

## Security

- **Keys stay in the backend.** The browser only talks to `/api`; the API and the MCP server call Gemini and
  Codebase themselves, with keys from `backend/.env` (git-ignored), sent in headers, never in a URL. Every reply,
  error and tool result goes through `env.redact`, which hides any `*KEY*`, `*TOKEN*`, `*SECRET*`, `*PASS*` value.
- **Every route but login/logout/me needs a login.** Each person sees only their own tickets.
  Passwords: PBKDF2-SHA256, 600k rounds. Session cookie: random, stored hashed, `HttpOnly`, `SameSite=Strict`,
  7 days, and `Secure` behind an HTTPS proxy.
- **Limits:** 10 login tries per username per 15 min; 10 AI drafts per person per minute and 20,000 characters
  per message (protects the Gemini quota and bill); 1 MB per request; 30 s socket timeout.
- **Forged requests:** POSTs must be JSON, which a form on another site can't send. Replies carry `nosniff`,
  a deny-all CSP and `no-referrer`.
- **Limit the keys themselves too:** in Google Cloud, restrict the Gemini key to the Generative Language API and
  set a quota. In Codebase, use an account that can only reach the ticket project.

### Sharing it with the team

The API listens on `127.0.0.1` only. To open it to others, put a reverse proxy with HTTPS in front, never the
API itself. For example [Caddy](https://caddyserver.com), after `npm run build` in `frontend/`:

```
tickets.example.com {
    handle /api/* {
        reverse_proxy 127.0.0.1:8000
    }
    handle {
        root * /path/to/autoTicketer/frontend/dist
        try_files {path} /index.html
        file_server
    }
}
```

Caddy gets the HTTPS certificate itself and tells the API the request was HTTPS, so the cookie gets `Secure`.

Hand-off rules for the tracker side: [`git/README.md`](git/README.md).
