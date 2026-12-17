# ADI-03 through ADI-07 — Completion report

## 1. Executive summary

Implemented two project skills, a read-only Rogue package validator with eight regression tests, two shared skills, and shared skill maintenance procedures. The offline handoff passed with a real Studio CLI export from a synthetic isolated publication and three representative archived packages. Unity validation covered the interchange contract and observed asset identity. Editor import, subsequent import behavior, and visual acceptance were not run.

The shared foundation stays in Benci.DevAgents. The producer and consumer procedures stay in their own repositories. Built-in agents were sufficient, and the shared skills remain ready for reviewed installation. CF-01 through CF-07 remained on hold.

## 2. Repository baselines and final states

| Repository | Baseline | Final state |
| --- | --- | --- |
| Benci.DevAgents | `C:/workspace/Benci.DevAgents`, `codex/foundation`, clean at `1f40eba`. | One local ADI-03–07 commit on the same branch, clean, with no remote. |
| Game Asset Studio | `C:/Users/Benci/.codex/worktrees/ui-flow-refresh/GameAssetStudio`, `codex/ui-flow-refresh` at `d761c14`, 14 staged, 26 unstaged, 9 untracked status entries. | Same branch and HEAD. Original index and status outside the newly added project skill matched the baseline. The one new skill file is untracked. |
| Rogue And Exile playable | `C:/workspace/RogueAndExile-Map01-Playable`, `feature/map01-playable-environment` at `a48d4df`, 0 staged, 49 unstaged, 131 untracked status entries. | Same branch and HEAD. Original index and status outside the newly added skill directory matched the baseline. The three new skill files are untracked. |

The earlier attached Rogue regional-ecology worktree supplied candidate importer source for comparison only. The Studio regression and CLI runs used a disposable snapshot of the current working tree, including relevant local source absent from HEAD.

## 3. ADI-03 — Project skills and offline rehearsal

**Implemented and verified.** `gas-export-published-clip` resolves exact source and publication identities, exports from an isolated store or reviews a supplied archive, and returns a handoff receipt. `rae-review-asset-handoff` validates schema-1 packages against the project profile and reports package integrity, optional metadata, and existing Unity identity. Codex `skills/list` discovered both from their authoritative project directories in a credential-free scratch Codex home.

Studio successfully executed the real Agent CLI against the repository’s synthetic saved-publication fixture. The receiving validator independently accepted the generated ZIP with Studio’s expected digest. Rotbloom provided the eight-direction archive rehearsal against production requirements.

## 4. ADI-04 — Demonstrated gap

**Implemented and verified for offline validation.** The playable project consumed schema-1 variant manifests and contained existing identity metadata, with no reusable read-only ingress validator. The new validator computes complete ZIP and referenced-payload hashes, compares index and sheet manifests, validates layout and timing, and compares destination metadata separately. Invalid producer packages return exit 2 and target-only identity failures return exit 3. This avoids sending a valid package back to Studio for a Unity metadata issue.

The candidate importer in the earlier Rogue worktree creates a new destination and has different Sprite naming behavior from observed production assets. Copying it would neither establish a stable repeat-import contract nor close the validation gap. Existing Studio export met the handoff requirement, so no Studio code or Unity Editor importer was added.

## 5. ADI-05 — Second-use validation

**Implemented and verified for offline reuse.** Broken Sentinel Movement reused the eight-facing profile with looping behavior. Warden Rupture Fissure exercised a materially different neutral-effect profile with three single-orientation publications and a different canvas. The repeated validator runs produced identical reports. Exact matches allow review to finish without creating duplicate assets. A copied Rotbloom ZIP with bad duration was rejected. Automated cases covered missing loop metadata, invalid and duplicate members, missing facings, target metadata failure, and active Sprite identity.

**Intentionally deferred.** An actual repeated Unity import remains a separate behavior from repeated validation. Warden still needs a human to select the intended effect variant and check preview composition or references when that work is authorized.

## 6. ADI-06 — Shared skills

**Implemented and verified.** Added `eng-architecture-review` for evidence-based SOLID and dependency analysis and `unity-asset-validation` for package contracts and identity-preserving import verification. Installed both into a disposable skills root, verified them in Codex, rolled one back, and confirmed its disappearance while the other remained visible. The installer supports file-inventory and byte verification, backup, rollback to absence, and restore without overwriting a different installed package.

**Intentionally deferred.** Generic preflight overlaps the global guidance, general regression review overlaps bundled review, and Unity test orchestration still depends on the owning project’s commands and isolated baseline. Combat analysis had no authorized recurring use in this phase. None warranted another shared skill.

## 7. ADI-07 — Specialists and orchestration

**Evaluation and documentation verified by independent review.** Project investigations and implementation fit bounded built-in agent assignments. Independent review found two actionable gaps and verified their fixes. There was no evidence of a repeated responsibility requiring a persistent custom role. [Orchestration guide](../Orchestration.md)

## 8. Shared architecture and directory structure

```text
Benci.DevAgents/
  AGENTS.md                         Global working agreements source
  README.md and CHANGELOG.md
  agents/README.md                  Inventory, no custom agent definitions
  skills/
    eng-architecture-review/SKILL.md
    unity-asset-validation/SKILL.md
  procedures/
    Manage-GlobalInstructions.ps1
    Manage-SharedSkill.ps1
  Documentation/
    Skill-Operations.md
    Orchestration.md
    Reports/ADI-03-through-ADI-07.md
```

The existing technology-independent global guidance and applicable project instructions load at session startup. Skill instructions are loaded on demand. The shared installation script copies one reviewed package to an explicit target. The project skills link directly to the owning application contracts instead of depending on a centrally installed skill.

## 9. Exact file inventory

| Repository | Created | Modified |
| --- | --- | --- |
| Benci.DevAgents | `Documentation/Orchestration.md`, `Documentation/Skill-Operations.md`, `Documentation/Reports/ADI-03-through-ADI-07.md`, `procedures/Manage-SharedSkill.ps1`, `skills/eng-architecture-review/SKILL.md`, `skills/unity-asset-validation/SKILL.md` | `.gitattributes`, `README.md`, `CHANGELOG.md`, `skills/README.md` |
| Game Asset Studio | `.agents/skills/gas-export-published-clip/SKILL.md` | None |
| Rogue And Exile playable | `.agents/skills/rae-review-asset-handoff/SKILL.md`, `.agents/skills/rae-review-asset-handoff/scripts/review_package.py`, `.agents/skills/rae-review-asset-handoff/scripts/test_review_package.py` | None |

No new Codex personal configuration files were installed. The installed global `AGENTS.md`, the canonical shared `AGENTS.md`, and its manager script were unchanged.

## 10–12. Skill inventory, agent inventory, and ownership

| Capability | Scope | Responsibility |
| --- | --- | --- |
| `eng-architecture-review` | Shared engineering | Trace evidence through a proposal or change and evaluate SOLID, dependencies, and extensibility. |
| `unity-asset-validation` | Shared Unity domain | Evaluate a package against actual importer and reference contracts and plan an isolated repeat import when authorized. |
| `gas-export-published-clip` | Studio project | Select an exact approved publication and package it for an offline handoff, or inspect an archived export. |
| `rae-review-asset-handoff` | Rogue project | Check the interchange schema, frames, metadata, and existing Unity identity for Map 01. |

**Custom agent inventory is empty.** Use the built-in `default`, `explorer`, and `worker` roles for lead synthesis, scoped research, and authorized implementation. Global guidance owns general collaboration boundaries. Studio owns producer contracts and store operations. Rogue owns consumer contracts, assets, import scope, and Unity verification. [Skill operations guide](../Skill-Operations.md)

## 13. Actual agent usage

Four agents participated over the session. The lead implemented shared infrastructure, assigned ownership, ran scratch installation and discovery checks, and integrated the evidence. One subagent owned Studio's skill and offline export verification. One owned Rogue's skill, validator, and fixture tests. An independent third subagent reviewed the integrated implementation, inspected source contracts, and independently accepted the Studio export and both eight-facing archived inputs. None of these assignments created a persistent agent.

## 14–16. Handoff, integrity, and second-use evidence

| Input and provenance | Observed contract | Existing asset identity |
| --- | --- | --- |
| Studio CLI synthetic Fixture Hold. Publication `93fcbfb2-62aa-4b4d-8617-5b9f9bd34e2f`, asset `48f4897b-2be3-4a26-a9bd-5cbcbec4f0c2`, source `996ccb55-8cd6-4834-aaec-e0fb8ed91fc1` and draft `939958cf-3f14-433c-b90b-c5aedea1a9cf`. | 1 South, 4 frames at 8 FPS, 0.5 s loop, 48×24 RGBA sheet, 24×12 frames, centered pivot. | The synthetic input has no target Unity asset. Seven store files stayed byte-identical. |
| Rotbloom Cap Slam archive, checked against the existing asset. Manifest publication `edffa9ff-af57-4dd2-ab82-6146a2abe734`, asset `be1587dc-2aea-4180-b96c-1c9fb580e378`. | 8 facings × 8 frames at 8 FPS, 1 s one-shot, 480×480 sheets, 160×160 frames, centered pivot, alpha 0–255. | 17 exact package-member matches, including available GUID evidence. 64 active GUID and Sprite file-ID references confirmed from serialized assets. |
| Broken Sentinel Movement archive. Manifest publication `e8cddbba-3ff8-4acd-a0a5-3636e2592f5e`. | 8 facings × 8 frames at 8 FPS, 1 s loop, 480×480 sheets, 160×160 frames, centered pivot, alpha 0–255. | 17 exact package-member matches and 64 active serialized GUID and Sprite file-ID references confirmed. |
| Warden Rupture Fissure archive. | 3 neutral publications, each South-only × 8 frames at 8 FPS, 1 s loop, 384×384 sheets, 128×128 frames, centered pivot, alpha 0–255. | 7 existing member/identity matches. Composite effect references, rotation, and visual geometry still need an approved preview. |

| Package | Complete ZIP SHA-256 | Referenced payload SHA-256 |
| --- | --- | --- |
| Studio fixture | `7072e169085645b203a1d128d4222d045ff2f5860803a7240f98e47f11831eb5` | `05e0a8f3fdbcdf59da89e8dfe797058f9a9cb38edcf16269792f598056c370ac` |
| Rotbloom | `2781714f4032c437d282e2e811cf838469e44eff4d1960f24198829f1eb82c99` | `064ceeabd743260cb7a93bfb533571fdecbb895c5bfacdee8bc66b1516586950` |
| Broken Sentinel | `eeb074f89861c0c655cdf110c6e9c51d4a4cd336bf56da1778b8633f5b887ade` | `5f506f3d91853f721add3b9219ddd0bc2b7ea5848646b2e2ca7f2afbdc06f710` |
| Warden | `295f4cce40bf71f969b6b697d8eb8a78a9820b56a3e48bc7dafb43f21fec7890` | `d53ac41716fd0707930a00bcae3da97ee35b2c0fad74209ac30edbbc9ad8fb20` |

Studio repeated the export from the same pin. All three ZIP members had identical hashes, while ZIP entry timestamps changed the second complete archive hash to `caea9f18ab287e854c9dd2b87f2caaaa6994244c959833e5958075da86817226`. Export to the occupied path returned exit 2 and kept the original bytes. A ZIP checksum identifies the exact transport archive. The payload digest hashes sorted lines of `<member SHA-256>  <member relative path>` with one UTF-8 newline per entry. Archived IDs establish the declarations present in the manifests. The live publication record was neither read nor changed. [Studio fixture evidence](C:/workspace/ADI-03-Studio-57fa3e5508cf47c3a7bfc9f3396a325f/hand-off/studio-verification.json)

The archived directories were restaged without authored `.meta` files. The ZIP writer used sorted `variants.json` and referenced sheet/manifest members, fixed default `ZipInfo` timestamps, and deflate. Each complete ZIP hash was calculated before asking the validator to match it. The validator read existing Unity `.meta` files separately for identity. The archived source directories remain available in the playable worktree:

- `Assets/Art/Characters/Enemies/Rotbloom/CapSlam`
- `Assets/Art/Characters/Enemies/BrokenSentinel/movement`
- `Assets/Art/Bosses/ForsakenWarden/PublishedEffectVariants/RuptureFissure`

```powershell
# Run from the Rogue playable checkout for an offline archive-in-place check.
$existing = 'Assets/Art/Characters/Enemies/Rotbloom/CapSlam'
python -B .agents/skills/rae-review-asset-handoff/scripts/review_package.py $existing --profile eight-direction --existing-package $existing
```

## 17–19. Automation, test results, and recovery

| Check | Result |
| --- | --- |
| Studio Release compilation | Passed with zero warnings and errors for the current working-tree source in a disposable snapshot. NuGet package sources were cleared. |
| Studio Windows regression runner | 122 of 122 passed with an isolated data environment. |
| Studio CLI fixture, publish-export consumer check | `list-assets`, `list-publications`, and two exact `export-publication` invocations passed. Expected occupied-path failure returned exit 2 and preserved the package. The Rogue validator matched the first ZIP digest. |
| Rogue validator suite | 8 of 8 passed, including the destination metadata fix. Ran with Python 3.14.7 and Pillow 12.3.0. No dependencies were installed. |
| Rogue representative fixtures | Three staged archive positives, one Studio-generated fixture positive, and the expected failure for bad staged Rotbloom timing. Repeated reports matched. |
| Shared PowerShell procedures | Passed fresh and repeat installs, hash verification, backup preservation and collision handling, same-name detection, local edit protection, rollback to absence, and exact restoration. A failed workflow check for a missing-source error initially matched the wrong message. Rerunning with the Windows message confirmed the intended throw and exact recovery. |
| Codex skill discovery | Installed Codex local app-server `skills/list` returned both project skills and both shared skills. The rolled-back shared skill disappeared. A preliminary `debug prompt-input` check did not surface the skill registry, so the installed discovery endpoint was used. The app server used a credential-free scratch home and no model turn. |
| Skill structure | Required frontmatter, folder names, source links where applicable, and actual Codex discovery were checked. The bundled validator was unavailable because the default Python lacks PyYAML. |
| Failed global guidance update | In a scratch Codex home, installed and backed up old guidance, removed the managed file, forced failure from a new checkout missing its guidance, then restored exact old bytes using the intact prior checkout. The installed global file was not involved. |
| Independent review | Reviewed installer, project skills, validator and shared architecture. Destination metadata triage and discovery warnings were fixed and rechecked. |

Studio reproducibility starts with a disposable snapshot of the repository inputs, then `dotnet build Tests/GameAssetStudio.Tests.csproj -c Release --artifacts-path <scratch>/build -p:RestoreConfigFile=<offline NuGet.Config> -p:NuGetAudit=false -nodeReuse:false`, where the NuGet config clears sources. Run the resulting Windows regression executable, then `--agent-fixture <scratch-store>` to create the synthetic publication. From Rogue run `python -B .agents/skills/rae-review-asset-handoff/scripts/test_review_package.py -v` for its focused suite. Never use a live Studio store for this rehearsal.

Automation covers the read-only transfer gate. Human work still includes selecting the approved publication and target, judging visual quality, accepting any differences, and approving an isolated Editor import if a future task requires one. No Unity Editor run, project import, repeat import, production scene verification, or visual playtest was performed.

## 20. Architecture and SOLID review

- **Single responsibility and dependency direction.** Producer export remains in the Studio CLI, package verification in the Unity consumer, and skill installation in the shared repository. Shared guidance depends on documented inputs and evidence. It has no runtime dependency on either application.
- **Open/closed and extensibility.** The review distinguishes eight-facing and neutral-effect contracts. Both use the same manifest, image, and identity checks. A future provider or importer variation can be evaluated at the owning boundary once a concrete input requires it.
- **Substitution and segregation.** ZIP and extracted-folder inputs are accepted through the same validation workflow, with explicit differences in digest coverage. Production scene and rendering behavior remain independent of the validation interface. Source and destination failures are reported separately.
- **Composition and testability.** Small inspectors compose around package, facing, and identity evidence. Fixtures can exercise these operations without Unity, Studio's WPF UI, or provider calls. Existing Studio export and regressions are reused. A shared script or custom agent wrapping the same project-specific checks would duplicate ownership.
- **Gameplay and presentation.** The Rogue skill checks asset and playback contract evidence without altering animation controllers, combat, runtime state, encounter design, or accepted production assets.

## 21–22. Preservation, limitations, and risks

Authoritative application branches, indices, and status fingerprints outside the new skill folders matched the baselines. No application changes were staged or committed. Global guidance and Codex config hashes matched the baseline. Existing personal skill and agent roots were not populated. Provider calls, credits, production art, live stores, scenes, prefabs, gameplay, trust commands, and external publication were outside execution.

The first isolated .NET SDK invocation reported `Installed an ASP.NET Core HTTPS development certificate.` No trust command ran. Certificate-store state was not inspected or changed afterward. Subsequent SDK work was configured to disable certificate generation.

The installer’s portable name scan warns on linked content or unfamiliar declarations. Verify linked, plugin, and managed catalog entries before adding a shared skill to a real profile. Rollback moves a verified package to a new path on the same volume. The existing global instructions manager still refuses to overwrite user changes. The documented recovery uses the intact prior checkout when the replacement revision is incomplete.

## 23–25. Installation decisions and next checkpoint

Review the two shared skills and choose the ones to install. For an approved global install use the explicit personal skills root, run the conflict check, verify both the file inventory and fresh Codex discovery, and keep the rollback location outside skill discovery. [Installation procedures](../Skill-Operations.md)

Future approval is required for a global install, publication or Git operations in the application repositories, a production asset import, provider work, and any gameplay change. A practical next checkpoint is **ADI-08 — Adoption and preview**. Accept the offline procedures, optionally install the selected shared skills, and authorize an isolated Editor preview only if it is needed. Keep combat checkpoints on hold.

## 26. Example prompts

- `Use $gas-export-published-clip to export this exact existing publication from the isolated store. Return the ZIP path, IDs, and SHA-256.`
- `Use $rae-review-asset-handoff on this staged ZIP and expected SHA-256. Compare the existing eight-facing Unity package without importing.`
- `Use $eng-architecture-review on this proposal. Surface SOLID and dependency risks, with evidence and the smallest corrective change.`
- `Use $unity-asset-validation to assess this Unity asset handoff and identify which GUID or Sprite references an approved repeat-import test should protect.`

## Appendix — Complete skill and agent definitions

No custom agent definition files were created. The four skill definitions follow verbatim.

### gas-export-published-clip

````markdown
---
name: gas-export-published-clip
description: Export an exact, already-published Game Asset Studio animation as an offline Unity handoff ZIP, or document an existing archived export when the publication store is unavailable.
---

# Export a published animation clip

Use this workflow from the Game Asset Studio worktree for a saved publication. The supported headless entry point is the Windows .NET Agent CLI. Follow the [Agent CLI guide](../../../Agent/README.md) for build paths and command details.

## Inputs and boundaries

- Obtain the Agent executable, an explicitly allowed isolated Studio store or an existing archive, the intended animation and facing set, and a new output ZIP path in isolated staging. Keep staging outside Unity asset directories.
- Use an approved copy of the store if needed. Keep approval records and source files intact. Avoid the `local` store alias. This workflow uses offline discovery and export only. Generation, provider operations, review mutations, and Unity imports need their own authorization and procedures.
- Prefer exact asset, source, and publication IDs supplied with the request. A display name or the most recent result is insufficient when there are multiple source versions, variants, or publications.

## Export and verify

1. Run `list-assets` against the explicit store. Confirm the asset ID and source version, then run `list-publications <asset-id> <source-id>` to resolve the requested publication by state, animation, variant, and facings. Select an archived publication only when it is the requested version. Stop on ambiguity, an invalid pin, or a missing required facing.
2. For a verified pin, run the exact export. The path must be unused and its parent directory must already exist. Check the exit code before parsing stdout. A failed export does not authorize replacing an existing artifact or choosing a different publication.

   ```powershell
   $json = & $agent $store export-publication $assetId $sourceId $publicationId $zipPath
   if ($LASTEXITCODE -ne 0) { throw "Studio export failed with exit code $LASTEXITCODE." }
   $receipt = $json | ConvertFrom-Json
   $sha256 = (Get-FileHash -LiteralPath $zipPath -Algorithm SHA256).Hash
   ```

3. Confirm the receipt returns the selected publication ID and its exact draft IDs, or an imported clip with no draft pins. Inspect `variants.json` and confirm that the ZIP carries the selected asset, source and publication, the required unique facings, and each corresponding PNG and sheet manifest. Compare declared frame counts, FPS, duration and loop across the index and sheets. Capture canvas, pivot and transparency findings where the data supports them. Leave consumer-specific validation to the receiving Unity project.
4. For an archived handoff, inspect the supplied file and compute its hash without opening a Studio store. Report IDs declared by the archive as manifest evidence and mark unverifiable publication history or missing metadata explicitly. If a trusted earlier hash is available, compare it and reject mismatches. Without one, the computed hash identifies the reviewed bytes for later integrity checks. To verify a repeat export, compare entry names and uncompressed entry hashes. ZIP timestamps can change the whole-file hash even when the contents match.

## Handoff report

Return the result (`exported`, `archived`, or `blocked`), package path and SHA-256, source version, asset/source/publication and available draft IDs, animation, variant and state, and the expected and observed facings. Summarize per-facing frame counts, FPS, loop, duration, canvas dimensions, and any missing metadata. Record CLI failures, manifest inconsistencies, and required consumer checks. Preserve package identity when handing the archive and expected hash to the receiving project.
````

### rae-review-asset-handoff

````markdown
---
name: rae-review-asset-handoff
description: Review a staged Game Asset Studio published-variant animation package against Rogue And Exile Unity animation and asset identity requirements.
---

# Review a Rogue And Exile asset handoff

Use this skill for a schema-1 Studio `variants.json` ZIP or extracted package headed to Rogue And Exile. It covers eight-direction character or boss clips and South-only neutral effects. For icons, raw provider output, or `effect.json` compositions, use the owning workflow.

## Inputs

- Verified playable checkout and target animation or preview scope.
- ZIP or extracted package in isolated staging. Request the expected archive SHA-256 for a ZIP, or the expected payload SHA-256 for a directory, when available. Record the source, publication, and review decision supplied by Studio. Treat IDs read from an archive as declared metadata.
- Choose `eight-direction` for a state driven by `BossAnimationSet` and `BossAnimationPlayback`, or `neutral-effect` for the neutral South lookup used by single-orientation effects.
- For an existing asset, supply the corresponding extracted Unity package directory for read-only identity comparison.

## Review

1. Check Git status and the applicable `AGENTS.md`. Confirm the worktree, expected animation name and source, intended facings, preview target, and authority for any further actions.
2. From the repository root with Python 3.11+ and Pillow available, run the command below. Supply the optional SHA-256 or existing package directory when known. Keep any report file in isolated staging.

```powershell
python -B .agents/skills/rae-review-asset-handoff/scripts/review_package.py $package --profile eight-direction --expected-sha256 $digest --existing-package $existingFolder
```

3. Review the JSON. Compare the asset, variant, publication, source IDs and version against the handoff. Review frame counts, FPS, duration, canvas, pivot, and alpha coverage. Confirm loop intent and inspect for visual artifacts where authorized. A locally computed digest identifies the artifact. It verifies transport only if matched against a separately supplied expected digest. The payload digest covers the files referenced by the index. The ZIP digest covers the complete archive.
4. Review the importer fit against `Assets/Scripts/Enemies/Visuals/BossAnimationSet.cs`, `Assets/Scripts/Enemies/Visuals/BossAnimationPlayback.cs`, `Assets/Tests/PlayMode/RotbloomCapSlamTests.cs`, and any source of truth for the target. These checks validate the interchange schema and project playback inputs. Unity Editor import, visual acceptance, and serialized reference resolution require a separate verification step.
5. For an existing asset, exact matches require no import. Stop for review if bytes, paths, Sprite counts, or identity evidence differ. Keep existing `.meta` GUIDs, Sprite subasset IDs, and serialized references. A new publication folder declares new paths and does not imply a safe in-place update. Compare intended Sprite names, pivots, PPU, and references against the existing asset set before authoring changes.

## Outcomes and authority

- Exit 0 returns `validated`, with package identity, digest, manifests, timing and Sprite evidence when requested. An absent comparison means existing asset identity was not checked.
- Exit 2 returns `invalid-package` with a reason. Request a corrected export from the same approved publication.
- Exit 3 returns `identity-review-required` with the comparison details, including any target `.meta` issues. Agree on asset ownership and an isolated import plan before changing any Unity files.
- This procedure is an offline review. It does not unpack ZIPs, spend credits, open a provider or live store, launch Unity, import assets, or alter scenes, prefabs, gameplay, `.meta` files, or accepted assets. Obtain authorization for any such follow-up. If an importer must be exercised, use an approved disposable validation copy.

Report the repository revision, fixture provenance, archive and payload digests, expectation match, asset/variant/publication/source IDs, facing and timing summary, canvas/pivot/alpha, manifest failures or warnings, existing GUID and Sprite ID check result, and remaining Editor or visual acceptance steps.
````

### eng-architecture-review

````markdown
---
name: eng-architecture-review
description: Review an architecture proposal or structural code change for SOLID, dependency direction, and practical extensibility. Use for an explicit design or architecture review across software projects.
---

# Architecture review

Start from the decision or change under review and the project's actual entry points. Use the requested baseline, applicable instructions, and source or design evidence. Trace one normal path and one failure or change scenario across the boundaries in question.

| Principle | Evidence to look for |
| --- | --- |
| Single responsibility | Identify independent reasons to change and the owner of each invariant. |
| Open/closed | Apply a plausible next change and see whether it extends a stable seam or edits a wider set of unrelated consumers. |
| Liskov substitution | Compare promised behavior, failure modes, and state transitions across implementations at the call site. |
| Interface segregation | Check whether callers and tests depend on operations they never use. |
| Dependency inversion | Follow dependencies from policy to mechanisms and locate the point that assembles concrete implementations. |

- Examine dependency direction and cycles, composition versus inheritance, and seams for substituting I/O or testing behavior. Where applicable, trace the boundary between gameplay state and presentation.
- Identify duplicated decisions that can drift, abstractions without a real substitution or change scenario, and smaller options that preserve callers. Tie each recommendation to an observed issue or plausible change.
- Distinguish current behavior from proposed behavior and an assumption from a verified result. For a proposal without code, state which risks need a prototype or test.

Return prioritized findings with evidence, affected callers, impact, and the smallest remedy. Record material trade-offs and open decisions. Give the verification or evidence that would resolve each consequential uncertainty.
````

### unity-asset-validation

````markdown
---
name: unity-asset-validation
description: Validate an existing asset package against a Unity project's import and reference contracts. Use for package handoffs, import planning, or repeat-import reviews with concrete source artifacts.
---

# Unity asset validation

Identify the package, producer version or publication if available, Unity baseline, intended target, and whether the request authorizes validation or an actual import. Read the owning project's importer, importer settings, and runtime consumer. Take expected formats, directions, pivots, scales, and timing from those sources.

1. Work against an explicit package in staging. Hash the original archive or required member files and compare any claimed checksum. Check schema, required members, path containment, duplicates, dimensions, frame bounds, timing, and the metadata the consumer requires. Record missing optional fields separately from errors.
2. Match exported fields and naming to the actual consumer. Inspect texture import settings and serialized references when replacing an asset. A valid manifest can still fail the Unity contract.
3. Record target asset GUIDs and referenced subasset file IDs for an existing import. Plan how both survive replacement. Use an existing project verifier when it covers these checks.
4. For an authorized import test, use an isolated project copy. Compare import and repeat-import results, including asset paths, GUIDs, subasset IDs, changed files, and unexpected duplicates. Capture any manual steps and distinguish static compatibility from runtime evidence.

Report the producer and consumer baselines, package identity and hash, checks performed, blocking mismatches, missing optional metadata, and the next authorized gate. Keep production assets and their references protected when testing a handoff.
````
