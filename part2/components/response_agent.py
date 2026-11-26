"""Response Agent: Langflow's built-in Agent under its own name, so traces show which agent ran."""

from lfx.components.models_and_agents.agent import AgentComponent


class ResponseAgentComponent(AgentComponent):
    display_name = "Response Agent"
    description = "Writes every reply to the customer and sends emails through Gmail when asked."
    name = "ResponseAgent"
