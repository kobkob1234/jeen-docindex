"""Generate the sample documents in docs/ (dev tool, needs fpdf2: pip install -r requirements-dev.txt).

    python scripts/generate_sample_docs.py [--out docs]
"""

import argparse
from pathlib import Path

import docx
from docx.enum.text import WD_ALIGN_PARAGRAPH
from fpdf import FPDF

GUIDE_TITLE = "CloudDesk Customer Support Guide"
GUIDE = [
    ("1. Login issues", [
        "If you cannot sign in to CloudDesk, first check that Caps Lock is off and that you are using "
        "the email address your account was created with. Most sign-in problems come from a mistyped "
        "email or a saved password that is out of date in the browser.",
        "After five failed sign-in attempts the account is locked for 15 minutes to protect it from "
        "password guessing. Wait for the lock to expire, or use the password reset link on the sign-in "
        "page to unlock the account immediately.",
        "Error ERR-401 (invalid session token) means your session has expired or was opened in another "
        "browser. Clear the cookies for clouddesk.example.com, close all CloudDesk tabs and sign in again. "
        "If your company uses single sign-on (SSO), sign in from your company portal instead of the "
        "CloudDesk page.",
    ]),
    ("2. Password reset", [
        "To reset your password, click \"Forgot password?\" on the sign-in page and enter your account "
        "email. The reset link is valid for 30 minutes and can be used once.",
        "If the reset email does not arrive within five minutes, check the spam folder and make sure "
        "no-reply@clouddesk.example.com is not blocked by your mail filter. Accounts managed by SSO "
        "cannot reset their password in CloudDesk; contact your IT department instead.",
    ]),
    ("3. Two-factor authentication", [
        "Two-factor authentication (2FA) adds a six-digit code from an authenticator app to every "
        "sign-in. You can enable it under Settings > Security.",
        "If you lost the phone with your authenticator app, use one of the ten backup codes you saved "
        "when you enabled 2FA. Without a backup code, an account administrator must verify your "
        "identity before support can disable 2FA on the account.",
    ]),
    ("4. Billing and invoices", [
        "Invoices are issued on the first day of each billing period and are available under "
        "Settings > Billing. Each invoice has a number in the format INV-2026-00123, which you should "
        "quote in any billing question.",
        "If a payment fails, CloudDesk retries the card three times over seven days and emails the "
        "account owner after each attempt. Update the card under Settings > Billing to avoid an "
        "interruption of service.",
        "Refunds are available within 14 days of a charge for annual plans. Monthly plans are not "
        "refunded, but you can cancel at any time and keep access until the end of the paid month.",
    ]),
    ("5. Subscription plans", [
        "CloudDesk offers three plans: Starter, Team and Enterprise. You can upgrade at any time and the "
        "price difference is charged pro rata for the rest of the billing period.",
        "Downgrades take effect at the start of the next billing period. If your team has more members "
        "than the new plan allows, remove members first; otherwise the downgrade is blocked.",
    ]),
    ("6. Account access and permissions", [
        "Each workspace has owners, administrators and members. Only owners can change billing details "
        "or delete the workspace, and only owners and administrators can invite or remove people.",
        "If a colleague left the company, an administrator should remove them under Settings > Members. "
        "Their tickets stay in the workspace and can be reassigned to another member.",
    ]),
    ("7. Performance and outages", [
        "If CloudDesk is slow or shows error 503 (service unavailable), check the status page at "
        "status.clouddesk.example.com before contacting support. Planned maintenance is announced there "
        "at least 48 hours in advance.",
        "For problems that only affect you, try another browser or a private window, and disable browser "
        "extensions that block scripts. Include your browser version when you report the problem.",
    ]),
    ("8. Contacting support", [
        "Open a ticket from the Help menu or write to support@clouddesk.example.com. Describe what you "
        "expected, what happened instead, and the exact error message or code.",
        "Tickets are handled by priority. High priority (service down or no one can sign in) gets a first "
        "response within one hour, Medium within one business day, and Low within three business days.",
    ]),
]

PLAYBOOK_TITLE = "Support Team Playbook"
PLAYBOOK = [
    ("Purpose", [
        "This playbook describes how the support team triages, prioritizes and escalates customer "
        "requests. Every agent follows it so that customers get the same answer whoever handles their "
        "ticket.",
    ]),
    ("Triage", [
        "Read the whole request before replying. Identify the customer, the product area and whether the "
        "customer is blocked from working. Search the knowledge base for an existing answer first.",
        "If information is missing, ask for all of it in a single reply: the account email, the exact "
        "error message, the time the problem started, and the steps to reproduce it.",
    ]),
    ("Priority levels", [
        "Set the priority from the impact on the customer, not from the tone of the message. A polite "
        "message about a full outage is still High priority.",
    ]),
    ("Escalation", [
        "Escalate to the on-call engineer when a High priority ticket has no workaround after 30 minutes, "
        "when several customers report the same error, or when you suspect a security incident.",
        "Login problems that affect a whole company usually come from their single sign-on configuration. "
        "Ask for the identity provider name and escalate to the identity team.",
        "Billing disputes over 500 USD and every refund outside the 14-day window need approval from the "
        "billing team lead.",
    ]),
    ("Closing a ticket", [
        "Close a ticket only after the customer confirms the fix or after five business days without a "
        "reply. Add a short internal note that says what the cause was and how it was solved.",
    ]),
]
PLAYBOOK_TABLE = [
    ("Category", "Owner team", "First response"),
    ("Login issue", "Identity", "1 hour if High"),
    ("Billing", "Billing", "1 business day"),
    ("Technical support", "Product support", "1 business day"),
    ("Account access", "Identity", "4 hours"),
    ("Subscription", "Billing", "1 business day"),
]

HEBREW_TITLE = "שאלות נפוצות - תמיכה"
HEBREW = [
    ("בעיות התחברות", [
        "אם אינך מצליח להתחבר, ודא שמקש Caps Lock כבוי ושאתה משתמש בכתובת הדוא\"ל שאיתה נפתח החשבון. "
        "אחרי חמישה ניסיונות כושלים החשבון ננעל ל-15 דקות.",
    ]),
    ("איפוס סיסמה", [
        "לחץ על \"שכחתי סיסמה\" בדף הכניסה והזן את כתובת הדוא\"ל של החשבון. הקישור לאיפוס תקף ל-30 דקות.",
    ]),
    ("חיוב וחשבוניות", [
        "החשבוניות זמינות בהגדרות תחת חיוב. החזר כספי אפשרי בתוך 14 יום מהחיוב בתוכניות שנתיות.",
    ]),
]


def write_pdf(path: Path) -> None:
    pdf = FPDF()
    pdf.set_title(GUIDE_TITLE)
    pdf.set_auto_page_break(auto=True, margin=18)
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 18)
    pdf.cell(0, 12, GUIDE_TITLE, new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)
    for heading, paragraphs in GUIDE:
        pdf.set_font("Helvetica", "B", 13)
        pdf.cell(0, 9, heading, new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", "", 11)
        for text in paragraphs:
            pdf.multi_cell(0, 6, text, new_x="LMARGIN", new_y="NEXT")
            pdf.ln(3)
    pdf.output(str(path))


def write_docx(path: Path, title: str, sections, table=None, rtl=False) -> None:
    document = docx.Document()
    document.core_properties.title = title
    document.add_heading(title, level=0)
    for i, (heading, paragraphs) in enumerate(sections):
        document.add_heading(heading, level=1)
        for text in paragraphs:
            document.add_paragraph(text)
        if table and i == 2:   # the table goes under "Priority levels"
            grid = document.add_table(rows=0, cols=len(table[0]))
            grid.style = "Table Grid"
            for row in table:
                cells = grid.add_row().cells
                for cell, value in zip(cells, row):
                    cell.text = value
    if rtl:
        for paragraph in document.paragraphs:
            paragraph.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    document.save(str(path))


def write_scanned_pdf(path: Path) -> None:
    """A page with drawings only, like a scan: no extractable text."""
    pdf = FPDF()
    pdf.add_page()
    pdf.set_fill_color(220, 220, 220)
    for i in range(12):
        pdf.rect(20, 30 + i * 18, 170 - (i % 3) * 30, 8, style="F")
    pdf.output(str(path))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=Path(__file__).resolve().parent.parent / "docs")
    out = parser.parse_args().out
    out.mkdir(parents=True, exist_ok=True)
    write_pdf(out / "example.pdf")
    write_docx(out / "support_playbook.docx", PLAYBOOK_TITLE, PLAYBOOK, table=PLAYBOOK_TABLE)
    write_docx(out / "hebrew_sample.docx", HEBREW_TITLE, HEBREW, rtl=True)
    write_scanned_pdf(out / "scanned_no_text.pdf")
    print(f"Wrote 4 sample documents to {out}")


if __name__ == "__main__":
    main()
