# Benci.DevAgents

This independent local repository owns shared Codex guidance. ADI-02 provides a short, technology-independent global `AGENTS.md`, an installation procedure, and placeholders for future shared capabilities.
Application repositories own their conventions, implementation, and project procedures.

| Path | Responsibility |
| --- | --- |
| `AGENTS.md` | Canonical global working agreements. |
| `procedures/Manage-GlobalInstructions.ps1` | Install, verify, back up, or roll back the global instruction file. |
| `agents/` | Reserved for future shared roles. |
| `skills/` | Reserved for future reusable skills. |
| `CHANGELOG.md` | Reviewed changes to the foundation. |

## Install and verify on Windows

Use PowerShell from the repository root, with an existing Codex home. The procedure
defaults to the current Codex home override or the `.codex` folder inside your Windows
user profile. Use `-CodexHome` with an explicit directory for a scratch check or a
separate installation. Review the selected Git revision before running it.

```powershell
git status --short --branch
git rev-parse HEAD
.\procedures\Manage-GlobalInstructions.ps1 -Action Install
.\procedures\Manage-GlobalInstructions.ps1 -Action Verify
```

Installation creates a missing `AGENTS.md` or accepts an identical copy. A different
existing file or an `AGENTS.override.md` triggers an error and is preserved. When a
different file already exists, back it up and review any merge or replacement separately.
Verification checks the file's SHA-256 against this checkout and checks for an override.
The procedure only manages `AGENTS.md` and the explicitly requested backup file.

Open a fresh Codex session from each intended project directory to verify discovery.
On CLI builds that offer `codex debug prompt-input`, use it to check the preview
locally before engaging the model. The example emits booleans and keeps raw prompt
content local. Replace the project marker with a distinctive sentence from the expected
project `AGENTS.md`. Run the snippet from the directory in question.

```powershell
$globalMarker = 'Confirm the intended outcome, working directory, applicable instructions, and scope before making changes.'
$projectMarker = '<distinctive sentence from the expected project AGENTS.md>'
$preview = (codex debug prompt-input 'Check the installed instruction chain.') -join "`n"
if ($LASTEXITCODE -ne 0) { throw 'Codex could not render the instruction preview.' }
[pscustomobject]@{
    GlobalGuidanceDetected = $preview.Contains($globalMarker)
    ProjectGuidanceDetected = $preview.Contains($projectMarker)
}
```

Both markers should appear for a project with its own guidance. For context, Codex
loads global guidance before the applicable repository chain. A nonempty override
at the same level takes precedence. Restart an existing session to load changes.

## Back up

Keep a copy of the installed instructions and a Git bundle in a separate backup
directory. Choose new filenames. Before a first install, if `AGENTS.md` is absent,
record that absence as the rollback state and skip the file copy.

```powershell
# Set $backupDirectory to an existing directory outside the repository.
$guidanceBackup = Join-Path $backupDirectory 'AGENTS.before.md'
.\procedures\Manage-GlobalInstructions.ps1 -Action Backup -BackupFile $guidanceBackup

$repoBackup = Join-Path $backupDirectory 'Benci.DevAgents.bundle'
if (Test-Path -LiteralPath $repoBackup) { throw 'Choose a new bundle path.' }
git bundle create $repoBackup --all
if ($LASTEXITCODE -ne 0) { throw 'Git bundle creation failed.' }
git bundle verify $repoBackup
```

A Git bundle captures committed history and refs. Review worktree changes before taking
a backup. Recover into a new directory with `git clone <bundle-path> <new-directory>`
and verify its commit before installing from it. Keep Codex configuration, credentials,
session data, and project files in their own backup workflows.

## Roll back or update

Use the same repository revision that supplied the currently installed file. The
procedure checks its SHA-256 before a rollback that would remove or replace it.
Run the procedures while the global file is free of concurrent edits.

```powershell
# If AGENTS.md was absent before this installation:
.\procedures\Manage-GlobalInstructions.ps1 -Action Rollback -RestoreAbsent

# Or restore the exact previous file:
.\procedures\Manage-GlobalInstructions.ps1 -Action Rollback -BackupFile $guidanceBackup
```

If the installed file gained edits, review and back it up before deciding how to
reconcile it. After rollback, start a fresh Codex session to see the restored
instruction state. For an update, back up the managed installation, roll it back
to absence from its supplying revision, then install and verify from the reviewed
new revision. If installation fails, use the saved file with the rollback procedure.

## Maintain the foundation

Keep always-loaded guidance brief. Put shared procedures in skills only after repeated
use, and reserve custom roles for distinct responsibilities. Use descriptive names
with a single owner, and keep paths and project parameters configurable. Record changes
and verification in `CHANGELOG.md`. Use the reviewed Git commit as the installation
version. Git preserves LF line endings in the canonical AGENTS.md so that a fresh checkout
can verify the same installed bytes. Keep the Git repository and provisioning local
unless publication is authorized.
