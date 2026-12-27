# Connecting Relay to a booking platform

Proposed deployment for a repair service. The local demo stops at the dispatch board.

```mermaid
flowchart LR
    A[Booking API] -->|Visits and capacity| B[Dispatch worker]
    B -->|Call request| C[Phone provider]
    C -->|Signed events| D[Webhook inbox]
    D --> E[LangGraph]
    E --> F[(PostgreSQL)]
    F -->|Outbox| G[(MongoDB)]
    F -->|Versioned changes| A
    E -->|Review ticket| H[Human desk]
```

| Boundary | Contract |
| --- | --- |
| Booking import | Read `GET /visits?date=YYYY-MM-DD`, `/technicians` and `/waitlist` for one service region. Store the provider IDs, timezone and booking version. |
| Calls | Check contact preferences before every attempt. Send `POST /calls` with a visit reference and callback URL. Only call consenting contacts. |
| Webhooks | Verify the signature and timestamp on `POST /events/voice`. Persist the event ID, call ID, sequence and keypad or transcript payload. Acknowledge after durable insertion. Ignore duplicates, quarantine conflicting retries and reconcile missing sequences. |
| Dispatch | Apply a versioned `PATCH /visits/{id}` with an idempotency key. On a conflict, fetch the latest schedule and offer a free slot. Confirm to the caller only after the platform accepts the change. |
| Review | Open an urgent ticket for hazards. Attach the reason and current booking to ambiguous cases. Record opt-outs in the central suppression list before any retry. |

PostgreSQL owns customers, technicians, visits, waiting, schedule, responses and the outbox. In production, enforce uniqueness on region, service day, technician and start time. MongoDB stores transcripts, extracted details and decisions keyed by event ID. Limit access to support staff and remove identifying details from traces.

If the platform or phone provider times out, reconcile the request ID before a bounded retry. Move exhausted attempts to review. Keep the reservation on silence or extraction failure. Retry MongoDB writes from the outbox without replaying the call. Alert on old outbox entries and unacknowledged urgent tickets.
