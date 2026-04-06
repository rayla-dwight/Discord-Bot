# Immediate TODO List

Last updated: 2026-04-05

This file is the short execution queue that sits on top of [DEVELOPMENT_PLAN.md](/c:/Users/Meowlyn/adoption_bot/DEVELOPMENT_PLAN.md). It should only contain the next practical tasks, not the full historical roadmap.

## P0 - Environment validation

- [ ] Run staging/manual validation for `/admin restart`.
- [ ] Verify the bot returns online cleanly after restart on the real host.
- [ ] Verify the first relationship interaction after restart works immediately in staging.
- [ ] Verify Graphviz is installed on the deployed host and `dot -V` succeeds.
- [ ] Run `/family_tree` on the deployed bot and confirm it sends a PNG successfully.

## P1 - Reliability and resilience

- [ ] Expand remaining chaos-style restart and Discord API fault simulations.
- [ ] Add any missing restart/status/dashboard/request-channel failure-path coverage that is still high risk.
- [ ] Re-run focused restart and relationship reliability suites once the local pytest temp-directory issue is resolved.

## P2 - Moderator/Admin surface cleanup

- [ ] Finish the remaining ownership cleanup between:
  - `bot/cogs/admin_cog.py`
  - `bot/cogs/admin_setup_cog.py`
  - `bot/cogs/relationship_cog.py`
- [ ] Decide whether `bot/cogs/admin_setup_cog.py` should be retired or repurposed.
- [ ] Finish the remaining guided/preflight polish for workflows that still depend on raw slash parameters.

## P3 - Coverage push

- [ ] Push toward near-complete automated coverage where it is reasonable for:
  - restart lifecycle behavior
  - moderator/admin mutation flows
  - relationship history and lifecycle edge cases
  - family-tree traversal and rendering behavior

## P4 - Final roadmap cleanup

- [ ] Re-audit [DEVELOPMENT_PLAN.md](/c:/Users/Meowlyn/adoption_bot/DEVELOPMENT_PLAN.md) against the codebase after the items above are done.
- [ ] Remove stale TODO items so only true environment-level or unresolved work remains open.

## Suggested order

1. Finish environment validation on the real bot host.
2. Expand the remaining resilience/fault-injection coverage.
3. Clean up the last moderator/admin ownership boundaries.
4. Do the final coverage push.
5. Re-audit the roadmap and close what is truly done.
