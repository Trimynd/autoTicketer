# frontend/

The autoTicketer web app (React + Vite). Write a message, the AI drafts tickets from your template, fix anything, approve. Approved tickets are saved to the backend's SQLite queue, and the queue board shows them until the sync sends them to Codebase.

## Run it

Two terminals:

```bash
# 1. the API (from the repo root)
cd backend && python -m api          # http://127.0.0.1:8000

# 2. the app
cd frontend && npm install && npm run dev   # http://localhost:5173
```

Vite forwards `/api` to the Python API, so open http://localhost:5173.

## Files

| File | What |
| :-- | :-- |
| `src/App.tsx` | Layout and state: drafts, approve, polling the queue every 4 s |
| `src/Composer.tsx` | Message box (`Ctrl+Enter` drafts) |
| `src/DraftPass.tsx` | One editable draft ticket (`Ctrl+Enter` inside it approves) |
| `src/Board.tsx` | The queue: status filters; a row whose status changes stays lit until you hover or focus it |
| `src/template.ts` | Splits a description into its template sections and back |
| `src/api.ts` | Calls to the backend API |
| `src/styles.css` | All styling and design tokens |
