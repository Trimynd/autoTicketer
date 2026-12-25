<div align="center">

<img src="assets/hero.svg" alt="autoTicketer: messy messages go into a machine and come out as clean, stamped tickets" width="100%">

<br>

<a href="#-what-it-is"><img src="https://img.shields.io/badge/status-early_development-FFC145?style=for-the-badge&labelColor=14161B" alt="Status: early development"></a>
<a href="#-contributing"><img src="https://img.shields.io/badge/PRs-welcome-6FDDB0?style=for-the-badge&labelColor=14161B" alt="PRs welcome"></a>
<a href="https://github.com/Trimynd/autoTicketer/issues"><img src="https://img.shields.io/badge/ideas-open_an_issue-FF8A65?style=for-the-badge&labelColor=14161B" alt="Ideas: open an issue"></a>

<h3>
  <a href="#-what-it-is">What it is</a>
  <span> · </span>
  <a href="#-getting-started">Getting started</a>
  <span> · </span>
  <a href="#-contributing">Contributing</a>
</h3>

</div>

<br>

## 🎫 What it is

Someone types *"login is broken AGAIN!!"* into a chat. Someone else has to turn that into a ticket with a title, labels and a status. **autoTicketer** aims to do that turn for you.

<table>
  <tr>
    <th width="50%">What comes in</th>
    <th width="50%">What comes out</th>
  </tr>
  <tr>
    <td><code>login is broken AGAIN!!</code></td>
    <td><b>Login fails on submit</b><br><code>bug</code> <code>urgent</code> · <i>open</i></td>
  </tr>
  <tr>
    <td><code>can we get dark mode pls</code></td>
    <td><b>Add a dark theme</b><br><code>feature</code> <code>ui</code> · <i>open</i></td>
  </tr>
  <tr>
    <td><code>export gives me 0 rows??</code></td>
    <td><b>CSV export is empty</b><br><code>bug</code> <code>data</code> · <i>open</i></td>
  </tr>
</table>

> [!NOTE]
> Early days: messages already become tickets in a local queue. Sending them to Codebase is next.

## 🚀 Getting started

```bash
git clone https://github.com/Trimynd/autoTicketer.git
cd autoTicketer
```

Needs Python 3.10+ and nothing else to install. Get a key at [Google AI Studio](https://aistudio.google.com/apikey).

```bash
cd backend
export GEMINI_API_KEY=...            # PowerShell: $env:GEMINI_API_KEY="..."
python -m ai "login is broken AGAIN!! rahul can you look, urgent"
python -m db list                    # review what the AI made
python -m db approve all             # or: python -m db approve 3 5
python test_handoff.py               # check without calling the API
```

The web app: run `python -m api` in `backend/`, then `npm install && npm run dev` in `frontend/`, and open http://localhost:5173. Details in [`frontend/README.md`](frontend/README.md).

### 🗂️ How it fits together

```
message ─▶ ai/ ─▶ tickets.db ─▶ you approve ─▶ git/ ─▶ Codebase / GitLab
```

```
autoTicketer/
├── backend/            Python, see backend/README.md
│   ├── ai/             message → tickets (Gemini)             ✅
│   ├── db/             SQLite queue + review commands          ✅
│   └── git/
│       ├── codebase/   approved rows → Codebase                in progress
│       └── gitlab/     approved rows → GitLab issues           in progress
├── frontend/           web app (React + Vite)                  ✅
└── assets/             README images
```

Folders talk only through the `tickets` table in [`backend/db/store.py`](backend/db/store.py), so each one can be worked on separately. Change that table only together.

## 🤝 Contributing

| Step | Command |
| :--: | :------ |
| **1** · Branch off `main` | `git switch -c your-branch` |
| **2** · Commit your change | `git commit -m "Describe your change"` |
| **3** · Push it | `git push -u origin your-branch` |
| **4** · Open a pull request | into `main` on GitHub |

Found a bug or have an idea? [Open an issue](https://github.com/Trimynd/autoTicketer/issues).

<br>

<div align="center">

<img src="assets/roll.svg" alt="" width="100%">

<sub>Built by <a href="https://github.com/Trimynd">Trimynd</a></sub>

</div>
