# Relay

Repair visit confirmation and dispatch simulator for the Shramii AI/ML internship assignment.

[Review guide and rubric](docs/review.md) · [Call flow](docs/flow.md) · [Integration design](docs/integration.md) · [Recorded cases](docs/results.json)

A repair shop has ten appointments tomorrow. If Manav cancels his 11:00 visit, the dispatcher can offer the time to Zoya, first on the waiting list. If Manav simply misses the call, his reservation stays in place. Those two outcomes drive most of the scheduling design.

The browser simulates keypad input and Hindi or English replies. All customers are fictional. The app makes no phone calls. It runs a small language model on the CPU and uses PostgreSQL and MongoDB. An API key is only needed to upload traces to LangSmith.

## Start with Docker Compose

Use Docker Desktop with Linux containers on Windows, or Docker Engine with Compose v2 on Linux. The target platform is x86-64. From the folder containing `compose.yaml`, run

```sh
docker compose up --build
```

Open [the dispatch desk](http://127.0.0.1:8000) after Uvicorn reports that startup is complete. The first build downloads two database images, Python dependencies and a 491 MB quantized model. The build verifies the model checksum. The first extraction loads the weights, so it can take longer than later calls. No GPU or paid model service is needed.

The databases stay on the Compose network. Only the UI and API listen on the host loopback address. The example credentials are for this local mock environment. Keep the service private. Stop it with `docker compose down`. The two named volumes preserve previous runs.

### Try a visit

1. Select Asha and leave the response on **1 · Confirm**. Click **English**, then **Process call**. The schedule shows her confirmed at 09:00. Expand **Call details** to see the JSON and graph route.
2. Select Dev, choose **3 · Reschedule**, then **हिन्दी** and **Process call**. Meera moves Dev to 16:00. Zoya gets an offer for his previous time. An offer reserves capacity while awaiting acceptance.
3. Select Manav and choose **2 · Cancel**. Arjun gets the next offer. Check **Call log** to see how each decision was made.
4. Ask about the inspection fee, then ask "How much will the repair cost?" The guide covers the ₹299 inspection. The second question needs a human estimate.
5. Click **Run 8 test cases**. This creates a separate run with fresh data and lists each result. Open **Handoffs** for the six flagged calls. Open **Databases** for the schedule schema, the exact SQL query for this run, a saved MongoDB document and the handoff query.

**New run** starts a separate board. The browser remembers the last run ID. The service date is the next calendar day in India when a run is created. Start a new run after midnight to advance the date. The full schedule includes pending reservations and holds. Only `confirmed` and `rescheduled` visits are ready to dispatch.

Use **Ready to dispatch** to hide holds and pending offers. The four capacity indicators count every reservation, including holds. Reschedule examples prefer an open time different from the current booking. On a fresh board, Pari has the only time with spare capacity. Her example deliberately requests a full slot and explains why her original time stays booked. If the saved run disappears, the desk creates a fresh board. Temporary server failures preserve the run ID for a reload.

## What happens during a call

[Flow diagram](docs/flow.md) · [Booking platform integration design](docs/integration.md)

`app/flow.py` builds a LangGraph state graph. [Call and scheduling rules](app/rules.py) can be tested independently. Each invocation holds the keypad choice, free text, current slot, available times and the decision. PostgreSQL stores the result across invocations.

- `calling` records the prompt and reply. It recognizes confirmation, cancellation, rescheduling, silence and incorrect keys. Opt-outs, hazards and conflicting statements take priority. When the customer presses 1 or 3 without details, the agent asks for them. Send the same choice with the complete reply in the next event.
- `detail` runs the extraction chain or looks up a question in the service guide. The language model has no database tools. It cannot allocate a technician.
- `decision` checks availability, handles missing fields and returns a reason. A full slot leaves the old reservation intact. A new time on a confirmation is treated as a request to move. A reschedule to the same time needs clarification.
- `human` flags the transcript for the review queue. A handoff records work for a person. The simulator does not contact a live operator or schedule automatic callbacks.

The example below is a complete reply.

```text
फ्रिज ठंडा नहीं कर रहा, मंदिर के पास, शाम 4 बजे
```

```json
{"problem":"फ्रिज ठंडा नहीं कर रहा","landmark":"मंदिर","slot":"16:00"}
```

### Language model and retrieval

`app/language.py` wraps Qwen2.5-0.5B-Instruct Q4_K_M in a LangChain LLM. A prompt, schema-constrained llama.cpp generation and a Pydantic parser produce the candidate fields. The parser checks fault and landmark spans against the reply. Explicit time patterns map to 09:00, 11:00, 14:00 or 16:00 IST. Ambiguous times stay null. A model or validation error sends the case to review.

The service guide in [data/faq.json](data/faq.json) contains four mock policies and prices in English and Hindi. The retriever matches phrases against the entries. When one entry matches, the prompt supplies its text to the model. The answer must quote the entry or its first sentence. Otherwise the app uses the complete entry. Missing or conflicting matches trigger a handoff. The short phrase list is easy to audit, but unfamiliar wording can miss an answer. Try "What is the inspection fee?" to see a known price.

The model is small. Comma-separated replies work best. The rules can miss uncommon appliance faults or colloquial Hindi. [Ten labeled examples](data/samples.jsonl) cover both languages, including missing fields. They are sample training data. The app does not train a model.

## Scheduling and storage

[Schema](app/schema.sql) · [Schedule query](app/schedule.sql)

PostgreSQL owns the relationships and constraints. Each run has three technicians, four times, ten initial visits and four waitlisted customers. Every technician can handle every mock appliance. All waitlisted customers are assumed available at any released time.

`process()` locks the run row before reading availability. Two changes on the same board therefore run in sequence. The database also enforces the primary key `(run_id, tech, slot)` and a unique `(run_id, visit)`. This works because a run has one service date. The scheduler prefers the original technician, then the first available technician. It gives a freed slot to the first eligible waiting customer inside the same transaction. An opt-out blocks later calls while preserving the booking for manual review.

The lock covers model inference, which limits throughput. For larger workloads, extract outside the transaction and recheck the booking version and capacity before committing. The [integration page](docs/integration.md) describes the production boundary.

MongoDB holds a document per event with a variable-length transcript, extracted JSON, route and reason. PostgreSQL keeps the response for replay and commits an outbox row with the schedule change. After commit the app upserts the MongoDB document by run ID and event ID. If MongoDB goes offline, the next call or the Databases tab retries the pending writes. The SQL change stays committed. The query below finds handoffs across all runs. The UI also filters by run ID.

```javascript
db.calls.find({human: true}, {run_id: 1, visit: 1, reason: 1})
```

## Tests and recorded results

For quick offline regression checks from the project root, use Python 3.12 and Node 20+ on the host. These use the standard libraries and simulated browser inputs.

```sh
python -m unittest tests.test_rules
node tests/desk.test.js
```

The live replay compares the outcome, human route, booking assignments, waiting order, visit state, opt-out flag and persisted response. Use **Download results (JSON)** immediately after replay to capture the checks for that run. The handoff log shows each event. The database view lists each referred visit once.

Run these commands in another terminal while the services are up.

```sh
docker compose exec desk python -m pytest -q
docker compose exec desk python -m app.scenarios
```

[Recorded results](docs/results.json) contain the observed and expected states. The eight cases run in order on one fresh board.

| Input | Outcome | What happens to the booking |
| --- | --- | --- |
| 7 | invalid | Repeat the menu and preserve the slot |
| No answer | no_answer | Record the missed call and keep the reservation |
| Confirms, then says they will be away | review | Hold for review |
| Sometime after lunch | clarify | Ask for precise details |
| Requests a full slot | full | Offer another time and retain the current slot |
| Burning smell | urgent | Escalate immediately |
| Unknown final repair price | unknown | Decline to guess and request review |
| Do not call again | opt_out | Suppress further calls and refer the booking |

The suite also tests the API, Hindi parsing, model failure, cancellation retries, a direct uniqueness violation and three simultaneous requests for the last two slots. The outage test deliberately makes a MongoDB write fail and checks recovery against a live collection. Tests use isolated run IDs and leave mock records in the configured databases.

## LangSmith

[Local trace summaries](docs/local-traces.json) show the two root runs without uploading them. The first completes a confirmation. The second reuses the same event ID with a conflicting cancellation. The handler raises an error before it can change the reservation. The script catches that expected exception outside the trace so the run is marked failed.

To generate hosted traces, copy `.env.example` to `.env`. Set `LANGSMITH_TRACING=true` and enter a LangSmith API key. Adjust the endpoint if your workspace uses a different region. Keep the file out of Git. Tracing sends mock inputs and outputs to the configured account.

```sh
docker compose up -d --force-recreate desk
docker compose exec desk python -m app.traces
```

The script prints the two run IDs and their workspace URLs. Open the runs in the `relay-demo` project and create reviewer-accessible share links. Check their permissions before submitting. Workspace URLs by themselves may require your login. To inspect local summaries without an account, run `docker compose exec desk python -m app.traces --local` with tracing disabled.

On Windows, after setting up `.env`, run `.\Generate-Traces.ps1` in PowerShell from the project folder. The launcher finds Docker Desktop even when its CLI is missing from PATH, starts the engine if needed, builds the services and runs the trace examples. Use `.\Generate-Traces.ps1 -CheckOnly` to validate local configuration without starting services or sending traces.

### If LangSmith denies access

1. Check the [LangSmith API settings](https://docs.langchain.com/langsmith/create-account-api-key). The default endpoint is US. For EU, APAC or AWS US, use `https://eu.api.smith.langchain.com`, `https://apac.api.smith.langchain.com` or `https://aws.api.smith.langchain.com` respectively.
2. For a personal key with one workspace, leave `LANGSMITH_WORKSPACE_ID` unset. Only keys covering multiple workspaces need the target **Workspace ID** from **Settings → General**. Use a token with permissions to write traces and read back the project and runs. An ingestion-only key cannot verify the results.
3. Run `.\Generate-Traces.ps1 -CheckAccess` to test project read access without building containers or uploading data. If it returns 401 or 403, check token expiry, membership and permissions in the selected workspace.
4. Run `.\Generate-Traces.ps1` to rebuild with the updated settings. The script checks both hosted outcomes before printing workspace links. Share each trace from its Details menu and check the public links in a private browser window.

## Native Python setup

Use Python 3.12 on x86-64 Linux or WSL with PostgreSQL 16 and MongoDB 7 running. Create an empty database and a PostgreSQL user with permission to create tables. Set both database URLs in `.env`. Include a database name in the MongoDB URI. On Debian or Ubuntu, the CPU wheel may need `libgomp1`.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pip install -r model.txt
python fetch_model.py
export MODEL_PATH=models/qwen.gguf
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

For a rules-only smoke test, leave `MODEL_PATH` unset and skip the model installation and download. The header identifies this mode. Use the model-backed mode for the assignment demonstration.

The [API explorer](http://127.0.0.1:8000/docs) lists the routes. Create a run with `POST /api/runs`. Send this body to `POST /api/runs/{run}/calls` using its returned ID.

```json
{
  "event_id": "44e7011e-39b3-455b-8a5a-da81c583dbbe",
  "visit": 1,
  "choice": "1",
  "reply": "AC leaks, near City Mall, 9 am"
}
```

Repeat the same ID and payload for a network retry. A different payload with that ID returns HTTP 409. Use a new UUID for a new response. Read the updated board through `GET /api/runs/{run}` and MongoDB evidence through `GET /api/runs/{run}/audit`. The explicit retry route is `POST /api/runs/{run}/sync`.

[Verification record](docs/verification.md)
