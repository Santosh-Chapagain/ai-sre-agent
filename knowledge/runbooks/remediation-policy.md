# Policy: What the AI SRE may do, and what only humans may do

This policy applies to every incident, whatever the alert.

## Actions the AI SRE may propose (always after a human approves)

- rollback <service>: return one ShopLite service (gateway, orders, inventory, payments) to its last
  version and settings that worked. Safe because it only goes back to a known good state.
- start redis / start postgres: start a stopped infrastructure container.
- none: do nothing and hand the incident to a human with the evidence.

Every action needs a human "yes". The AI SRE never runs anything on its own.

## Actions only humans may take

- Changing code, settings or the database.
- Deploying a new version.
- Stopping, deleting or scaling any container.
- Anything not on the list above.

## Rules for choosing

- Prefer the smallest action that stops the damage.
- Fix the source of the problem, not a victim.
- Infrastructure down (database, cache): start it; do not roll back applications for it.
- Never repeat an action that already failed in the same incident.
- When unsure, choose none. Handing over with good evidence is a good outcome; a wrong fix is not.

## Immediate fix vs permanent fix

A rollback or a start is first aid. It stops the damage but does not remove the cause. Every incident
report must also say what the engineers should change permanently, and how to catch it earlier next time.
