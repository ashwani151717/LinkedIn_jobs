import re
from html import unescape

EMAIL_RE = re.compile(
    r"(?<![A-Z0-9._%+-])([A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,})(?![A-Z0-9._%+-])",
    re.IGNORECASE,
)

OBFUSCATED_RE = re.compile(
    r"([A-Z0-9._%+-]+)\s*(?:\[at\]|\(at\)|\s+at\s+|\s+@\s+)\s*([A-Z0-9-]+(?:\.[A-Z0-9-]+)*)\s*(?:\[dot\]|\(dot\)|\s+dot\s+|\s*\.\s*)\s*([A-Z]{2,10})\b",
    re.IGNORECASE,
)

BLOCKED_DOMAINS = {
    "linkedin.com",
    "email.com",
    "sentry.io",
}

BLOCKED_LOCAL = {
    "noreply",
    "no-reply",
    "donotreply",
    "do-not-reply",
    "resume",
    "cv",
    "email",
    "mail",
    "send",
    "hiring",
    "opening",
    "apply",
    "contact",
}

HIRING_HINTS = (
    "resume",
    "cv",
    "send",
    "share",
    "mail",
    "email",
    "apply",
    "hiring",
    "opening",
    "opportunity",
    "vacancy",
    "interested",
    "reach out",
    "drop",
)

ROLE_PATTERNS = [
    re.compile(r"\b((?:Senior |Lead |Junior )?(?:DevOps|DevSecOps|SRE|Site Reliability|Platform|Cloud|Infrastructure)(?: Engineer| Specialist))\b", re.I),
    re.compile(r"\b((?:Senior |Lead |Junior )?(?:DevOps|DevSecOps|SRE|Site Reliability|Platform|Cloud|Infrastructure))\b", re.I),
    re.compile(r"(?:hiring|looking for|opening for|role[:\s]+|position[:\s]+)\s*[:\-]?\s*([A-Za-z0-9 /+.#-]{3,60})", re.I),
]


def normalize_text(text):
    text = unescape(text or "")
    text = text.replace("\u00a0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    return text.strip()


def split_posts(raw_text):
    text = normalize_text(raw_text)
    if not text:
        return []
    chunks = re.split(r"\n\s*(?:---+|===+|Post\s+\d+[:.]?)\s*\n|\n{2,}", text, flags=re.I)
    posts = [chunk.strip() for chunk in chunks if len(chunk.strip()) >= 20]
    return posts or ([text] if text else [])


def extract_emails(text):
    found = []
    seen = set()
    for match in EMAIL_RE.findall(text):
        email = match.strip(".,;:()[]<>").lower()
        if email not in seen and is_usable_email(email):
            seen.add(email)
            found.append(email)
    for local, domain, tld in OBFUSCATED_RE.findall(text):
        email = f"{local}@{domain}.{tld}".lower().replace(" ", "")
        if email not in seen and is_usable_email(email):
            seen.add(email)
            found.append(email)
    return found


def is_usable_email(email):
    if "@" not in email:
        return False
    local, domain = email.split("@", 1)
    if local in BLOCKED_LOCAL:
        return False
    if domain in BLOCKED_DOMAINS or domain.endswith(".linkedin.com"):
        return False
    if "." not in domain:
        return False
    tld = domain.rsplit(".", 1)[-1]
    if not (2 <= len(tld) <= 10 and tld.isalpha()):
        return False
    return True


def looks_like_hiring_post(text, emails):
    lowered = text.lower()
    if emails and any(hint in lowered for hint in HIRING_HINTS):
        return True
    return bool(emails) and any(
        word in lowered for word in ("hiring", "opening", "job", "role", "position")
    )


def matches_keywords(text, keywords):
    if not keywords:
        return True
    lowered = text.lower()
    return any(keyword.strip().lower() in lowered for keyword in keywords if keyword.strip())


def guess_job_title(text, fallback="DevOps Engineer"):
    for pattern in ROLE_PATTERNS:
        match = pattern.search(text)
        if match:
            title = re.sub(r"\s+", " ", match.group(1)).strip(" :-")
            if 3 <= len(title) <= 60:
                return title.title() if title.islower() else title
    return fallback


def guess_company(text):
    patterns = [
        re.compile(r"(?:at|@|company[:\s]+)\s*([A-Z][A-Za-z0-9&.\- ]{2,40})", re.M),
        re.compile(r"^([A-Z][A-Za-z0-9&.\- ]{2,40})\s+(?:is hiring|hiring)", re.M),
    ]
    for pattern in patterns:
        match = pattern.search(text)
        if match:
            company = match.group(1).strip(" .,")
            if company.lower() not in {"we", "our", "the", "hiring"}:
                return company
    return ""


def snippet(text, limit=280):
    compact = re.sub(r"\s+", " ", text).strip()
    if len(compact) <= limit:
        return compact
    return compact[: limit - 1].rstrip() + "…"


def split_linkedin_dump(raw_text):
    text = normalize_text(raw_text)
    if not text:
        return []
    if re.search(r"(?im)^feed post\s*$", text) or "Feed post" in text:
        chunks = re.split(r"(?im)^\s*Feed post\s*$", text)
        posts = [chunk.strip() for chunk in chunks if chunk.strip()]
        if posts:
            return posts
    return split_posts(text) or [text]


def parse_email_list(raw_text):
    text = normalize_text(raw_text)
    emails = extract_emails(text)
    if emails:
        return emails
    found = []
    seen = set()
    for part in re.split(r"[\s,;]+", text):
        email = part.strip(".,;:()[]<>").lower()
        if email and email not in seen and is_usable_email(email):
            seen.add(email)
            found.append(email)
    return found


def parse_pasted_content(raw_text, fallback_title="DevOps Engineer"):
    results = []
    seen = set()
    for chunk in split_linkedin_dump(raw_text):
        for email in extract_emails(chunk):
            if email in seen:
                continue
            seen.add(email)
            results.append(
                {
                    "email": email,
                    "job_title": guess_job_title(chunk, fallback_title),
                    "company": guess_company(chunk),
                    "snippet": snippet(chunk),
                    "text": chunk,
                }
            )
    if results:
        return results
    for email in parse_email_list(raw_text):
        results.append(
            {
                "email": email,
                "job_title": fallback_title,
                "company": "",
                "snippet": email,
                "text": raw_text,
            }
        )
    return results


def parse_posts(raw_text, keywords):
    results = []
    for post in split_posts(raw_text):
        emails = extract_emails(post)
        if not emails:
            continue
        if not looks_like_hiring_post(post, emails):
            continue
        if not matches_keywords(post, keywords):
            continue
        results.append(
            {
                "text": post,
                "emails": emails,
                "job_title": guess_job_title(post),
                "company": guess_company(post),
                "snippet": snippet(post),
            }
        )
    return results
