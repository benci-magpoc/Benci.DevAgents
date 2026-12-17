# ADI-08 — Shared skill activation and operational validation

## Activation and integrity

Both approved skills are installed and enabled in the actual personal Codex profile. Installed files were copied from the accepted clean `Benci.DevAgents` revision `d4534f46b51b047a253168f6d7385764e8220a8a` using `Manage-SharedSkill.ps1 -Action Install`, then verified with its `Verify` action and independent SHA-256 comparisons.

| Installed file | Files | Bytes | Source and installed SHA-256 |
| --- | ---: | ---: | --- |
| [eng-architecture-review/SKILL.md](C:/Users/Benci/.agents/skills/eng-architecture-review/SKILL.md) | 1 | 2002 | `E23A83A17814BBAD90FE54AFD0FA1F96A8F7F79BD35F01B0E1E58F450891562B` |
| [unity-asset-validation/SKILL.md](C:/Users/Benci/.agents/skills/unity-asset-validation/SKILL.md) | 1 | 1823 | `CDD3E6157846E4D5E49865C8D999936810D9DD7B47F376C1547BC3B2C2EA2FA9` |

The actual Codex home was `C:/Users/Benci/.codex`. The standalone personal root `C:/Users/Benci/.agents/skills` was empty before installation and contains exactly these two packages afterward. Both prior states were absence, so there were no older user bytes to back up. The rollback procedure moves each verified directory to a new path outside all skill roots, on the same volume, using the source revision that supplied it. Live rollback was not needed. [Skill operations](../Skill-Operations.md#back-up-and-roll-back)

The installed global `AGENTS.md` remained byte-identical at SHA-256 `405A8B8E97ED7DDB6F7FA923E2335A65442A2B49740C1DE2AFF49F14C5AD4318`. The global Codex configuration hash also matched the preflight. No global override, personal custom-agent directory, or user skill overrides surfaced. The reviewed roots were regular directories. No local admin skill root or user requirements file surfaced in the inspected standard locations. The existing bundled and plugin locations were left in place.

## Discovery and instructions

Fresh local `skills/list` requests were made using the actual personal configuration before and after installation. The prior catalog contained six system entries and eight user-scope plugin skills, with no standalone personal skills and no collision on either approved name. The bundled `match-settings-to-the-task` definition was present on disk and did not appear in this particular catalog. The other on-disk system definitions visible in the catalog were `create-statusline`, `imagegen`, `openai-docs`, `review-agent`, `skill-creator`, and `skill-installer`. Existing local plugin skills covered Computer Use, Word documents, PDF, presentations, Excel live control, spreadsheets, templates, and visualization.

| Fresh context | Shared skills | Project-specific skill |
| --- | --- | --- |
| `C:/workspace/Benci.DevAgents` | Both enabled with `user` scope from the personal root | None |
| `C:/workspace/RogueAndExile-Map01-Playable` | Both enabled with `user` scope from the personal root | `rae-review-asset-handoff`, enabled with `repo` scope |
| `C:/Users/Benci/.codex/worktrees/ui-flow-refresh/GameAssetStudio` | Both enabled with `user` scope from the personal root | `gas-export-published-clip`, enabled with `repo` scope |

All three reported zero duplicate names and zero catalog errors. Two pre-existing plugin interface warnings were reproduced in each fresh context before and after installation. They relate to small and large icon paths with `..` that must resolve under the plugin `assets/` directory. No plugin files or settings were edited.

Local prompt previews confirmed that global guidance precedes project guidance in both applications. The shared maintenance repo preview contained the guidance twice because its canonical source `AGENTS.md` also serves as that repository’s root instructions. This short duplication is confined to the shared repo. Raw prompt contents were kept out of the output.

## Operational exercise

| Evidence | Result |
| --- | --- |
| File installation | Both approved packages copied and verified by exact file SHA-256. |
| Discovery | Both shared skills and the applicable project skill appeared in fresh catalogs against the actual profile. |
| Explicit selection | The lead and subagents selected the named installed files directly, read their full procedure, and applied it during the existing session. |
| Agent execution | Two subagents performed architecture reviews. The lead applied the shared Unity procedure and invoked the Rogue validator locally. |
| Workflow completion | Both read-only architecture reviews returned evidence and proposed tests. The Rogue validator exited 0 and matched the accepted checksum and all scoped serialized Sprite references. |

The fresh catalog and prompt checks started no model turn. Interactive `$` picker routing and automatic skill selection were not exercised end to end. The Studio project skill was checked for discovery. No new Studio export or provider work was part of ADI-08.

### Rogue And Exile architecture

Scope was the Map 01 miniboss reward flow on the playable working tree at `a48d4df`. The normal trace followed encounter defeat notification, once-per-run tracking, treasure creation, Sanctuary unlock, chest handoff to the UI, and reset on a new run. Both encounters follow the same idempotent notification contract. Existing integration test source covers defeat order, repeat defeat, reset, and XP/reward separation. [Progression flow](C:/workspace/RogueAndExile-Map01-Playable/Assets/Scripts/Core/Map01MinibossProgression.cs:95) · [Integration coverage](C:/workspace/RogueAndExile-Map01-Playable/Assets/Tests/PlayMode/Map01RunIntegrationTests.cs:925)

- **First decision to resolve.** The chest retires when the UI accepts the request. The UI can accept and then consume all queued choices when no eligible options or usable cards remain. Confirm the intended exhausted-catalog rule and add a focused scenario before changing the result contract. This is a source-traced path. [Chest](C:/workspace/RogueAndExile-Map01-Playable/Assets/Scripts/Pickups/MinibossRewardChest.cs:28) · [UI admission](C:/workspace/RogueAndExile-Map01-Playable/Assets/Scripts/UI/UIManager.cs:140) · [Empty offers](C:/workspace/RogueAndExile-Map01-Playable/Assets/Scripts/UI/UIManager.cs:177)
- **SOLID implications.** Defeat policy also builds ward presentation, formats status, and calls concrete UI. Keep existing composition and consider a small presentation boundary if a real change creates a separate reason to modify it. The fixed two-miniboss design matches the current requirement. A third miniboss would be a useful test of whether identifiers and gate conditions need to become authored data. Current encounter senders meet the same behavioral contract and no relevant inheritance seam warrants a substitution test. The chest uses one collection operation and gate consumers need narrow read access, so there is no evidence for a broad abstraction. [Progression ownership](C:/workspace/RogueAndExile-Map01-Playable/Assets/Scripts/Core/Map01MinibossProgression.cs:26)

### Game Asset Studio architecture

Scope was offline publication export on the authoritative working tree at `d761c14`. The normal trace resolved the exact asset/source/publication, verified the precise approved draft revisions or imported clip data, then staged and moved the package without overwriting an existing ZIP. Desktop and CLI reuse the package writer. [CLI dispatcher](C:/Users/Benci/.codex/worktrees/ui-flow-refresh/GameAssetStudio/Agent/Program.cs:190) · [Publication assembly](C:/Users/Benci/.codex/worktrees/ui-flow-refresh/GameAssetStudio/Library/AnimationPublication.cs:23) · [Package writer](C:/Users/Benci/.codex/worktrees/ui-flow-refresh/GameAssetStudio/Export/SpriteSheetExporter.cs:296)

- **First decision to resolve.** `finish` can move the ZIP before saving its receipt. An interruption in that interval leaves valid bytes at a destination the same-path retry refuses to adopt. The existing recovery is the same decisions with a new path. If stronger recovery is needed, add an isolated interruption-after-move regression that checks original bytes and a single publication. Existing coverage interrupts after publication at an earlier point. [Finish](C:/Users/Benci/.codex/worktrees/ui-flow-refresh/GameAssetStudio/Agent/SavedAnimation.cs:151) · [Receipt validation](C:/Users/Benci/.codex/worktrees/ui-flow-refresh/GameAssetStudio/Agent/ReviewReceiptStore.cs:49) · [Coverage](C:/Users/Benci/.codex/worktrees/ui-flow-refresh/GameAssetStudio/Tests/AgentWorkflowTests.cs:560)
- **Package boundary.** The standalone CLI export omits effect links supplied by the desktop published-variant workflow. Existing parity checks skip `variants.json`, so they cover sheet payload parity. Use the appropriate effect workflow when composition metadata is needed. [Standalone export](C:/Users/Benci/.codex/worktrees/ui-flow-refresh/GameAssetStudio/Agent/SavedAnimation.cs:159) · [Desktop export](C:/Users/Benci/.codex/worktrees/ui-flow-refresh/GameAssetStudio/MainWindow.PackageExport.cs:90) · [Parity test](C:/Users/Benci/.codex/worktrees/ui-flow-refresh/GameAssetStudio/Tests/AgentWorkflowTests.cs:335)
- **SOLID implications.** Exact selection, package creation, and persistence have clear ownership. Draft and imported clips share the output contract, with the imported receipt’s draft IDs intentionally absent. The CLI command is narrow and bypasses the UI. Its coordinator calls concrete stores and a static writer. Existing isolated fixture seams support ordinary regression checks. Consider only the failure-injection seam a demonstrated new test needs. [Exact selection](C:/Users/Benci/.codex/worktrees/ui-flow-refresh/GameAssetStudio/Library/AnimationVariants.cs:62) · [Imported fixture](C:/Users/Benci/.codex/worktrees/ui-flow-refresh/GameAssetStudio/Tests/AgentWorkflowTests.cs:173)

Both architecture reviews used the same shared sequence and tailored the evidence to their domains. Rogue traced runtime state, a player-facing queue, and serialization. Studio traced publication identity, package persistence, and recovery. These are source-based findings without changes, builds, or runtime reproductions.

### Unity asset validation

Explicitly selected the installed `unity-asset-validation` procedure and the local Rogue handoff skill for the previously accepted Rotbloom Cap Slam extracted archive, source `da947f43-5dcc-4229-bf22-ef8b108899cc` version 1, publication `edffa9ff-af57-4dd2-ab82-6146a2abe734`. The shared procedure established importer fit and identity scope. The project skill supplied the eight-facing profile and deterministic validator.

The validator matched accepted payload SHA-256 `064ceeabd743260cb7a93bfb533571fdecbb895c5bfacdee8bc66b1516586950` with zero warnings. It found eight facings, each eight frames at 8 FPS, 1 s one-shot playback, 480×480 sheets, 160×160 frames, and a centered pivot. The check observed 17 indexed member paths with matching identity and 64 current Sprite GUID/file-ID pairs that matched the `RotbloomCapSlam` serialized sequences exactly. The package and existing identity were read from the same extracted tree already in the playable repo. Integrity comes from comparison with the independently recorded prior payload digest, plus a separate check of the serialized references. A new ZIP transfer and Unity import were outside this exercise. [Archive declaration](C:/workspace/RogueAndExile-Map01-Playable/Assets/Art/Characters/Enemies/Rotbloom/CapSlam/variants.json:7) · [Serialized consumer](C:/workspace/RogueAndExile-Map01-Playable/Assets/ScriptableObjects/Visuals/RotbloomCapSlam.asset:15)

## Agents and reusability

Three agents participated. The lead owned activation, catalog and integrity checks, read-only asset validation, and the final documentation. One read-only subagent reviewed Rogue’s miniboss reward flow and one reviewed Studio’s publication/export boundary. Each read the same installed engineering skill and its own project instructions. The projects’ separate contracts provided clean delegation boundaries. The lead used the two resulting reports directly. No persistent agents were needed.

The architecture skill supplies the method, and the project procedures supply precise commands and constraints. The shared Unity checklist and the Rogue validator split review planning from execution. The Studio-only export skill was neither needed nor loaded for the Rogue review. No duplicate validator run was required when both Unity skills applied.

## Exact application skill preservation plan

**Proposed for separate approval.** Both application Git indices and full status fingerprints stayed unchanged. The following files remain untracked. Verify the listed SHA-256 values before copying.

| Repository | Untracked path | SHA-256 |
| --- | --- | --- |
| Rogue | `.agents/skills/rae-review-asset-handoff/SKILL.md` | `59376AB0FACFD5FAB3532703EE3CDC65E66D0EC102020F2735BE2557FDD2CB91` |
| Rogue | `.agents/skills/rae-review-asset-handoff/scripts/review_package.py` | `8105C87DD282477C037E8C46806CA4D63B497E0C8DB4E53E7FE04C64B0C9FCA8` |
| Rogue | `.agents/skills/rae-review-asset-handoff/scripts/test_review_package.py` | `535404773AA51DCB8871EA64E92E2E67B1D7DA62F9FE2A3F19628CA337F4A3AE` |
| Studio | `.agents/skills/gas-export-published-clip/SKILL.md` | `14B295C06E59A3802BDEBA61A257606A8BA6D0CB14D3BBC99A93D3FE75DFC052` |

1. After separate authorization, snapshot both active paths' full status and index hashes again. Check the branch names and destination paths are unused.
2. Create `codex/preserve-adi08-rae-skills` at `a48d4df9563494b0c8c4b96d161bea0ea14aed34` in `C:/Users/Benci/.codex/worktrees/adi-08-preserve-rae/RogueAndExile`. Create `codex/preserve-adi08-gas-skills` at `d761c1444b129532c6d4c1e7f6a64b214061e08e` in `C:/Users/Benci/.codex/worktrees/adi-08-preserve-gas/GameAssetStudio`. Attach the new worktrees to the chat for the preservation task.
3. Copy only the three Rogue paths and the one Studio path from the authoritative working trees into their matching preservation worktrees, with the same relative paths. Verify all four hashes. In each new worktree use an explicit `git add --` list containing only that repository’s listed paths. Review `git diff --cached --name-status` and `git diff --cached --check` before a separately authorized local commit. Recheck the original worktrees' status and byte-for-byte indices.
4. Treat those branches as content preservation until the target baseline is ready. Rogue’s `BossAnimationSet.cs`, `BossAnimationPlayback.cs`, `RotbloomCapSlamTests.cs`, and archived `variants.json` are absent from the current committed baseline. Studio’s inspected CLI documentation and dispatcher have staged edits, and `Agent/SavedAnimation.cs` has unstaged edits. Preserve those existing changes where they are. Validate the relevant dependencies against a separately approved integration baseline before any merge, cherry-pick, or publication. Leave the originals in place.

## Final Git state and readiness

| Repository | Final state |
| --- | --- |
| Benci.DevAgents | Local ADI-08 documentation commit on `codex/foundation` based on `d4534f4`, clean, no remote. |
| Rogue playable | `feature/map01-playable-environment` at `a48d4df`; full status and index matched baseline, including the three untracked skill files. |
| Game Asset Studio | `codex/ui-flow-refresh` at `d761c14`; full status and index matched baseline, including the untracked skill and existing staged/unstaged work. |

The [developer guide](../Developer-Guide.md) is the entry point for future projects, delegation, explicit invocation, and updates. The next practical step is a separate decision about protecting the application skill files and, if needed, authorizing an isolated Unity preview. A generic headless Unity importer, repeated import behavior, and visual acceptance remain open. This checkpoint neither opened Unity or Studio nor contacted an asset provider, changed trust or certificates, or performed a gameplay change.

**CF-01 through CF-07 remain on hold.** The installed skills are ready for read-only planning and review. This validation does not establish gameplay or Unity runtime readiness and does not authorize combat implementation.
