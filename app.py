import csv
import io
import json
import os
import re
import secrets
import sqlite3
import psycopg
from psycopg.rows import dict_row
import time
from datetime import datetime, date, timedelta
from functools import wraps

from flask import (
    Flask, render_template, request, redirect, url_for,
    session, flash, Response, abort, g
)
from flask_wtf.csrf import CSRFProtect
from werkzeug.security import generate_password_hash, check_password_hash

BASE_DIR = os.path.abspath(os.path.dirname(__file__))

STATUSES = ["Applied", "Interview", "Offer", "Rejected"]
INTERVIEW_TYPES = ["Online", "Phone", "In-person"]
MIN_PASSWORD_LENGTH = 8
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

def load_env_file():

    path = os.path.join(BASE_DIR, ".env")
    if not os.path.exists(path):
        return
    with open(path) as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip().strip('"'))

load_env_file()


DATABASE_URL = os.environ.get("DATABASE_URL")
DATABASE = os.environ.get("DATABASE_PATH", os.path.join(BASE_DIR, "jobtrack.db"))
IS_POSTGRES = bool(DATABASE_URL)

app = Flask(__name__)

if not os.environ.get("SECRET_KEY"):
    os.environ["SECRET_KEY"] = secrets.token_hex(32)
    with open(os.path.join(BASE_DIR, ".env"), "a") as f:
        f.write("SECRET_KEY=" + os.environ["SECRET_KEY"] + "\n")

app.secret_key = os.environ["SECRET_KEY"]

app.permanent_session_lifetime = timedelta(days=30)
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = os.environ.get("COOKIE_SECURE") == "1"

csrf = CSRFProtect(app)


class DatabaseConnection:
    def __init__(self, connection, is_postgres=False):
        self.connection = connection
        self.is_postgres = is_postgres

    def execute(self, query, params=()):
        if self.is_postgres:
            query = query.replace("?", "%s")
        return self.connection.execute(query, params)

    def commit(self):
        self.connection.commit()

    def close(self):
        self.connection.close()


def get_db():
    if "db" not in g:
        if IS_POSTGRES:
            connection = psycopg.connect(
                DATABASE_URL,
                row_factory=dict_row,
                sslmode="require"
            )
        else:
            connection = sqlite3.connect(DATABASE)
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys = ON")

        g.db = DatabaseConnection(connection, IS_POSTGRES)

    return g.db


@app.teardown_appcontext
def close_db(error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    conn = get_db()

    id_type = "BIGSERIAL PRIMARY KEY" if IS_POSTGRES else "INTEGER PRIMARY KEY AUTOINCREMENT"
    foreign_id_type = "BIGINT" if IS_POSTGRES else "INTEGER"

    conn.execute(f"""
        CREATE TABLE IF NOT EXISTS users (
            id {id_type},
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            password TEXT NOT NULL
        )
    """)

    conn.execute(f"""
        CREATE TABLE IF NOT EXISTS applications (
            id {id_type},
            user_id {foreign_id_type} NOT NULL,
            company TEXT NOT NULL,
            position TEXT NOT NULL,
            location TEXT,
            date_applied TEXT NOT NULL,
            status TEXT NOT NULL,
            job_url TEXT,
            notes TEXT,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    """)

    if not IS_POSTGRES:
        columns = [
            row["name"]
            for row in conn.execute("PRAGMA table_info(applications)")
        ]
        if "follow_up_date" in columns:
            conn.execute(
                "ALTER TABLE applications DROP COLUMN follow_up_date"
            )

    conn.execute(f"""
        CREATE TABLE IF NOT EXISTS interviews (
            id {id_type},
            user_id {foreign_id_type} NOT NULL,
            application_id {foreign_id_type} NOT NULL,
            interview_date TEXT NOT NULL,
            interview_time TEXT,
            interview_type TEXT,
            notes TEXT,
            FOREIGN KEY (user_id) REFERENCES users(id),
            FOREIGN KEY (application_id) REFERENCES applications(id)
        )
    """)

    conn.execute(f"""
        CREATE TABLE IF NOT EXISTS deleted_applications (
            id {id_type},
            user_id {foreign_id_type} NOT NULL,
            undo_token TEXT NOT NULL UNIQUE,
            application_data TEXT NOT NULL,
            interviews_data TEXT NOT NULL,
            deleted_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    """)

    conn.execute(
        "UPDATE interviews SET interview_type = 'In-person' WHERE interview_type = 'In Person'"
    )

    conn.commit()


with app.app_context():
    init_db()

@app.after_request
def no_cache(response):
    if "user_id" in session and request.endpoint != "static":
        response.headers["Cache-Control"] = "no-store"
    return response

def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            if session.get("logged_out"):
                return redirect(url_for("home"))
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped

def is_valid_date(value):
    try:
        datetime.strptime(value, "%Y-%m-%d")
        return True
    except (ValueError, TypeError):
        return False

def is_valid_time(value):
    try:
        datetime.strptime(value, "%H:%M")
        return True
    except (ValueError, TypeError):
        return False

def get_application_form():
    data = {
        "company": request.form.get("company", "").strip(),
        "position": request.form.get("position", "").strip(),
        "location": request.form.get("location", "").strip(),
        "date_applied": request.form.get("date_applied", "").strip(),
        "status": request.form.get("status", "").strip(),
        "job_url": request.form.get("job_url", "").strip(),
        "notes": request.form.get("notes", "").strip(),
    }

    if not data["company"] or not data["position"] or not data["location"]:
        return data, "Company, position and location are required."


    if not is_valid_date(data["date_applied"]):
        return data, "Please enter a valid application date."

    if data["status"] not in STATUSES:
        return data, "Please choose a valid status."

    if data["job_url"] and not re.match(r"^https?://", data["job_url"], re.I):
        return data, "Job URL must start with http:// or https://"

    return data, None

def get_interview_form():
    """Read and validate the add/edit interview form."""

    data = {
        "application_id": request.form.get("application_id", "").strip(),
        "interview_date": request.form.get("interview_date", "").strip(),
        "interview_time": request.form.get("interview_time", "").strip(),
        "interview_type": request.form.get("interview_type", "").strip(),
        "notes": request.form.get("notes", "").strip(),
    }

    if not is_valid_date(data["interview_date"]):
        return data, "Please enter a valid interview date."

    if data["interview_time"] and not is_valid_time(data["interview_time"]):
        return data, "Please enter a valid interview time."

    if data["interview_type"] and data["interview_type"] not in INTERVIEW_TYPES:
        return data, "Please choose a valid interview type."

    return data, None

def user_owns_application(conn, application_id):
    row = conn.execute(
        "SELECT id FROM applications WHERE id = ? AND user_id = ?",
        (application_id, session["user_id"])
    ).fetchone()
    return row is not None

def get_status_counts(conn):
    """{'Applied': 3, 'Interview': 1, ...} for the logged-in user"""
    rows = conn.execute("""
        SELECT status, COUNT(*) AS count
        FROM applications
        WHERE user_id = ?
        GROUP BY status
    """, (session["user_id"],)).fetchall()
    return {row["status"]: row["count"] for row in rows}

def csv_safe(value):
    value = "" if value is None else str(value)

    if value.lstrip(" \t\r\n").startswith(("=", "+", "-", "@")):
        return "'" + value

    return value

def validate_password(password, confirm_password):
    if password != confirm_password:
        return "Passwords do not match."
    if len(password) < MIN_PASSWORD_LENGTH:
        return f"Password must be at least {MIN_PASSWORD_LENGTH} characters."
    return None

failed_logins = {}
MAX_FAILED_LOGINS = 5
LOCKOUT_SECONDS = 300

def too_many_attempts(ip):
    now = time.time()
    attempts = [t for t in failed_logins.get(ip, []) if now - t < LOCKOUT_SECONDS]
    failed_logins[ip] = attempts
    return len(attempts) >= MAX_FAILED_LOGINS

@app.route("/")
def home():
    return render_template("index.html")

@app.route("/register", methods=["GET", "POST"])
def register():

    if request.method == "POST":

        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        if not name:
            flash("Please enter your name.", "error")
            return redirect(url_for("register"))

        if not EMAIL_PATTERN.match(email):
            flash("Please enter a valid email address.", "error")
            return redirect(url_for("register"))

        error = validate_password(password, confirm_password)
        if error:
            flash(error, "error")
            return redirect(url_for("register"))

        conn = get_db()

        try:
            conn.execute("""
                INSERT INTO users (name, email, password)
                VALUES (?, ?, ?)
            """, (name, email, generate_password_hash(password)))
            conn.commit()

        except (sqlite3.IntegrityError, psycopg.IntegrityError):
            flash("An account with this email already exists.", "error")
            return redirect(url_for("register"))

        flash("Account created successfully. Please log in.", "success")
        return redirect(url_for("login"))

    return render_template("register.html")

@app.route("/login", methods=["GET", "POST"])
def login():

    if request.method == "POST":

        ip = request.remote_addr or "unknown"

        if too_many_attempts(ip):
            flash("Too many failed attempts. Try again in a few minutes.", "error")
            return render_template("login.html")

        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        conn = get_db()

        user = conn.execute(
            "SELECT * FROM users WHERE LOWER(email) = ?", (email,)
        ).fetchone()

        if user and check_password_hash(user["password"], password):

            failed_logins.pop(ip, None)

            session.clear()
            session["user_id"] = user["id"]
            session["user_name"] = user["name"]
            session.permanent = bool(request.form.get("remember_me"))

            return redirect(url_for("dashboard"))

        failed_logins.setdefault(ip, []).append(time.time())
        flash("Invalid email or password.", "error")

    return render_template("login.html")

@app.route("/dashboard")
@login_required
def dashboard():

    conn = get_db()
    user_id = session["user_id"]

    status_counts = get_status_counts(conn)

    total_applications = sum(status_counts.values())
    applied = status_counts.get("Applied", 0)
    interviews = status_counts.get("Interview", 0)
    offers = status_counts.get("Offer", 0)
    rejected = status_counts.get("Rejected", 0)

    recent_applications = conn.execute("""
        SELECT *
        FROM applications
        WHERE user_id = ?
        ORDER BY id DESC
        LIMIT 5
    """, (user_id,)).fetchall()

    today = date.today()
    current_week_start = today - timedelta(days=today.weekday())
    first_week_start = current_week_start - timedelta(weeks=7)

    weekly_applications = []
    for offset in range(8):
        week_start = first_week_start + timedelta(weeks=offset)
        weekly_applications.append({
            "label": week_start.strftime("%b %d"),
            "count": 0
        })

    dates = conn.execute("""
        SELECT date_applied
        FROM applications
        WHERE user_id = ?
        AND date_applied >= ?
    """, (user_id, first_week_start.isoformat())).fetchall()

    for row in dates:
        try:
            applied_on = datetime.strptime(row["date_applied"], "%Y-%m-%d").date()
        except ValueError:
            continue
        week_index = (applied_on - first_week_start).days // 7
        if 0 <= week_index < 8:
            weekly_applications[week_index]["count"] += 1

    upcoming_interviews = conn.execute("""
        SELECT
            interviews.*,
            applications.company,
            applications.position
        FROM interviews
        JOIN applications
            ON interviews.application_id = applications.id
        WHERE interviews.user_id = ?
        AND interviews.interview_date >= ?
        ORDER BY
            interviews.interview_date ASC,
            interviews.interview_time ASC
        LIMIT 3
    """, (user_id, today.isoformat())).fetchall()

    return render_template(
        "dashboard.html",
        total_applications=total_applications,
        applied=applied,
        interviews=interviews,
        offers=offers,
        rejected=rejected,
        recent_applications=recent_applications,
        upcoming_interviews=upcoming_interviews,
        status_counts=status_counts,
        weekly_applications=weekly_applications,
        today=today.isoformat()
    )

@app.route("/applications")
@login_required
def applications():

    conn = get_db()

    search = request.args.get("search", "").strip()
    status_filter = request.args.get("status", "").strip()

    query = "SELECT * FROM applications WHERE user_id = ?"
    params = [session["user_id"]]

    if search:
        query += """
            AND (
                LOWER(company) LIKE LOWER(?)
                OR LOWER(position) LIKE LOWER(?)
                OR LOWER(location) LIKE LOWER(?)
                OR LOWER(status) LIKE LOWER(?)
            )
        """
        search_value = f"%{search}%"
        params.extend([search_value] * 4)

    if status_filter:
        query += " AND status = ?"
        params.append(status_filter)

    sort = request.args.get("sort", "date_desc")
    sort_options = {
        "date_desc": "date_applied DESC, id DESC",
        "date_asc": "date_applied ASC, id ASC",
        "company_asc": "LOWER(company) ASC, id DESC",
        "company_desc": "LOWER(company) DESC, id DESC",
    }
    query += " ORDER BY " + sort_options.get(sort, sort_options["date_desc"])

    applications = conn.execute(query, params).fetchall()

    undo_token = session.get("undo_delete_token")
    pending_undo = None
    undo_seconds = 0
    if undo_token:
        pending_undo = conn.execute(
            """
            SELECT undo_token, application_data, deleted_at
            FROM deleted_applications
            WHERE undo_token = ? AND user_id = ?
            """,
            (undo_token, session["user_id"])
        ).fetchone()
        if pending_undo:
            expires_at = datetime.fromisoformat(pending_undo["deleted_at"]) + timedelta(seconds=60)
            if datetime.now() > expires_at:
                conn.execute(
                    "DELETE FROM deleted_applications WHERE undo_token = ? AND user_id = ?",
                    (undo_token, session["user_id"])
                )
                conn.commit()
                session.pop("undo_delete_token", None)
                pending_undo = None
            else:
                undo_seconds = max(0, (expires_at - datetime.now()).total_seconds())
        else:
            session.pop("undo_delete_token", None)

    status_counts = get_status_counts(conn)

    return render_template(
    "applications.html",
    applications=applications,
    total_applications=sum(status_counts.values()),
    applied=status_counts.get("Applied", 0),
    interview_count=status_counts.get("Interview", 0),
    offers=status_counts.get("Offer", 0),
    rejected=status_counts.get("Rejected", 0),
    search=search,
    status_filter=status_filter,
    sort=sort,
    current_date=date.today().isoformat(),
    pending_undo=pending_undo,
    undo_seconds=undo_seconds
    )

@app.route("/applications/export")
@login_required
def export_applications():

    conn = get_db()

    rows = conn.execute("""
        SELECT company, position, location, date_applied, status,
               job_url, notes
        FROM applications
        WHERE user_id = ?
        ORDER BY date_applied DESC, id DESC
    """, (session["user_id"],)).fetchall()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "Company", "Position", "Location", "Date Applied",
        "Status", "Job URL", "Notes"
    ])

    for row in rows:
        writer.writerow([csv_safe(value) for value in (
            row["company"], row["position"], row["location"],
            row["date_applied"], row["status"],
            row["job_url"], row["notes"]
        )])

    response = Response(output.getvalue(), mimetype="text/csv")
    response.headers["Content-Disposition"] = "attachment; filename=jobtrack-applications.csv"
    return response

@app.route("/applications/add", methods=["GET", "POST"])
@login_required
def add_application():

    if request.method == "POST":

        data, error = get_application_form()

        if error:
            flash(error, "error")
            return redirect(url_for("add_application"))

        conn = get_db()

        conn.execute("""
            INSERT INTO applications
            (user_id, company, position, location, date_applied,
             status, job_url, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            session["user_id"],
            data["company"],
            data["position"],
            data["location"],
            data["date_applied"],
            data["status"],
            data["job_url"],
            data["notes"]
        ))

        conn.commit()

        return redirect(url_for("applications"))

    return render_template("add_application.html")

@app.route("/applications/edit/<int:application_id>", methods=["GET", "POST"])
@login_required
def edit_application(application_id):

    conn = get_db()

    application = conn.execute("""
        SELECT *
        FROM applications
        WHERE id = ?
        AND user_id = ?
    """, (application_id, session["user_id"])).fetchone()

    if not application:
        abort(404)

    if request.method == "POST":

        data, error = get_application_form()

        if error:
            flash(error, "error")
            return redirect(url_for("edit_application", application_id=application_id))

        conn.execute("""
            UPDATE applications
            SET
                company = ?,
                position = ?,
                location = ?,
                date_applied = ?,
                status = ?,
                job_url = ?,
                notes = ?
            WHERE id = ?
            AND user_id = ?
        """, (
            data["company"],
            data["position"],
            data["location"],
            data["date_applied"],
            data["status"],
            data["job_url"],
            data["notes"],
            application_id,
            session["user_id"]
        ))

        conn.commit()

        return redirect(url_for("applications"))

    return render_template("edit_application.html", application=application)

@app.route("/applications/delete/<int:application_id>", methods=["POST"])
@login_required
def delete_application(application_id):
    conn = get_db()
    user_id = session["user_id"]

    application = conn.execute(
        "SELECT * FROM applications WHERE id = ? AND user_id = ?",
        (application_id, user_id)
    ).fetchone()

    if not application:
        abort(404)

    interviews = conn.execute(
        "SELECT * FROM interviews WHERE application_id = ? AND user_id = ?",
        (application_id, user_id)
    ).fetchall()

    conn.execute("DELETE FROM deleted_applications WHERE user_id = ?", (user_id,))

    undo_token = secrets.token_urlsafe(24)
    deleted_at = datetime.now().isoformat(timespec="seconds")
    conn.execute(
        """
        INSERT INTO deleted_applications
            (user_id, undo_token, application_data, interviews_data, deleted_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (
            user_id,
            undo_token,
            json.dumps(dict(application)),
            json.dumps([dict(interview) for interview in interviews]),
            deleted_at
        )
    )

    conn.execute(
        "DELETE FROM interviews WHERE application_id = ? AND user_id = ?",
        (application_id, user_id)
    )
    conn.execute(
        "DELETE FROM applications WHERE id = ? AND user_id = ?",
        (application_id, user_id)
    )
    conn.commit()

    session["undo_delete_token"] = undo_token
    flash("Application deleted.", "success")
    return redirect(url_for("applications"))

@app.route("/applications/undo", methods=["POST"])
@login_required
def undo_delete_application():
    conn = get_db()
    user_id = session["user_id"]
    undo_token = session.get("undo_delete_token")

    if not undo_token:
        flash("There is no recent deletion to undo.", "error")
        return redirect(url_for("applications"))

    deleted = conn.execute(
        """
        SELECT * FROM deleted_applications
        WHERE undo_token = ? AND user_id = ?
        """,
        (undo_token, user_id)
    ).fetchone()

    if not deleted:
        session.pop("undo_delete_token", None)
        flash("This deletion can no longer be undone.", "error")
        return redirect(url_for("applications"))

    expires_at = datetime.fromisoformat(deleted["deleted_at"]) + timedelta(seconds=60)
    if datetime.now() > expires_at:
        conn.execute("DELETE FROM deleted_applications WHERE id = ?", (deleted["id"],))
        conn.commit()
        session.pop("undo_delete_token", None)
        flash("The undo period has expired.", "error")
        return redirect(url_for("applications"))

    application = json.loads(deleted["application_data"])
    interviews = json.loads(deleted["interviews_data"])

    conn.execute(
        """
        INSERT INTO applications
            (id, user_id, company, position, location, date_applied, status,
             job_url, notes)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            application["id"], application["user_id"], application["company"],
            application["position"], application["location"], application["date_applied"],
            application["status"], application["job_url"], application["notes"]
        )
    )

    for interview in interviews:
        conn.execute(
            """
            INSERT INTO interviews
                (id, user_id, application_id, interview_date, interview_time, interview_type, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                interview["id"], interview["user_id"], interview["application_id"],
                interview["interview_date"], interview["interview_time"],
                interview["interview_type"], interview["notes"]
            )
        )

    if IS_POSTGRES:
        conn.execute("""
            SELECT setval(
                pg_get_serial_sequence('applications', 'id'),
                COALESCE((SELECT MAX(id) FROM applications), 1),
                true
            )
        """)

        conn.execute("""
            SELECT setval(
                pg_get_serial_sequence('interviews', 'id'),
                COALESCE((SELECT MAX(id) FROM interviews), 1),
                true
            )
        """)


    conn.execute("DELETE FROM deleted_applications WHERE id = ?", (deleted["id"],))
    conn.commit()
    session.pop("undo_delete_token", None)

    flash("Application restored successfully.", "success")
    return redirect(url_for("applications"))


@app.route("/interviews")
@login_required
def interviews():

    conn = get_db()
    user_id = session["user_id"]

    rows = conn.execute("""
        SELECT
            applications.*,
            interviews.id AS interview_id,
            interviews.interview_date,
            interviews.interview_time,
            interviews.interview_type,
            interviews.notes AS interview_notes
        FROM applications
        LEFT JOIN interviews
            ON applications.id = interviews.application_id
            AND interviews.user_id = applications.user_id
        WHERE applications.user_id = ?
        AND (
            applications.status = 'Interview'
            OR EXISTS (
                SELECT 1
                FROM interviews AS scheduled
                WHERE scheduled.application_id = applications.id
                AND scheduled.user_id = applications.user_id
            )
        )
        ORDER BY applications.date_applied DESC, interviews.interview_date ASC
    """, (user_id,)).fetchall()

    application_list = []
    application_map = {}

    for row in rows:
        application_id = row["id"]

        if application_id not in application_map:
            application_data = dict(row)
            application_data["scheduled_interviews"] = []
            application_map[application_id] = application_data
            application_list.append(application_data)

        if row["interview_id"] is not None:
            interview_date = row["interview_date"]

            try:
                parsed_date = datetime.strptime(interview_date, "%Y-%m-%d")
            except (ValueError, TypeError):
                parsed_date = None

            interview_data = {
                "id": row["interview_id"],
                "interview_date": interview_date,
                "interview_time": row["interview_time"],
                "interview_type": row["interview_type"],
                "notes": row["interview_notes"],
                "month": parsed_date.strftime("%b").upper() if parsed_date else "",
                "day": parsed_date.strftime("%d") if parsed_date else "",
            }

            application_map[application_id]["scheduled_interviews"].append(interview_data)

    scheduled_count = sum(
        len(application["scheduled_interviews"])
        for application in application_list
    )

    not_scheduled_count = sum(
        1 for application in application_list
        if not application["scheduled_interviews"]
    )

    return render_template(
        "interviews.html",
        applications=application_list,
        current_date=date.today().isoformat(),
        scheduled_count=scheduled_count,
        not_scheduled_count=not_scheduled_count
    )

@app.route("/interviews/add", methods=["GET", "POST"])
@login_required
def add_interview():

    conn = get_db()

    if request.method == "POST":

        data, error = get_interview_form()

        if error:
            flash(error, "error")
            return redirect(url_for("add_interview"))

        if not user_owns_application(conn, data["application_id"]):
            abort(404)

        conn.execute("""
            INSERT INTO interviews
            (user_id, application_id, interview_date,
             interview_time, interview_type, notes)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            session["user_id"],
            data["application_id"],
            data["interview_date"],
            data["interview_time"],
            data["interview_type"],
            data["notes"]
        ))

        conn.execute("""
            UPDATE applications
            SET status = 'Interview'
            WHERE id = ?
            AND user_id = ?
            AND status = 'Applied'
        """, (data["application_id"], session["user_id"]))

        conn.commit()

        return redirect(url_for("interviews"))

    applications = conn.execute("""
        SELECT id, company, position
        FROM applications
        WHERE user_id = ?
        ORDER BY date_applied DESC
    """, (session["user_id"],)).fetchall()

    return render_template("add_interview.html", applications=applications)

@app.route("/interviews/edit/<int:interview_id>", methods=["GET", "POST"])
@login_required
def edit_interview(interview_id):

    conn = get_db()

    interview = conn.execute("""
        SELECT *
        FROM interviews
        WHERE id = ?
        AND user_id = ?
    """, (interview_id, session["user_id"])).fetchone()

    if not interview:
        abort(404)

    if request.method == "POST":

        data, error = get_interview_form()

        if error:
            flash(error, "error")
            return redirect(url_for("edit_interview", interview_id=interview_id))

        if not user_owns_application(conn, data["application_id"]):
            abort(404)

        conn.execute("""
            UPDATE interviews
            SET
                application_id = ?,
                interview_date = ?,
                interview_time = ?,
                interview_type = ?,
                notes = ?
            WHERE id = ?
            AND user_id = ?
        """, (
            data["application_id"],
            data["interview_date"],
            data["interview_time"],
            data["interview_type"],
            data["notes"],
            interview_id,
            session["user_id"]
        ))

        conn.commit()

        return redirect(url_for("interviews"))

    applications = conn.execute("""
        SELECT id, company, position
        FROM applications
        WHERE user_id = ?
        ORDER BY date_applied DESC
    """, (session["user_id"],)).fetchall()

    return render_template(
        "edit_interview.html",
        interview=interview,
        applications=applications
    )

@app.route("/interviews/delete/<int:interview_id>", methods=["POST"])
@login_required
def delete_interview(interview_id):

    conn = get_db()

    conn.execute("""
        DELETE FROM interviews
        WHERE id = ?
        AND user_id = ?
    """, (interview_id, session["user_id"]))

    conn.commit()

    return redirect(url_for("interviews"))

@app.route("/settings", methods=["GET", "POST"])
@login_required
def settings():

    conn = get_db()

    if request.method == "POST":

        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()

        if not name:
            flash("Name cannot be empty.", "error")
            return redirect(url_for("settings"))

        if not EMAIL_PATTERN.match(email):
            flash("Please enter a valid email address.", "error")
            return redirect(url_for("settings"))

        try:
            conn.execute("""
                UPDATE users
                SET name = ?, email = ?
                WHERE id = ?
            """, (name, email, session["user_id"]))
            conn.commit()

        except (sqlite3.IntegrityError, psycopg.IntegrityError):
            flash("An account with this email already exists.", "error")
            return redirect(url_for("settings"))

        session["user_name"] = name
        flash("Profile updated.", "success")

        return redirect(url_for("settings"))

    user = conn.execute("""
        SELECT name, email
        FROM users
        WHERE id = ?
    """, (session["user_id"],)).fetchone()

    return render_template("settings.html", user=user)

@app.route("/settings/password", methods=["POST"])
@login_required
def change_password():

    current_password = request.form.get("current_password", "")
    new_password = request.form.get("new_password", "")
    confirm_password = request.form.get("confirm_password", "")

    error = validate_password(new_password, confirm_password)
    if error:
        flash(error, "error")
        return redirect(url_for("settings"))

    conn = get_db()

    user = conn.execute(
        "SELECT password FROM users WHERE id = ?", (session["user_id"],)
    ).fetchone()

    if not user or not check_password_hash(user["password"], current_password):
        flash("Current password is incorrect.", "error")
        return redirect(url_for("settings"))

    conn.execute(
        "UPDATE users SET password = ? WHERE id = ?",
        (generate_password_hash(new_password), session["user_id"])
    )
    conn.commit()

    flash("Password updated.", "success")

    return redirect(url_for("settings"))

@app.route("/settings/delete-account", methods=["POST"])
@login_required
def delete_account():

    user_id = session["user_id"]

    conn = get_db()

    user = conn.execute(
        "SELECT password FROM users WHERE id = ?", (user_id,)
    ).fetchone()

    if not user or not check_password_hash(user["password"], request.form.get("password", "")):
        flash("Wrong password. Your account was not deleted.", "error")
        return redirect(url_for("settings"))

    conn.execute("DELETE FROM deleted_applications WHERE user_id = ?", (user_id,))
    conn.execute("DELETE FROM interviews WHERE user_id = ?", (user_id,))
    conn.execute("DELETE FROM applications WHERE user_id = ?", (user_id,))
    conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
    conn.commit()

    session.clear()

    return redirect(url_for("register"))

@app.route("/logout", methods=["POST"])
@login_required
def logout():

    session.clear()
    session["logged_out"] = True

    return redirect(url_for("login"))

@app.errorhandler(404)
def not_found(error):
    return render_template(
        "error.html", code=404,
        title="Page not found",
        message="The page you are looking for does not exist."
    ), 404

@app.errorhandler(500)
def server_error(error):
    return render_template(
        "error.html", code=500,
        title="Something went wrong",
        message="An unexpected error happened. Please try again."
    ), 500

if __name__ == "__main__":

    app.run(debug=os.environ.get("FLASK_DEBUG") == "1")
