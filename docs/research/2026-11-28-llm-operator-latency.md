# LLM operator latency on CPU-only hardware

**Dates:** 2026-11-27 to 2026-11-28
**Component:** web chat operator (`anthill/chat.py`, `anthill/server.py`, `anthill/session.py`, `web/src/components/ChatPanel.tsx`)
**Question:** Why does the LLM chat take minutes per command, and what can be done on the available hardware?

## 1. Setup

| Item | Value |
|---|---|
| Machine | Intel Core i7-7700HQ (4 cores / 8 threads, 2017), 16 GB RAM |
| OS | macOS 13.7.2 (Ventura) |
| Inference | Ollama, **CPU only** (`ollama ps` → `100% CPU`; Ollama has no GPU acceleration on Intel Macs) |
| Endpoint | OpenAI-compatible, `http://localhost:11434/v1` |
| Models tried | `ibm/granite4:3b` (2.1 GB), `qwen3:1.7b` (1.4 GB); also installed `gemma3:1b`, `gemma4:latest` (9.6 GB) |
| Command used for comparisons | "All ants should go to the center" (4 robots, 12 × 8 m world) |

Latency numbers below come from the JSONL call logs in `logs/llm/` (`latency_s`, `ttft_s`, `usage.tokens_*`).

## 2. Baseline: what was measured

`granite4:3b`, original chat flow (each chat turn = up to 3 LLM rounds: tool call, tool result, confirmation text):

| Log | Round | Prompt tokens | Output tokens | Time to first token | Total |
|---|---|---|---|---|---|
| `20261127-122603` | 1 | 1376 | 34 | 279 s | 279 s |
| | 2 | 1462 | 33 | 18 s | 19 s |
| | 3 (confirmation only) | 1548 | 115 | 8 s | 38 s |
| | 1 | 1579 | 34 | 307 s | 308 s |
| | 2 | 1665 | 33 | 65 s | 67 s |
| | 3 (confirmation only) | 1751 | 115 | 32 s | 177 s |
| `20261127-231812` | 1 | 803 | 68 | 114 s | 125 s |

Observations:
- Almost all the time is **prompt processing** (time to first token), not generation. ~1,500 prompt tokens should take well under 30 s on this CPU when idle.
- Round 3 only writes a sentence like "ant_1 is moving", yet cost 38–177 s.

## 3. Root causes

1. **Thermal throttling.** `pmset -g therm` reported `CPU_Speed_Limit = 26`: the CPU was running at ~26 % of rated speed.
2. **CPU contention.** Load average was **108** on 8 logical cores. A background Node gateway process was using ~170 % CPU on its own; browser helpers and widgets added more. Ollama competed with all of it.
3. **No GPU path.** Ollama only accelerates via Metal on Apple Silicon; on this Intel Mac it is CPU only.
4. **Too many LLM rounds per command.** The confirmation round added a full prompt re-read (~1,500+ tokens) to every successful command.
5. **Thinking tokens (Qwen3).** `qwen3:1.7b` is a reasoning model and by default writes long reasoning before answering (see §6).
6. **Model reloads.** Ollama unloaded the model after ~1 minute idle, so the next command also paid the load time.

Removing the background gateway process brought load from 108 to ~28 within a minute; a warm `granite4:3b` then answered a short prompt in 9.1 s including load (vs. minutes before).

## 4. Environment incident: Ollama auto-update broke the server

- Ollama auto-updated 0.21.2 → **0.40.18**, whose app bundle declares `LSMinimumSystemVersion = 14.0`. On macOS 13 the app no longer launches (`open -a Ollama` → "Unable to find application"), so the server it normally starts never came up. Symptom in the web UI: LLM status "Error"; `curl localhost:11434` → connection refused.
- The bundled CLI (`/Applications/Ollama.app/Contents/Resources/ollama`) still runs on macOS 13.
- **Fix:** a user LaunchAgent `~/Library/LaunchAgents/local.ollama.serve.plist` runs `ollama serve` at login with `KeepAlive` (auto-restart, verified by killing it: back in ~10 s) and `OLLAMA_KEEP_ALIVE=-1` (model stays loaded). Log: `~/.ollama/logs/serve.log`.
- Side effect of `OLLAMA_KEEP_ALIVE=-1`: every model selected stays in RAM until `ollama stop <model>`. With two models loaded (4.4 GB) the machine slowed further.

## 5. Changes to the code

### 5.1 One LLM round per successful command (`anthill/chat.py`)

- System prompt rewritten to be terse: think in one or two sentences, call the tools, **do not write a reply after tool calls**.
- When every tool call in a round succeeds, the turn ends immediately. Status lines are written by code from the simulator's own result, not by the LLM:
  ```
  Target: ant_0 → (2, 3)
  Working out path…
  ✓ ant_0 heading to (2.00, 3.00) as cmd_1: 4.2 m path, 14 waypoints
  Done: 1 command sent.
  ```
- If any call fails, the result goes back to the model for a retry (as before), shown as `✗ … (asking the model to retry)`.
- The old behaviour is kept behind `OperatorAgent(..., confirm_with_llm=True)` for comparison.
- Effect: removes the confirmation round (38–177 s per command in the baseline).

### 5.2 Model selector in the UI

- Backend: `OperatorAgent.list_models()` (provider `GET /v1/models`), `GET /api/llm-models`, `POST /api/llm-model` (switches the running chat; no restart).
- Frontend: Astryx `Selector` in the chat header replacing the model-name text; status dot kept; disabled while a reply streams; reverts on error. Works with any OpenAI-compatible provider, not just Ollama.
- Limitation: the list does not mark which models support tool calling (`gemma3:1b` appears but cannot move robots). The choice resets to `LLM_MODEL` on server restart.

### 5.3 Thinking turned off by default

Measured on the same Ollama (`qwen3:1.7b`, "What is 2+3?"):

| Request option | Reasoning chars | Output tokens |
|---|---|---|
| none | 1368 | 399 |
| `think: false` | 1368 | 399 (ignored by Ollama's OpenAI-compatible API) |
| `reasoning_effort: "none"` | 0 | **16** |

Operator calls with `qwen3:1.7b` before the change wrote 893–2,280 reasoning characters (326–778 output tokens) and took 55–120 s.

- `OperatorAgent(reasoning_effort="none")` is now the default; configurable with `LLM_REASONING_EFFORT` (`none` / `low` / `medium` / `high`, or `default` to send nothing).
- If a provider rejects the parameter (e.g. non-reasoning OpenAI models), it is dropped once and remembered. The value is recorded in the call log `params`.

### 5.4 Helping small models pick valid coordinates (`anthill/chat.py`, `anthill/session.py`)

**Issue observed** (log `20261128-002138`, `qwen3:1.7b`): for "All ants should go to the center" the model sent all four ants to **(0, 0)**, the bottom-left corner. All four were rejected ("inside or too close to an obstacle"), so nothing moved and the UI showed four red ✗.

Fixes:
- The snapshot sent to the model now includes `world.center` (e.g. `[6.0, 4.0]`) so the model copies numbers instead of computing them.
- Rejected targets now name the nearest free cell: `target (0.00, 0.00) is inside or too close to an obstacle; nearest free point is (0.38, 0.38)`. Same for out-of-bounds targets.
- Prompt states that (0, 0) is a corner and asks for ~0.6 m spacing when sending several robots to one place.

### 5.5 Spreading robots sent to the same point (`anthill/session.py`)

**Issue observed:** after 5.3–5.4 the model chose the right point, but sent all four ants to exactly (6, 4). It ignored the spacing instruction. The simulator accepted all four, so they would converge on one cell and jam.

Fix (deterministic, independent of the model): if a target is within `2 × footprint + 0.1 m` of another robot's active goal or of a parked robot, it is moved to the nearest free cell that respects that spacing. The result says so: `ant_1 heading to (2.12, 2.62) … (moved from (2.50, 3.00), which another robot already holds)`.

### 5.6 Correcting near-miss targets instead of rejecting them (`anthill/session.py`)

**Issue observed** (log `20261128-011017`, `qwen3:1.7b`, thinking off): "send ant2 and ant 1 to the left most corners" → both ants sent to exactly **(0, 0)**. Rejected (an exact corner is never reachable: the 0.17 m body overlaps the walls), so the UI showed ✗. On the retry the model only **described** the suggested point in text ("the nearest free point is (0.38, 0.38)") and made no tool call, so the turn ended with nothing moved. It also read "left most corners" as a single point.

Fixes:
- A target that is in a wall/obstacle or outside the world, but within **1.0 m** of a reachable cell, is moved to the nearest reachable cell and the result says so: `ant_1 heading to (0.38, 0.38) … ((0.00, 0.00) is inside or too close to an obstacle or wall, so using the nearest reachable point)`. Targets farther off (typos, wrong units) are still rejected with the nearest-free-point hint.
- The snapshot now includes `world.corners` (`bottom_left`, `bottom_right`, `top_left`, `top_right`); the prompt says "left corners" means bottom_left and top_left, and to call the tool again rather than describe the fix.

Same command after the fix (simulator only, 8 × 6 m test world): ant_1 → (0.38, 0.38), ant_0 → (0.38, 5.62).

Also seen in that log: two round-1 calls 2 s apart for the same message (85 s and 123 s). Two turns running at once share the CPU and roughly double each one's latency; likely a second browser tab or a resubmit.

### 5.7 Thinking display (`web/src/components/ChatPanel.tsx`)

Reasoning now renders in a fixed-height (160 px) box that scrolls internally and follows new text while streaming; scrolling up pauses following until the reader returns to the bottom. The chat no longer grows with every thought.

### 5.8 Robots that do not exist, and faked tool results (`anthill/chat.py`)

**Issue observed** (log `20261128-011738`, `qwen3:1.7b`, thinking off, 4 robots `ant_0`–`ant_3`): "ant 7 should move to ant 2" produced **no tool call**. Instead the model wrote, as plain reply text:

```
Calling move_robot for ant_7 to reach ant_2's position. …
Target: ant_7 → (7.96, 0.97)
Working out path…
✓ ant_7 heading to (7.96, 0.97) as cmd_1: 0.0 m
```

It copied the status-line format that §5.1 writes into the chat, which the browser sends back as chat history, and faked a success for a robot that does not exist. The UI showed a ✓ although nothing ran. This is a hallucinated tool result caused by the model imitating its own context.

Fixes (all deterministic, none rely on the model):
- **Pre-check the operator's message.** Robot mentions such as "ant 7" / "ant_7" that are not in the world are answered immediately, with no LLM call: `No such robot: ant_7. Robots in this world: ant_0, ant_1, ant_2, ant_3.` (logged as `unknown_robot`).
- **Check every tool call's robot.** A call naming a robot that is not in the snapshot is not executed and **not retried** (a retry invites the model to substitute some other robot): `✗ no such robot 'ant_7' (robots: …)`, then `Done: 0 commands sent, 1 skipped (no such robot).` Recorded as `unknown_robot: true` on the `tool_result`. `stop_robot` with `all` is still allowed.
- **Keep status lines out of history.** Code-written lines (`Target:`, `Working out path…`, `✓`, `✗`, `Done:`) are stripped from assistant turns before they are sent to the model, so there is nothing to imitate.
- **Flag described-but-not-called actions.** If a round ends with no tool call but the reply contains status-like text (`✓`, `heading to (`, `Working out path`), the UI shows a warning: "The model described a robot action but did not call a tool, so nothing moved." (logged as `fake_action`).

Research point: with a small model, any structured text the system writes into the conversation becomes a template the model may reproduce as fake output. System-generated status should either stay out of the model's context or be clearly separated from it.

## 6. Results

| Configuration | Model output (command: "All ants should go to the center" unless stated) | Time | Outcome |
|---|---|---|---|
| `granite4:3b`, original 3-round flow, throttled + loaded CPU | (similar commands, §2) | 2–5 min per round | moved |
| `qwen3:1.7b`, thinking on, one-round flow | 4 × `(0, 0)` | 86 s (+ retry 55 s+) | all rejected, nothing moved |
| `qwen3:1.7b`, thinking off (`reasoning_effort: "none"`), centre in snapshot | 4 × `(6, 4)` | **20 s** | correct point; spread by the simulator (§5.5) |
| `qwen3:1.7b`, thinking off, live app | "send ant2 and ant 1 to the left most corners" → 2 × `(0, 0)` | 85 s (+16 s retry, no tool call) | rejected, nothing moved; fixed by §5.6 |
| `qwen3:1.7b`, thinking off, live app | "ant 7 should move to ant 2" (no ant_7) → no tool call, fake `✓ ant_7 heading to …` text | 23 s | false success shown; fixed by §5.8 (now answered instantly, no LLM call) |

## 7. Tests

- Updated: `tests/test_chat_operator.py`, `tests/test_llm_log.py` for the one-round flow.
- Added: status-line output without a second round; model list/switch endpoints; provider unreachable; `reasoning_effort` default and fallback; same-target spreading; nearest-free-point hint.
- Full suite passes except two failures that pre-date this work (see Open issues).

## 8. Open issues

| Issue | Detail |
|---|---|
| MuJoCo ray API | `test_milestone6_mujoco` fails: installed MuJoCo's `mj_ray` needs an extra `geomid` output array (`anthill/backends/mujoco_backend.py:325`). Blocks MuJoCo lidar and the VLA work. |
| Isaac adapter test | `test_isaac_adapter::test_embodiment_to_isaac_articulation_cfg_and_action` fails; not investigated. |
| Lint in `mjcf.py` | `ruff` B904 (raise without `from`) at line 51 and UP015 at line 81. |
| Small-model accuracy | 1.7B models still make spatial mistakes; validation + retry + simulator-side spreading compensate but cost extra rounds on failure. |
| Tool support not shown | Model selector lists models that cannot call tools. |
| RAM with keep-alive | Each selected model stays loaded; unload unused ones with `ollama stop`. |
| Hardware ceiling | Comfortable local ceiling is ~3–4B parameters at Q4; 7–8B fits in RAM but takes ~1–2 min per turn. A hosted OpenAI-compatible endpoint (set `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY`) gives ~1 s responses. |

## 9. Ideas for the report

- **Latency vs. correctness trade-off:** compare `confirm_with_llm=True/False` and `reasoning_effort` none/low/high on a fixed command set using `anthill logs summary` (calls per turn, tokens, latency, schema failures, re-prompts).
- **Where to put robustness:** the move from prompt instructions (ignored by a 1.7B model) to simulator-side constraints (target spreading, nearest-free hints) is a design finding in its own right: small LLMs pick intent, deterministic code enforces geometry.
- **Local vs. hosted:** same prompts against a hosted model to separate model quality from hardware limits.
