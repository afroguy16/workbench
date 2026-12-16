# Ovue Module Boundaries

Author: Seyi (Codex Agent) · Driver: Jonathan

## 1. Scope and baseline

This design covers Ovue only. The proposed modules are a migration plan. The running service, HTTP contract, routing rules and existing conversation creation remain unchanged by this document.

The [PR #76 head](https://github.com/afroguy16/workbench/commit/4c2e7b2746de8505e46da72d3c9f277d76cc5911) was compared with the [squash merge](https://github.com/afroguy16/workbench/commit/e428f2781b3880349037b85e25680cc2a8edf4b3). The `sidecars/ovue` tree is `32194e469ce5c115e315c3cc2c65c1fa993d1416` at both revisions. The comparison found no Ovue differences. The inventory uses the merged revision.

## 2. Current responsibilities

### 2.1 Entry points

The [startup script][server] loads configuration and calls `serve`. The [HTTP handler][http] owns the following routes. The inventory counts four explicit method and path combinations. Unknown paths and unsupported methods use the fallback behavior described in the table.

| Entry point | Owner and behavior | Access and early return |
| --- | --- | --- |
| `GET /health` | `http.do_GET` returns liveness | Public, no registry lookup |
| `GET /status/<conversation_id>` | `http._get_status` loads the registry and selects status handling | Shared secret required, invalid ID returns 400, invalid registry returns 503, inconsistent harness returns 409, Codex returns 501, unknown legacy status returns 404 |
| `POST /` | `http.do_POST` parses and dispatches a message | Shared secret required, invalid size or body returns 400, unavailable routing registry returns 503 |
| `POST /ovue` | Same handler and behavior as `POST /` | Same checks and early returns |
| Other GET and POST paths | Handler returns 404 | Unknown POST paths are rejected before authentication |
| Other HTTP methods | The standard HTTP handler returns 501 | No Ovue method handler is registered |

The [opt-in Codex check][e2e] is a test command, not a service entry point. It uses a temporary registry and HTTP server and can queue a real follow-up. It is not part of the default test suite.

### 2.2 Files and dependencies

The table records direct Ovue imports at the merged revision. Standard library imports are omitted from the dependency column. File links point to the immutable baseline.

| File | Responsibility | Direct Ovue dependencies |
| --- | --- | --- |
| [server.py][server] | Process entry and server startup | `config`, `http` |
| [__init__.py][init] | Package marker | None |
| [config.py][config] | Read environment settings and hold runtime configuration | None |
| [auth.py][auth] | Extract shared-secret headers and compare them | None |
| [http.py][http] | HTTP framing, authentication, registry loading, status handling and dispatch | `auth`, `config`, `conversations`, `dispatch`, `payload`, `registry` |
| [payload.py][payload] | Parse messages and caller metadata, render sender and audience labels | `registry`, `routing` |
| [routing.py][routing] | Parse selectors, intersect role and project filters, add named targets, deduplicate and exclude, format audience | `registry` |
| [registry.py][registry] | Read roster, roles and projects, resolve handles and identities, validate harnesses | `config` |
| [dispatch.py][dispatch] | Render one prompt, choose adapters, aggregate per-target results and preserve the existing new-conversation path | `agentapi`, `codex`, `config`, `conversations`, `payload`, `registry`, `routing` |
| [agentapi.py][agentapi] | Run the Antigravity command and translate its result into `Delivery` | None |
| [conversations.py][conversations] | Query Antigravity metadata, inspect legacy transcripts, report existence and status | `config` |
| [codex.py][codex] | Validate the session and workspace, speak app-server JSON, manage child processes and timeouts, queue and interpret acknowledgement | `agentapi` for `Delivery` |

The HTTP layer calls parsing and dispatch. Dispatch selects recipients through routing and the registry, then calls the appropriate adapter. The status path currently lives in HTTP and calls the registry and Antigravity conversation service directly. Codex status is explicitly unsupported.

## 3. Proposed ownership

### 3.1 Allowed dependencies

Dependencies point from the caller to the modules listed. Standard library imports are allowed subject to the I/O restrictions in section 4. A module may import only the listed Ovue modules. The table describes the proposed end state.

| Module | Owns | Allowed Ovue imports |
| --- | --- | --- |
| `server.py` | Startup composition | `config`, `http` |
| `config` | Runtime settings and environment loading | None |
| `auth` | Header extraction and secret comparison | None |
| `models` | Data-only message, caller, route, exclusions and delivery result types | None |
| `registry` | In-memory snapshot, handle lookup, identity and harness validation | None |
| `registry_store` | Read roster, roles and projects into a snapshot | `config`, `registry` |
| `routing` | Parse selectors and select targets using the snapshot | `models`, `registry` |
| `payload` | Validate request shape and resolve input handles | `models`, `registry`, `routing` |
| `labels` | Render sender, audience, exclusions and caller metadata | `models`, `registry`, `routing` |
| `dispatch` | Select targets and adapters, send the rendered prompt, aggregate results | `agentapi`, `codex`, `config`, `conversations`, `labels`, `models`, `registry`, `routing` |
| `status` | Choose status behavior by harness and return status results | `config`, `conversations`, `registry` |
| `agentapi` | Antigravity command invocation and result translation | `models` |
| `conversations` | Antigravity metadata, existence and transcript status | `config` |
| `codex` | Codex delivery coordination, session and workspace validation | `models`, `codex_protocol`, `codex_process`, `codex_queue` |
| `codex_protocol` | JSON line request and response framing, including unsupported interactive requests | None |
| `codex_process` | Owned child creation, termination and bounded waiting | None |
| `codex_queue` | Queue command construction and acknowledgement interpretation | `codex_process` |
| `http` | HTTP methods, authentication, request limits, response mapping | `auth`, `config`, `dispatch`, `payload`, `registry_store`, `status` |

The package marker has no imports. The graph must remain acyclic. The HTTP module owns transport responses and authentication gates. It does not choose a delivery adapter or read conversation transcripts. The dispatch and status modules do not access the filesystem or subprocesses directly.

### 3.2 Boundaries and exclusions

| Current file | Proposed destination | Boundary to preserve |
| --- | --- | --- |
| `server.py`, `__init__.py`, `config.py`, `auth.py` | Keep their names and roles | No routing or delivery in startup, configuration or authentication |
| `http.py` | Keep HTTP handling and move harness-specific status selection to `status` | No adapter invocation or transcript access in the HTTP layer |
| `payload.py` | Types in `models`, parsing in `payload`, rendering in `labels` | Parsing does not send messages. Rendering does not read storage or authenticate callers |
| `routing.py` | Keep selection and selector parsing, move display formatting to `labels` | No network, filesystem or subprocess access |
| `registry.py` | Snapshot and resolution in `registry`, file reads in `registry_store` | Resolution does not read files. Storage does not dispatch |
| `dispatch.py` | Keep orchestration and result aggregation | No protocol parsing, process lifecycle or HTTP response writes |
| `agentapi.py`, `conversations.py` | Keep separate, move `Delivery` to `models` | Command delivery stays separate from metadata and status reads |
| `codex.py` | Coordinator in `codex`, protocol in `codex_protocol`, processes in `codex_process`, queue command and acknowledgement in `codex_queue` | Protocol framing never starts processes. Process handling never selects recipients or interprets messages |
| HTTP status branch | `status` | Codex returns unsupported status and null fields without reading Antigravity transcripts |

## 4. Coupling and checks

### 4.1 Coupling to remove

The [Codex adapter][codex] imports `Delivery` from the Antigravity adapter and owns JSON framing, process groups, the in-flight map, workspace checks, queue output and timeouts. Separating protocol and process ownership makes the queue acknowledgement and cleanup paths independently testable. Keep exact session selection, workspace validation before queueing, per-session in-flight protection and uncertain outcomes without automatic retries.

The [registry][registry] reads files on each request while also resolving names, validating IDs and selecting harnesses. A pure snapshot lets routing and rendering use the same registry without disk access. Preserve the current distinction between an invalid roster and missing role or project data, and the legacy fallback for unregistered IDs. Duplicate session IDs must still fail rather than select an arbitrary agent.

The [payload][payload] and [routing][routing] modules both format audience information. Move presentation into `labels` while keeping the selection rules in `routing`. Keep the [authentication][auth] check, the two legacy adapter responsibilities and the [dispatch][dispatch] result aggregation separate.

### 4.2 Enforceable boundary checks

Add a `tests/test_boundaries.py` check in the first execution slice. Parse every package Python file with the standard library AST and compare direct imports with the allowlist in section 3.1. Resolve relative imports, including `from . import name`, and absolute `ovue` imports. Fail on unknown modules, unlisted edges and cycles. Add test fixtures proving that a forbidden edge and a cycle fail the check. Update the allowlist in the same reviewed change that introduces a module.

Add a capability check for imports of `subprocess`, filesystem and environment APIs. Restrict process creation to `agentapi` and `codex_process`, file reads to storage and legacy conversation modules, and environment reads to `config`. Permit `codex` to inspect workspace path metadata for validation without reading file contents. Permit the HTTP module to use the standard HTTP server and the legacy conversation module to use its existing network client. Reject dynamic imports in package code so the static graph remains useful. Review aliases and indirect calls manually when a static check cannot establish a capability. These checks guard architecture in CI and do not provide a runtime security sandbox.

Run the boundary test with the existing Ovue suite in the [Ovue workflow](../../.github/workflows/ovue-tests.yml). Record any temporary compatibility imports explicitly and remove them with the migration slice that owns them.

### 4.3 Regression plan

| Behavior | Baseline evidence and required regression |
| --- | --- |
| Authentication and framing | [Authentication tests](tests/test_auth.py) cover both header forms and missing or wrong secrets. Add handler tests for public health, protected status and both POST paths, invalid bodies and unknown paths. Preserve the order of early returns |
| Selection and exclusions | [Routing tests](tests/test_routing.py) and [audience tests](tests/test_audience.py) cover role and project intersection, named targets, sender removal, exclusions, deduplication and labels. Compare both adapters' prompts, including missing sender roles and no routing IDs in labels |
| Adapter selection | [Dispatch tests](tests/test_dispatch.py) cover legacy and Codex routing, unsupported harnesses, ambiguous sessions and failure without fallback. Preserve per-recipient results and partial-success HTTP behavior |
| Workspace and protocol | [Codex tests](tests/test_codex.py) cover exact session and workspace checks, unavailable status, missing executable, duplicate in-flight work, queue warnings and timeouts. Test protocol responses and owned-process cleanup independently after extraction |
| Delivery failures | Keep command failure and timeout tests for each adapter. Assert no automatic retry after uncertain queue acknowledgement and no cross-harness fallback |
| Status | [Status tests](tests/test_status.py) cover unsupported Codex status with null fields, legacy status and invalid or missing registry. Assert that Codex never reads legacy transcripts |
| Optional live verification | The [bounded Codex check][e2e] requires an explicitly designated disposable thread and may consume usage. Run only with authorization in a suitable environment. Live Antigravity delivery remains a separate environment-dependent check |

## 5. Migration sequence

Each row identifies a proposed execution ticket and one independently reviewable pull request. Confirm the design with the owner before creating the tickets. No runtime data migration or change to the public API is planned.

| Order and proposed ticket | Scope and verification | Rollback |
| --- | --- | --- |
| 1. Ovue contract and boundary tests | Capture HTTP and failure cases from section 4.3. Add the import and capability checker in reporting mode for the current layout, then enforce the approved current edges. Run the full suite | Revert the test-only change |
| 2. Separate registry storage | Move file reads into `registry_store` and keep lookup and harness resolution in `registry`. Verify fresh reads, malformed files, duplicate IDs and legacy entries. Enforce the new edges | Revert this slice to restore the original loader |
| 3. Separate message types and labels | Move data types to `models` and rendering to `labels`. Preserve selector parsing, labels and exclusions. Compare prompt and routing results for both harnesses | Revert the extraction and its import updates together |
| 4. Separate Codex protocol and process handling | Extract protocol, owned process lifecycle and queue handling behind the existing adapter. Test timeouts, cleanup, duplicate delivery, workspace checks and uncertain acknowledgement with fake processes. Run the authorized live check only when available | Revert this slice to restore the original adapter |
| 5. Separate status orchestration | Move harness-specific status selection out of HTTP. Verify every status response and that Codex never invokes legacy status. Run the full suite and the boundary check | Revert this slice to restore the HTTP status branch |

Merge slices in order. Each pull request must preserve the baseline contract and update the allowed dependency graph with its code. A revert of an earlier slice after later slices have landed also requires reverting its dependents in reverse order. Stop the migration if a contract test changes unexpectedly and investigate before continuing.

## 6. Baseline verification

The default Ovue suite passed 55 tests at the merged revision using `python3 -m unittest discover -s tests -v` from `sidecars/ovue`. The tree comparison and direct-import inventory were checked locally. The spike did not run live delivery or implement the proposed guards. The existing suite does not establish live Antigravity delivery.

[server]: https://github.com/afroguy16/workbench/blob/e428f2781b3880349037b85e25680cc2a8edf4b3/sidecars/ovue/server.py
[init]: https://github.com/afroguy16/workbench/blob/e428f2781b3880349037b85e25680cc2a8edf4b3/sidecars/ovue/ovue/__init__.py
[config]: https://github.com/afroguy16/workbench/blob/e428f2781b3880349037b85e25680cc2a8edf4b3/sidecars/ovue/ovue/config.py
[auth]: https://github.com/afroguy16/workbench/blob/e428f2781b3880349037b85e25680cc2a8edf4b3/sidecars/ovue/ovue/auth.py
[http]: https://github.com/afroguy16/workbench/blob/e428f2781b3880349037b85e25680cc2a8edf4b3/sidecars/ovue/ovue/http.py
[payload]: https://github.com/afroguy16/workbench/blob/e428f2781b3880349037b85e25680cc2a8edf4b3/sidecars/ovue/ovue/payload.py
[routing]: https://github.com/afroguy16/workbench/blob/e428f2781b3880349037b85e25680cc2a8edf4b3/sidecars/ovue/ovue/routing.py
[registry]: https://github.com/afroguy16/workbench/blob/e428f2781b3880349037b85e25680cc2a8edf4b3/sidecars/ovue/ovue/registry.py
[dispatch]: https://github.com/afroguy16/workbench/blob/e428f2781b3880349037b85e25680cc2a8edf4b3/sidecars/ovue/ovue/dispatch.py
[agentapi]: https://github.com/afroguy16/workbench/blob/e428f2781b3880349037b85e25680cc2a8edf4b3/sidecars/ovue/ovue/agentapi.py
[conversations]: https://github.com/afroguy16/workbench/blob/e428f2781b3880349037b85e25680cc2a8edf4b3/sidecars/ovue/ovue/conversations.py
[codex]: https://github.com/afroguy16/workbench/blob/e428f2781b3880349037b85e25680cc2a8edf4b3/sidecars/ovue/ovue/codex.py
[e2e]: tests/e2e_codex.py
