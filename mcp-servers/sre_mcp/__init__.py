"""MCP tool servers for the AI SRE agent.

Three servers, one per evidence source an on-call engineer checks:
  metrics_server   Prometheus + Alertmanager   "what is the system doing?"
  logs_server      Loki                         "what are the services saying?"   (next)
  platform_server  deploy history + Docker      "what changed, is it running?"    (next)

All tools are read-only. They never touch /admin/faults, the scenario answer keys or
ShopLite source code: the agent sees only what a real on-call engineer would see.
"""
