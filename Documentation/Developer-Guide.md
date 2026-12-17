# Developer guide for Codex workflows

Start in the authoritative project checkout. Read its current instructions, confirm the branch and working tree, and choose the smallest skill that covers the requested outcome.

## Choose a skill

| Skill | Available in | Use it for |
| --- | --- | --- |
| `eng-architecture-review` | Personal Codex skills | A design or structural code review that needs evidence about SOLID, dependencies, failure boundaries, and extensibility. |
| `unity-asset-validation` | Personal Codex skills | Reviewing a Unity package, importer fit, or an identity-preserving import plan against an actual Unity consumer. |
| `rae-review-asset-handoff` | Rogue And Exile playable checkout | Deterministic review of a Studio `variants.json` handoff against Rogue facing, timing, and GUID/Sprite file-ID contracts. |
| `gas-export-published-clip` | Game Asset Studio production checkout | Offline export of an exact existing publication from an approved isolated store, or review of a supplied archive. |

The installed shared skills were sourced from `d4534f4` during ADI-08. Their canonical definitions are in [the shared inventory](../skills/README.md). Each project owns its skill, source contracts, and verification commands.

Open a fresh Codex context in the project after installing or updating a skill. Type `$` and select the skill where the client offers a picker, or include its exact name, such as `$eng-architecture-review`, in the request. Confirm its name and location in the skill catalog if several scopes are involved. Automatic selection works well when the task clearly matches a single skill. Choose explicitly for handoffs, cross-project reviews, or a specific review method.

Keep one owner for each step. For a Unity handoff, the shared Unity skill establishes the review target, permissions, and identity evidence. The Rogue skill runs the project-specific verifier and reports its results. The Studio skill owns the producer publication and ZIP. Use the existing project verifier once even when both review skills apply.

## Delegate when work separates cleanly

Ask Codex to delegate independent questions and specify which checkout, files, and evidence belong to each subagent. The lead owns authorization, integration, verification, and the final report. Give shared Unity serialization and each store a single writer. For a focused or tightly coupled task, one agent is usually enough.

To determine how many agents actually ran, check the session’s subagent activity and ask for the lead and child assignments in the completion report. A suggested agent count is a planning input. Actual usage comes from the spawned tasks and their returned evidence. [Orchestration guide](Orchestration.md)

## Install, update, or roll back

Install selected shared skills from a reviewed Git revision with `Manage-SharedSkill.ps1`. Verify the destination inventory and SHA-256, then confirm discovery in a fresh context. Watch for duplicate names across personal, project, plugin, and managed skills.

Retain the previously installed revision and back up its exact bytes before an update. Use that revision to roll back the managed copy, then install and verify the new revision. A first installation can be rolled back to absence by moving the verified skill out of discovery into a new backup path on the same volume. If a new installation fails after removal, restore from the saved backup and verify the prior version. [Skill operations and commands](Skill-Operations.md)

## Add another project or shared skill

Start with the new project's `AGENTS.md`, source-of-truth references, and a representative workflow. Reuse the installed engineering skill where it fits. Add a project skill only when a procedure depends on the project’s assets, commands, or contracts. Keep package schemas, fixtures, and technical rules in the repository that owns them.

Promote a procedure into a shared skill after it solves the same problem in more than one task or project. Choose a unique domain-prefixed name, state its applicability and output, and verify it against a representative case and a meaningful failure case. Review one explicit installation in scratch before distributing it. [Naming and maintenance](Skill-Operations.md#add-a-project-or-skill)

## Example prompts

| Task | Prompt |
| --- | --- |
| Architecture review | `Use $eng-architecture-review on the subsystem in this checkout. Trace a normal path and an interruption. Report trade-offs, evidence, and the smallest justified improvement.` |
| New Unity feature | `Plan a Unity feature using the project's existing scene and data contracts. Delegate read-only source discovery and test coverage checks, then propose file ownership and a validation plan.` |
| New gameplay skill | `Review the design for a new gameplay ability against existing definitions, supports, progression, and presentation. Keep this to design and identify approval gates for implementation.` |
| New enemy | `Plan an enemy using this project's encounter, animation, and reward conventions. Identify reusable assets, required facings, and an isolated visual acceptance step.` |
| Asset validation | `Use $unity-asset-validation and $rae-review-asset-handoff on this package and expected SHA-256. Check frames, import fit, and existing GUID/Sprite IDs without importing.` |
| Studio export | `Use $gas-export-published-clip with this explicit isolated store, publication ID, and new staging path. Return the exact pin and ZIP SHA-256.` |
| Cross-project development | `Review this Studio-to-Unity handoff. Give one agent the producer contract and another the consumer contract. Keep staging separate from production and report the next authorized gate.` |
| Regression investigation | `Compare this regression with the approved baseline. Give evidence for the failing path and existing coverage. Run only the authorized checks in isolation.` |

## Capabilities that need separate work

The handoff validates supported packages and observed Unity identity. A generic headless Unity importer, repeated import behavior, and automated visual acceptance remain open. Studio exports existing approved publications offline. Provider generation, effect composition, and new gameplay or content implementation require their own task and permissions.

ADI-08 adds workspace readiness. CF-01 through CF-07 remain on hold and require separate authorization.
