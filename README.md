# SkillPath

SkillPath is a multi-agent service with a local browser interface that helps
professionals review their competences, choose a development direction, identify gaps
and generate a personalised learning plan.

This repository contains the SkillPath design report (`report.md`). The implementation
follows the actors and actions described there; the early project sketch informed only
the idea of a free-LLM fallback chain and bounded concurrency. All implementation code,
prompts, API messages and documentation are in English.

## What the service does

- Stores a persistent, versioned user profile with work experience, declared and
  transferable skills, interests, preferences and previous reports.
- Runs three specialist analyses:
  - interests and possible development directions;
  - competences, transferable skills and gaps;
  - a personalised recommendation or learning roadmap.
- Coordinates the flow through a session state machine, asks for missing information
  and never fabricates user data.
- Persists reports with an audit trail and validates that recommendations refer to the
  current profile version.
- Runs fully offline with a deterministic fake LLM, or against a configurable
  OpenAI-compatible fallback chain (for example Groq and OpenRouter).

## Components

| Component | Responsibility | Main operation |
|---|---|---|
| `OrchestratorAgent` | Dialogue, intake, workflow state, profile lifecycle and result integration | Session turns, direction selection, support format |
| `ProfileManager` | Profile loading, validation, versioning and persistence | `load`, `update_user_data`, `update_derived` |
| `InterestAgent` | Interests, motivations, preferences and candidate directions | `assess(InterestContext)` |
| `CompetencyAgent` | Declared skills, transferable skills and gaps | `assess(CompetencyContext)` |
| `RecommendationAgent` | Roadmaps, plans and recommendations | `generate(RecommendationContext)` |

`ProfileManager` is the only component that writes the profile. The orchestrator creates
profiles on demand, sends typed changes and derived reports, and receives updated
profiles. Specialist agents read a snapshot and return reports. Every report carries the
profile version and conversation id that produced it.

Profile, session and workflow endpoints call the orchestrator. A session for an unknown
user creates a default profile first.

## Workflow

```text
INTAKE
  -> determine whether the user knows the target direction
  -> discovery: InterestAgent + CompetencyAgent concurrently
  -> known target: CompetencyAgent only
ASSESSING
  -> missing data: AWAITING_CLARIFICATION
  -> complete: AWAITING_DIRECTION
AWAITING_DIRECTION
  -> user confirms or changes direction
AWAITING_FORMAT
  -> user selects ROADMAP, STUDY_PLAN, MATERIAL_LIST or COURSE_RECOMMENDATION
PLANNING
  -> CompetencyAgent gap analysis for the confirmed direction
  -> RecommendationAgent
COMPLETED
```

Domain statuses:

| Status | Meaning |
|---|---|
| `COMPLETED` | The step produced a usable result |
| `INCOMPLETE` | More user data is required; the service asks targeted questions |
| `FAILED` | A technical or validation failure occurred; the user can retry |

Profile writes use optimistic concurrency. A write must include the expected
`profileVersion`; a stale version returns `409 Conflict`. A recommendation is only
accepted when its `profileVersion` equals the current profile version. If the profile
changes outside a session, the next session interaction resets the analyses and
rebuilds results.

## Project layout

```text
src/skillpath/
  main.py                     FastAPI app factory and lifespan wiring
  config.py                   Environment settings
  domain/                     Enums, contracts, profile messages, errors, commands
  ports/                      LLM, repository and profile manager interfaces
  agents/                     Orchestrator, ProfileManager and specialist agents
  adapters/llm/               LangChain fake and OpenAI-compatible fallback models
  adapters/persistence/       SQLite profile, session and audit storage
  api/                        HTTP routes and request schemas
  prompts/                    English system prompts
tests/                        Agent, profile manager, LLM, orchestrator and API tests
frontend/                     React/TypeScript GUI and browser tests
```

## Setup

Python 3.11 or newer is required. The code is tested with Python 3.14.

```bash
python -m venv .venv
```

Windows:

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
```

Linux/macOS:

```bash
.venv/bin/python -m pip install -e ".[dev]"
```

## Configuration

Copy `.env.example` to `.env` and adjust as needed.

| Variable | Default | Meaning |
|---|---|---|
| `SKILLPATH_DATABASE_PATH` | `skillpath.db` | SQLite database file |
| `SKILLPATH_LLM_PROVIDER` | `fake` | `fake` or `openai-compatible` |
| `SKILLPATH_LLM_CHAIN` | Groq then OpenRouter entries | Ordered `provider:model` fallbacks |
| `SKILLPATH_LLM_MAX_CONCURRENCY` | `2` | Maximum simultaneous LLM calls |
| `SKILLPATH_LLM_TIMEOUT_SECONDS` | `60` | Per-provider request timeout |
| `SKILLPATH_LLM_BACKOFF_SECONDS` | `0.5` | Delay before trying the next provider |
| `GROQ_API_KEY` | empty | Groq API key |
| `OPENROUTER_API_KEY` | empty | OpenRouter API key |
| `GROQ_BASE_URL` | `https://api.groq.com/openai/v1` | Groq-compatible endpoint |
| `OPENROUTER_BASE_URL` | `https://openrouter.ai/api/v1` | OpenRouter endpoint |

Supported chain providers are `groq` and `openrouter`. Entries without an API key are
skipped. If every entry is skipped, application startup fails with a clear error.
Use `SKILLPATH_LLM_PROVIDER=fake` for offline development and tests.

## Run

```bash
uvicorn skillpath.main:app --reload
```

or:

```bash
python -m skillpath
```

or:

```bash
python -m skillpath.main
```

Interactive API documentation is available at `http://127.0.0.1:8000/docs`.

### Browser interface

The GUI is intended for a trusted local/demo environment with synthetic data:
there is no authentication or authorization. The fake LLM produces illustrative,
generic results. External LLM providers receive submitted context.

With the backend running, use Node.js 20.19+ or 22.12+ in a second terminal:

```powershell
cd frontend
npm ci
npm run dev
```

Open `http://127.0.0.1:5173`. Vite proxies `/api` to
`http://127.0.0.1:8000`; set `SKILLPATH_API_TARGET` before starting Vite to use a
different backend address. The GUI stores the session ID in browser storage for
resume; “Forget on this browser” does not delete server data. Enter a short career
summary under “About you”; structured profile fields remain available under
“Detailed profile (optional)”. List profile fields are additive; the current API
does not provide list item deletion.

Open-ended exploration offers at least six distinct directions when successful.
The fake provider supplies eight generic examples and does not interpret the summary
as a real career adviser would. Each new session asks for a support format again,
even when the same direction was used previously.

`npm run build` type-checks and builds the frontend into `frontend/dist`. For a
production-style deployment, serve the SPA with a same-origin `/api` reverse proxy
that strips the prefix and forwards to FastAPI. Do not expose it publicly without
adding authentication, authorization and data lifecycle controls.

## HTTP API

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/health` | Health and active LLM provider |
| `POST` | `/users` | Create a profile |
| `GET` | `/users/{userId}/profile` | Read a profile |
| `PUT` | `/users/{userId}/profile` | Update a profile with `expectedVersion` |
| `POST` | `/users/{userId}/sessions` | Create a workflow session |
| `GET` | `/sessions/{sessionId}` | Read session state and artifacts |
| `GET` | `/sessions/{sessionId}/reports` | Read the agent audit trail |
| `POST` | `/sessions/{sessionId}/messages` | Send a conversational turn |
| `POST` | `/sessions/{sessionId}/direction` | Confirm or change the direction |
| `POST` | `/sessions/{sessionId}/support-format` | Set the preferred support format |
| `POST` | `/analyses/interests` | Call `InterestAgent` directly |
| `POST` | `/analyses/competencies` | Call `CompetencyAgent` directly |
| `POST` | `/recommendations` | Call `RecommendationAgent` directly |

Direct analysis endpoints are stateless: they validate the supplied context and return
a report without writing to the profile. They are useful for testing and future
integrations.

Session turn responses include `conversationId`, the current `stage`, a turn `status`,
the assistant `reply`, pending questions, reports and (when available) the
recommendation. Error mapping:

| Status | Meaning |
|---|---|
| `404` | Unknown user or session |
| `409` | Profile version conflict or duplicate user |
| `422` | Invalid request body |
| `502` | LLM transport failure outside a handled agent report |

### Example flow

Create a profile:

```bash
curl -X POST http://127.0.0.1:8000/users \
  -H "Content-Type: application/json" \
  -d '{
    "userId": "user-1",
    "workExperience": {
      "industry": "IT",
      "roles": ["Java Developer"],
      "description": "Builds Spring Boot services."
    },
    "declaredSkills": [
      {"name": "Java", "level": "advanced"},
      {"name": "Spring Boot", "level": "advanced"},
      {"name": "SQL", "level": "intermediate"}
    ],
    "interests": ["concurrent systems", "artificial intelligence"],
    "motivations": ["deeper technical work"],
    "targetCompetencies": ["Kotlin coroutines", "structured concurrency"]
  }'
```

Create a session:

```bash
curl -X POST http://127.0.0.1:8000/users/user-1/sessions
```

Start a discovery flow:

```bash
curl -X POST http://127.0.0.1:8000/sessions/SESSION_ID/messages \
  -H "Content-Type: application/json" \
  -d '{"message": "I am not sure which direction fits me.", "goalKnown": false}'
```

The response includes `candidateDirections`, reports, `stage` and `pendingQuestions`.
Select a direction:

```bash
curl -X POST http://127.0.0.1:8000/sessions/SESSION_ID/direction \
  -H "Content-Type: application/json" \
  -d '{"direction": "Backend engineering"}'
```

Choose a support format:

```bash
curl -X POST http://127.0.0.1:8000/sessions/SESSION_ID/support-format \
  -H "Content-Type: application/json" \
  -d '{"supportFormat": "ROADMAP"}'
```

The final response has `stage: "COMPLETED"` and a `recommendation` containing the
ordered roadmap, rationale and unverified optional sources.

A user who already knows the target can complete the flow in one turn:

```bash
curl -X POST http://127.0.0.1:8000/sessions/SESSION_ID/messages \
  -H "Content-Type: application/json" \
  -d '{
    "message": "I already know my target.",
    "goalKnown": true,
    "targetDirection": "Backend engineering",
    "supportFormat": "STUDY_PLAN"
  }'
```

## LLM routing

`SKILLPATH_LLM_PROVIDER=openai-compatible` uses LangChain `ChatOpenAI` models built from
the ordered `SKILLPATH_LLM_CHAIN`. The first model is composed with
`with_fallbacks`, so timeouts, HTTP errors, malformed responses and empty completions
move the request to the next provider after the configured backoff. A global async
semaphore limits simultaneous provider calls to `SKILLPATH_LLM_MAX_CONCURRENCY`. When
all providers fail, the affected agent returns `status: "FAILED"` with a reason instead
of inventing content.

Every agent uses LangChain `ChatPromptTemplate` and `PydanticOutputParser`. The output is
validated against the expected model and one LangChain repair attempt is made before
reporting a failure.

## Tests

```bash
python -m pytest
ruff check src tests
ruff format --check src tests
```

For browser tests, install frontend dependencies as above, activate the Python
environment with the backend dependencies installed, then run:

```powershell
cd frontend
npx playwright install --only-shell chromium
npm run test:e2e
```

The browser suite starts its own Vite server and a test-only fake-LLM backend on
ports 15174 and 18373, using an in-memory SQLite database. It requires both ports
to be free and does not use external LLM credentials.
Alternatively, if Microsoft Edge is installed, set
`SKILLPATH_PLAYWRIGHT_CHANNEL=msedge` before `npm run test:e2e` to use it instead
of installing Playwright's Chromium.

The suite covers:

- agent success, invalid JSON repair and failure paths;
- fallback ordering, malformed responses and semaphore concurrency;
- discovery concurrency, known-target flow, clarification and profile updates;
- profile manager user-data/derived writes, merging and staleness rejection;
- optimistic concurrency and recommendation freshness;
- HTTP endpoints, direct worker calls and persistence across restarts.

For proposed career-persona journeys and model-quality evaluation, see
[CAREER_E2E_TEST_DESIGN.md](CAREER_E2E_TEST_DESIGN.md). The proposed browser
interface and its implementation phases are described in
[GUI_IMPLEMENTATION_PLAN.md](GUI_IMPLEMENTATION_PLAN.md).

## Current limitations

- Authentication and authorisation are not implemented.
- External course and material verification is not implemented. Sources returned by
  the recommendation agent are marked `verified: false`.
- Free-text intake uses one LLM extraction step and should be extended for richer
  profile correction flows.
- The fake provider is deterministic and intended for development, tests and demos.
- `report.md` is the original design source and remains in Polish; this implementation,
  its prompts, responses and documentation are English.
