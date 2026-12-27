# Relay review guide

Start with a fresh run. Ten reservations occupy twelve technician slots. Two openings remain at 16:00. A reservation protects capacity while a confirmation tells a technician to travel.

| Evaluation area | Marks | Evidence to show |
| --- | ---: | --- |
| Logic and test cases | 30 | Run the eight cases and download the JSON. Visit 5 keeps its original slot. Visit 8 disappears from the call selector. The call log retains all eight events. |
| Agent flow | 25 | Confirm Asha in English and move Dev in Hindi. Expand call details to inspect the transcript, three extracted fields, route and reason. Check Zoya's offer at Dev's previous time. |
| LangGraph, retrieval and databases | 20 | Compare the ₹299 inspection fee with an unknown repair estimate. Inspect the [graph](flow.md), [FAQ](../data/faq.json), schedule query, unique technician slot and MongoDB handoff query. |
| Integration design | 15 | Walk through the [platform boundary](integration.md), from a signed webhook to an idempotent booking update. Explain how the outbox survives a failed MongoDB write. |
| Clarity and documentation | 10 | Show the [setup steps](../README.md), [ten bilingual examples](../data/samples.jsonl), [tests](../tests/test_calls.py) and [verification record](verification.md). |

## Three questions to rehearse

**Why can two customers request the same time?** Capacity is per technician. A run lock serializes schedule changes. A unique database key prevents two visits from occupying the same technician and time even if the application makes a mistake.

**What if the model guesses a price or time?** The guide supplies the approved price. The generator can quote the guide or the app falls back to its text. The time parser requires a recognized slot and rejects contradictory day periods. A failed model load sends the call to review.

**What happens on retry?** A matching event ID and payload replay the stored result. A changed payload gets HTTP 409. An unknown board gets HTTP 404. Retrying MongoDB synchronization never reallocates a slot.

## Submission checks

- The included three-minute recording shows the earlier desk. The capacity indicators, filter and expanded replay checks were added later.
- [Recorded outcomes](results.json) and [local trace summaries](local-traces.json) are from the original run. The current replay can export a new report after setup.
- Generate the successful and failed hosted runs using the [LangSmith instructions](../README.md#langsmith). Include two reviewer-accessible links with the submission. Local summaries alone do not satisfy the sharing requirement.
- Include the video separately when publishing through Git. The repository ignores MP4 files.
