"""Emails: one template, sent by SMTP in the background.

    send_email("marie@example.com", "Your CountWellOne sign-in details", title="Welcome to One Transport",
               intro="Your account is ready.", rows=[("Username", "marie.uwera", True)],
               button=("Sign in", "/firm/login"), tone="info")

Without MAIL_SERVER (and in tests) the message goes to current_app.extensions["mail_outbox"] and the log."""
import logging
import os
import smtplib
import threading
from email.message import EmailMessage
from email.utils import formataddr, make_msgid

from flask import current_app, g, has_request_context, request

log = logging.getLogger(__name__)

# tone -> (badge text, badge text colour, badge background, accent)
TONES = {
    "info": ("Update", "#17606b", "#d5ecee"),
    "success": ("Good news", "#047857", "#d1fae5"),
    "warning": ("Needs attention", "#b45309", "#fef3c7"),
    "danger": ("Important", "#b91c1c", "#fee2e2"),
    "welcome": ("Welcome", "#6d28d9", "#ede9fe"),
    "security": ("Security", "#334155", "#e2e8f0"),
}

LOGO_CID = "countwell-logo"
def absolute(path):
    """'/firm/login' -> 'https://your-site/b/login' (works inside a page request and from `flask` commands)."""
    if not path or path.startswith(("http://", "https://")):
        return path
    base = request.host_url if has_request_context() else current_app.config.get("APP_URL", "")
    return base.rstrip("/") + "/" + path.lstrip("/")


def render_email(*, title, intro=None, paragraphs=(), rows=(), after=(), code=None, button=None, tone="info", badge=None, note=None,
                 footer_quote=True, business=None):
    """(html, text) for one email. rows: [(label, value, monospace?)]; button: (label, path or URL); footer_quote:
    {"text", "author"}; business: its name and logo head the email (else CountWellOne's); after: paragraphs under the
    rows (a code, then how long it works)."""
    badge_text, badge_fg, badge_bg = TONES.get(tone, TONES["info"])
    rows = [(r[0], r[1], r[2] if len(r) > 2 else False) for r in rows]
    button = (button[0], absolute(button[1])) if button else None
    quote = (footer_quote["text"], footer_quote.get("author") or "", None) if isinstance(footer_quote, dict) else None
    # get_template(): emails don't use the page helpers, so they render the same anywhere
    html = current_app.jinja_env.get_template("email/message.html").render(title=title, intro=intro, paragraphs=list(paragraphs), rows=rows, after=list(after), code=code,
                           button=button, badge=badge or badge_text, badge_fg=badge_fg, badge_bg=badge_bg,
                           note=note, quote=quote, logo_cid=LOGO_CID,
                           brand=business.name if business is not None else None, home_url=absolute("/"),
                           brand_logo=bool(business is not None and getattr(business, "logo_version", None)))
    lines = [title, "", *([intro, ""] if intro else []), *[p + "\n" for p in paragraphs]]
    lines += [f"Code: {code}", ""] if code else []
    lines += [f"{label}: {value}" for label, value, _ in rows]
    lines += ["", *after] if after else []
    if button:
        lines += ["", f"{button[0]}: {button[1]}"]
    if note:
        lines += ["", note]
    lines += (["", "—", f"“{quote[0]}”" + (f" — {quote[1]}" if quote[1] else "")] if quote else []) + ["", f"Sent by {business.name} through CountWellOne ({absolute('/')})" if business is not None else "CountWellOne · Your business accountant"]
    return html, "\n".join(lines).replace("\n\n\n", "\n\n")


def _logo_bytes():
    path = os.path.join(current_app.root_path, "assets", "email-logo.png")     # inside the app, not public/
    try:
        with open(path, "rb") as f:
            return f.read()
    except OSError:
        return None


def build_message(to, subject, html, text, business=None, reply_to=None, attachments=()):
    cfg = current_app.config
    msg = EmailMessage()
    msg["Subject"] = subject
    sender = cfg.get("MAIL_FROM_NAME") or "CountWellOne"
    if business is not None:
        sender = business.name                                # who it is from, shown in the inbox
    msg["From"] = formataddr((sender, cfg.get("MAIL_FROM") or cfg.get("MAIL_USERNAME") or "countwell@localhost"))
    msg["To"] = to
    if reply_to:                            # "Reply" answers this address (the Contact page: whoever wrote)
        msg["Reply-To"] = reply_to
    msg["Message-ID"] = make_msgid(domain="countwell")
    msg.set_content(text)
    msg.add_alternative(html, subtype="html")
    if business is None:
        logo = _logo_bytes()
    else:                                   # the business's own logo; none uploaded: just its name, no picture
        logo = business.logo if getattr(business, "logo_version", None) else None
    if logo:
        msg.get_payload()[1].add_related(logo, maintype="image", subtype="png", cid=f"<{LOGO_CID}>",
                                         filename="logo.png" if business is not None else "countwell.png")
    for filename, data, maintype, subtype in attachments:   # (the weekly report's PDF)
        msg.add_attachment(data, maintype=maintype, subtype=subtype, filename=filename)
    return msg


def _explain(exc, server, port):
    """A plain-words reason for a failed send (shown on the page and in the console)."""
    if isinstance(exc, smtplib.SMTPAuthenticationError):
        return ("Gmail refused the sign-in. Check MAIL_USERNAME and MAIL_PASSWORD in .env — MAIL_PASSWORD must be a "
                "Gmail app password, not your normal password.")
    if isinstance(exc, smtplib.SMTPRecipientsRefused):
        return "The email address was refused. Check it is typed correctly."
    import ssl
    detail = f" (technical detail: {type(exc).__name__}: {exc})"
    if isinstance(exc, ssl.SSLError):
        return (f"Reached {server}:{port}, but the secure connection failed — often antivirus 'email protection' "
                f"or a firewall checking email. Try MAIL_PORT=465, or turn that protection off.{detail}")
    if isinstance(exc, (OSError, smtplib.SMTPConnectError, smtplib.SMTPServerDisconnected)):
        return (f"Couldn't reach {server}:{port}. The network, a firewall or antivirus may block it — "
                f"try MAIL_PORT=465 or another network.{detail}")
    return f"{type(exc).__name__}: {exc}"


def _deliver(settings, msg):
    """Hand the message to the mail server. Returns (sent, reason if not)."""
    server, port, user, password = settings
    try:
        if port == 465:
            smtp = smtplib.SMTP_SSL(server, port, timeout=20)
        else:
            smtp = smtplib.SMTP(server, port, timeout=20)
            smtp.starttls()
        with smtp:
            if user:
                smtp.login(user, password)
            smtp.send_message(msg)
        log.warning("Email sent to %s: %s", msg["To"], msg["Subject"])
        return True, None
    except Exception as exc:  # never break a page because an email failed
        reason = _explain(exc, server, port)
        log.error("Could not send email to %s (%s): %s", msg["To"], msg["Subject"], reason)
        return False, reason


def results():
    """What happened to the emails sent during this page request: [{"to", "sent", "reason"}]."""
    return list(g.get("mail_results", [])) if has_request_context() else []


def _record(to, sent, reason=None):
    result = {"to": to, "sent": sent, "reason": reason}
    if has_request_context():
        g.setdefault("mail_results", []).append(result)
    return result


def send_email(to, subject, wait=False, reply_to=None, attachments=(), **content):
    """Send one email. wait=True sends now and reports the result; otherwise it goes in the background (sent=None).
    Returns {"to", "sent", "reason"}."""
    if not to:
        return _record(to, False, "No email address.")
    business = content.get("business")
    html, text = render_email(**content)
    msg = build_message(to, subject, html, text, business=business, reply_to=reply_to, attachments=attachments)
    cfg = current_app.config
    if not cfg.get("MAIL_SERVER"):          # email off (tests, your computer): kept here to read, never sent
        outbox = current_app.extensions.setdefault("mail_outbox", [])
        outbox.append({"to": to, "subject": subject, "html": html, "text": text, "reply_to": reply_to,
                       "attachments": [a[0] for a in attachments]})
        del outbox[:-500]                   # (only the latest: a long-running local server doesn't fill up)
        log.warning("Email NOT sent to %s (%s): MAIL_SERVER is empty in .env, so email is off.", to, subject)
        return _record(to, False, "Email is switched off: MAIL_SERVER is empty in .env (add the MAIL_ lines and restart the app).")
    settings = (cfg["MAIL_SERVER"], int(cfg.get("MAIL_PORT") or 587), cfg.get("MAIL_USERNAME"),
                (cfg.get("MAIL_PASSWORD") or "").replace(" ", ""))   # Gmail app passwords are shown with spaces
    if wait or not cfg.get("MAIL_ASYNC", True):
        sent, reason = _deliver(settings, msg)
        return _record(to, sent, reason)
    threading.Thread(target=_deliver, args=(settings, msg), daemon=True).start()
    return _record(to, None)
