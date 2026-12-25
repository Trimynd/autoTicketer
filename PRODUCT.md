# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Stack

React + Vite in `frontend/` (user's choice). Python standard-library backend in `backend/` serves a JSON API; Vite proxies `/api` to it in development.

## Users

The team's own developers, and only them. They are mid-work, usually with chat, the repo and the issue tracker open alongside, and want a bug report or request someone just sent turned into a proper ticket without retyping it. Comfortable with dense, keyboard-driven tools.

## Product Purpose

autoTicketer turns a messy message ("login is broken AGAIN!! rahul pls look") into clean tickets filled into the team's ticket template, lets a developer check and edit them, and on approval saves them to a queue that is then sent to the issue tracker. Success: a ticket worth filing exists seconds after the message was pasted, with nothing retyped and nothing filed that a human did not approve.

## Positioning

The AI drafts, a human approves, and nothing reaches the tracker unapproved. Drafts follow the team's own template and rules, which live as plain Markdown in `backend/ai/intent/` and are edited without code.

## Operating Context

- Flow: write or paste a message, the AI fills the ticket template into one or more draft tickets (not saved), the developer edits fields if needed, clicks Approve, the ticket is saved to the SQLite queue as `approved`, and a separate sync (owned by another teammate, `backend/git/`) sends approved tickets to Codebase (and possibly GitLab) and writes back `created` with the tracker's ticket number, or `failed` with an error.
- One message can yield several tickets, or none when nothing is actionable.
- The AI call takes about 1–3 seconds (Gemini 3.1 Flash Lite).

## Capabilities and Constraints

- Ticket fields: summary (under 80 chars), description (filled from the template for its type), type (`bug`, `enhancement`, `task`), priority (`critical`, `high`, `normal`, `low`), assignee (a name or empty).
- Queue statuses after approval: `approved` (waiting to be sent), `created` (in the tracker, with its number), `failed` (with an error; can be re-approved).
- Allowed values are defined once in `backend/db/store.py`.
- Undecided: whether each ticket goes to Codebase, GitLab or both. No user accounts or auth yet.

## Brand Commitments

Name: autoTicketer. The README art (dark ground with amber, mint and coral) is explicitly not binding for the app; the user left the app's look open.

## Evidence on Hand

No real tickets, screenshots or users yet. Any example messages and tickets shown in the UI are illustrative.

## Product Principles

1. Nothing reaches the tracker without a human approval.
2. Never make the developer retype what the message already said.
3. Fast enough to use mid-conversation: paste, glance, approve.
4. The team's template and rules are the source of truth for what a good ticket is.
