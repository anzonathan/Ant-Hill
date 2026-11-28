# Research notes

Dated lab notes: what was tried, what was measured, what changed, and what is still open.
Each entry is written so it can be cited in the final-year report. Code references are
to [github.com/anzonathan/Ant-Hill](https://github.com/anzonathan/Ant-Hill).

| Date | Entry | Topic |
|---|---|---|
| 2026-11-28 | [LLM operator latency on CPU-only hardware](2026-11-28-llm-operator-latency.md) | Chat operator speed, small local models, tool-calling reliability, model selector |
| 2026-11-28 | [VLA plan for LeKiwi and MasterPi](2026-11-28-vla-plan.md) | How a vision-language-action policy would fit the stack, incl. navigation-only VLA |
| 2026-11-28 | [Keyboard control and MuJoCo sessions](2026-11-28-control-layer-and-mujoco-sessions.md) | Teleop in 2D and MuJoCo, MuJoCo from the web app, URDF registry and upload |
| 2026-11-28 | [Dynamic-obstacle RL benchmark and first baselines](2026-11-28-rl-benchmark-baselines.md) | Environment design, bugs found, baseline results for A\*, RRT\*, ACO, straight-line, random |

## Conventions

- File name: `YYYY-MM-DD-short-topic.md`.
- Record numbers with their source (log file, command) so they can be reproduced.
- Keep "Open issues" current; move solved ones to "Resolved" with the fix.
