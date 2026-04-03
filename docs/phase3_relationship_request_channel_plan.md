# Relationship Request Channel Plan

## Scope

This document describes how interactive request-channel behavior overlays the existing relationship service lifecycle without changing core persistence semantics.

- Canonical state remains in `RelationshipService`.
- Request statuses remain `pending`, `accepted`, `rejected`.
- Discord UI messages are treated as projections that can be reconciled from DB state.

## Configuration

- `RELATIONSHIP_REQUESTS_CHANNEL_ID` (optional integer)
  - **Set:** successful create actions post an interactive message to the channel.
  - **Unset:** request creation still succeeds and users continue through slash-command actions.

## User-facing flow

1. User runs `/relationship action:create user:@member`.
2. Service validation runs (`create_request`).
3. On success, bot posts request details to the configured requests channel.
4. Recipient can choose action via Discord components:
   - Accept
   - Reject
   - Report
5. Bot reconciles state changes in both storage and message UI.

Current implementation note (2026-04-03):

- `accept` and `reject` finalize request state.
- `report` currently acknowledges the user and is reserved for future moderation escalation integration.

## Interaction handling requirements

- Component custom IDs include action token + request ID.
- Actor authorization is checked against intended recipient.
- Persistence is re-checked before mutation for idempotency.
- Duplicate/stale interactions return non-fatal ephemeral feedback.

## Message synchronization

- Message content is rendered from current DB status, not assumed local state.
- Correlation identifiers (message id/channel id/request id) are stored in request metadata.
- Any slash-command resolution path should be able to trigger message reconciliation.

## Edge-case handling

- **Requests channel unavailable:** DB state remains created; user is informed that post failed.
- **Message deleted:** slash-command fallback remains available.
- **Unauthorized interaction:** no state change; ephemeral denial response.
- **Already resolved request:** return “already handled” and refresh visual state.
- **Tampered/unknown custom ID:** reject interaction and record audit detail.

## Extensibility notes

- Keep component payload compact (request ID + action).
- Add new outcomes (for example `expired`) as additive rendering states.
- Keep reporting hooks separate from core request finalization to avoid coupling moderation workflows with relationship state transitions.
