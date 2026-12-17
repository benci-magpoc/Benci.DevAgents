# Maintain and install shared skills

`Benci.DevAgents` is the versioned source for shared capabilities. Keep project workflows and contracts in their application repositories. Copy only reviewed skills from a known Git revision. Each installation is scoped to the reviewed skills and approved destination. See the [developer guide](Developer-Guide.md) for the current workflow and activation record.

## Choose a destination

Use PowerShell 7.2 or later. Pass an explicit existing skills root. For a trial, use the `.agents/skills` directory of a disposable project or an isolated Codex setup. For a later approved personal installation, use the author's normal `$HOME/.agents/skills` directory. Leave the existing Codex settings, project instructions, and plugin cache in place.

Review the installed skill catalog for duplicate names first. The procedure checks regular `SKILL.md` files for name collisions under the requested directory and any existing directories passed with `-OtherSkillRoots`. Include other applicable personal and project skill roots when known. Review managed and plugin skills in the Codex picker as applicable. Resolve discovery warnings for linked content or an unrecognized declaration there before activation.

```powershell
$skillsRoot = '<existing directory for the reviewed skills>'
$otherRoots = @() # Add only existing applicable roots.
$skillName = 'eng-architecture-review'
.\procedures\Manage-SharedSkill.ps1 -Action Install -SkillName $skillName -SkillsRoot $skillsRoot -OtherSkillRoots $otherRoots
.\procedures\Manage-SharedSkill.ps1 -Action Verify -SkillName $skillName -SkillsRoot $skillsRoot -OtherSkillRoots $otherRoots
```

Installation stages and hashes a regular package tree before moving it into place. An identical installation can be repeated. Different existing files and same-name packages produce an error. Verification compares paths and SHA-256 hashes against the reviewed source. Keep a shared package self-contained and use regular files and directories.

Use a fresh context and check its skill picker or the local Codex app-server `skills/list` catalog. Confirm the expected skill name, location, and enabled status. The `debug prompt-input` preview can verify instruction layering. Discovery establishes availability. A representative task exercises procedural behavior.

## Back up and roll back

Use a backup parent directory outside all active skill roots. Choose a new path for each backup. `Backup` copies the installed package, and `Rollback` moves a verified managed installation out of discovery into a new path on the same volume. Both preserve existing backup destinations. `Restore` installs from a backup into an empty target or verifies an identical installed copy. Restore refuses a different existing package.

```powershell
$priorBackup = Join-Path $backupParent 'eng-architecture-review.before-update'
$retiredCopy = Join-Path $backupParent 'eng-architecture-review.retired'
.\procedures\Manage-SharedSkill.ps1 -Action Backup -SkillName $skillName -SkillsRoot $skillsRoot -BackupDirectory $priorBackup
.\procedures\Manage-SharedSkill.ps1 -Action Rollback -SkillName $skillName -SkillsRoot $skillsRoot -BackupDirectory $retiredCopy
.\procedures\Manage-SharedSkill.ps1 -Action Restore -SkillName $skillName -SkillsRoot $skillsRoot -BackupDirectory $priorBackup -OtherSkillRoots $otherRoots
```

For an update, run `Backup` and `Rollback` using the currently installed revision and install the reviewed new revision. Use `Restore` from the saved backup if installation fails and the target is empty. Preserve any local edits and reconcile them in a separate review. Keep backup copies until discovery and a representative use pass.

## Add a project or skill

- For a new project, establish the authoritative workspace and its owning `AGENTS.md`. Keep its stack, commands, fixtures, and compatibility rules in that repository. Use `.agents/skills/<project-prefix>-<task>/SKILL.md` for a demonstrated project workflow.
- For a new shared capability, check the built-ins and existing inventory first. Use a unique case-insensitive, lowercase, verb-led name with the `eng-`, `unity-`, or other meaningful domain prefix. Match the directory name to the skill's metadata. Keep authoring, examples, and tests with the source that owns the contract.
- Write a discriminating description and small entry point. Include applicability, actual inputs, outcomes, permission boundaries, and references loaded only when needed. Add a script when deterministic behavior materially helps.
- Test a representative task, a nearby task that should use a different workflow, and meaningful failure handling. Record changes and checks in the changelog. Document minimum runtime, package or schema versions, and changed behavior when applicable. Keep projects compatible by adopting shared skills from reviewed revisions.

## Inventory and example prompts

| Skill | Example |
| --- | --- |
| `eng-architecture-review` | `Use $eng-architecture-review on this proposal. Trace the critical path and identify SOLID or dependency risks.` |
| `unity-asset-validation` | `Use $unity-asset-validation to review this staged animation package against the import contract. Report identity, hashes, and any reference risks.` |
| `gas-export-published-clip` | `Use $gas-export-published-clip to export this saved publication from the isolated store. Return the exact IDs and SHA-256.` |
| `rae-review-asset-handoff` | `Use $rae-review-asset-handoff to check this archive for Map 01. Compare it against the indicated existing assets without importing.` |

The first two skills are shared source packages in this repository. The other two are discovered from their owning application projects.
