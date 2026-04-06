# Relationship Request Channel Plan

## Scope

This document describes how interactive request-channel behavior overlays the existing relationship service lifecycle without changing core persistence semantics.

- Canonical state remains in `RelationshipService`.
- Lifecycle state now includes `pending`, `accepted`, `rejected`, `cancelled`, `ended`, and `expired`.
- Discord UI messages are treated as projections that can be reconciled from DB state.

## Configuration

- `RELATIONSHIP_REQUESTS_CHANNEL_ID` (optional integer)
  - **Set:** successful create actions post an interactive message to the channel.
  - **Unset:** request creation still succeeds and users continue through slash-command actions.
- `RELATIONSHIP_UPDATES_CHANNEL_ID` (optional integer)
  - **Set:** moderator report escalations and relationship update announcements can be delivered to staff-visible channels.
  - **Unset:** report actions still acknowledge the user, but moderation escalation becomes an unavailable/no-destination path.

## User-facing flow

1. User runs `/relationship action:create user:@member`.
2. Service validation runs (`create_request`).
3. On success, bot posts request details to the configured requests channel when available.
4. Recipient can choose action via Discord components:
   - Accept
   - Reject
   - Report
5. Bot reconciles state changes in both storage and message UI.

Current implementation note (2026-04-05):

- `accept` and `reject` finalize request state.
- `report` acknowledges the user and escalates request details to the configured relationship updates channel for moderator review when available.
- Delivery failures and missing moderation destinations return non-fatal user feedback instead of breaking the interaction.

## Interaction handling requirements

- Component custom IDs include action token + request ID.
- Actor authorization is checked against intended recipient.
- Persistence is re-checked before mutation for idempotency.
- Duplicate or stale interactions return non-fatal ephemeral feedback.

## Message synchronization

- Message content is rendered from current DB status, not assumed local state.
- Correlation identifiers (message ID, channel ID, request ID) can be stored in request metadata when needed for reconciliation.
- Slash-command resolution paths should be able to trigger message reconciliation or fallback workflows.

## Edge-case handling

- **Requests channel unavailable:** DB state remains created; user is informed that the channel post failed.
- **Message deleted:** slash-command fallback remains available.
- **Unauthorized interaction:** no state change; ephemeral denial response.
- **Already resolved request:** return "already handled" feedback and refresh visual state when possible.
- **Tampered or unknown custom ID:** reject interaction and record audit detail.
- **Moderator escalation delivery failure:** user report is still acknowledged and staff are directed to inspect channel configuration or permissions.

## Extensibility notes

- Keep component payload compact (request ID + action).
- Add new outcomes (for example `expired`) as additive rendering states.
- Keep reporting hooks separate from core request finalization so moderation escalation does not mutate the underlying relationship state on its own.
