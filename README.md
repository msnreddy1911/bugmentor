# BugMentor AI — Interactive Code & Screenshot Debugger

A full-stack web application styled in a warm **Terracotta Craft** editorial theme that helps students debug broken code, terminal errors, and uploaded screenshots simultaneously—complete with progressive hints, clean fixes, and a relational SQLite database tracking recurring mistake patterns.

---

## Tech Stack

| Layer | Technology | Purpose |
| :--- | :--- | :--- |
| **Frontend** | HTML5, CSS3, Vanilla JavaScript (ES6) | Tactile Terracotta Craft workbench with code input + image upload/paste |
| **Backend** | Python 3 + Flask | REST API handling `multipart/form-data` (code + error + screenshot) |
| **Database** | SQLite (`sqlite3`) | Two normalized tables (`debug_sessions` & `mistake_patterns`) with foreign keys |
| **AI Engine** | Google Gemini API (`gemini-3.5-flash-lite`) | Multimodal code + screenshot analysis + offline error-pattern fallback |

---

## Project Structure

```text
bugmentor/
├── app.py                 # Flask application & REST API endpoints
├── database.py            # SQLite schema initialization & CRUD queries
├── debugger_engine.py     # Multimodal Gemini integration + offline fallback
├── requirements.txt       # Python dependencies
├── .env.example           # Environment variable template
├── .gitignore             # Git ignore rules
├── templates/
│   └── index.html         # Single-page application shell
└── static/
    ├── css/
    │   └── style.css      # Terracotta Craft stylesheet
    └── js/
        └── app.js         # Frontend controller (drag/drop, paste, history, analytics)
```

---

## Quick Start

### 1. Install dependencies
```bash
cd bugmentor
pip install -r requirements.txt
```

### 2. Run the application
```bash
python app.py
```
Open **http://127.0.0.1:5001** in your browser.
*(Runs on port `5001` by default so it won't conflict if your first project is running on port `5000`.)*

### 3. Connect Gemini AI (Optional)
Click **API Settings** in the top-right corner and paste your free Google AI Studio Gemini API key (or copy `.env.example` to `.env` and set `GEMINI_API_KEY=`). Without a key, the app runs in local fallback mode automatically.

---

## Database Schema (SQLite)

Created automatically at `instance/bugmentor.db`:

1. **`mistake_patterns`**: Stores `id`, `tag_name` (UNIQUE), `category`, `occurrence_count`, `prevention_tip`, and `last_seen_at`.
2. **`debug_sessions`**: Stores `id`, `title`, `language`, `code`, `error_message`, `image_filename`, `root_cause`, `explanation`, `progressive_hint`, `fixed_code`, `pattern_id` (foreign key referencing `mistake_patterns.id`), `is_resolved`, `engine`, and `created_at`.

To inspect rows from Windows PowerShell:
```powershell
python -c "import sqlite3; c=sqlite3.connect('instance/bugmentor.db'); print('\n'.join(str(r) for r in c.execute('SELECT id, title, language, is_resolved FROM debug_sessions').fetchall()))"
```
