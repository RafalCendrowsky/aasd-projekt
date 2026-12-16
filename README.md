# SkillPath backend

Initial backend implementation of SkillPath, a multi-agent service that helps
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
| `OrchestratorAgent` | Dialogue, intake, workflow state, profile lifecycle and result integration | Text-only session turns |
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

Profiles are created without user data. Profile details, development directions and
support formats are extracted from users' conversational messages; the public API does
not provide profile mutation or structured choice endpoints. A recommendation is only
accepted when its `profileVersion` equals the current profile version.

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

## HTTP API

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/health` | Health and active LLM provider |
| `POST` | `/users` | Create an empty profile; accepts only optional `userId` |
| `GET` | `/users/{userId}/profile` | Read a profile |
| `POST` | `/users/{userId}/sessions` | Create a workflow session |
| `GET` | `/users/{userId}/sessions` | List a user's sessions in creation order |
| `GET` | `/sessions/{sessionId}` | Read session state and artifacts |
| `DELETE` | `/sessions/{sessionId}` | Delete a session and its reports |
| `GET` | `/sessions/{sessionId}/reports` | Read the agent audit trail |
| `POST` | `/sessions/{sessionId}/message` | Send a text-only conversational turn |
| `POST` | `/analyses/interests` | Call `InterestAgent` directly |
| `POST` | `/analyses/competencies` | Call `CompetencyAgent` directly |
| `POST` | `/recommendations` | Call `RecommendationAgent` directly |

The session list returns current session states in creation order, or an empty array
when the user has no sessions. An unknown user returns `404`.

Direct analysis endpoints are stateless: they validate the supplied context and return
a report without writing to the profile. They are useful for testing and future
integrations.

Session turn responses include `conversationId`, the current `stage`, a turn `status`,
the assistant `reply`, pending questions, reports and (when available) the
recommendation. The configured AI interprets each message with recent conversation
context and generates the reply from the resulting workflow state. If reply generation
fails, a deterministic fallback is returned; the offline fake provider is deterministic.
Error mapping:

| Status | Meaning |
|---|---|
| `404` | Unknown user or session |
| `409` | Profile version conflict or duplicate user |
| `422` | Invalid request body |
| `502` | LLM transport failure outside a handled agent report |

### Example flow

Create an empty profile:

```bash
curl -X POST http://127.0.0.1:8000/users \
  -H "Content-Type: application/json" \
  -d '{"userId": "user-1"}'
```

Create a session (the body is optional):

```bash
curl -X POST http://127.0.0.1:8000/users/user-1/sessions
```

You can optionally send `{"goalKnown": true}` if you know your direction or
`{"goalKnown": false}` if you want to explore, even if a saved direction exists.

Start a discovery flow:

```bash
curl -X POST http://127.0.0.1:8000/sessions/SESSION_ID/message \
  -H "Content-Type: application/json" \
  -d '{"message": "I am an experienced Java developer interested in concurrent systems, but I am not sure which direction fits me."}'
```

Once a direction is selected, the assistant may ask a brief question about what you
can do independently at your stated level, but only for a skill needed in that role.
This is a conversational clarification, not a quiz or verification. Answer briefly
or say "skip"; an unclear answer gets at most one follow-up. Skills irrelevant to the
current role remain in the profile and can be considered for a later direction.
The response includes `candidateDirections`, reports, `stage` and `pendingQuestions`.
Select a direction through another natural-language reply:

```bash
curl -X POST http://127.0.0.1:8000/sessions/SESSION_ID/message \
  -H "Content-Type: application/json" \
  -d '{"message": "I choose Backend engineering."}'
```

After the direction is confirmed, the assistant asks how you prefer to learn and can
ask a follow-up if the preference is unclear. For example, practical project-based
learning can lead to a milestone-oriented roadmap, while a preference for reading at
your own pace can lead to a curated material list; clients do not need to send internal
format enum values. You can skip this choice; after repeated unclear answers the
assistant also uses a roadmap as a stated, changeable default. The final response has
`stage: "COMPLETED"` and a
`recommendation` containing the ordered roadmap, rationale and unverified optional
sources.

A user who already knows the target can give their goal and preference in one message:

```bash
curl -X POST http://127.0.0.1:8000/sessions/SESSION_ID/message \
  -H "Content-Type: application/json" \
  -d '{"message": "I have advanced Java skills and want to become a Backend engineer. Please create a study plan."}'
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

The suite covers:

- agent success, invalid JSON repair and failure paths;
- fallback ordering, malformed responses and semaphore concurrency;
- discovery concurrency, known-target flow, clarification and profile updates;
- profile manager user-data/derived writes, merging and staleness rejection;
- optimistic concurrency and recommendation freshness;
- HTTP endpoints, direct worker calls and persistence across restarts.

## Current limitations

- Authentication and authorisation are not implemented.
- External course and material verification is not implemented. Sources returned by
  the recommendation agent are marked `verified: false`.
- Free-text intake uses one LLM extraction step and should be extended for richer
  profile correction flows.
- The fake provider is deterministic and intended for development, tests and demos.
- `report.md` is the original design source and remains in Polish; this implementation,
  its prompts, responses and documentation are English.
