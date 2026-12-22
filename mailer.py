import base64
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from email.header import decode_header, make_header
from email.mime.application import MIMEApplication
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import parsedate_to_datetime
from pathlib import Path

from ssl_util import ssl_context

ROOT = Path(__file__).resolve().parent
CREDENTIALS_CANDIDATES = [ROOT / "credentials.json", ROOT / "credentials.js"]
CREDENTIALS_FILE = ROOT / "credentials.json"
TOKEN_FILE = ROOT / "token.json"
SCOPES = [
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/userinfo.email",
    "openid",
]


def public_base_url():
    return (
        os.environ.get("PUBLIC_URL")
        or os.environ.get("RENDER_EXTERNAL_URL")
        or "http://127.0.0.1:5000"
    ).rstrip("/")


def redirect_uri():
    return public_base_url() + "/oauth2callback"


AUTH_URI = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URI = "https://oauth2.googleapis.com/token"
READ_SCOPES = {
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.modify",
    "https://mail.google.com/",
}


def credentials_path():
    for path in CREDENTIALS_CANDIDATES:
        if path.exists():
            return path
    return CREDENTIALS_FILE


def load_client_json():
    raw = (os.environ.get("GOOGLE_CREDENTIALS_JSON") or "").strip()
    if raw:
        return json.loads(raw)
    try:
        import db
        stored = db.get_secret("google_credentials")
        if stored:
            return json.loads(stored)
    except Exception:
        pass
    path = credentials_path()
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return None


def credentials_configured():
    return bool(load_client_json())


def load_client_config():
    data = load_client_json()
    if not data:
        raise ValueError("Add Google OAuth credentials before connecting Gmail.")
    client = data.get("web") or data.get("installed")
    if not client:
        raise ValueError("credentials.json must contain a web or installed OAuth client.")
    return client


def authorization_url(state):
    client = load_client_config()
    query = urllib.parse.urlencode(
        {
            "client_id": client["client_id"],
            "redirect_uri": redirect_uri(),
            "response_type": "code",
            "scope": " ".join(SCOPES),
            "access_type": "offline",
            "include_granted_scopes": "true",
            "prompt": "consent",
            "state": state,
        }
    )
    return f"{AUTH_URI}?{query}"


def is_rate_limit_error(status, detail):
    text = (detail or "").lower()
    return status in {403, 429} and (
        "ratelimitexceeded" in text
        or "quota exceeded" in text
        or "rate_limit_exceeded" in text
        or "usagelimits" in text
    )


def http_json(url, data=None, headers=None, method=None, retries=4):
    body = None
    req_headers = dict(headers or {})
    if data is not None and not isinstance(data, (bytes, bytearray)):
        if req_headers.get("Content-Type") == "application/json":
            body = json.dumps(data).encode("utf-8")
        else:
            body = urllib.parse.urlencode(data).encode("utf-8")
            req_headers.setdefault("Content-Type", "application/x-www-form-urlencoded")
    elif isinstance(data, (bytes, bytearray)):
        body = data
    last_error = None
    for attempt in range(retries):
        request = urllib.request.Request(url, data=body, headers=req_headers, method=method)
        try:
            with urllib.request.urlopen(request, context=ssl_context(), timeout=30) as response:
                payload = response.read().decode("utf-8")
                return json.loads(payload) if payload else {}
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            last_error = RuntimeError(f"Google API error {exc.code}: {detail}")
            if is_rate_limit_error(exc.code, detail) and attempt < retries - 1:
                time.sleep(2 ** attempt)
                continue
            if is_rate_limit_error(exc.code, detail):
                raise RuntimeError(
                    "Gmail quota is temporarily exceeded. Wait one minute, then check replies again."
                ) from exc
            raise last_error from exc
    raise last_error


def save_token(token):
    payload = json.dumps(token, indent=2)
    try:
        TOKEN_FILE.write_text(payload, encoding="utf-8")
    except OSError:
        pass
    try:
        import db
        db.save_secret("gmail_token", payload)
    except Exception:
        pass


def load_token():
    try:
        import db
        stored = db.get_secret("gmail_token")
        if stored:
            return json.loads(stored)
    except Exception:
        pass
    if not TOKEN_FILE.exists():
        return None
    return json.loads(TOKEN_FILE.read_text(encoding="utf-8"))


def exchange_code(code):
    client = load_client_config()
    token = http_json(
        client.get("token_uri") or TOKEN_URI,
        {
            "code": code,
            "client_id": client["client_id"],
            "client_secret": client["client_secret"],
            "redirect_uri": redirect_uri(),
            "grant_type": "authorization_code",
        },
    )
    token["expires_at"] = int(time.time()) + int(token.get("expires_in", 3600)) - 60
    save_token(token)
    return token


def refresh_token(token):
    client = load_client_config()
    refreshed = http_json(
        client.get("token_uri") or TOKEN_URI,
        {
            "refresh_token": token["refresh_token"],
            "client_id": client["client_id"],
            "client_secret": client["client_secret"],
            "grant_type": "refresh_token",
        },
    )
    token["access_token"] = refreshed["access_token"]
    token["expires_at"] = int(time.time()) + int(refreshed.get("expires_in", 3600)) - 60
    if refreshed.get("refresh_token"):
        token["refresh_token"] = refreshed["refresh_token"]
    if refreshed.get("scope"):
        token["scope"] = refreshed["scope"]
    save_token(token)
    return token


def load_credentials():
    token = load_token()
    if not token or not token.get("access_token"):
        return None
    if int(token.get("expires_at") or 0) <= int(time.time()):
        if not token.get("refresh_token"):
            return None
        token = refresh_token(token)
    return token


def granted_scopes():
    token = load_token() or {}
    return set((token.get("scope") or "").split())


_READ_PROBE = {"checked": False, "ok": False}


def can_read_mail():
    token = load_credentials()
    if not token:
        _READ_PROBE["checked"] = False
        _READ_PROBE["ok"] = False
        return False
    scopes = granted_scopes()
    if scopes:
        return bool(scopes & READ_SCOPES)
    if _READ_PROBE["checked"]:
        return _READ_PROBE["ok"]
    try:
        gmail_get("profile")
        _READ_PROBE["ok"] = True
    except Exception:
        _READ_PROBE["ok"] = False
    _READ_PROBE["checked"] = True
    return _READ_PROBE["ok"]


def connected_email():
    token = load_credentials()
    if not token:
        return ""
    try:
        info = http_json(
            "https://www.googleapis.com/oauth2/v2/userinfo",
            headers={"Authorization": f"Bearer {token['access_token']}"},
        )
        return info.get("email", "")
    except Exception:
        return ""


def disconnect():
    _READ_PROBE["checked"] = False
    _READ_PROBE["ok"] = False
    if TOKEN_FILE.exists():
        TOKEN_FILE.unlink()
    try:
        import db
        db.delete_secret("gmail_token")
    except Exception:
        pass


def render_template(template, values):
    rendered = template or ""
    for key, value in values.items():
        rendered = rendered.replace("{{" + key + "}}", value or "")
    return rendered.strip()


def gmail_headers(token):
    return {
        "Authorization": f"Bearer {token['access_token']}",
        "Content-Type": "application/json",
    }


def gmail_get(path, query=None):
    token = load_credentials()
    if not token:
        raise RuntimeError("Gmail is not connected.")
    url = f"https://gmail.googleapis.com/gmail/v1/users/me/{path}"
    if query:
        url += "?" + urllib.parse.urlencode(query, doseq=True)
    return http_json(url, headers={"Authorization": f"Bearer {token['access_token']}"})


def decode_header_value(value):
    if not value:
        return ""
    try:
        return str(make_header(decode_header(value)))
    except Exception:
        return value


def header_map(payload):
    headers = {}
    for item in payload.get("headers") or []:
        headers[item.get("name", "").lower()] = decode_header_value(item.get("value") or "")
    return headers


def decode_part_data(data):
    if not data:
        return ""
    padded = data + "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(padded.encode("utf-8")).decode("utf-8", errors="replace")


def walk_parts(payload):
    if not payload:
        return
    yield payload
    for part in payload.get("parts") or []:
        yield from walk_parts(part)


def extract_body(payload):
    plain = []
    html = []
    for part in walk_parts(payload):
        mime = (part.get("mimeType") or "").lower()
        data = ((part.get("body") or {}).get("data")) or ""
        if not data:
            continue
        text = decode_part_data(data)
        if mime == "text/plain":
            plain.append(text)
        elif mime == "text/html":
            html.append(text)
    if plain:
        return "\n".join(plain).strip()
    if html:
        text = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", html[0])
        text = re.sub(r"(?i)<br\s*/?>", "\n", text)
        text = re.sub(r"(?i)</p>", "\n", text)
        text = re.sub(r"<[^>]+>", " ", text)
        return re.sub(r"[ \t]+\n", "\n", text).strip()
    return ""


def parse_message(message):
    payload = message.get("payload") or {}
    headers = header_map(payload)
    received = headers.get("date") or ""
    try:
        received_at = parsedate_to_datetime(received).isoformat() if received else ""
    except Exception:
        received_at = received
    return {
        "gmail_message_id": message.get("id") or "",
        "gmail_thread_id": message.get("threadId") or "",
        "rfc_message_id": headers.get("message-id") or "",
        "from_header": headers.get("from") or "",
        "to_header": headers.get("to") or "",
        "subject": headers.get("subject") or "",
        "body": extract_body(payload) or (message.get("snippet") or ""),
        "received_at": received_at,
        "label_ids": message.get("labelIds") or [],
    }


def list_message_ids(query, max_results=50):
    ids = []
    page_token = None
    while len(ids) < max_results:
        params = {"q": query, "maxResults": min(50, max_results - len(ids))}
        if page_token:
            params["pageToken"] = page_token
        payload = gmail_get("messages", params)
        ids.extend(item["id"] for item in payload.get("messages") or [])
        page_token = payload.get("nextPageToken")
        if not page_token:
            break
    return ids


def get_message(message_id, format="full"):
    query = {"format": format}
    if format == "metadata":
        query["metadataHeaders"] = ["From", "To", "Subject", "Date", "Message-ID"]
    return parse_message(gmail_get(f"messages/{message_id}", query))


def get_thread_messages(thread_id):
    if not thread_id:
        return []
    payload = gmail_get(f"threads/{thread_id}", {"format": "full"})
    return [parse_message(message) for message in payload.get("messages") or []]


def send_raw_message(raw_bytes, thread_id=""):
    token = load_credentials()
    if not token:
        raise RuntimeError("Gmail is not connected.")
    payload = {"raw": base64.urlsafe_b64encode(raw_bytes).decode("utf-8")}
    if thread_id:
        payload["threadId"] = thread_id
    return http_json(
        "https://gmail.googleapis.com/gmail/v1/users/me/messages/send",
        payload,
        headers=gmail_headers(token),
        method="POST",
    )


def send_application(to_email, subject, body, resume_path, resume_name):
    resume = Path(resume_path)
    if not resume.exists():
        raise RuntimeError("Resume PDF is missing. Upload it in Settings.")

    message = MIMEMultipart()
    message["to"] = to_email
    message["subject"] = subject
    message.attach(MIMEText(body, "plain", "utf-8"))

    attachment = MIMEApplication(resume.read_bytes(), _subtype="pdf")
    attachment.add_header(
        "Content-Disposition",
        "attachment",
        filename=resume_name or "resume.pdf",
    )
    message.attach(attachment)
    result = send_raw_message(message.as_bytes())
    return {
        "id": result.get("id") or "",
        "threadId": result.get("threadId") or "",
    }


def send_reply(to_email, subject, body, thread_id="", rfc_message_id="", resume_path=None, resume_name=""):
    message = MIMEMultipart()
    message["to"] = to_email
    message["subject"] = subject
    if rfc_message_id:
        message["In-Reply-To"] = rfc_message_id
        message["References"] = rfc_message_id
    message.attach(MIMEText(body, "plain", "utf-8"))
    if resume_path:
        resume = Path(resume_path)
        if resume.exists():
            attachment = MIMEApplication(resume.read_bytes(), _subtype="pdf")
            attachment.add_header(
                "Content-Disposition",
                "attachment",
                filename=resume_name or "resume.pdf",
            )
            message.attach(attachment)
    result = send_raw_message(message.as_bytes(), thread_id=thread_id)
    return {
        "id": result.get("id") or "",
        "threadId": result.get("threadId") or "",
    }
