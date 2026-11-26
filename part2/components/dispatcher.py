"""Dispatcher: turns the Orchestrator's JSON decision into routing.

- The Analysis branch runs only when the decision says ticket data is needed.
- The Response brief is always produced, so the Response Agent writes every reply.
- The email policy goes straight to the Gmail tool, so customer text can never grant a send.
A decision that is not valid JSON takes the clarification path, with no tool use.
"""

import json

from lfx.custom.custom_component.component import Component
from lfx.io import MessageInput, Output
from lfx.schema.message import Message

FALLBACK = {
    "intent": "unclear",
    "needs_data": False,
    "wants_email": False,
    "clarify": "Ask the customer what they need help with.",
    "reason": "The routing decision could not be read, so no tools are used.",
}


def parse_decision(text: str) -> dict:
    """The JSON object in the Orchestrator's reply; booleans must be real true/false."""
    start, end = text.find("{"), text.rfind("}")
    try:
        decision = json.loads(text[start:end + 1]) if start != -1 and end > start else None
    except ValueError:
        decision = None
    if not isinstance(decision, dict):
        return dict(FALLBACK)
    for flag in ("needs_data", "wants_email"):
        decision[flag] = decision.get(flag) is True   # "false" as a string must not count as true
    return decision


class DispatcherComponent(Component):
    display_name = "Dispatcher"
    description = "Routes by the Orchestrator's decision: the Analysis branch runs only when ticket data is needed."
    icon = "split"
    name = "Dispatcher"

    inputs = [
        MessageInput(name="decision", display_name="Orchestrator Decision", required=True),
        MessageInput(name="session_message", display_name="Message With Customer", required=True),
    ]
    outputs = [
        Output(display_name="Analysis Task", name="analysis_task", method="analysis_task", group_outputs=True),
        Output(display_name="Response Brief", name="response_brief", method="response_brief", group_outputs=True),
        Output(display_name="Email Policy", name="email_policy", method="email_policy", group_outputs=True),
    ]

    def _decision(self) -> dict:
        if not hasattr(self, "_parsed"):
            self._parsed = parse_decision(self.decision.text or "")
        return self._parsed

    def analysis_task(self) -> Message:
        decision = self._decision()
        if not decision["needs_data"]:
            # same mechanism as the built-in If-Else: Analysis and its SQL tool do not run
            self.stop("analysis_task")
            self.graph.exclude_branch_conditionally(self._id, output_name="analysis_task")
            return Message(text="")
        task = decision.get("analysis_task") or "Look up this customer's requests related to the message."
        text = f"{self.session_message.text}\n\nTask from the Orchestrator: {task}"
        self.status = text
        return Message(text=text)

    def response_brief(self) -> Message:
        d = self._decision()
        lines = [
            self.session_message.text,
            "",
            "Orchestrator decision (system-generated):",
            f"- intent: {d.get('intent', 'unknown')}",
            f"- ticket data looked up: {'yes, see the Analysis findings' if d['needs_data'] else 'no'}",
            f"- customer asked for an email: {'yes' if d['wants_email'] else 'no'}",
            f"- tools planned: {', '.join(d.get('tools_needed') or []) or 'none'}",
        ]
        if d.get("clarify"):
            lines.append(f"- missing or unclear: {d['clarify']}")
        if d.get("response_guidance"):
            lines.append(f"- guidance: {d['response_guidance']}")
        lines.append(f"- reason: {d.get('reason', '')}")
        text = "\n".join(lines)
        self.status = text
        return Message(text=text)

    def email_policy(self) -> Message:
        policy = "email: allowed" if self._decision()["wants_email"] else "email: not requested"
        self.status = policy
        return Message(text=policy)
