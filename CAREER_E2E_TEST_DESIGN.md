# Career journey end-to-end test design

## Current coverage and gap

[`test_full_discovery_flow`](tests/test_api.py) exercises the HTTP API, SQLite and
the fake LLM: a Python/SQL developer interested in AI and data explores directions,
selects one and receives a roadmap. Other tests cover a known target, missing
information, direction changes, version conflicts and restart persistence. These are
in-process API integration tests, not browser end-to-end tests.

They do not compare distinct career personas or establish that suggestions actually
fit each person's skills and interests. The default fake LLM returns the same eight
illustrative discovery directions for every profile and does not interpret the career
summary as a real model would. It is useful for wiring tests, not quality evaluation.

The interest agent receives the career summary, interests and preferences, but not
the separate structured work experience or declared skills fields. The competency
agent receives the summary and those structured fields. Discovery displays the interest
agent's directions; there is no explicit
cross-agent ranking based on both reports. Therefore, a test requiring directions to
be demonstrably tailored to both X and Y is a **product acceptance goal**, not a
guarantee of today's implementation.

## Test levels

1. **Deterministic API journeys, required in CI:** use `TestClient`, the real app and
   an isolated SQLite database. Replace only the LLM with a persona-specific
   `FakeLLM(handler=...)`. Verify HTTP behavior, persisted state, agent inputs and
   predictable outputs. Scripted answers prove data flow, not model reasoning.
2. **Real-model quality evaluation, optional/manual:** run the same synthetic personas
   through a configured provider, record the model and run date, and score results
   using the rubric below. This is not a deterministic CI gate. Never use real user
   data or credentials in fixtures, recordings or reports; provider calls transmit
   the supplied synthetic context externally and may incur costs.
3. **Browser journeys:** the GUI has Playwright tests against the actual UI and
   backend with a deterministic fake LLM and an isolated in-memory SQLite database.
   These cover general workflow and recovery cases, not yet the full persona matrix
   below. They are browser-to-database E2E tests.

## Persona fixtures

All people below are synthetic. Suggested directions and gaps are examples for
scripted fixtures and reviewer reference, not mandatory real-model wording or proof
that a career is suitable. Every scripted report should include valid schema fields,
avoid unsupported claims and label inferred skills `INFERRED`, not `VERIFIED`.

| ID | Experience and declared skills | Interests and preferences | Example chosen direction | Example gaps |
|---|---|---|---|---|
| P1 | Java/Spring Boot backend developer; Java and SQL | AI, building reliable services; prefers project-based learning | ML platform engineering | model serving, ML deployment |
| P2 | Data analyst; SQL, dashboards, spreadsheet analysis | environmental data and automation | environmental data engineering | data pipelines, workflow orchestration |
| P3 | Technical writer; API documentation, interviewing developers | developer tools and teaching | developer education | instructional design, sample application development |
| P4 | Manufacturing quality engineer; process analysis and root-cause analysis | sustainability, improving processes | sustainability process analysis | emissions accounting, sustainability reporting |

Use the fields `workExperience`, `declaredSkills`, `interests`, `motivations`,
`preferredTasks`, `constraints` and `targetCompetencies` as applicable. Keep source
facts distinct from the example gaps; do not put gaps in declared skills. For P1 use
`ROADMAP`, P2 `STUDY_PLAN`, P3 `MATERIAL_LIST` and P4 `COURSE_RECOMMENDATION`.
The current API always represents outputs as a `roadmap` list, regardless of format;
do not assert that external courses or materials have been verified.

## API journey A: explore a new career

Run once for each persona, using a distinct user ID and database per case.

1. `POST /users` with the persona and save `profileVersion` from the 201 response.
   `POST /users/{userId}/sessions` and save `sessionId`.
2. `POST /sessions/{sessionId}/messages` with
   `{"message":"I want to explore new career options.","goalKnown":false}`.
   Assert HTTP 200, `stage=AWAITING_DIRECTION`, `status=COMPLETED`, nonempty
   at least six distinct `candidateDirections`, completed interest and competency reports, and no
   recommendation. `status=COMPLETED` here describes the step, not the whole journey.
3. Inspect recorded LLM requests: interest context contains the persona's interests,
   preferences and constraints; discovery competency context contains their work
   experience and declared skills with `includeGaps=false`. Assert each context has
   the correct user, session and profile version. Do not expect skills in the
   interest context.
4. Choose the fixture's proposed direction with `POST /sessions/{sessionId}/direction`
   and `{"direction":"...","expectedProfileVersion":<latest version>}`. Assert
   `stage=AWAITING_FORMAT` and the chosen direction. Use the version returned by this
   response in the next request.
5. `POST /sessions/{sessionId}/support-format` with
   `{"supportFormat":"...","expectedProfileVersion":<latest version>}`. Assert
   `stage=COMPLETED`, a completed recommendation, a nonempty ordered roadmap and
   the chosen direction and format. The recorded gap-analysis request must contain
   `includeGaps=true`, the selected direction and the persona's declared skills;
   the recommendation request must contain that direction, format and gap report.
6. `GET /users/{userId}/profile`, `GET /sessions/{sessionId}` and
   `GET /sessions/{sessionId}/reports`. Assert the confirmed direction and format
   persist, the session and profile contain the recommendation, its
   `profileVersion` equals the current profile version, and audit records include
   interest, competency and recommendation. Check the scripted results survive
   unchanged in the API responses; audit records can include multiple competency
   reports.

**Fixture behavior:** return at least six distinct persona-specific interest candidates, a discovery
competency report, a target-specific gap report and a recommendation referencing
the selected direction and scripted gaps. Branch the fake handler by action and
`includeGaps`, not by call order: discovery runs concurrently. Record requests and
parse their JSON context for assertions. Use a fresh fake per test. Patch
`skillpath.main.build_llm` before entering `TestClient` so lifespan wiring uses it.

## Additional journeys

| ID | Setup and action | Observable assertions |
|---|---|---|
| B: missing information | Create an empty profile; script both discovery agents as incomplete with specific missing fields. Explore, then submit supplied skills and interests through `PUT /users/{userId}/profile` using the current `expectedVersion`; send another message with `goalKnown=false`. | First response is `AWAITING_CLARIFICATION`/`INCOMPLETE` with questions and no recommendation. The second runs with updated inputs and reaches `AWAITING_DIRECTION`; no unstated skills are added. |
| C: known target | Use P1, send `goalKnown=true`, `targetDirection="ML platform engineering"` and `supportFormat="ROADMAP"` in one message. | A completed recommendation targets that direction; recorded calls contain competency and recommendation but no interest call. Profile and recommendation versions match. |
| D: profile changes | Complete P2. Fetch the profile, add a new declared skill using its `expectedVersion`, then send a new session message to resume. | Profile version increments; the next interaction reruns gap analysis and recommendation with the updated skill and returns a recommendation at the new version. A simple session GET alone does not trigger resynchronization. |
| E: stale write | Update a persona profile once, then submit another profile update using the old `expectedVersion`. | HTTP 409 reports expected and actual versions; a subsequent GET confirms the stale write did not change the profile. |
| F: provider failure and retry | Script a competency failure on the first attempt and valid reports on retry. Explore twice. | First turn returns HTTP 200 with `stage=FAILED`, `status=FAILED` and a reason; the retry proceeds after the scripted recovery. Do not treat HTTP 200 alone as success. |
| G: restart | Complete a persona journey, close the app and reopen it against the same temporary database. | Profile, session, recommendation and audit records are still available and consistent. |

For the browser suite, cover A for at least P1 and P3 and B, E and F: enter profile
data, explore, choose a direction, choose a format and inspect the persisted plan or
error. Also reload the page and resume the same session. Use accessible UI selectors,
not CSS layout selectors.

## Optional model-quality rubric

Evaluate each persona using real responses, separately from the scripted CI suite.
Capture the inputs, discovery reports, selected direction and final plan. A reviewer
scores each category 0 (missing or materially wrong), 1 (partial) or 2 (clear):

- **Interest fit:** explanations connect directions to stated interests/preferences.
- **Transfer and integration:** suggestions and plan use the person's actual skills
  and experience alongside interests. This may reveal the current integration gap.
- **Grounding:** no invented user credentials, experience or verification; inferred
  skills are distinguishable from declared ones.
- **Plan usefulness:** actions address relevant gaps, are ordered and reflect the
  selected direction and format.

For a proposed acceptance run, evaluate all four personas once per named
model/configuration. Pass only if every persona scores at least 6/8 and no category
scores 0. Record individual scores and concrete evidence; do not average away a
failed persona. This is a proposed threshold, not an existing benchmark. Use
different models or repeated runs only as separately reported evaluations, because
results are nondeterministic.

## Implementation order

1. Add persona fixtures and a request-recording fake handler to the existing test
   structure; implement A and C as parametrized API tests.
2. Add B and D-G using temporary databases and explicit assertions above.
3. Run `python -m pytest` and `ruff check src tests`; keep live-model checks opt-in.
4. Extend the existing browser suite with the persona-specific cases and keep its
   deterministic backend fixtures isolated from production data.
