"""The AI SRE agent ("the doctor").

An alert from Alertmanager starts a LangGraph workflow: a triage agent, three specialist
agents (metrics, logs, changes) working in parallel through the MCP tool servers, and a
chief agent that writes the diagnosis: root cause, victims, recommended fix.
"""
