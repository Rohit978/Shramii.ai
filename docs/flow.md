# Call flow

```mermaid
flowchart TD
    start([Response received]) --> check{Known event ID?}
    check -->|Same payload| replay[Return stored result]
    check -->|Changed payload| reject[Reject with HTTP 409]
    check -->|New| active{Active and callable?}
    active -->|No| reject
    active -->|Yes| call[Calling agent]
    call -->|1 or 3 with a reply| detail[Detail agent]
    call -->|Other response or priority override| decide[Decision agent]
    detail -->|Question| rag[Retrieve service guide and check quote]
    detail -->|Details| fields[Extract and validate JSON]
    fields --> decide
    rag --> decide
    decide -->|Unclear, urgent, full, unknown or opt-out| desk[Human handoff]
    desk --> write[Commit response and audit outbox]
    decide -->|Cancel or move| fill[Offer released time to first eligible customer]
    fill --> write
    decide -->|Other| write
    write --> sync[Upsert MongoDB document]
    sync -->|Unavailable| pending[Keep event for retry]
    sync -->|Saved| done([Show schedule and call history])
```

The compiled graph contains calling, detail, decision and human nodes. The FAQ chain and extraction chain run inside detail. PostgreSQL handles checks before the graph and writes after it, all in the same transaction. MongoDB sync starts after commit.
