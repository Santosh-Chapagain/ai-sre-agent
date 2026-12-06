"""deployctl: a small deploy simulator that plays the role of a company's CI/CD system.

Real companies deploy with GitHub Actions, ArgoCD, Jenkins... All of them do three things
that matter for incident response:
  1. change what is running (new version or new config),
  2. keep a history of every change (who, what, when),
  3. allow a rollback to the previous state.
deployctl does exactly these three things for ShopLite, locally, in seconds.
"""
