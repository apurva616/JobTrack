# JobTrack

JobTrack is a job application tracker built with Flask, SQLite, HTML, CSS and JavaScript. It keeps job applications and interview details in one place.

## Features

- Create an account and log in with securely hashed passwords.
- Add, edit, search, filter and sort job applications.
- Search by company, position, location or application status.
- View Applied, Interview, Offers and Rejected applications from the sidebar.
- Delete an application and undo the most recent deletion for 60 seconds. Associated interview records are restored too.
- Schedule and manage interviews.
- View application totals, status breakdowns and weekly activity.
- Export applications as a CSV file.
- Follow your computer's light or dark appearance by default, or choose a theme in Settings.

## Requirements

- Python 3.10 or newer
- The packages listed in `requirements.txt`

## Setup on Windows

Open a terminal in the project folder and run:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python app.py
```

If PowerShell blocks activation, use Command Prompt instead:

```bat
.venv\Scripts\activate.bat
```

## Setup on macOS or Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python app.py
```

Then open <http://127.0.0.1:5000> in your browser. The app creates `jobtrack.db` and a local `.env` file with a secret key the first time it runs. Keep `.env` private; it is excluded from Git.

## Updating an existing copy

Stop the server before replacing project files. Keep a backup of `jobtrack.db` and `.env`. Copy both files into the updated project folder before starting it. Existing accounts and applications are stored in `jobtrack.db`.

## Project structure

```text
app.py                 Flask routes, validation and database setup
requirements.txt       Python dependencies
templates/             Jinja HTML templates
static/css/            Page styles and shared theme styles
static/js/theme.js     System-aware light/dark theme
static/images/         Icons and decorative images
README.md              Setup and project notes
```

## Security notes

- Passwords are stored as hashes, not plain text.
- POST forms use CSRF protection.
- Database queries use parameters.
- Application and interview records are scoped to the signed-in user.
- The built-in login attempt limit is stored in memory and resets when the server restarts.
- For public deployment, use HTTPS, a production WSGI server, and set `COOKIE_SECURE=1`.
