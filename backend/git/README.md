# git/: db → issue trackers

One folder per tracker. Each one reads approved tickets from the SQLite queue
and creates them in its tracker.

| Folder | Tracker |
| :-- | :-- |
| [`codebase/`](codebase/) | Codebase (codebasehq.com) |
| [`gitlab/`](gitlab/) | GitLab issues |

## What you get

Use `db/store.py`: `store.connect()` opens `tickets.db` (or `$TICKETS_DB`).
Rows to send are `store.list_tickets(conn, "approved")`. Each row has:

| Column | Values |
| :-- | :-- |
| `id` | Queue id (not the tracker's number) |
| `summary` | Never empty |
| `description` | May be empty |
| `type` | `bug`, `enhancement`, `task` |
| `priority` | `critical`, `high`, `normal`, `low` |
| `assignee` | A name as typed in the message, or `NULL` (map it to a tracker user) |
| `user_id` | Who approved it (`users.id`), or `NULL` for rows made with the CLI |

## What you write back

On success: `status = 'created'`, `codebase_ticket_id = <ticket number>`.
On failure: `status = 'failed'`, `error = <what went wrong>`. `python -m db approve <id>` sends it again.

Don't touch rows in any other status. If you need a new column or status, change
`db/store.py` together with the ai/ side, since both sides depend on it.
