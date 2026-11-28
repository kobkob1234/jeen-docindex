"""Merge: joins the Orchestrator brief with the Analysis findings, when Analysis ran."""

from lfx.custom.custom_component.component import Component
from lfx.io import MessageInput, Output
from lfx.schema.message import Message


class MergeBriefComponent(Component):
    display_name = "Merge"
    description = "Joins the Orchestrator brief and, when the Analysis branch ran, its findings."
    icon = "merge"
    name = "MergeBrief"

    inputs = [
        MessageInput(name="brief", display_name="Response Brief", required=True),
        MessageInput(name="findings", display_name="Analysis Findings"),
    ]
    outputs = [Output(display_name="Brief For Response", name="merged", method="merged")]

    def merged(self) -> Message:
        findings = (self.findings.text if self.findings else "") or ""
        text = self.brief.text
        if findings.strip():
            text += f"\n\nAnalysis findings:\n{findings.strip()}"
        self.status = text
        return Message(text=text, id=self.brief.id)   # keeps the chat message's id, see Customer Session
