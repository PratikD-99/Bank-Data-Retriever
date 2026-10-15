# Frontend

A small chat page for Bank Data Retriever. It is plain HTML, CSS and JavaScript (no build step) and talks to the backend only through its HTTP API. It holds no API keys and no data.

## Run it

You need two terminals.

**Terminal 1: the backend** (from the `backend/` folder, with the virtual environment active)
```bash
uvicorn app.api.main:app --reload --port 8000
```

**Terminal 2: the frontend** (from this `frontend/` folder)
```bash
python -m http.server 5500
```

Open http://localhost:5500 in your browser.

## Configuration

The backend address is the `API_URL` constant at the top of `app.js` (default `http://127.0.0.1:8000`).

The backend only accepts requests from known frontend addresses (CORS). By default these are localhost ports 5500, 3000, 5173 and 8080. To serve the page from another address, set `FRONTEND_ORIGINS` in `backend/.env`.

## What it shows

- Chat bubbles for the conversation
- A follow-up question from the system when your question is unclear
- For answers: a one-line description, the rows in a table, and an expandable "SQL used" section
- A clear message when the data cannot answer a question, or when something goes wrong
- "New chat" starts a fresh conversation

## Files

```
frontend/
├── index.html   # page structure
├── style.css    # styling (follows the system light/dark setting)
├── app.js       # chat logic and API calls
└── README.md
```
