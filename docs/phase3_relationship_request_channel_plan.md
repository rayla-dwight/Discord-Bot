# Phase 3 Extension Plan: Interactive Relationship Request Channel

## Scope and constraints

This plan extends the existing Phase 3 relationship lifecycle without redesigning the current service/data model.
The implementation keeps `RelationshipService` as the source of truth for request state (`pending`, `accepted`, `rejected`) and layers Discord UI interactions on top.

## New configuration variable

- **Name**: `RELATIONSHIP_REQUESTS_CHANNEL_ID`
- **Type**: optional integer (Discord channel ID)
- **Purpose**:
  - When set: every successful `/relationship_create` posts an interactive request message to this channel.
  - When unset: existing request creation behavior still works, but channel posting is skipped and responder fallback remains via existing slash commands.

## High-level behavior

1. User runs `/relationship_create`.
2. Existing validation runs in `RelationshipService.create_request`.
3. If request is created (`REQUEST_CREATED` + `request_id`), bot posts a structured message in `RELATIONSHIP_REQUESTS_CHANNEL_ID` with:
   - initiator mention
   - recipient mention
   - relationship type
   - request ID
   - status badge (`pending`)
4. Message includes Discord UI controls for recipient:
   - **Approve**
   - **Deny**
   - **Flag/Report**
5. Interaction handling validates actor and request status, then updates both:
   - persistence state in `RelationshipService`
   - visual state on the channel message (buttons disabled + outcome reflected)

## Event flow: request creation to resolution

1. **Create command received** (`relationship_cog.relationship_create`).
2. **Relationship request created** via `create_request(...)`.
3. **Channel message published** with a persisted correlation in metadata:
   - append `request_message_channel_id`
   - append `request_message_id`
4. **Recipient clicks interaction**.
5. **Interaction validator** checks:
   - requester is the intended recipient only
   - request exists and is still `pending`
   - action is not stale/duplicate
6. **Decision application**:
   - Approve → `accept_request(request_id, confirmer_id)`
   - Deny → `reject_request(request_id, confirmer_id)`
   - Flag/Report → moderation/audit event + optional reject policy (implementation choice documented before rollout)
7. **Message reconciliation**:
   - pending UI disabled
   - embed/status updated to accepted/rejected/reported
   - terminal timestamp added

## Interaction handling strategy

- Use Discord component custom IDs containing an action token and request ID (for example, `relreq:approve:<request_id>`).
- Route component interactions through a dedicated handler in the relationship cog layer.
- Authorization gate:
  - Compare `interaction.user.id` with expected confirmer (object side of the pending request).
  - Reject unauthorized clicks ephemerally.
- Idempotency gate:
  - Always re-check persistence before mutate.
  - If already resolved, send ephemeral "already handled" and refresh message state from DB.

## Message/state synchronization approach

- `RelationshipService` remains canonical.
- Message is a projection of state and should be repairable:
  - On interaction, fetch latest request rows by `request_id`.
  - Render message from current status rather than assumed status.
- Store message correlation data in existing metadata payload to avoid schema redesign.
- Add a reconciliation helper that can update a request message by `request_id` after any lifecycle transition (slash command or button).

## Lifecycle + validation integration

- **Pending**: initial state from existing `create_request`.
- **Accepted**: button approve should call existing `accept_request`; existing confirmer and participant checks remain enforced.
- **Rejected**: button deny should call existing `reject_request`; existing pending-state checks remain enforced.
- **Validation/confirmation**: all current duplicate/self/exclusive checks stay in `create_request` and `_finalize_request`.
- **Bidirectional handling**: no changes to dual-row model; interaction resolves the same `request_id`, and both rows transition together through existing service logic.

## Error handling and edge cases

- Configured channel missing or inaccessible:
  - command still succeeds for DB creation
  - user gets warning that channel post failed
  - structured log with reason code (`REQUEST_MESSAGE_POST_FAILED`)
- Message deleted before response:
  - interaction path unavailable, but slash fallback still works
  - optional repair command can repost from `request_id`
- Duplicate clicks / race conditions:
  - DB pending check prevents double-finalization
  - second click gets non-fatal "already resolved"
- Unauthorized actor clicks:
  - ephemeral denial, no state change
- Initiator attempting self-confirmation:
  - existing service guard remains (`CONFIRMATION_NOT_ALLOWED`)
- Unknown request ID/custom ID tampering:
  - reject interaction ephemerally + audit log

## Scalability and extensibility notes

- Keep component payload compact (`request_id` only), derive all state server-side.
- Use message rendering helpers so additional outcomes (e.g., timeout/expired) are additive.
- Keep report/flag action as a separate workflow hook (audit/mod queue) to avoid coupling moderation concerns into core relationship state transitions.
