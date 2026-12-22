import json
import os
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import dns.resolver
from pymongo import ASCENDING, DESCENDING, MongoClient, ReturnDocument
from pymongo.errors import DuplicateKeyError

from reply_parser import PROFILE_FIELDS

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
SQLITE_PATH = DATA_DIR / "applications.db"
RESUME_DIR = DATA_DIR / "uploads"
ENV_PATH = ROOT / ".env"

PROFILE_SETTING_KEYS = [field["key"] for field in PROFILE_FIELDS if field["key"] not in {"resume", "applied_role"}]

_client = None
_db = None


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def load_env():
    values = {}
    if ENV_PATH.exists():
        for line in ENV_PATH.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip().strip('"').strip("'")
    for key, value in values.items():
        os.environ.setdefault(key, value)
    return values


def configure_dns():
    resolver = dns.resolver.Resolver(configure=True)
    nameservers = ["8.8.8.8", "1.1.1.1"]
    for server in resolver.nameservers:
        if server not in nameservers:
            nameservers.append(server)
    resolver.nameservers = nameservers
    dns.resolver.default_resolver = resolver


def mongo_settings():
    load_env()
    uri = (os.environ.get("MONGODB_URI") or "").strip()
    name = (os.environ.get("MONGODB_DB") or "applydesk").strip() or "applydesk"
    if not uri:
        raise RuntimeError("Add MONGODB_URI to the .env file before starting ApplyDesk.")
    return uri, name


def get_db():
    global _client, _db
    if _db is not None:
        return _db
    configure_dns()
    uri, name = mongo_settings()
    _client = MongoClient(uri, serverSelectionTimeoutMS=20000)
    _client.admin.command("ping")
    _db = _client[name]
    return _db


def save_secret(name, value):
    get_db().secrets.update_one(
        {"_id": name},
        {"$set": {"value": value, "updated_at": utc_now()}},
        upsert=True,
    )


def get_secret(name):
    row = get_db().secrets.find_one({"_id": name})
    return (row or {}).get("value")


def delete_secret(name):
    get_db().secrets.delete_one({"_id": name})


def save_blob(name, data, content_type="application/octet-stream"):
    get_db().blobs.update_one(
        {"_id": name},
        {"$set": {"data": data, "content_type": content_type, "updated_at": utc_now()}},
        upsert=True,
    )


def get_blob(name):
    row = get_db().blobs.find_one({"_id": name})
    if not row or row.get("data") is None:
        return None
    return bytes(row["data"])


def sync_local_runtime():
    credentials = ROOT / "credentials.json"
    if not credentials.exists():
        credentials = ROOT / "credentials.js"
    if credentials.exists() and not get_secret("google_credentials"):
        save_secret("google_credentials", credentials.read_text(encoding="utf-8"))
    token_file = ROOT / "token.json"
    if token_file.exists() and not get_secret("gmail_token"):
        save_secret("gmail_token", token_file.read_text(encoding="utf-8"))
    settings = get_settings()
    filename = settings.get("resume_filename") or ""
    resume_file = RESUME_DIR / filename if filename else None
    if resume_file and resume_file.exists() and not get_blob("resume_pdf"):
        save_blob("resume_pdf", resume_file.read_bytes(), "application/pdf")


def mongo_status():
    try:
        db = get_db()
        db.command("ping")
        return {"mongo_connected": True, "mongo_db": db.name}
    except Exception as exc:
        return {"mongo_connected": False, "mongo_db": "", "mongo_error": str(exc)}


def next_id(name):
    doc = get_db().counters.find_one_and_update(
        {"_id": name},
        {"$inc": {"seq": 1}},
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )
    return int(doc["seq"])


def ensure_counter(name, minimum):
    current = get_db().counters.find_one({"_id": name}) or {}
    seq = int(current.get("seq") or 0)
    if seq < minimum:
        get_db().counters.update_one({"_id": name}, {"$set": {"seq": minimum}}, upsert=True)


def public_doc(doc):
    if not doc:
        return None
    item = dict(doc)
    item.pop("_id", None)
    return item


def normalize_email(email):
    return (email or "").strip().lower()


def remember_email(email, status="extracted", extra=None):
    email = normalize_email(email)
    if not email:
        return
    now = utc_now()
    update = {
        "$set": {
            "email": email,
            "status": status,
            "updated_at": now,
        },
        "$setOnInsert": {
            "first_seen_at": now,
        },
    }
    if extra:
        update["$set"].update(extra)
    if status == "sent":
        update["$set"]["sent_at"] = extra.get("sent_at") if extra and extra.get("sent_at") else now
    get_db().used_emails.update_one({"email": email}, update, upsert=True)


def init_db():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    RESUME_DIR.mkdir(parents=True, exist_ok=True)
    db = get_db()
    db.settings.create_index("key", unique=True)
    db.posts.create_index("id", unique=True)
    db.applications.create_index("id", unique=True)
    db.applications.create_index([("recruiter_email", ASCENDING)])
    db.applications.create_index([("status", ASCENDING)])
    db.replies.create_index("id", unique=True)
    db.replies.create_index("gmail_message_id", unique=True)
    db.replies.create_index([("status", ASCENDING)])
    db.used_emails.create_index("email", unique=True)
    migrate_sqlite()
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
        "current_location": "",
        "preferred_location": "",
        "work_mode": "",
        "willing_to_relocate": "",
        "total_experience": "",
        "relevant_experience": "",
        "current_company": "",
        "current_company_experience": "",
        "current_designation": "",
        "current_ctc": "",
        "expected_ctc": "",
        "notice_period": "",
        "notice_negotiable": "",
        "joining_date": "",
        "pan_card": "",
        "date_of_birth": "",
        "last_working_day": "",
        "offer_in_hand": "",
        "skills": "",
        "certifications": "",
        "education": "",
        "linkedin_profile": "",
        "github_url": "",
        "portfolio_url": "",
        "availability": "",
        "reason_for_change": "",
        "work_authorization": "",
    }
    for key, value in defaults.items():
        db.settings.update_one({"key": key}, {"$setOnInsert": {"key": key, "value": value}}, upsert=True)
    current_keywords = db.settings.find_one({"key": "keywords"})
    if current_keywords and "kubernetes" in (current_keywords.get("value") or "").lower():
        db.settings.update_one({"key": "keywords"}, {"$set": {"value": defaults["keywords"]}})
    sync_used_emails()
    sync_local_runtime()


def migrate_sqlite():
    if not SQLITE_PATH.exists():
        return
    db = get_db()
    if db.applications.estimated_document_count() or db.settings.estimated_document_count():
        return
    conn = sqlite3.connect(SQLITE_PATH)
    conn.row_factory = sqlite3.Row
    try:
        settings = [dict(row) for row in conn.execute("SELECT key, value FROM settings")]
        posts = [dict(row) for row in conn.execute("SELECT * FROM posts")]
        applications = [dict(row) for row in conn.execute("SELECT * FROM applications")]
        replies = [dict(row) for row in conn.execute("SELECT * FROM replies")]
    finally:
        conn.close()
    if settings:
        db.settings.insert_many(settings)
    if posts:
        db.posts.insert_many(posts)
        ensure_counter("posts", max(item["id"] for item in posts))
    if applications:
        db.applications.insert_many(applications)
        ensure_counter("applications", max(item["id"] for item in applications))
    if replies:
        decoded = []
        for item in replies:
            item["requested_fields"] = json.loads(item.get("requested_fields") or "[]")
            item["missing_fields"] = json.loads(item.get("missing_fields") or "[]")
            item["attach_resume"] = bool(item.get("attach_resume"))
            decoded.append(item)
        db.replies.insert_many(decoded)
        ensure_counter("replies", max(item["id"] for item in replies))


def sync_used_emails():
    for item in get_db().applications.find({}, {"recruiter_email": 1, "status": 1, "sent_at": 1, "job_title": 1, "company": 1}):
        email = item.get("recruiter_email")
        status = item.get("status") or "extracted"
        extra = {
            "job_title": item.get("job_title") or "",
            "company": item.get("company") or "",
        }
        if item.get("sent_at"):
            extra["sent_at"] = item["sent_at"]
        remember_email(email, "sent" if status == "sent" else status, extra)


def get_settings():
    rows = get_db().settings.find()
    return {row["key"]: row.get("value", "") for row in rows}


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
        *PROFILE_SETTING_KEYS,
    }
    db = get_db()
    for key, value in payload.items():
        if key in allowed:
            db.settings.update_one(
                {"key": key},
                {"$set": {"key": key, "value": "" if value is None else str(value)}},
                upsert=True,
            )


def insert_post(source_text, job_title, company):
    post_id = next_id("posts")
    get_db().posts.insert_one(
        {
            "id": post_id,
            "source_text": source_text,
            "job_title": job_title,
            "company": company,
            "created_at": utc_now(),
        }
    )
    return post_id


def already_applied(email):
    email = normalize_email(email)
    used = get_db().used_emails.find_one({"email": email})
    if used:
        return public_doc(used)
    row = get_db().applications.find_one(
        {"recruiter_email": {"$regex": f"^{re.escape(email)}$", "$options": "i"}},
        sort=[("id", DESCENDING)],
    )
    return public_doc(row)


def insert_application(record):
    app_id = next_id("applications")
    email = record["recruiter_email"]
    doc = {
        "id": app_id,
        "post_id": record.get("post_id"),
        "recruiter_email": email,
        "job_title": record.get("job_title"),
        "company": record.get("company"),
        "snippet": record.get("snippet"),
        "subject": record.get("subject"),
        "body": record.get("body"),
        "status": record.get("status", "pending"),
        "error": record.get("error") or "",
        "created_at": utc_now(),
        "sent_at": record.get("sent_at"),
        "gmail_message_id": record.get("gmail_message_id") or "",
        "gmail_thread_id": record.get("gmail_thread_id") or "",
    }
    get_db().applications.insert_one(doc)
    remember_email(
        email,
        "sent" if doc["status"] == "sent" else doc["status"],
        {"job_title": doc.get("job_title") or "", "company": doc.get("company") or ""},
    )
    return app_id


def list_applications(status=None):
    query = {"status": status} if status else {}
    rows = get_db().applications.find(query).sort("id", DESCENDING)
    return [public_doc(row) for row in rows]


def get_application(app_id):
    return public_doc(get_db().applications.find_one({"id": int(app_id)}))


def find_application_for_reply(from_email, thread_id="", subject=""):
    db = get_db()
    if thread_id:
        row = db.applications.find_one(
            {"gmail_thread_id": thread_id, "status": "sent"},
            sort=[("id", DESCENDING)],
        )
        if row:
            return public_doc(row)
    if from_email:
        row = db.applications.find_one(
            {
                "recruiter_email": {"$regex": f"^{re.escape(normalize_email(from_email))}$", "$options": "i"},
                "status": "sent",
            },
            sort=[("id", DESCENDING)],
        )
        if row:
            return public_doc(row)
    cleaned = (subject or "").strip()
    while cleaned.lower().startswith(("re:", "fw:", "fwd:")):
        cleaned = cleaned.split(":", 1)[-1].strip()
    if cleaned:
        rows = list(
            db.applications.find(
                {"status": "sent", "subject": {"$regex": f"^{re.escape(cleaned)}$", "$options": "i"}}
            ).sort("id", DESCENDING)
        )
        if len(rows) == 1:
            return public_doc(rows[0])
    return None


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
        "gmail_message_id",
        "gmail_thread_id",
    }
    updates = {key: value for key, value in fields.items() if key in allowed}
    if not updates:
        return
    get_db().applications.update_one({"id": int(app_id)}, {"$set": updates})
    item = get_application(app_id)
    if item:
        remember_email(
            item.get("recruiter_email"),
            "sent" if item.get("status") == "sent" else item.get("status") or "extracted",
            {
                "job_title": item.get("job_title") or "",
                "company": item.get("company") or "",
                "sent_at": item.get("sent_at") or "",
            },
        )


def delete_application(app_id):
    item = get_application(app_id)
    get_db().applications.delete_one({"id": int(app_id)})
    if item:
        remember_email(
            item.get("recruiter_email"),
            "sent" if item.get("status") == "sent" else "extracted",
            {"job_title": item.get("job_title") or "", "company": item.get("company") or ""},
        )


def sent_today_count():
    today = datetime.now(timezone.utc).date().isoformat()
    return get_db().applications.count_documents(
        {"status": "sent", "sent_at": {"$regex": f"^{today}"}}
    )


def _decode_reply(row):
    item = public_doc(row)
    if not item:
        return None
    requested = item.get("requested_fields") or []
    missing = item.get("missing_fields") or []
    if isinstance(requested, str):
        requested = json.loads(requested or "[]")
    if isinstance(missing, str):
        missing = json.loads(missing or "[]")
    item["requested_fields"] = requested
    item["missing_fields"] = missing
    item["attach_resume"] = bool(item.get("attach_resume"))
    return item


def insert_reply(record):
    reply_id = next_id("replies")
    doc = {
        "id": reply_id,
        "application_id": record.get("application_id"),
        "gmail_message_id": record["gmail_message_id"],
        "gmail_thread_id": record.get("gmail_thread_id") or "",
        "rfc_message_id": record.get("rfc_message_id") or "",
        "from_email": record.get("from_email") or "",
        "subject": record.get("subject") or "",
        "body": record.get("body") or "",
        "received_at": record.get("received_at") or utc_now(),
        "requested_fields": record.get("requested_fields") or [],
        "missing_fields": record.get("missing_fields") or [],
        "reply_subject": record.get("reply_subject") or "",
        "reply_body": record.get("reply_body") or "",
        "attach_resume": bool(record.get("attach_resume")),
        "status": record.get("status", "pending"),
        "error": record.get("error") or "",
        "created_at": utc_now(),
        "sent_at": record.get("sent_at"),
    }
    try:
        get_db().replies.insert_one(doc)
    except DuplicateKeyError:
        return None
    return reply_id


def delete_sample_replies():
    get_db().replies.delete_many(
        {
            "$or": [
                {"gmail_message_id": {"$regex": "^sample-"}},
                {"from_email": {"$regex": "\\.example$"}},
            ]
        }
    )


def delete_pending_replies():
    get_db().replies.delete_many({"status": "pending"})


def reply_exists(gmail_message_id):
    return bool(get_db().replies.find_one({"gmail_message_id": gmail_message_id}, {"id": 1}))


def list_replies(status=None):
    query = {"status": status} if status else {}
    rows = get_db().replies.find(query).sort("id", DESCENDING)
    return [_decode_reply(row) for row in rows]


def get_reply(reply_id):
    return _decode_reply(get_db().replies.find_one({"id": int(reply_id)}))


def update_reply(reply_id, fields):
    allowed = {
        "reply_subject",
        "reply_body",
        "status",
        "error",
        "sent_at",
        "attach_resume",
        "missing_fields",
        "requested_fields",
    }
    updates = {}
    for key, value in fields.items():
        if key not in allowed:
            continue
        if key in {"missing_fields", "requested_fields"} and isinstance(value, str):
            value = json.loads(value or "[]")
        if key == "attach_resume":
            value = bool(value)
        updates[key] = value
    if not updates:
        return
    get_db().replies.update_one({"id": int(reply_id)}, {"$set": updates})


def stats():
    db = get_db()
    counts = {row["_id"]: row["n"] for row in db.applications.aggregate([{"$group": {"_id": "$status", "n": {"$sum": 1}}}])}
    reply_counts = {row["_id"]: row["n"] for row in db.replies.aggregate([{"$group": {"_id": "$status", "n": {"$sum": 1}}}])}
    return {
        "pending": counts.get("pending", 0),
        "sent": counts.get("sent", 0),
        "failed": counts.get("failed", 0),
        "skipped": counts.get("skipped", 0),
        "duplicate": counts.get("duplicate", 0),
        "sent_today": sent_today_count(),
        "replies_pending": reply_counts.get("pending", 0),
        "replies_sent": reply_counts.get("sent", 0),
        "used_emails": db.used_emails.count_documents({}),
    }
