# Student Buddy (v3 - new design)

New in v3: landing page, gradient dashboard with daily-goal ring, icon navigation, illustrated empty states, focus-timer dial, AI chat suggestion chips, refreshed 6 themes. No database changes, so no new migration.

Django study-companion app.

Gemini is called with Python's built-in urllib (no google-genai package), so Windows Application Control has nothing to block.

Features: notes (PDF upload, search, AI-generated notes), tasks, learning tracker, career goals,
growth log with streak and daily goal, AI tests with scores and leaderboard, focus timer,
6 colour themes, and an AI study assistant (Gemini) that reads your notes and can save its
answers to your notes.

Upgrading from v1: copy your `.env` into the new folder (or keep the old folder and replace the
files), then run `python manage.py migrate`. Your existing account and data stay.

## Run locally (Windows PowerShell)
```
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env        # then open .env and put your GEMINI_API_KEY
python manage.py migrate
python manage.py createsuperuser   # optional, for /admin/
python manage.py runserver
```
Open http://127.0.0.1:8000/

## Tests
```
python manage.py test
```

## Deploy on Render
- Build command: `pip install -r requirements.txt && python manage.py collectstatic --noinput && python manage.py migrate`
- Start command: `gunicorn core.wsgi`
- Environment: `SECRET_KEY` (long random), `DEBUG=False`, `GEMINI_API_KEY`,
  `ALLOWED_HOSTS=your-app.onrender.com`, `CSRF_TRUSTED_ORIGINS=https://your-app.onrender.com`
- Note: Render's free disk is temporary, so uploaded files and SQLite data reset on redeploy.
  Use a Render Postgres database + persistent disk for real use.
