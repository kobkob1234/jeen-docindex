"""Analysis Agent: Langflow's built-in Agent under its own name, so traces show which agent ran."""

from lfx.components.models_and_agents.agent import AgentComponent


class AnalysisAgentComponent(AgentComponent):
    display_name = "Analysis Agent"
    description = "Looks up the customer's requests with SQL, classifies them and sets urgency."
    name = "AnalysisAgent"
