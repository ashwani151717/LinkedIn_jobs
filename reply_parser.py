import re
from html import unescape

PROFILE_FIELDS = [
    {"key": "applied_role", "label": "Role", "patterns": [r"\brole\s*:", r"\bapplied role\b", r"\bposition applied\b", r"\bjob role\b"]},
    {"key": "full_name", "label": "Full name", "patterns": [r"\bfull name\b", r"\byour name\b", r"\bcandidate name\b", r"\bname\s*:"]},
    {"key": "phone", "label": "Phone", "patterns": [r"\bphone\b", r"\bmobile\b", r"\bcontact number\b", r"\bwhatsapp\b"]},
    {"key": "gmail_email", "label": "Email", "patterns": [r"\bemail\b", r"\bmail id\b", r"\bemail id\b", r"\bemail\s*:"]},
    {"key": "current_location", "label": "Current location", "patterns": [r"\bcurrent location\b", r"\bpresent location\b", r"\bcurrent city\b", r"\bwhere are you (?:based|located)\b", r"\blocation\s*:"]},
    {"key": "preferred_location", "label": "Preferred location", "patterns": [r"\bpreferred location\b", r"\bjob location\b", r"\bwork location\b", r"\bpreferred city\b"]},
    {"key": "work_mode", "label": "Preferred work mode", "patterns": [r"\bwork mode\b", r"\bpreferred work mode\b", r"\bremote or hybrid\b", r"\bwfo\b", r"\bwfh\b"]},
    {"key": "willing_to_relocate", "label": "Willing to relocate", "patterns": [r"\brelocat", r"\bwilling to move\b"]},
    {"key": "total_experience", "label": "Total experience", "patterns": [r"\btotal experience\b", r"\btotal exp\b", r"\boverall experience\b", r"\byears of experience\b"]},
    {"key": "relevant_experience", "label": "Relevant experience", "patterns": [r"\brelevant experience\b", r"\brelevant exp\b", r"\bdevops experience\b", r"\bhands[- ]on experience\b"]},
    {"key": "current_company", "label": "Current company", "patterns": [r"\bcurrent company\b", r"\bpresent company\b", r"\bcurrent employer\b", r"\borganization\b"]},
    {"key": "current_company_experience", "label": "Experience with current company", "patterns": [r"\bexperience with current company\b", r"\bexp(?:erience)? with current company\b", r"\bcurrent company experience\b", r"\btenure\b"]},
    {"key": "current_designation", "label": "Current designation", "patterns": [r"\bcurrent designation\b", r"\bcurrent role\b", r"\bjob title\b", r"\bdesignation\b"]},
    {"key": "current_ctc", "label": "Current CTC", "patterns": [r"\bcurrent ctc\b", r"\bcurrent salary\b", r"\bpresent ctc\b", r"\bcurrent compensation\b"]},
    {"key": "expected_ctc", "label": "Expected CTC", "patterns": [r"\bexpected ctc\b", r"\bexpected salary\b", r"\bexpected compensation\b", r"\bectc\b"]},
    {"key": "notice_period", "label": "Notice period", "patterns": [r"\bnotice period\b", r"\bnotice\b", r"\bnp\b", r"\bserving notice\b"]},
    {"key": "notice_negotiable", "label": "Notice period negotiable", "patterns": [r"\bnotice.{0,20}negotia", r"\bnegotiable notice\b"]},
    {"key": "joining_date", "label": "Earliest joining date", "patterns": [r"\bearliest joining\b", r"\bjoining date\b", r"\bavailable to join\b", r"\bcan join\b"]},
    {"key": "last_working_day", "label": "Last working day", "patterns": [r"\blast working day\b", r"\blwd\b", r"\blast date\b"]},
    {"key": "offer_in_hand", "label": "Offer in hand", "patterns": [r"\boffer in hand\b", r"\bholding offer\b", r"\bany offer\b"]},
    {"key": "skills", "label": "Skills", "patterns": [r"\bskills\b", r"\btech stack\b", r"\btechnical skills\b", r"\btools\b"]},
    {"key": "certifications", "label": "Certifications", "patterns": [r"\bcertification", r"\bcertified\b", r"\bcka\b", r"\baws certified\b"]},
    {"key": "education", "label": "Education", "patterns": [r"\beducation\b", r"\bqualification\b", r"\bdegree\b", r"\bgraduation\b"]},
    {"key": "linkedin_profile", "label": "LinkedIn profile", "patterns": [r"\blinkedin profile\b", r"\blinkedin url\b", r"\blinkedin id\b", r"\blinkedin\b"]},
    {"key": "pan_card", "label": "PAN card", "patterns": [r"\bpan card\b", r"\bpan number\b", r"\bpan no\b", r"\bpan\s*:"]},
    {"key": "date_of_birth", "label": "Date of birth", "patterns": [r"\bdate of birth\b", r"\bdob\b", r"\bbirth date\b"]},
    {"key": "github_url", "label": "GitHub", "patterns": [r"\bgithub\b"]},
    {"key": "portfolio_url", "label": "Portfolio", "patterns": [r"\bportfolio\b", r"\bpersonal website\b"]},
    {"key": "availability", "label": "Interview availability", "patterns": [r"\bavailability\b", r"\bavailable for (?:a )?call\b", r"\binterview slot\b", r"\bconvenient time\b"]},
    {"key": "reason_for_change", "label": "Reason for change", "patterns": [r"\breason for change\b", r"\bwhy (?:are you )?looking\b", r"\breason for leaving\b"]},
    {"key": "work_authorization", "label": "Work authorization", "patterns": [r"\bwork authorization\b", r"\bvisa status\b", r"\bvisa\b", r"\bwork permit\b"]},
    {"key": "resume", "label": "Resume", "patterns": [r"\bresume\b", r"\bcv\b", r"\bupdated resume\b", r"\bupdated cv\b", r"\bshare (?:your )?cv\b"]},
]

FORM_LABELS = {
    "role": "applied_role",
    "applied role": "applied_role",
    "job role": "applied_role",
    "position": "applied_role",
    "name": "full_name",
    "full name": "full_name",
    "candidate name": "full_name",
    "phone": "phone",
    "mobile": "phone",
    "contact number": "phone",
    "email": "gmail_email",
    "email id": "gmail_email",
    "location": "current_location",
    "current location": "current_location",
    "preferred location": "preferred_location",
    "work mode": "work_mode",
    "preferred work mode": "work_mode",
    "total exp": "total_experience",
    "total experience": "total_experience",
    "relevant exp": "relevant_experience",
    "relevant experience": "relevant_experience",
    "current company": "current_company",
    "experience with current company": "current_company_experience",
    "current company experience": "current_company_experience",
    "current designation": "current_designation",
    "designation": "current_designation",
    "current salary": "current_ctc",
    "current ctc": "current_ctc",
    "expected salary": "expected_ctc",
    "expected ctc": "expected_ctc",
    "notice period": "notice_period",
    "notice": "notice_period",
    "notice period negotiable": "notice_negotiable",
    "joining date": "joining_date",
    "earliest joining date": "joining_date",
    "linkedin": "linkedin_profile",
    "linkedin profile": "linkedin_profile",
    "certifications": "certifications",
    "certification": "certifications",
    "visa status": "work_authorization",
    "updated cv": "resume",
    "updated resume": "resume",
    "cv": "resume",
    "resume": "resume",
    "pan": "pan_card",
    "pan card": "pan_card",
    "dob": "date_of_birth",
    "date of birth": "date_of_birth",
}

DERIVED_FIELDS = {"resume", "applied_role"}

FIELD_BY_KEY = {item["key"]: item for item in PROFILE_FIELDS}
ASK_HINTS = (
    "please share",
    "please send",
    "kindly share",
    "kindly send",
    "share your",
    "send your",
    "provide",
    "confirm",
    "let us know",
    "need your",
    "require",
    "details",
    "information",
)


def normalize_text(text):
    text = unescape(text or "")
    text = re.sub(r"<[^>]+>", " ", text)
    text = text.replace("\u00a0", " ")
    return re.sub(r"\s+", " ", text).strip()


def extract_email_address(value):
    match = re.search(r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}", value or "", re.I)
    return match.group(0).lower() if match else ""


AUTOMATED_SENDER_HINTS = (
    "noreply",
    "no-reply",
    "no_reply",
    "donotreply",
    "do-not-reply",
    "mailer-daemon",
    "notification@",
    "notifications@",
    "jobalerts",
    "naukrialerts",
    "indeedapply@",
    "messages.naukri.com",
)
AUTOMATED_DOMAINS = {
    "linkedin.com",
    "naukri.com",
    "indeed.com",
    "googlemail.com",
}
CONFIRMATION_SUBJECTS = (
    "thank you for your application",
    "application received",
    "indeed application",
    "ai-shortlisted",
)


def is_automated_sender(email):
    value = (email or "").lower()
    if not value:
        return True
    if any(hint in value for hint in AUTOMATED_SENDER_HINTS):
        return True
    domain = value.split("@")[-1]
    return domain in AUTOMATED_DOMAINS or domain.endswith(".naukri.com") or domain.endswith(".indeed.com")


def looks_like_application_reply(subject, body=""):
    subject_text = (subject or "").strip().lower()
    if any(phrase in subject_text for phrase in CONFIRMATION_SUBJECTS):
        return False
    reply_prefix = subject_text.startswith(("re:", "fw:", "fwd:"))
    mentions_application = "application" in subject_text
    return reply_prefix and mentions_application


def latest_message_text(text):
    raw = text or ""
    cut_points = []
    for pattern in (
        r"(?im)^-----Original Message-----",
        r"(?im)^From:\s.+$",
        r"(?im)^On .+ wrote:\s*$",
        r"(?im)^-+ ?Forwarded message ?-+",
    ):
        match = re.search(pattern, raw)
        if match:
            cut_points.append(match.start())
    if cut_points:
        raw = raw[: min(cut_points)]
    return raw


def role_from_subject(subject):
    text = (subject or "").strip()
    while text.lower().startswith(("re:", "fw:", "fwd:")):
        text = text.split(":", 1)[-1].strip()
    match = re.search(r"application for\s+(.+?)(?:\s*\|\s*|$)", text, re.I)
    return match.group(1).strip() if match else ""


def form_label_key(label):
    cleaned = re.sub(r"\s+", " ", (label or "").strip().lower())
    cleaned = re.sub(r"\s+in\s+.+$", "", cleaned)
    if cleaned in FORM_LABELS:
        return FORM_LABELS[cleaned]
    if cleaned.startswith("relevant exp"):
        return "relevant_experience"
    if cleaned.startswith("total exp"):
        return "total_experience"
    return ""


def detect_form_fields(text):
    hits = []
    lowered = normalize_text(text).lower()
    for line in (text or "").splitlines():
        label = re.split(r"[:\-–]", line, maxsplit=1)[0]
        key = form_label_key(label)
        if not key:
            continue
        needle = re.sub(r"\s+", " ", label.strip().lower())
        pos = lowered.find(needle) if needle else -1
        hits.append((pos if pos >= 0 else 0, key))
    return hits


def detect_requested_fields(text):
    latest = latest_message_text(text)
    lowered = normalize_text(latest).lower()
    hits = []
    for field in PROFILE_FIELDS:
        positions = [match.start() for pattern in field["patterns"] for match in [re.search(pattern, lowered)] if match]
        if positions:
            hits.append((min(positions), field["key"]))
    hits.extend(detect_form_fields(latest))
    hits.sort()
    found = []
    for _, key in hits:
        if key not in found:
            found.append(key)
    if "current_ctc" in found and "expected_ctc" not in found and re.search(r"\bctc\b", lowered):
        found.append("expected_ctc")
    if found:
        return found
    if any(hint in lowered for hint in ASK_HINTS):
        return [field["key"] for field in PROFILE_FIELDS if field["key"] not in DERIVED_FIELDS]
    return []


def filled_profile(settings, application=None, incoming=None):
    values = {}
    for field in PROFILE_FIELDS:
        key = field["key"]
        if key in DERIVED_FIELDS:
            continue
        values[key] = (settings.get(key) or "").strip()
    if not values.get("gmail_email"):
        values["gmail_email"] = (settings.get("gmail_email") or "").strip()
    if not values.get("current_designation"):
        values["current_designation"] = (settings.get("job_title") or "").strip()
    values["applied_role"] = (
        ((application or {}).get("job_title") or "").strip()
        or role_from_subject((incoming or {}).get("subject") or "")
        or values.get("current_designation")
        or (settings.get("job_title") or "").strip()
    )
    return values


def missing_fields(settings, requested, application=None, incoming=None):
    profile = filled_profile(settings, application, incoming)
    missing = []
    for key in requested:
        if key in DERIVED_FIELDS:
            continue
        if not profile.get(key):
            missing.append(key)
    return missing


def draft_reply(settings, incoming, application=None):
    requested = detect_requested_fields(incoming.get("body") or "")
    if not requested:
        requested = detect_requested_fields(
            " ".join(
                [
                    incoming.get("subject") or "",
                    incoming.get("body") or "",
                ]
            )
        )
    profile = filled_profile(settings, application, incoming)
    keys = requested or [field["key"] for field in PROFILE_FIELDS if field["key"] not in DERIVED_FIELDS]
    lines = [
        "Hi,",
        "",
        "Thank you for your response. Please find the requested details below.",
        "",
    ]
    included = []
    for key in keys:
        if key == "resume":
            continue
        value = profile.get(key) or ""
        if not value and not requested:
            continue
        label = FIELD_BY_KEY[key]["label"]
        lines.append(f"{label}: {value or '—'}")
        included.append(key)
    if "resume" in requested:
        lines.extend(["", "Please find my resume attached."])
    job_title = profile.get("applied_role") or ""
    if job_title:
        lines.extend(["", f"I remain interested in the {job_title} opportunity."])
    lines.extend(
        [
            "",
            "Best regards,",
            profile.get("full_name") or settings.get("full_name") or "",
            profile.get("phone") or settings.get("phone") or "",
        ]
    )
    subject = incoming.get("subject") or "Re: Application"
    if not subject.lower().startswith("re:"):
        subject = f"Re: {subject}"
    return {
        "requested_fields": requested,
        "included_fields": included,
        "missing_fields": missing_fields(settings, requested, application, incoming),
        "attach_resume": "resume" in requested,
        "reply_subject": subject,
        "reply_body": "\n".join(line for line in lines if line is not None).strip(),
    }
