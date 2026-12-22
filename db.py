import sqlite3
from datetime import datetime, timezone
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent / "data"
DB_PATH = DATA_DIR / "applications.db"
RESUME_DIR = DATA_DIR / "uploads"


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def connect():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    RESUME_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    with connect() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS posts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source_text TEXT NOT NULL,
                job_title TEXT,
                company TEXT,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS applications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                post_id INTEGER,
                recruiter_email TEXT NOT NULL,
                job_title TEXT,
                company TEXT,
                snippet TEXT,
                subject TEXT,
                body TEXT,
                status TEXT NOT NULL DEFAULT 'pending',
                error TEXT,
                created_at TEXT NOT NULL,
                sent_at TEXT,
                FOREIGN KEY (post_id) REFERENCES posts(id)
            );

            CREATE INDEX IF NOT EXISTS idx_applications_email
                ON applications(recruiter_email);
            CREATE INDEX IF NOT EXISTS idx_applications_status
                ON applications(status);
            """
        )
        defaults = {
            "full_name": "Ashwani Kumar",
            "phone": "",
            "job_title": "DevOps Engineer",
            "linkedin_url": "https://www.linkedin.com/search/results/content/?keywords=devops%20hiring&origin=FACETED_SEARCH&datePosted=%5B%22past-24h%22%5D",
            "keywords": "devops hiring,devsecops hiring,sre hiring,platform engineer hiring,cloud engineer hiring",
            "date_posted": "past-24h",
            "daily_limit": "25",
            "subject_template": "Application for {{job_title}} | {{full_name}}",
            "body_template": (
                "Hi,\n\n"
                "I came across your LinkedIn post regarding the {{job_title}} opportunity.\n\n"
                "I am interested in this position and would like to apply.\n\n"
                "Please find my resume attached for your consideration.\n\n"
                "Best regards,\n"
                "{{full_name}}\n"
                "{{phone}}"
            ),
            "resume_filename": "",
            "gmail_email": "",
        }
        for key, value in defaults.items():
            conn.execute(
                "INSERT OR IGNORE INTO settings(key, value) VALUES (?, ?)",
                (key, value),
            )
        current_keywords = conn.execute(
            "SELECT value FROM settings WHERE key = 'keywords'"
        ).fetchone()
        if current_keywords and "kubernetes" in (current_keywords["value"] or "").lower():
            conn.execute(
                "UPDATE settings SET value = ? WHERE key = 'keywords'",
                (defaults["keywords"],),
            )


def get_settings():
    with connect() as conn:
        rows = conn.execute("SELECT key, value FROM settings").fetchall()
    return {row["key"]: row["value"] for row in rows}


def update_settings(payload):
    allowed = {
        "full_name",
        "phone",
        "job_title",
        "linkedin_url",
        "keywords",
        "date_posted",
        "daily_limit",
        "subject_template",
        "body_template",
        "resume_filename",
        "gmail_email",
    }
    with connect() as conn:
        for key, value in payload.items():
            if key in allowed:
                conn.execute(
                    "INSERT INTO settings(key, value) VALUES (?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (key, "" if value is None else str(value)),
                )


def insert_post(source_text, job_title, company):
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO posts(source_text, job_title, company, created_at) VALUES (?, ?, ?, ?)",
            (source_text, job_title, company, utc_now()),
        )
        return cur.lastrowid


def already_applied(email):
    with connect() as conn:
        row = conn.execute(
            """
            SELECT id, status FROM applications
            WHERE lower(recruiter_email) = lower(?)
              AND status IN ('pending', 'sent')
            ORDER BY id DESC LIMIT 1
            """,
            (email,),
        ).fetchone()
    return dict(row) if row else None


def insert_application(record):
    with connect() as conn:
        cur = conn.execute(
            """
            INSERT INTO applications(
                post_id, recruiter_email, job_title, company, snippet,
                subject, body, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record.get("post_id"),
                record["recruiter_email"],
                record.get("job_title"),
                record.get("company"),
                record.get("snippet"),
                record.get("subject"),
                record.get("body"),
                record.get("status", "pending"),
                utc_now(),
            ),
        )
        return cur.lastrowid


def list_applications(status=None):
    query = "SELECT * FROM applications"
    params = []
    if status:
        query += " WHERE status = ?"
        params.append(status)
    query += " ORDER BY id DESC"
    with connect() as conn:
        rows = conn.execute(query, params).fetchall()
    return [dict(row) for row in rows]


def get_application(app_id):
    with connect() as conn:
        row = conn.execute(
            "SELECT * FROM applications WHERE id = ?", (app_id,)
        ).fetchone()
    return dict(row) if row else None


def update_application(app_id, fields):
    allowed = {
        "recruiter_email",
        "job_title",
        "company",
        "subject",
        "body",
        "status",
        "error",
        "sent_at",
    }
    assignments = []
    values = []
    for key, value in fields.items():
        if key in allowed:
            assignments.append(f"{key} = ?")
            values.append(value)
    if not assignments:
        return
    values.append(app_id)
    with connect() as conn:
        conn.execute(
            f"UPDATE applications SET {', '.join(assignments)} WHERE id = ?",
            values,
        )


def delete_application(app_id):
    with connect() as conn:
        conn.execute("DELETE FROM applications WHERE id = ?", (app_id,))


def sent_today_count():
    today = datetime.now(timezone.utc).date().isoformat()
    with connect() as conn:
        row = conn.execute(
            """
            SELECT COUNT(*) AS n FROM applications
            WHERE status = 'sent' AND sent_at LIKE ?
            """,
            (f"{today}%",),
        ).fetchone()
    return int(row["n"])


def stats():
    with connect() as conn:
        rows = conn.execute(
            "SELECT status, COUNT(*) AS n FROM applications GROUP BY status"
        ).fetchall()
    counts = {row["status"]: row["n"] for row in rows}
    return {
        "pending": counts.get("pending", 0),
        "sent": counts.get("sent", 0),
        "failed": counts.get("failed", 0),
        "skipped": counts.get("skipped", 0),
        "duplicate": counts.get("duplicate", 0),
        "sent_today": sent_today_count(),
    }
