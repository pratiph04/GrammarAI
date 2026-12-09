import csv
import io
import json
import os
import re
from datetime import datetime, timedelta, timezone
from docx import Document
from dotenv import load_dotenv
from flask import Flask, Response, jsonify, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash
import database
from check import check_grammar
from mailer import send_reset_email


load_dotenv()

MAX_CHARS = 3000       
MONTHLY_LIMIT = 250     
MAX_RESETS_PER_HOUR = 3 

app = Flask(__name__)


secret_key = os.environ.get("SECRET_KEY")
if not secret_key:
    secret_key = os.urandom(24)
app.secret_key = secret_key

app.config["SESSION_COOKIE_HTTPONLY"] = True      # JavaScript cannot read the login cookie
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"     # other websites cannot post to us as you
app.config["MAX_CONTENT_LENGTH"] = 1024 * 1024    # refuse requests bigger than 1 MB

# When the site is online (APP_URL starts with https), the login cookie is only sent over https.
# On your own computer APP_URL is empty, so this stays False and http://127.0.0.1:5000 still works.
app.config["SESSION_COOKIE_SECURE"] = os.environ.get("APP_URL", "").startswith("https")


database.init_db()      



def parse_time(text):
    """'2026-12-01 06:42:00' (UTC) -> a datetime"""
    return datetime.strptime(text, database.TIME_FORMAT).replace(tzinfo=timezone.utc)


def get_initials(name):
    """'Emma Thompson' -> 'ET'"""
    parts = name.split()
    if len(parts) == 0:
        return "?"
    letters = parts[0][0]
    if len(parts) > 1:
        letters = letters + parts[-1][0]
    return letters.upper()


def iso_utc(text):
    """'2026-12-01 06:42:00' -> '2026-12-01T06:42:00Z' (so the browser can show the user's own time zone)"""
    return text.replace(" ", "T") + "Z"


def time_ago(text):
    """'2026-12-01 06:42:00' -> '5m ago', '2h ago', '3d ago'"""
    if not text:
        return "never"
    seconds = int((datetime.now(timezone.utc) - parse_time(text)).total_seconds())
    if seconds < 60:
        return "just now"
    if seconds < 3600:
        return str(seconds // 60) + "m ago"
    if seconds < 86400:
        return str(seconds // 3600) + "h ago"
    if seconds < 86400 * 14:
        return str(seconds // 86400) + "d ago"
    return parse_time(text).strftime("%d %b %Y")


def short_date(text):
    return parse_time(text).strftime("%d %b %Y, %H:%M") + " UTC"



app.add_template_filter(get_initials, "initials")
app.add_template_filter(iso_utc, "iso_utc")
app.add_template_filter(time_ago, "time_ago")
app.add_template_filter(short_date, "short_date")


def is_valid_email(email):
    if len(email) > 254:
        return False
    
    return re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) is not None


@app.after_request
def add_security_headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src https://fonts.gstatic.com; "
        "script-src 'self'; img-src 'self' data:; base-uri 'self'; form-action 'self'"
    )
    return response


@app.route("/")
def landing():                                      
    return render_template("landing.html")


@app.route("/register", methods=["GET", "POST"])
def register():                                     
    error = None

    if request.method == "POST":
        first = request.form.get("first_name", "").strip()
        last = request.form.get("last_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        
        if first == "" or last == "" or len(first) > 50 or len(last) > 50:
            error = "Please enter your first and last name."
        elif not is_valid_email(email):
            error = "Please enter a valid email address."
        elif len(password) < 8:
            error = "Your password must be at least 8 characters."
        elif len(password) > 128:
            error = "Your password is too long (max 128 characters)."
        else:
            username = first + " " + last
            created = database.create_user(username, email, generate_password_hash(password))
            if created:
                return redirect(url_for("login", registered=1))
            error = "That email is already registered. Try signing in."

    return render_template("register.html", error=error, form=request.form)


@app.route("/login", methods=["GET", "POST"])
def login():                                        
    error = None

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        user = database.get_user_by_email(email)
        if user is not None and check_password_hash(user["password"], password):
            session.clear()
            session["user_id"] = user["user_id"]
            session["username"] = user["username"]
            return redirect(url_for("checker"))
        error = "Wrong email or password. Please try again."

    registered = request.args.get("registered") == "1"
    reset_done = request.args.get("reset") == "1"
    return render_template("login.html", error=error, registered=registered, reset_done=reset_done)


@app.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    error = None
    sent = False

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()

        if not is_valid_email(email):
            error = "Please enter a valid email address."
        else:
            user = database.get_user_by_email(email)
            if user is not None and database.count_recent_resets(user["user_id"]) < MAX_RESETS_PER_HOUR:
                token = database.create_reset_token(user["user_id"])

                base_url = os.environ.get("APP_URL", "").strip().rstrip("/")
                if base_url == "":
                    base_url = request.host_url.rstrip("/")
                link = base_url + url_for("reset_password", token=token)

                send_reset_email(user["email"], user["username"], link)

            sent = True

    return render_template("forgot_password.html", error=error, sent=sent)


@app.route("/reset-password/<token>", methods=["GET", "POST"])
def reset_password(token):
    reset = database.get_valid_reset(token)
    if reset is None:
        # wrong, used or expired link
        return render_template("reset_password.html", invalid=True, error=None), 400

    error = None
    if request.method == "POST":
        password = request.form.get("password", "")
        confirm = request.form.get("confirm", "")

        if len(password) < 8:
            error = "Your password must be at least 8 characters."
        elif len(password) > 128:
            error = "Your password is too long (max 128 characters)."
        elif password != confirm:
            error = "The two passwords do not match."
        else:
            database.reset_password(reset["user_id"], generate_password_hash(password))
            return redirect(url_for("login", reset=1))

    return render_template("reset_password.html", invalid=False, error=error)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("landing"))


@app.route("/app")
def checker():                                     
    if "user_id" not in session:
        return redirect(url_for("login"))

    user_id = session["user_id"]
    used = database.count_checks_this_month(user_id)

    percent = int(used / MONTHLY_LIMIT * 100)
    if percent > 100:
        percent = 100

    return render_template(
        "app.html",
        recent=database.get_recent_history(user_id),
        used=used,
        limit=MONTHLY_LIMIT,
        percent=percent,
        max_chars=MAX_CHARS,
    )


@app.route("/api/check", methods=["POST"])
def api_check():
    if "user_id" not in session:
        return jsonify(error="Please sign in first."), 401
    user_id = session["user_id"]

    data = request.get_json(silent=True)
    text = ""
    if isinstance(data, dict):
        if "text" in data:
            if isinstance(data["text"], str):
                text = data["text"].strip()

    if text == "":
        return jsonify(error="Please enter some text."), 400
    if len(text) > MAX_CHARS:
        return jsonify(error="Text is too long (max " + str(MAX_CHARS) + " characters)."), 400

    used = database.count_checks_this_month(user_id)
    if used >= MONTHLY_LIMIT:
        return jsonify(error="You have used all " + str(MONTHLY_LIMIT) + " checks for this month."), 429

    try:
        result = check_grammar(text)
    except Exception as error:
        print("AI request failed:", type(error).__name__, error)     # shows in your terminal
        return jsonify(error="The AI service is unavailable. Please try again."), 502

    history_id, created_at = database.add_history(user_id, text, result)
    result["history_id"] = history_id
    result["created_at"] = iso_utc(created_at)
    result["used"] = used + 1
    result["limit"] = MONTHLY_LIMIT
    return jsonify(result)

@app.route("/api/extract-docx", methods=["POST"])
def api_extract_docx():
    if "user_id" not in session:
        return jsonify(error="Please sign in first."), 401

    file = request.files.get("file")
    if file is None or not file.filename.lower().endswith(".docx"):
        return jsonify(error="Please choose a .docx file."), 400

    # a .docx file is a zip of XML files, so we let python-docx open it for us
    try:
        document = Document(file)
    except Exception:
        return jsonify(error="Could not read that .docx file."), 400

    lines = []
    for paragraph in document.paragraphs:
        lines.append(paragraph.text)
    text = "\n".join(lines).strip()

    if text == "":
        return jsonify(error="That file has no text."), 400
    if len(text) > MAX_CHARS:
        return jsonify(error="That file has " + str(len(text)) + " characters. The limit is " + str(MAX_CHARS) + "."), 400
    return jsonify(text=text)

@app.route("/api/history/<int:history_id>")
def api_history_item(history_id):
    if "user_id" not in session:
        return jsonify(error="Please sign in first."), 401

    row = database.get_history_item(session["user_id"], history_id)
    if row is None:
        return jsonify(error="That check was not found."), 404
    return jsonify(original_text=row["original_text"], result=json.loads(row["result_json"]))


@app.route("/api/history/clear", methods=["POST"])
def api_history_clear():
    if "user_id" not in session:
        return jsonify(error="Please sign in first."), 401

    database.clear_history(session["user_id"])
    return jsonify(ok=True)


@app.route("/api/feedback", methods=["POST"])
def api_feedback():
    if "user_id" not in session:
        return jsonify(error="Please sign in first."), 401

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        data = {}

    rating = None
    if "rating" in data:
        rating = data["rating"]
    if isinstance(rating, bool) or not isinstance(rating, int) or rating < 1 or rating > 5:
        return jsonify(error="Please choose a rating from 1 to 5 stars."), 400

    comment = ""
    if "comment" in data:
        if isinstance(data["comment"], str):
            comment = data["comment"].strip()[:500]

    database.add_feedback(session["user_id"], rating, comment)
    return jsonify(ok=True)


#admin >>
@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():                                  
    error = None

    if request.method == "POST":
        username = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        admin = database.get_admin_by_username(username)
        if admin is not None and check_password_hash(admin["password"], password):
            session.clear()
            session["admin_id"] = admin["admin_id"]
            return redirect(url_for("admin_overview"))
        error = "Wrong administrator email or password."

    return render_template("admin_login.html", error=error)


@app.route("/admin/logout")
def admin_logout():
    session.clear()
    return redirect(url_for("admin_login"))


@app.route("/admin")
def admin_overview():                               
    if "admin_id" not in session:
        return redirect(url_for("admin_login"))

    today = datetime.now(timezone.utc)
    days = []
    for i in range(6, -1, -1):
        days.append(today - timedelta(days=i))

    per_day = {}
    rows = database.checks_per_day(days[0].strftime("%Y-%m-%d"))
    for row in rows:
        per_day[row["day"]] = row["total"]

    highest = 0
    for count in per_day.values():
        if count > highest:
            highest = count

    letters = "MTWTFSS"      
    bars = []
    for day in days:
        key = day.strftime("%Y-%m-%d")
        count = 0
        if key in per_day:
            count = per_day[key]
        height = 0
        if highest > 0:
            height = round(count / highest * 100)
        bars.append({"label": letters[day.weekday()], "count": count, "height": height})

    today_text = today.strftime("%B") + " " + str(today.day) + ", " + str(today.year)

    return render_template(
        "admin_overview.html",
        page="overview",
        today_text=today_text,
        stats=database.overview_stats(),
        bars=bars,
        recent_users=database.all_users_with_stats(5),
    )


@app.route("/admin/users")
def admin_users():
    if "admin_id" not in session:
        return redirect(url_for("admin_login"))
    return render_template("admin_users.html", page="users", users=database.all_users_with_stats())


@app.route("/admin/feedback")
def admin_feedback():
    if "admin_id" not in session:
        return redirect(url_for("admin_login"))
    return render_template(
        "admin_feedback.html",
        page="feedback",
        items=database.all_feedback(),
        summary=database.feedback_summary(),
    )


@app.route("/admin/reports")
def admin_reports():
    if "admin_id" not in session:
        return redirect(url_for("admin_login"))
    return render_template(
        "admin_reports.html",
        page="reports",
        stats=database.overview_stats(),
        summary=database.feedback_summary(),
    )


def safe_cell(cell):
    """If a text cell starts with = + - or @, Excel may treat it as a formula (CSV injection).
    Putting a quote in front makes it plain text."""
    if isinstance(cell, str) and cell != "":
        if cell[0] in ("=", "+", "-", "@", "\t", "\r"):
            return "'" + cell
    return cell


def make_csv(filename, header, rows):
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(header)
    for row in rows:
        clean_row = []
        for cell in row:
            clean_row.append(safe_cell(cell))
        writer.writerow(clean_row)

    return Response(
        "﻿" + buffer.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=" + filename},
    )


@app.route("/admin/reports/users.csv")
def admin_report_users():
    if "admin_id" not in session:
        return redirect(url_for("admin_login"))

    rows = []
    for u in database.all_users_with_stats():
        last_active = u["last_active"]
        if last_active is None:
            last_active = ""
        rows.append([u["user_id"], u["username"], u["email"], u["joined_at"], u["checks"], last_active])

    header = ["user_id", "name", "email", "joined_at_utc", "checks", "last_active_utc"]
    return make_csv("users.csv", header, rows)


@app.route("/admin/reports/feedback.csv")
def admin_report_feedback():
    if "admin_id" not in session:
        return redirect(url_for("admin_login"))

    rows = []
    for f in database.all_feedback():
        rows.append([f["feedback_id"], f["username"], f["email"], f["rating"], f["comment"], f["created_at"]])

    header = ["feedback_id", "name", "email", "rating", "comment", "created_at_utc"]
    return make_csv("feedback.csv", header, rows)


@app.route("/admin/reports/activity.csv")
def admin_report_activity():
    if "admin_id" not in session:
        return redirect(url_for("admin_login"))

    since = (datetime.now(timezone.utc) - timedelta(days=29)).strftime("%Y-%m-%d")
    rows = []
    for r in database.checks_per_day(since):
        rows.append([r["day"], r["total"], r["people"]])

    header = ["date_utc", "grammar_checks", "active_users"]
    return make_csv("activity_last_30_days.csv", header, rows)

if __name__ == "__main__":
    app.run(debug=True)
