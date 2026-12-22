# Verification — 2026-10-14

- Python suite: **19 passed**. Includes a real Strands SDK loop with deterministic
  provider fixtures, filesystem checkpoint resume, cooperative Stop, session CRUD/drafts,
  local request boundary checks, model availability fallback and stdio MCP invocation.
- Frontend: TypeScript check and Vite production build passed; npm install audit reported
  no known vulnerabilities at installation time.
- Browser: desktop layout (1280 × 850), narrow layout, Settings JSON examples and
  transport connection tests inspected. No browser console errors observed.
- Bedrock: discovery in `us-east-1` returned 116 catalog models/inference profiles.
  Availability is checked separately. Claude Sonnet 5 completed real streaming chat
  and invoked the bundled `demo_echo` MCP tool.
- MCP: real tool discovery and `echo` calls succeeded over **stdio** and
  **Streamable HTTP** against the bundled harmless demo. Connection tests surfaced
  tools in the Settings UI. The HTTP example remains saved but disabled; its separate
  demo process was stopped after testing. Stdio demo remains enabled.
- Resume: supplied synthetic incident reference `TEST-741`, shut down/restarted the
  backend, reloaded the UI and asked for the earlier reference. The real model returned
  `TEST-741`, confirming agent history persisted independently of the browser.
- Sonnet 5.5: first invocation returned `AccessDeniedException` referencing missing
  Marketplace subscription permissions. Availability queries later reported ready,
  showing that a positive availability result does not guarantee a successful call.
  Local saved selection is the verified Sonnet 5 profile. No IAM or Marketplace
  configuration was changed.

All test prompts and tool output were synthetic. These checks do not establish
production security, document fidelity or compatibility with arbitrary MCP servers.

## 2026-10-16 completed cloud integration

- `python -m pytest -q`: **32 passed**. Covers real Strands SDK local loop fixtures,
  managed handoff/resume and replay rejection, browser identity binding, signed URL
  non-persistence, naming, MCP bridge readiness, preserved CDP connection during control,
  and cleanup routed through the Harness ARN. Automated AWS streams use deterministic fixtures.
- TypeScript and Vite production build pass. Deferred DCV vendor bundle is approximately 2 MB;
  the main UI bundle is approximately 254 KB. `npm audit` reported zero vulnerabilities.
- WordCraft: 16 tools discovered; synthetic DOCX created, saved, reopened and read.
  GridCraft: 21 tools discovered; synthetic XLSX created, saved, reopened and read,
  including `SUM(B2:B3)` evaluating to 5. Closed optional desktop bridges are disabled.
- Approved IAM deployment and scoped Runtime trust correction applied. Dedicated Harness
  `ClaimHarnessCloud` reached `READY` in `us-east-1`.
  The local app is configured to invoke it with Claude Sonnet 5.
- **Real managed test:** opened example.com, paused at `request_user_input`, displayed an
  agent-named input card and inline DCV video, enabled Take control, and resumed the same
  runtime `02d3a63b-fd82-4c46-8524-2bb51f594689` and browser session
  `01M53EM22SXHZJKPG7Y5NKJ4RF`. The resumed browser tool read `document.title` and reported
  **Example Domain**. No real credentials were entered; credential entry itself was not tested.
- The first live test exposed a CDP disconnect when disabling the automation stream.
  Control now uses the managed loop's existing pause and UI input gating, preserving CDP.
  A regression test and the fresh successful managed resume verify the correction.
- All other configured native tools passed live synthetic checks in the same session:
  shell printed `HARNESS_SHELL_OK`; file_operations created and read back
  `/tmp/claim-harness-smoke.txt` containing `HARNESS_FILE_OK`; code_interpreter returned 5 for 2+3.
- Both inline viewer and right panel opening/closing were exercised. The final verification
  session was ended after testing; its conversation is retained. The earlier test session's
  browser resource was also deleted, verified by AWS ResourceNotFoundException.
- Cloud termination uses `StopRuntimeSession` with the Harness ARN, as required for managed
  runtimes. Direct underlying Runtime termination was rejected by AWS and corrected.

All live prompts used synthetic data. This POC does not establish production security,
credential isolation enforcement, document fidelity, or arbitrary MCP compatibility.

## 2026-10-17 browser recovery and Markdown

- Regression reproduced: after a native `max_iterations_exceeded` stream, POST browser-control returned
  409 with “Wait for the cloud agent to pause before taking control.” The same endpoint now succeeds.
  All four execution-limit stop reasons are tested as a preserved `paused` browser, rather than an error.
- Regression reproduced: control waited for an older HTTP stream to close after AWS had already confirmed
  runtime termination. A blocking-stream fixture now verifies control returns while that stream is still open.
- Backend suite: **39 passed**, including normal handoff/resume, stale identity rejection, uncertain-runtime
  stop before error takeover, preserved browser on forced takeover, and original local agent/MCP behavior.
- Frontend TypeScript and Vite production build pass. `npm test` checks headings, tables, lists and code,
  plus raw HTML/script, unsafe-link, and tracking-image handling. Production `npm audit`: zero vulnerabilities.
- Real cloud/browser test used synthetic DOM content on example.com. Agent created a Test code input and
  returned the specific phrase **Enter test code TEST42 in the Test code field**. Reloading the app retained
  the pending handoff and exact cloud/browser identity. CUA typed TEST42 through the remote DCV keyboard.
  Continuing the same managed runtime returned the observed value TEST42 in a rendered Markdown table.
- Zoom testing exposed DCV focus scrolling the actual-size viewport to its origin. The viewer now preserves
  the scroll position when its hidden input receives focus; the live typing check retained scrollTop 367.
- Tested expanded window, actual-size scrolling, restored viewer, right panel and manual reconnect. Zoom
  and expansion retain the viewer connection rather than requesting remote resolution changes.
- Real forced-takeover test opened example.com and ran a bounded sleep command. **Stop agent & take control**
  stopped runtime `1f76f0f3-6213-4b82-8bac-83e4d858e03b` while preserving browser
  `01M547BF3EHWA1Q95C3Y4E6E52`; UI showed **You have control** before the old stream closed.
  Manual Reconnect remained available. Synthetic resources were ended after testing.
- This verifies recovery with a controlled active tool call. It does not establish reliable completion of
  arbitrary Amazon flows or browser automation inside Chrome's PDF viewer. No Amazon cart was modified,
  no insurance form was submitted, and no real credentials or personal data were entered.

## PDF artifact delivery — 2026-10-19

- Reproduced the strict-parser failure with the original blank public DWC001 PDF; compatibility mode
  reads all 99 AcroForm fields. The source fixture locks down that regression.
- Real managed Harness run called `browser` and the new `fill_pdf_form` inline tool, inspected fields,
  filled the latest two-field request, and returned an actual conversation download. The handler ran
  locally in the app. No browser typing or cloud-filesystem export was claimed.
- Independently fetched the download through HTTP: 3 pages, 99 interactive fields, exact requested
  Name/Address values, and all other 97 blank. Rendered page 1 and visually verified readable text.
- No sensitive fields, signatures or submissions. Customer test values and generated PDFs stay in
  ignored `.data/`, not Git. The public test fixture is blank.
- Backend: 43 pytest tests passed. Frontend Markdown/link safety check passed. No frontend changes.

## MCP context overflow — 2026-10-19

- Actual enabled catalog: 84 MCP tools / 5,116,669 schema characters. ClaimCenter accounted for
  5,078,032 characters across 25 tools; the failed conversation itself had only a few KB of text.
- Reproduced the catalog-budget assertion failure before the fix. Bounded model-facing definitions
  now total 60,080 characters including the schema inspector; every MCP tool name is retained.
- Large schemas stay outside the prompt and are inspected via bounded JSON-pointer pages.
  Wrapped calls decode the JSON arguments and forward the original name/input/cancellation state
  to the original MCP adapter. Tests cover paging, references, exact forwarding and invalid JSON.
- Repeated the tool-recognition question in the original failing conversation against Bedrock.
  It completed successfully and recognized the ClaimCenter tools. No business tools or customer
  record access were performed. Existing messages and MCP settings were preserved.
- Context-overflow errors now identify context size instead of suggesting a connection problem.
- Backend: 47 pytest tests passed. No frontend changes. Actual MCP schemas remain in ignored debug
  storage; the committed test fixture is synthetic.
