"""Orchestrator Agent: Langflow's built-in Agent under its own name, so traces show which agent ran."""

from lfx.components.models_and_agents.agent import AgentComponent


class OrchestratorAgentComponent(AgentComponent):
    display_name = "Orchestrator Agent"
    description = "Decides which agents and tools a message needs; uses no tools itself."
    name = "OrchestratorAgent"
