# JobTrack

**A job application tracker built with Flask, Python, HTML, CSS and JavaScript.**

JobTrack helps users organise job applications, track their progress and manage interview schedules in one place.

**Live Demo:** https://jobtrack-rpef.onrender.com

**GitHub Repository:** https://github.com/apurva616/JobTrack

## Why I built this

I built JobTrack because it was easy to lose track of which companies I had applied to, what stage each application was at, and when my next interview was. I wanted to keep all of it in one place.

## What I Learned

- Learned how to connect a Flask application to a PostgreSQL database and manage application data.
- Faced challenges while deploying the application and configuring the database connection and solved them by debugging errors, checking deployment logs, and correcting the configuration.
- Learned how to implement user authentication, password hashing, and session management.
- Improved my problem-solving and debugging skills by testing features and fixing errors during development.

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

## Technologies Used

- Python and Flask
- SQLite for local development
- PostgreSQL (Neon) for deployment
- HTML, CSS and JavaScript
- Gunicorn
- Flask-WTF

## Requirements

- Python 3.10 or newer
- The packages listed in `requirements.txt`

## Local Setup on Windows

Clone the repository:

```bash
git clone https://github.com/apurva616/JobTrack.git
cd JobTrack
```

Create and activate a virtual environment:

```bash
python -m venv .venv
.venv\Scripts\Activate.ps1
```

Install dependencies:

```bash
python -m pip install -r requirements.txt
```

Start the application:

```bash
python app.py
```

Open http://127.0.0.1:5000 in your browser.

If PowerShell blocks activation, use Command Prompt instead:

```bash
.venv\Scripts\activate.bat
```

## Local Setup on macOS or Linux

Clone the repository:

```bash
git clone https://github.com/apurva616/JobTrack.git
cd JobTrack
```

Create and activate a virtual environment:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

Install dependencies:

```bash
python -m pip install -r requirements.txt
```

Start the application:

```bash
python app.py
```

Open http://127.0.0.1:5000 in your browser.

## Project Structure

```text
app.py                 Flask routes and database setup
requirements.txt       Python dependencies
templates/             Jinja HTML templates
static/css/            Stylesheets
static/js/theme.js     Theme handling
static/images/         Icons and decorative images
README.md              Project documentation
```

## Security

- Passwords are stored as hashes, not plain text.
- POST forms use CSRF protection.
- Database queries use parameters.
- Application and interview records are scoped to the signed-in user.
- Login attempt limits help protect against repeated failed logins.
- Production deployment uses HTTPS, Gunicorn and secure cookie settings.