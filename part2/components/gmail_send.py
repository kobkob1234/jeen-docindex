"""Gmail tool: sends an email to the signed-in customer through Gmail SMTP.

Demo mode delivers every email to a demo inbox instead, with the intended recipient in the
subject, because the sample customers have example.com addresses. The result is returned as
JSON for the agent, never raised, so a failure can be explained to the customer.

Two wired inputs gate every send, whatever the agent decides: the Dispatcher's email policy (set
from the Orchestrator's decision, never from customer text) and the Analysis findings (a failed
lookup blocks the send).
"""

import json
import smtplib
import socket
from email.message import EmailMessage

from lfx.custom.custom_component.component import Component
from lfx.io import BoolInput, MessageInput, MessageTextInput, MultilineInput, Output, SecretStrInput, StrInput
from lfx.schema.message import Message

SMTP_HOST = "smtp.gmail.com"
SMTP_PORT = 465
TIMEOUT_SECONDS = 20


class SupportGmailComponent(Component):
    display_name = "Gmail"
    description = (
        "Send an email to the signed-in customer. Use only when the customer asked for an email "
        "and the facts to send are known. Returns JSON with status 'sent' or 'error'."
    )
    icon = "mail"
    name = "SupportGmail"

    inputs = [
        MessageTextInput(name="subject", display_name="Subject", tool_mode=True, info="Email subject line."),
        MultilineInput(name="body", display_name="Body", tool_mode=True, info="Plain-text email body."),
        StrInput(name="customer_email", display_name="Customer Email", load_from_db=True, value="CUSTOMER_EMAIL"),
        StrInput(name="gmail_address", display_name="Gmail Address", load_from_db=True, value="GMAIL_ADDRESS"),
        SecretStrInput(name="app_password", display_name="Gmail App Password", value="GMAIL_APP_PASSWORD"),
        StrInput(name="demo_inbox", display_name="Demo Inbox", load_from_db=True, value="DEMO_INBOX"),
        BoolInput(name="demo_mode", display_name="Demo Mode", value=True,
                  info="Deliver to the demo inbox instead of the customer's address."),
        MessageInput(name="email_policy", display_name="Email Policy",
                     info="From the Dispatcher: 'email: allowed' only when the customer asked for an email."),
        MessageInput(name="lookup_findings", display_name="Lookup Findings",
                     info="From the Analysis Agent, when it ran; a failed lookup blocks the send."),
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
        if "LOOKUP: error" in findings:
            return {"status": "blocked", "reason": "the ticket lookup failed, so there is nothing reliable to send"}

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
