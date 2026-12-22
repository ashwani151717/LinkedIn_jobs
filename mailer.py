import base64
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from email.mime.application import MIMEApplication
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path

from ssl_util import ssl_context

ROOT = Path(__file__).resolve().parent
CREDENTIALS_CANDIDATES = [ROOT / "credentials.json", ROOT / "credentials.js"]
CREDENTIALS_FILE = ROOT / "credentials.json"
TOKEN_FILE = ROOT / "token.json"
SCOPES = [
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/userinfo.email",
    "openid",
]
REDIRECT_URI = "http://127.0.0.1:5000/oauth2callback"
AUTH_URI = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URI = "https://oauth2.googleapis.com/token"


def credentials_path():
    for path in CREDENTIALS_CANDIDATES:
        if path.exists():
            return path
    return CREDENTIALS_FILE


def credentials_configured():
    return credentials_path().exists()


def load_client_config():
    path = credentials_path()
    with path.open(encoding="utf-8") as handle:
        data = json.load(handle)
    client = data.get("web") or data.get("installed")
    if not client:
        raise ValueError("credentials.json must contain a web or installed OAuth client.")
    return client


def authorization_url(state):
    client = load_client_config()
    query = urllib.parse.urlencode(
        {
            "client_id": client["client_id"],
            "redirect_uri": REDIRECT_URI,
            "response_type": "code",
            "scope": " ".join(SCOPES),
            "access_type": "offline",
            "include_granted_scopes": "true",
            "prompt": "consent",
            "state": state,
        }
    )
    return f"{AUTH_URI}?{query}"


def http_json(url, data=None, headers=None, method=None):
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
    request = urllib.request.Request(url, data=body, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(request, context=ssl_context(), timeout=30) as response:
            payload = response.read().decode("utf-8")
            return json.loads(payload) if payload else {}
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Google API error {exc.code}: {detail}") from exc


def save_token(token):
    TOKEN_FILE.write_text(json.dumps(token, indent=2), encoding="utf-8")


def load_token():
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
            "redirect_uri": REDIRECT_URI,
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
    if TOKEN_FILE.exists():
        TOKEN_FILE.unlink()


def render_template(template, values):
    rendered = template or ""
    for key, value in values.items():
        rendered = rendered.replace("{{" + key + "}}", value or "")
    return rendered.strip()


def send_application(to_email, subject, body, resume_path, resume_name):
    token = load_credentials()
    if not token:
        raise RuntimeError("Gmail is not connected.")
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

    raw = base64.urlsafe_b64encode(message.as_bytes()).decode("utf-8")
    return http_json(
        "https://gmail.googleapis.com/gmail/v1/users/me/messages/send",
        {"raw": raw},
        headers={
            "Authorization": f"Bearer {token['access_token']}",
            "Content-Type": "application/json",
        },
        method="POST",
    ).get("id")
