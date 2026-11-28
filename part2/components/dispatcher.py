"""Dispatcher: turns the Orchestrator's JSON decision into routing.

The decision's tools_needed list is the route:
- "sql" runs the Analysis branch; without it the Analysis Agent and its SQL tool do not run.
- "gmail" sets the email policy that unlocks the Gmail tool, so customer text can never grant a send.
The Response brief is always produced, so the Response Agent writes every reply.
A decision that is not valid JSON takes the clarification path, with no tool use.
"""

import json

from lfx.custom.custom_component.component import Component
from lfx.io import MessageInput, Output
from lfx.schema.message import Message

TOOLS = ("sql", "gmail")

FALLBACK = {
    "intent": "unclear",
    "tools_needed": [],
    "clarify": "what the customer needs help with",
    "reason": "The routing decision could not be read, so no tools are used.",
}


def parse_decision(text: str) -> dict:
    """The JSON object in the Orchestrator's reply, with tools_needed reduced to the known tool names."""
    start, end = text.find("{"), text.rfind("}")
    try:
        decision = json.loads(text[start:end + 1]) if start != -1 and end > start else None
    except ValueError:
        decision = None
    if not isinstance(decision, dict):
        return dict(FALLBACK)
    chosen = decision.get("tools_needed")
    chosen = [chosen] if isinstance(chosen, str) else chosen if isinstance(chosen, list) else []
    names = {str(item).strip().lower() for item in chosen}
    decision["tools_needed"] = [tool for tool in TOOLS if tool in names]   # exact names only
    return decision


class DispatcherComponent(Component):
    display_name = "Dispatcher"
    description = "Routes by the Orchestrator's decision: the Analysis branch runs only when it chose the SQL tool."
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
        d = self._decision()
        if "sql" not in d["tools_needed"]:
            # same mechanism as the built-in If-Else: Analysis and its SQL tool do not run
            self.stop("analysis_task")
            self.graph.exclude_branch_conditionally(self._id, output_name="analysis_task")
            return Message(text="")
        task = d.get("analysis_task") or "Find this customer's requests related to the message."
        text = "\n".join([
            self.session_message.text,
            "",
            "Orchestrator brief (system-generated):",
            f"- intent: {d.get('intent', 'unknown')}",
            f"- task: {task}",
            f"- customer asked for an email: {'yes' if 'gmail' in d['tools_needed'] else 'no'}",
        ])
        self.status = text
        return Message(text=text)   # no id: the Analysis Agent reads no conversation history

    def response_brief(self) -> Message:
        d = self._decision()
        tools = d["tools_needed"]
        lines = [
            self.session_message.text,
            "",
            "Orchestrator decision (system-generated):",
            f"- intent: {d.get('intent', 'unknown')}",
            f"- tools chosen: {', '.join(tools) or 'none'}",
            f"- ticket data looked up: {'yes, see the Analysis findings' if 'sql' in tools else 'no'}",
            f"- customer asked for an email: {'yes' if 'gmail' in tools else 'no'}",
        ]
        if d.get("clarify"):
            lines.append(f"- missing or unclear: {d['clarify']}")
        if d.get("response_guidance"):
            lines.append(f"- guidance: {d['response_guidance']}")
        lines.append(f"- reason: {d.get('reason', '')}")
        text = "\n".join(lines)
        self.status = text
        return Message(text=text, id=self.session_message.id)   # keeps the chat message's id, see Customer Session

    def email_policy(self) -> Message:
        policy = "email: allowed" if "gmail" in self._decision()["tools_needed"] else "email: not requested"
        self.status = policy
        return Message(text=policy)
