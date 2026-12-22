import json
import mimetypes
import re
import secrets
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import db
import extractor
import mailer

ROOT = Path(__file__).resolve().parent
HOST = "127.0.0.1"
PORT = 5000
OAUTH_STATES = set()

db.init_db()


def resume_path():
    settings = db.get_settings()
    filename = settings.get("resume_filename") or ""
    if not filename:
        return None
    path = db.RESUME_DIR / filename
    return path if path.exists() else None


def template_values(settings, job_title="", company="", recruiter_email=""):
    return {
        "full_name": settings.get("full_name", ""),
        "phone": settings.get("phone", ""),
        "job_title": job_title or settings.get("job_title") or "DevOps Engineer",
        "company": company or "your team",
        "recruiter_email": recruiter_email,
    }


def refresh_pending_templates(settings):
    for item in db.list_applications("pending"):
        values = template_values(
            settings,
            item.get("job_title") or settings.get("job_title"),
            item.get("company"),
            item.get("recruiter_email"),
        )
        db.update_application(
            item["id"],
            {
                "subject": mailer.render_template(settings.get("subject_template"), values),
                "body": mailer.render_template(settings.get("body_template"), values),
            },
        )


def public_status():
    settings = db.get_settings()
    gmail_email = settings.get("gmail_email") or ""
    connected = bool(mailer.load_credentials())
    if connected and not gmail_email:
        gmail_email = mailer.connected_email()
        if gmail_email:
            db.update_settings({"gmail_email": gmail_email})
            settings = db.get_settings()
    path = resume_path()
    return {
        "settings": settings,
        "gmail_connected": connected,
        "gmail_email": gmail_email,
        "credentials_configured": mailer.credentials_configured(),
        "resume_uploaded": bool(path),
        "resume_filename": path.name if path else "",
        "stats": db.stats(),
    }


def parse_multipart(handler):
    content_type = handler.headers.get("Content-Type", "")
    match = re.search(r"boundary=(.+)", content_type)
    if not match:
        raise ValueError("Missing multipart boundary.")
    boundary = match.group(1).strip().strip('"').encode("utf-8")
    length = int(handler.headers.get("Content-Length", "0"))
    body = handler.rfile.read(length)
    parts = body.split(b"--" + boundary)
    files = {}
    for part in parts:
        if b"Content-Disposition" not in part:
            continue
        header_blob, _, content = part.partition(b"\r\n\r\n")
        if not content:
            continue
        if content.endswith(b"\r\n"):
            content = content[:-2]
        headers = header_blob.decode("utf-8", errors="replace")
        name_match = re.search(r'name="([^"]+)"', headers)
        filename_match = re.search(r'filename="([^"]*)"', headers)
        if not name_match:
            continue
        files[name_match.group(1)] = {
            "filename": filename_match.group(1) if filename_match else "",
            "content": content,
        }
    return files


class AppHandler(BaseHTTPRequestHandler):
    server_version = "ApplyDesk/1.0"

    def log_message(self, format, *args):
        print("[%s] %s" % (self.log_date_time_string(), format % args))

    def send_json(self, payload, status=200, extra_headers=None):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if extra_headers:
            for key, value in extra_headers.items():
                self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def send_bytes(self, body, content_type, status=200):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def redirect(self, location, extra_headers=None):
        self.send_response(302)
        self.send_header("Location", location)
        if extra_headers:
            for key, value in extra_headers.items():
                self.send_header(key, value)
        self.end_headers()

    def read_json(self):
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0:
            return {}
        raw = self.rfile.read(length).decode("utf-8")
        return json.loads(raw) if raw else {}

    def cookie_value(self, name):
        cookie = SimpleCookie()
        cookie.load(self.headers.get("Cookie", ""))
        morsel = cookie.get(name)
        return morsel.value if morsel else ""

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        if path == "/":
            html = (ROOT / "templates" / "index.html").read_bytes()
            self.send_bytes(html, "text/html; charset=utf-8")
            return
        if path.startswith("/static/"):
            relative = path[len("/static/") :]
            file_path = (ROOT / "static" / relative).resolve()
            if ROOT / "static" not in file_path.parents and file_path != ROOT / "static":
                self.send_json({"error": "Not found."}, 404)
                return
            if not file_path.exists() or not file_path.is_file():
                self.send_json({"error": "Not found."}, 404)
                return
            content_type = mimetypes.guess_type(str(file_path))[0] or "application/octet-stream"
            self.send_bytes(file_path.read_bytes(), content_type)
            return
        if path == "/api/status":
            self.send_json(public_status())
            return
        if path == "/api/queue":
            query = parse_qs(parsed.query)
            status = (query.get("status") or [None])[0]
            self.send_json({"items": db.list_applications(status), "stats": db.stats()})
            return
        if path == "/api/gmail/connect":
            if not mailer.credentials_configured():
                self.send_json(
                    {"error": "Add credentials.json from Google Cloud Console before connecting Gmail."},
                    400,
                )
                return
            state = secrets.token_urlsafe(24)
            OAUTH_STATES.add(state)
            self.redirect(
                mailer.authorization_url(state),
                {"Set-Cookie": f"oauth_state={state}; HttpOnly; Path=/; SameSite=Lax"},
            )
            return
        if path == "/oauth2callback":
            query = parse_qs(parsed.query)
            state = (query.get("state") or [""])[0]
            code = (query.get("code") or [""])[0]
            cookie_state = self.cookie_value("oauth_state")
            if not code or state not in OAUTH_STATES or state != cookie_state:
                self.send_json({"error": "Gmail authorization failed. Try connecting again."}, 400)
                return
            OAUTH_STATES.discard(state)
            try:
                mailer.exchange_code(code)
                email = mailer.connected_email()
                db.update_settings({"gmail_email": email})
            except Exception as exc:
                self.send_json({"error": str(exc)}, 400)
                return
            self.redirect("/?gmail=connected")
            return
        self.send_json({"error": "Not found."}, 404)

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path
        try:
            if path == "/api/settings":
                db.update_settings(self.read_json())
                refresh_pending_templates(db.get_settings())
                self.send_json(public_status())
                return
            if path == "/api/resume":
                files = parse_multipart(self)
                uploaded = files.get("resume")
                if not uploaded or not uploaded["filename"]:
                    self.send_json({"error": "Choose a PDF resume to upload."}, 400)
                    return
                filename = Path(uploaded["filename"]).name
                if not filename.lower().endswith(".pdf"):
                    self.send_json({"error": "Resume must be a PDF file."}, 400)
                    return
                safe = re.sub(r"[^A-Za-z0-9._-]", "_", filename) or "resume.pdf"
                db.RESUME_DIR.mkdir(parents=True, exist_ok=True)
                destination = db.RESUME_DIR / safe
                destination.write_bytes(uploaded["content"])
                db.update_settings({"resume_filename": safe})
                self.send_json(public_status())
                return
            if path == "/api/gmail/disconnect":
                mailer.disconnect()
                db.update_settings({"gmail_email": ""})
                self.send_json(public_status())
                return
            if path == "/api/posts/extract":
                payload = self.read_json()
                raw_text = (payload.get("text") or "").strip()
                if not raw_text:
                    self.send_json({"error": "Paste LinkedIn posts or recruiter emails first."}, 400)
                    return
                settings = db.get_settings()
                if payload.get("job_title") or payload.get("full_name") or payload.get("phone") is not None:
                    db.update_settings(
                        {
                            "job_title": payload.get("job_title") or settings.get("job_title"),
                            "full_name": payload.get("full_name") or settings.get("full_name"),
                            "phone": payload.get("phone") if payload.get("phone") is not None else settings.get("phone"),
                        }
                    )
                    settings = db.get_settings()
                fallback_title = settings.get("job_title") or "DevOps Engineer"
                parsed = extractor.parse_pasted_content(raw_text, fallback_title)
                if not parsed:
                    self.send_json({"error": "No valid emails found in the pasted text."}, 400)
                    return
                emails = [item["email"] for item in parsed]
                post_id = db.insert_post(raw_text, fallback_title, "")
                created = []
                skipped = []
                for item in parsed:
                    email = item["email"]
                    job_title = item.get("job_title") or fallback_title
                    existing = db.already_applied(email)
                    values = template_values(settings, job_title, item.get("company") or "", email)
                    record = {
                        "post_id": post_id,
                        "recruiter_email": email,
                        "job_title": job_title,
                        "company": item.get("company") or "",
                        "snippet": item.get("snippet") or email,
                        "subject": mailer.render_template(settings.get("subject_template"), values),
                        "body": mailer.render_template(settings.get("body_template"), values),
                        "status": "duplicate" if existing else "pending",
                    }
                    app_id = db.insert_application(record)
                    if existing:
                        skipped.append({"id": app_id, "email": email, "reason": "duplicate"})
                    else:
                        created.append(db.get_application(app_id))
                self.send_json(
                    {
                        "created": created,
                        "skipped": skipped,
                        "emails_found": len(emails),
                        "stats": db.stats(),
                    }
                )
                return
            if path == "/api/queue/send":
                self.handle_send()
                return
            if path == "/api/sample":
                sample_path = ROOT / "data" / "sample-linkedin-paste.txt"
                sample = sample_path.read_text(encoding="utf-8") if sample_path.exists() else (
                    "Send your resume to priya.recruiter@northwind.example\n"
                    "Please share CV at talent@cloudspan.example"
                )
                self.send_json({"text": sample})
                return
        except Exception as exc:
            self.send_json({"error": str(exc)}, 400)
            return
        self.send_json({"error": "Not found."}, 404)

    def do_PATCH(self):
        match = re.fullmatch(r"/api/queue/(\d+)", urlparse(self.path).path)
        if not match:
            self.send_json({"error": "Not found."}, 404)
            return
        app_id = int(match.group(1))
        if not db.get_application(app_id):
            self.send_json({"error": "Application not found."}, 404)
            return
        db.update_application(app_id, self.read_json())
        self.send_json(db.get_application(app_id))

    def do_DELETE(self):
        match = re.fullmatch(r"/api/queue/(\d+)", urlparse(self.path).path)
        if not match:
            self.send_json({"error": "Not found."}, 404)
            return
        db.delete_application(int(match.group(1)))
        self.send_json({"ok": True, "stats": db.stats()})

    def handle_send(self):
        payload = self.read_json()
        ids = payload.get("ids") or []
        if not ids:
            self.send_json({"error": "Select at least one application to send."}, 400)
            return
        settings = db.get_settings()
        path = resume_path()
        if not mailer.load_credentials():
            self.send_json({"error": "Connect Gmail before sending applications."}, 400)
            return
        if not path:
            self.send_json({"error": "Upload your PDF resume before sending."}, 400)
            return
        try:
            daily_limit = max(1, int(settings.get("daily_limit") or 25))
        except ValueError:
            daily_limit = 25
        remaining = daily_limit - db.sent_today_count()
        if remaining <= 0:
            self.send_json({"error": f"Daily send limit of {daily_limit} reached."}, 400)
            return
        results = []
        for app_id in ids:
            if remaining <= 0:
                results.append({"id": app_id, "status": "failed", "error": "Daily send limit reached."})
                continue
            item = db.get_application(int(app_id))
            if not item:
                results.append({"id": app_id, "status": "failed", "error": "Not found."})
                continue
            if item["status"] == "sent":
                results.append({"id": app_id, "status": "sent", "error": "Already sent."})
                continue
            try:
                mailer.send_application(
                    item["recruiter_email"],
                    item["subject"],
                    item["body"],
                    path,
                    path.name,
                )
                db.update_application(item["id"], {"status": "sent", "error": "", "sent_at": db.utc_now()})
                remaining -= 1
                results.append({"id": item["id"], "status": "sent"})
            except Exception as exc:
                db.update_application(item["id"], {"status": "failed", "error": str(exc)})
                results.append({"id": item["id"], "status": "failed", "error": str(exc)})
        self.send_json({"results": results, "stats": db.stats()})


def main():
    server = ThreadingHTTPServer((HOST, PORT), AppHandler)
    print(f"ApplyDesk running at http://{HOST}:{PORT}")
    server.serve_forever()


if __name__ == "__main__":
    main()
