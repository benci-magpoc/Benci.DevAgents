# Orchestrating development work

## Lead and delegation

The lead confirms the task and authorized baseline, chooses checkpoints, assigns ownership, integrates changes, and owns the final evidence. Keep coupled work with one owner. Delegate independent questions when a second context or parallel work is worth the time and model cost.

| Situation | Assignment |
| --- | --- |
| Evidence from separate repositories or subsystems | Use an explorer per bounded question. Return paths, findings, and uncertainties. |
| Implementation across independent areas | Assign each worker an explicit file set, interface, baseline, verification, and stop condition. Tell workers which generated artifacts and existing changes to preserve. |
| Unity scenes, prefabs, controllers, or ScriptableObjects | Assign a single writer per serialized asset and its linked `.meta` changes. Coordinate references and import paths before parallel work. |
| Review after integration | Give an independent reviewer the integrated diff, intended behavior, tests, and affected contracts. Keep review read-only unless fixes are separately assigned. |

## Integration and recovery

- Identify shared state first, including Unity serialization, Studio stores, fixtures, output paths, and provider authorization. A skill invocation or delegated assignment carries the original authority and limits.
- Use disposable worktrees or validation copies when they serve a clear isolation need. Identify which committed and working-tree changes constitute the baseline. An ordinary worktree from a commit omits local staged, unstaged, and untracked work.
- Keep one integration owner and name the owner of each test run. Unity tests may write import state, so use an approved isolated copy and avoid an editor's active project. Use isolated stores and fixture data for Studio checks.
- If a step fails, preserve the failing input, output, and any receipts. Diagnose the smallest failing boundary before retrying. Confirm state and authorization before repeating an external or mutating action. Report partial verification and unresolved results.
- Start with one lead for routine work. Add independent exploration, implementation, or review when each added agent has a distinct task. Use concise evidence summaries and references to control context and agent costs.

## Persistent roles

Use the built-in `default`, `explorer`, and `worker` roles. ADI-03 through ADI-06 exercised separate Studio and Unity responsibilities and an independent review. These assignments used built-in orchestration and focused skills. The shared inventory currently has no persistent custom roles.

Revisit a persistent specialist after a recurring assignment needs the same distinct constraints, tool limits, or output contract. Architecture, regression, Unity integration, gameplay balance, and asset pipeline checks can begin as evidence-driven assignments and skills. Use one unique role name and owner if a proven requirement later warrants a TOML definition.
