"""Gmail tool: sends an email to the signed-in customer through Gmail SMTP.

Demo mode delivers every email to a demo inbox instead, with the intended recipient in the
subject, because the sample customers have example.com addresses. The result is returned as
JSON for the agent, never raised, so a failure can be explained to the customer.

Two wired inputs gate every send, whatever the agent decides: the Dispatcher's email policy (set
from the Orchestrator's decision, never from customer text) and the Analysis findings (when a
lookup ran, it must have succeeded and the report must list send_summary_email).
"""

import json
import re
import smtplib
import socket
from email.message import EmailMessage

from lfx.custom.custom_component.component import Component
from lfx.io import BoolInput, MessageInput, MessageTextInput, MultilineInput, Output, SecretStrInput, StrInput
from lfx.schema.message import Message

SMTP_HOST = "smtp.gmail.com"
SMTP_PORT = 465
TIMEOUT_SECONDS = 20

LOOKUP_LINE = re.compile(r"^\W*LOOKUP\W+(\w+)", re.IGNORECASE | re.MULTILINE)
ACTIONS_LINE = re.compile(r"^\W*ACTIONS\W+(.*)$", re.IGNORECASE | re.MULTILINE)
LOOKUP_BLOCKS = {
    "no_matching_rows": "the lookup found no matching request, so there are no details to send",
    "error": "the ticket lookup failed, so there is nothing reliable to send",
}


def findings_block(findings: str) -> str:
    """Why the Analysis report rules out a send; "" when it allows one or no lookup ran."""
    if not findings.strip():
        return ""
    lookup = LOOKUP_LINE.search(findings)
    outcome = lookup.group(1).lower() if lookup else ""
    if outcome in LOOKUP_BLOCKS:
        return LOOKUP_BLOCKS[outcome]
    if outcome != "success":
        return "the lookup result could not be read, so there is nothing reliable to send"
    actions = ACTIONS_LINE.search(findings)
    if not actions or "send_summary_email" not in actions.group(1).lower():
        return "the analysis did not list send_summary_email, so no email is approved for this result"
    return ""


class SupportGmailComponent(Component):
    display_name = "Gmail"
    description = (
        "Send one plain-text email to the signed-in customer's registered address. The recipient is fixed, so "
        "there is no address argument. Call it only when the customer asked for an email and the content is "
        "approved, at most once per message. Returns JSON: status 'sent' (with intended_recipient, "
        "delivered_to and subject), 'error' (not sent, with a reason) or 'blocked' (refused by the system; "
        "do not retry)."
    )
    icon = "mail"
    name = "SupportGmail"

    inputs = [
        MessageTextInput(name="subject", display_name="Subject", tool_mode=True,
                         info="Subject naming the request or topic, e.g. 'Your CloudDesk request #12: Subscription'."),
        MultilineInput(name="body", display_name="Body", tool_mode=True,
                       info="Plain text, no Markdown: a greeting by first name, the request facts or the approved "
                            "guidance, the next step, and the sign-off 'CloudDesk Support'."),
        StrInput(name="customer_email", display_name="Customer Email", load_from_db=True, value="CUSTOMER_EMAIL"),
        StrInput(name="gmail_address", display_name="Gmail Address", load_from_db=True, value="GMAIL_ADDRESS"),
        SecretStrInput(name="app_password", display_name="Gmail App Password", value="GMAIL_APP_PASSWORD"),
        StrInput(name="demo_inbox", display_name="Demo Inbox", load_from_db=True, value="DEMO_INBOX"),
        BoolInput(name="demo_mode", display_name="Demo Mode", value=True,
                  info="Deliver to the demo inbox instead of the customer's address."),
        MessageInput(name="email_policy", display_name="Email Policy",
                     info="From the Dispatcher: 'email: allowed' only when the customer asked for an email."),
        MessageInput(name="lookup_findings", display_name="Lookup Findings",
                     info="From the Analysis Agent, when it ran: the lookup must have succeeded and "
                          "ACTIONS must list send_summary_email."),
    ]
    outputs = [Output(display_name="Send Result", name="send_email", method="send_email")]

    def send_email(self) -> Message:
        result = self._send()
        self.status = result
        return Message(text=json.dumps(result))

    def _send(self) -> dict:
        policy = ((self.email_policy.text if self.email_policy else "") or "").strip()
        findings = (self.lookup_findings.text if self.lookup_findings else "") or ""
        if policy != "email: allowed":
            return {"status": "blocked", "reason": "the customer did not ask for an email"}
        block = findings_block(findings)
        if block:
            return {"status": "blocked", "reason": block}

        subject, body = (self.subject or "").strip(), (self.body or "").strip()
        if not subject or not body:
            return {"status": "error", "reason": "the email needs a subject and a body"}
        sender, password = (self.gmail_address or "").strip(), (self.app_password or "").strip()
        if not sender or not password:
            return {"status": "error", "reason": "Gmail is not configured (address or app password missing)"}

        intended = (self.customer_email or "").strip()
        deliver_to = (self.demo_inbox or "").strip() if self.demo_mode else intended
        if not deliver_to:
            return {"status": "error", "reason": "no recipient is configured"}

        msg = EmailMessage()
        msg["From"] = sender
        msg["To"] = deliver_to
        msg["Subject"] = f"[Demo: to {intended}] {subject}" if self.demo_mode else subject
        msg.set_content(body)

        stage = "connecting"
        try:
            with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, timeout=TIMEOUT_SECONDS) as smtp:
                stage = "signing in"
                # PLAIN only: on a rejected password smtplib's login() retries with LOGIN, Gmail then
                # drops the connection, and the real "bad credentials" error is lost
                smtp.ehlo()
                smtp.user, smtp.password = sender, password
                smtp.auth("PLAIN", smtp.auth_plain)
                stage = "sending"
                smtp.send_message(msg)
        except smtplib.SMTPAuthenticationError:
            return {"status": "error", "reason": "Gmail rejected the sign-in (check the app password)"}
        except smtplib.SMTPRecipientsRefused:
            return {"status": "error", "reason": "Gmail refused the recipient address"}
        except (smtplib.SMTPException, OSError, socket.timeout) as e:
            detail = str(e).replace(password, "***")[:200]
            return {"status": "error", "reason": f"sending failed while {stage} ({type(e).__name__}: {detail})"}

        return {
            "status": "sent",
            "intended_recipient": intended,
            "delivered_to": "demo inbox" if self.demo_mode else intended,
            "subject": subject,
        }
