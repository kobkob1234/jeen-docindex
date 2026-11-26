"""Dispatcher: turns the Orchestrator's JSON decision into routing.

The Analysis branch runs only when the decision says ticket data is needed. The Response brief
is always produced, so the Response Agent writes every reply. A decision that is not valid JSON
takes the clarification path, with no tool use.
"""

import json
import re

from lfx.custom.custom_component.component import Component
from lfx.io import MessageInput, Output
from lfx.schema.message import Message

_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$")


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
    ]

    def _decision(self) -> dict:
        """Parsed decision; an unreadable one becomes a request for clarification."""
        if not hasattr(self, "_parsed"):
            raw = _FENCE.sub("", (self.decision.text or "").strip())
            try:
                parsed = json.loads(raw)
                if not isinstance(parsed, dict):
                    raise ValueError("not a JSON object")
            except ValueError:
                parsed = {
                    "intent": "unclear",
                    "needs_data": False,
                    "wants_email": False,
                    "clarify": "Ask the customer what they need help with.",
                    "reason": "The routing decision could not be read, so no tools are used.",
                }
            self._parsed = parsed
        return self._parsed

    def analysis_task(self) -> Message:
        decision = self._decision()
        if not decision.get("needs_data"):
            # same mechanism as the built-in If-Else: Analysis and its SQL tool do not run
            self.stop("analysis_task")
            self.graph.exclude_branch_conditionally(self._id, output_name="analysis_task")
            return Message(text="")
        text = (
            f"{self.session_message.text}\n\n"
            f"Task from the Orchestrator: {decision.get('analysis_task') or 'Look up this customer’s requests.'}"
        )
        self.status = text
        return Message(text=text)

    def response_brief(self) -> Message:
        d = self._decision()
        lines = [
            self.session_message.text,
            "",
            "Orchestrator decision:",
            f"- intent: {d.get('intent', 'unknown')}",
            f"- ticket data looked up: {'yes, see the Analysis findings' if d.get('needs_data') else 'no'}",
            f"- customer asked for an email: {'yes' if d.get('wants_email') else 'no'}",
        ]
        if d.get("clarify"):
            lines.append(f"- missing or unclear: {d['clarify']}")
        if d.get("response_guidance"):
            lines.append(f"- guidance: {d['response_guidance']}")
        lines.append(f"- reason: {d.get('reason', '')}")
        text = "\n".join(lines)
        self.status = text
        return Message(text=text)
