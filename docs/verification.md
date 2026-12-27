# Verification record

## Current revision

Six standard-library Python tests and four Node desk tests passed. They cover all ten labeled replies, time qualifiers, priority handling, alternative slots, checksum cleanup, stale runs, temporary errors, bilingual samples and the dispatch filter. The Node tests use a simulated DOM and API.

An additional rules-only smoke check ran the eight assignment inputs through a locally available LangGraph 1.0.2 installation with database drivers and the checkpoint serializer mocked. All eight decisions and human-routing flags matched. Both missing-model paths reached human review. The API handlers returned the expected errors with mocked calls. Compose configuration validation passed.

Docker Desktop did not start in the verification environment. The pinned package set, live databases, model inference and browser layout were not reverified. Run the full suite in Compose before recording new evidence.

## Earlier baseline

Run on 27 December 2026 with synthetic customers. The model-backed suite passed 17 tests in 80.35 seconds while the browser test ran alongside it. The eight assignment cases also ran separately. See [their results](results.json).

| Check | Environment and outcome |
| --- | --- |
| Native install | Fresh x86-64 Linux virtual environment, Python 3.12.16. Dependency check passed. |
| Model | Qwen2.5-0.5B-Instruct Q4_K_M with llama-cpp-python 0.3.38. File checksum verified. |
| Databases | PostgreSQL 16.2 and MongoDB 7.0.14 on local TCP ports. Actual writes and reads verified. |
| Browser | Chromium 131. Confirmed in English, rescheduled in Hindi, cancelled, queried the inspection fee, replayed all eight cases, checked handoffs, SQL, MongoDB evidence and fresh run. Also checked 390 px viewport overflow. |
| Trace examples | [Two local summaries](local-traces.json) from the LangSmith SDK. The failed example deliberately submits a conflicting event ID. No hosted traces were uploaded. |
| Docker | Compose v2.39.2 validated the configuration. No Docker daemon was available for an image build or container launch. |

The browser captures in the accompanying video show the mock workflow. The demo uses text input and on-screen captions. No customer calls were placed.
