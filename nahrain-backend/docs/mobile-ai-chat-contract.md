# Mobile AI chat contract

This is the integration spec for the mobile **ExpertScreen** against the Nahrain AI orchestrator backend. It documents every field the client should expect and every field it may send. Anything not listed here is not part of the contract and may change.

The new endpoint is `POST /api/ai/chat`. It replaces the older `/api/expert/*` rule-based chat. Both are currently mounted; switch when ready.

---

## Endpoints

### `POST /api/ai/chat`

Send a user message, get a freeform conversational answer with structured side-channel metadata.

### `GET /api/ai/conversations`
List conversations (id, title, updated_at, turn_count).

### `GET /api/ai/conversations/{id}`
Get a conversation with all messages.

### `DELETE /api/ai/conversations/{id}`
Delete a conversation and its messages.

### `GET /api/ai/health`
Liveness + which models are configured. Public.

> The `/api/ai/registry` and `/api/ai/expert-knowledge/*` admin endpoints are protected by `X-Admin-Token` when `AI_REQUIRE_ADMIN_AUTH=true` is set on the backend. The mobile app should **not** call them as a normal user.

---

## Request

```json
POST /api/ai/chat
Content-Type: application/json

{
  "message": "What if Tigris inflow drops by 20%?",
  "conversation_id": "4060000f308441f1",
  "history": null,
  "persist": true,
  "debug": false
}
```

| Field | Type | Required | Default | Notes |
|---|---|---|---|---|
| `message` | string | yes | — | 1-4000 chars. The user's latest message. |
| `conversation_id` | string | no | null | If present, server loads DB history for this conversation and ignores `history`. If null and `persist=true`, server creates a new conversation. |
| `history` | array | no | null | Client-supplied context fallback. Each entry: `{"role": "user"\|"assistant", "content": string}`. Only used when `conversation_id` is null. |
| `persist` | bool | no | `true` | If false, no DB write. Use for "incognito" turns. |
| `debug` | bool | no | `false` | If true, response includes a `debug` block with classifier internals (see below). **Do not set this for end-user traffic.** |

---

## Response

```json
{
  "answer": "If the inflow to the Tigris River drops by 20%, …",
  "conversation_id": "4060000f308441f1",
  "model": "qwen/qwen-2.5-72b-instruct",
  "fallback_used": false,
  "latency_ms": 21240.5,
  "sources": [...],
  "meta": {...}
}
```

### Top-level fields the client MUST handle

| Field | Type | Description |
|---|---|---|
| `answer` | string | Freeform natural-language answer. Render this directly to the user. May be Arabic, Iraqi Arabic, or English depending on the question's language. Markdown formatting is sometimes present when the user asked for a report or table. |
| `conversation_id` | string | Echo this back on the next request to continue the conversation server-side. |
| `model` | string \| null | Which LLM produced the answer (e.g. `"qwen/qwen-2.5-72b-instruct"`). `null` when the backend has no API key configured. |
| `fallback_used` | bool | `true` if the main model failed and the fallback model produced the answer. |
| `latency_ms` | number | End-to-end orchestrator latency, including classifier + tools + answer. |
| `sources` | array | Compact list of which sources informed the answer. Safe to show in a "Show sources" panel. See structure below. |
| `meta` | object | Structured limitations + confidence. Useful for source-display UIs and dashboards. **Never render this prose-style to the end user.** See structure below. |

### `sources` — each element

```json
{
  "kind": "platform_data",
  "tool": "getGovernorateStatus",
  "args": { "governorate_name": "dhi_qar" },
  "summary": "Baseline status data for governorate 'dhi_qar'."
}
```

| Field | Type | Description |
|---|---|---|
| `kind` | string | One of: `platform_data`, `prediction`, `simulation`, `expert_knowledge`, `geography`, `weather`. |
| `tool` | string | The registered tool name. |
| `args` | object | The args the tool was called with. Useful for "open this in the simulation screen". |
| `summary` | string | One-sentence English summary suitable for chip text. |

The `sources` array is empty when the answer relied only on the LLM's general knowledge (e.g. "What is salinity?"). Only `status: "ok"` tool results appear here.

### `meta` — keys

| Key | Type | Description |
|---|---|---|
| `is_scenario` | bool | True if any hypothetical simulation tool ran. Show a "scenario, not current fact" badge when true. |
| `expert_knowledge_used` | bool | True if approved expert knowledge was retrieved and used. |
| `live_data_used` | bool | True if a live data source (e.g. WeatherAPI) was hit. |
| `classifier_confidence` | number | 0..1 from the intent classifier. |
| `classifier_source` | string | `"llm"` (preferred) or `"fallback"` (the rule-based classifier ran because the LLM failed/was unconfigured). |
| `model_confidences` | array | Per-ML-tool confidences, e.g. `[{"tool":"predictGovernorateRisk","confidence":0.999,"model":"XGBoost v1.0"}]`. |
| `data_quality_notes` | array of strings | Notes about how to interpret a number (e.g. "heuristic baseline, not a precise countdown"). |
| `limitations` | array of strings | Strings the UI may surface in a "Limitations" footer. |
| `unavailable_tools` | array | Tools that were requested but returned `unavailable`. The answer should already cover this naturally; this is for telemetry. |

### `debug` — only when `debug: true` was sent

```json
{
  "classification": { ... validated classifier output ... },
  "raw_classifier_output": { ... raw JSON from the LLM ... },
  "classification_warnings": ["Unknown tool 'foo'"],
  "unresolved_entities": { "rivers": ["dijla"] },
  "tool_calls": [{"tool":"X", "args":{...}, "status":"ok", "latency_ms":120}],
  "rejected_tools": [{"tool":"X", "args":{...}, "reason":"duplicate (canonical args match an earlier call)"}],
  "tool_results": [{"tool":"X", "args":{...}, "result":{...}}]
}
```

When `debug` is false (the production default), **none of these internal fields appear** anywhere in the response. The mobile client should never depend on them.

---

## Error responses

| Status | Body | When |
|---|---|---|
| `422` | FastAPI validation error JSON | The request didn't match the schema (e.g. message > 4000 chars). |
| `500` | `{"detail": {"error": "AI orchestrator failure", "details": "..."}}` | Unhandled internal error. The error message is safe to log but should not be shown to the end user. |

The chat endpoint never returns a partial answer. If anything goes wrong, the request fails outright — clients should retry with backoff. The orchestrator's own LLM failures are absorbed: if both main and fallback models fail, you'll still get a 200 with an `answer` that describes the degraded state.

---

## Examples

### Conceptual question (no tools needed)

Request:
```json
{ "message": "What is salinity?" }
```

Response sketch:
```json
{
  "answer": "Salinity is the concentration of dissolved salts in water…",
  "conversation_id": "abc123",
  "model": "qwen/qwen-2.5-72b-instruct",
  "fallback_used": false,
  "latency_ms": 15561,
  "sources": [],
  "meta": {
    "is_scenario": false,
    "expert_knowledge_used": false,
    "live_data_used": false,
    "classifier_confidence": 1.0,
    "classifier_source": "llm",
    "model_confidences": [],
    "data_quality_notes": [],
    "limitations": [],
    "unavailable_tools": []
  }
}
```

### Scenario (hypothetical simulation)

Request:
```json
{ "message": "What if Tigris inflow drops by 20%?", "conversation_id": "abc123" }
```

Response sketch (truncated):
```json
{
  "answer": "If the inflow to the Tigris River drops by 20%, …",
  "conversation_id": "abc123",
  "model": "qwen/qwen-2.5-72b-instruct",
  "sources": [
    { "kind": "simulation", "tool": "runInflowReductionScenario", "args": {"river":"tigris","reduction_percent":20}, "summary": "Hypothetical scenario: inflow_reduction (runInflowReductionScenario)." },
    { "kind": "geography",  "tool": "getGeographyContext",        "args": {"river":"tigris"}, "summary": "Geography reference: flow order of tigris" }
  ],
  "meta": {
    "is_scenario": true,
    "limitations": ["runInflowReductionScenario: hypothetical scenario, not a current fact."]
  }
}
```

Hint: when `meta.is_scenario` is true, the UI should add a small "scenario" badge above the answer.

### Risk prediction

Request:
```json
{ "message": "How many days until Dhi Qar reaches danger?" }
```

`meta.model_confidences` will be populated:
```json
[{"tool":"predictGovernorateRisk","confidence":0.999,"model":"XGBoost v1.0"}]
```
`meta.data_quality_notes` will include the "heuristic baseline, not a precise countdown" caveat. Surface that as a footnote.

### Expert capture

Request:
```json
{ "message": "When Tigris flow drops, Wasit and Diyala should be monitored early." }
```

`sources` will include a `savePendingExpertKnowledge` entry. `meta.limitations` will include "Expert knowledge capture is pending review; not yet trusted." Acknowledge the capture in the UI; do **not** present it as accepted truth.

---

## Caveats and best practices

- **Latency is high** (~10-70s depending on the question complexity and OpenRouter load). Show a clear "thinking" state. Streaming is on the Phase 5 backlog.
- **The answer may be Arabic or Iraqi Arabic** when the user wrote in those. Use the `dir="rtl"` text direction when the first character is in the Arabic Unicode range.
- **Don't try to parse the `answer` string for structured data.** Use `sources` and `meta` instead.
- **Don't expose `meta.limitations` as prose** by default. Render it in a collapsible "Limitations" section, or as a small footer.
- The contract is stable across debug states for `answer`, `conversation_id`, `model`, `fallback_used`, `latency_ms`, `sources`, and `meta`. The `debug` field is the only field whose presence depends on the request.
- The mobile screen state should persist `conversation_id` per chat thread; rotate it when starting a fresh conversation.

---

## Backend env vars relevant to mobile behavior

| Env var | Effect on responses |
|---|---|
| `OPENROUTER_MAIN_MODEL` | Shown in `response.model`. |
| `OPENROUTER_FALLBACK_MODEL` | Shown in `response.model` when `fallback_used: true`. |
| `OPENROUTER_API_KEY` | When unset, `answer` is a stub explaining the unconfigured state. |
| `AI_MAX_TOOL_CALLS_PER_REQUEST` (default 8) | Hard cap on tool calls per request. Excess rejections appear in `debug.rejected_tools` if debug is on. |
| `AI_MAX_SIMULATION_CALLS_PER_REQUEST` (default 2) | Cap on simulation tool calls per request. |
| `AI_MAX_ML_CALLS_PER_REQUEST` (default 4) | Cap on ML tool calls per request. |
| `AI_REQUIRE_ADMIN_AUTH` (default false) | When true, `/api/ai/registry` and all expert-knowledge admin endpoints require `X-Admin-Token`. Has no effect on `/api/ai/chat`. |

---

## Migration path from `/api/expert/*`

The legacy rule-based chat is still mounted. To switch the mobile `ExpertScreen`:

1. Change the endpoint from `POST /api/expert/ask` to `POST /api/ai/chat`.
2. Rename the request body fields: `session_id` → `conversation_id`, `message` stays.
3. The response shape is different — `answer` and `conversation_id` replace `response.answer` / `session_id`. Adapt the renderer.
4. Keep the existing thumbs-up / correction UI pointed at `/api/expert/feedback/*` for now (those endpoints are not part of the new orchestrator yet).
5. Persist `conversation_id` in `ChatHistoryScreen` and pass it back on every turn in the same thread.
