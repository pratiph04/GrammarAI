
import hashlib
import json
import os
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone

from dotenv import load_dotenv
from werkzeug.security import generate_password_hash

load_dotenv()

DATABASE = os.environ.get("DATABASE", "grammar.db")

TIME_FORMAT = "%Y-%m-%d %H:%M:%S"


def now_utc():
    return datetime.now(timezone.utc).strftime(TIME_FORMAT)


def get_connection():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row   
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

TABLES = """
CREATE TABLE IF NOT EXISTS users (
    user_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    username  TEXT NOT NULL,
    email     TEXT NOT NULL UNIQUE,
    password  TEXT NOT NULL,
    joined_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS writing_history (
    history_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id        INTEGER NOT NULL REFERENCES users(user_id),
    original_text  TEXT NOT NULL,
    corrected_text TEXT NOT NULL,
    result_json    TEXT NOT NULL,
    score          INTEGER NOT NULL,
    is_cleared     INTEGER NOT NULL DEFAULT 0,
    created_at     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS feedback (
    feedback_id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL REFERENCES users(user_id),
    rating      INTEGER NOT NULL CHECK (rating BETWEEN 1 AND 5),
    comment     TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS administrators (
    admin_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    username   TEXT NOT NULL UNIQUE,
    password   TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS password_resets (
    reset_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL REFERENCES users(user_id),
    token_hash TEXT NOT NULL UNIQUE,
    expires_at TEXT NOT NULL,
    used       INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
"""


def init_db():
    conn = get_connection()
    conn.executescript(TABLES)
    conn.commit()
    conn.close()


#create admin account
    admin_name = os.environ.get("ADMIN_EMAIL", "").strip().lower()
    admin_password = os.environ.get("ADMIN_PASSWORD", "")
    if admin_name != "" and admin_password != "":
        if get_admin_by_username(admin_name) is None:
            conn = get_connection()
            conn.execute(
                "INSERT INTO administrators (username, password, created_at) VALUES (?, ?, ?)",
                (admin_name, generate_password_hash(admin_password), now_utc()),
            )
            conn.commit()
            conn.close()



def create_user(username, email, password_hash):
    """Returns True if the user was created, False if the email is already used."""
    conn = get_connection()
    try:
        conn.execute(
            "INSERT INTO users (username, email, password, joined_at) VALUES (?, ?, ?, ?)",
            (username, email, password_hash, now_utc()),
        )
        conn.commit()
        created = True
    except sqlite3.IntegrityError:
        created = False
    conn.close()
    return created


def get_user_by_email(email):
    conn = get_connection()
    row = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
    conn.close()
    return row          


def get_admin_by_username(username):
    conn = get_connection()
    row = conn.execute("SELECT * FROM administrators WHERE username = ?", (username,)).fetchone()
    conn.close()
    return row

RESET_HOURS = 1  
def hash_token(token):
    return hashlib.sha256(token.encode()).hexdigest()


def create_reset_token(user_id):
    """Saves a new reset token for this user and returns the token (to put in the email)."""
    token = secrets.token_urlsafe(32)
    expires_at = (datetime.now(timezone.utc) + timedelta(hours=RESET_HOURS)).strftime(TIME_FORMAT)
    conn = get_connection()
    conn.execute(
        "INSERT INTO password_resets (user_id, token_hash, expires_at, created_at) VALUES (?, ?, ?, ?)",
        (user_id, hash_token(token), expires_at, now_utc()),
    )
    conn.commit()
    conn.close()
    return token


def count_recent_resets(user_id):
    """How many reset links were asked for ibn the last hour (so nobody can spam one person's inbox)."""
    since = (datetime.now(timezone.utc) - timedelta(hours=1)).strftime(TIME_FORMAT)
    conn = get_connection()
    row = conn.execute(
        "SELECT COUNT(*) FROM password_resets WHERE user_id = ? AND created_at >= ?",
        (user_id, since),
    ).fetchone()
    conn.close()
    return row[0]


def get_valid_reset(token):
    """Returns the reset row if the token exists, is not used and has not expired. Otherwise None."""
    conn = get_connection()
    row = conn.execute(
        "SELECT * FROM password_resets WHERE token_hash = ? AND used = 0 AND expires_at > ?",
        (hash_token(token), now_utc()),
    ).fetchone()
    conn.close()
    return row


def reset_password(user_id, new_password_hash):
    """Saves the new password and makes every reset link of this user unusable."""
    conn = get_connection()
    conn.execute("UPDATE users SET password = ? WHERE user_id = ?", (new_password_hash, user_id))
    conn.execute("UPDATE password_resets SET used = 1 WHERE user_id = ?", (user_id,))
    conn.commit()
    conn.close()

def add_history(user_id, original_text, result):
    """Saves one grammar check. Returns (history_id, created_at)."""
    created_at = now_utc()
    conn = get_connection()
    cursor = conn.execute(
        "INSERT INTO writing_history "
        "(user_id, original_text, corrected_text, result_json, score, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (user_id, original_text, result["corrected_text"], json.dumps(result),
         result["score"], created_at),
    )
    conn.commit()
    history_id = cursor.lastrowid       
    conn.close()
    return history_id, created_at


def get_recent_history(user_id):
    conn = get_connection()
    rows = conn.execute(
        "SELECT history_id, original_text, created_at FROM writing_history "
        "WHERE user_id = ? AND is_cleared = 0 ORDER BY history_id DESC LIMIT 15",
        (user_id,),
    ).fetchall()
    conn.close()
    return rows


def get_history_item(user_id, history_id):
    # we check user_id too, so nobody can open another person's writing
    conn = get_connection()
    row = conn.execute(
        "SELECT * FROM writing_history WHERE history_id = ? AND user_id = ? AND is_cleared = 0",
        (history_id, user_id),
    ).fetchone()
    conn.close()
    return row


def clear_history(user_id):
    conn = get_connection()
    conn.execute(
        "UPDATE writing_history SET original_text = '', corrected_text = '', "
        "result_json = '{}', is_cleared = 1 WHERE user_id = ?",
        (user_id,),
    )
    conn.commit()
    conn.close()


def count_checks_this_month(user_id):
    month_start = datetime.now(timezone.utc).strftime("%Y-%m-01 00:00:00")
    conn = get_connection()
    row = conn.execute(
        "SELECT COUNT(*) FROM writing_history WHERE user_id = ? AND created_at >= ?",
        (user_id, month_start),
    ).fetchone()
    conn.close()
    return row[0]


def add_feedback(user_id, rating, comment):
    conn = get_connection()
    conn.execute(
        "INSERT INTO feedback (user_id, rating, comment, created_at) VALUES (?, ?, ?, ?)",
        (user_id, rating, comment, now_utc()),
    )
    conn.commit()
    conn.close()


def overview_stats():
    now = datetime.now(timezone.utc)
    today = now.strftime("%Y-%m-%d")
    yesterday = (now - timedelta(days=1)).strftime("%Y-%m-%d")
    month_start = now.strftime("%Y-%m-01 00:00:00")
    week_start = (now - timedelta(days=7)).strftime(TIME_FORMAT)

    conn = get_connection()
    stats = {}

    stats["total_users"] = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]

    stats["new_users_month"] = conn.execute(
        "SELECT COUNT(*) FROM users WHERE joined_at >= ?", (month_start,)).fetchone()[0]

    stats["total_checks"] = conn.execute("SELECT COUNT(*) FROM writing_history").fetchone()[0]

    stats["checks_week"] = conn.execute(
        "SELECT COUNT(*) FROM writing_history WHERE created_at >= ?", (week_start,)).fetchone()[0]

    stats["active_today"] = conn.execute(
        "SELECT COUNT(DISTINCT user_id) FROM writing_history WHERE substr(created_at, 1, 10) = ?",
        (today,)).fetchone()[0]

    stats["active_yesterday"] = conn.execute(
        "SELECT COUNT(DISTINCT user_id) FROM writing_history WHERE substr(created_at, 1, 10) = ?",
        (yesterday,)).fetchone()[0]

    average = conn.execute("SELECT AVG(score) FROM writing_history").fetchone()[0]
    if average is None:
        stats["avg_score"] = None      
    else:
        stats["avg_score"] = round(average, 1)

    conn.close()
    return stats


def checks_per_day(since_date):
    """One row per day (from since_date, like '2026-11-25'): the day, number of checks, number of people."""
    conn = get_connection()
    rows = conn.execute(
        "SELECT substr(created_at, 1, 10) AS day, COUNT(*) AS total, "
        "COUNT(DISTINCT user_id) AS people FROM writing_history "
        "WHERE substr(created_at, 1, 10) >= ? GROUP BY day ORDER BY day",
        (since_date,),
    ).fetchall()
    conn.close()
    return rows


def all_users_with_stats(limit=None):
    sql = (
        "SELECT u.user_id, u.username, u.email, u.joined_at, "
        "COUNT(h.history_id) AS checks, MAX(h.created_at) AS last_active "
        "FROM users u LEFT JOIN writing_history h ON h.user_id = u.user_id "
        "GROUP BY u.user_id ORDER BY u.user_id DESC"
    )
    conn = get_connection()
    if limit is None:
        rows = conn.execute(sql).fetchall()
    else:
        rows = conn.execute(sql + " LIMIT ?", (limit,)).fetchall()
    conn.close()
    return rows


def all_feedback():
    conn = get_connection()
    rows = conn.execute(
        "SELECT f.feedback_id, f.rating, f.comment, f.created_at, u.username, u.email "
        "FROM feedback f JOIN users u ON u.user_id = f.user_id ORDER BY f.feedback_id DESC"
    ).fetchall()
    conn.close()
    return rows


def feedback_summary():
    conn = get_connection()
    row = conn.execute("SELECT COUNT(*), AVG(rating) FROM feedback").fetchone()
    conn.close()
    summary = {"total": row[0], "average": None}
    if row[1] is not None:
        summary["average"] = round(row[1], 2)
    return summary
