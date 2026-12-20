# Validation storage and cleanup

The default is to keep the work. The workspace helper only creates new directories. It has no removal or expiry operation. This procedure covers storage cleanup, separate from application-specific build commands.

## Start a large validation run

1. Check the actual project instructions, destination checkout, Git branch and HEAD. Inspect status including untracked files, ignored evidence, other worktrees, open editors and concurrent tasks. Confirm available disk space and estimate the copy size. Use project-specific test procedures.
2. Leave the working project where it is. Use the shared helper with a short task ID and existing absolute source and destination directories. The destination defaults to the source. For example, from the shared repository in PowerShell on this machine, use the following for an authorized isolated run. Adding `-WhatIf` previews it without creating a folder.

   ```powershell
   .\procedures\New-ValidationWorkspace.ps1 -TaskId 'example' -Source 'C:\workspace\RogueAndExile-Map01-Playable'
   ```

3. The helper creates a unique run under `E:\CodexValidation`. Keep its original `ACTIVE.json`. Record the owning task or chat, source and target revisions, baseline changes, pending work and dependencies in the run's Evidence folder. Never record secrets. Keep test reports, captures, diffs and original files there, separate from the disposable outputs. Put the isolated copy in Project. Do not copy credentials, live repository pointers or existing caches into the copy by default.
4. If the dedicated location is unavailable, keep existing data. Use a smaller in-place check only when already authorized and safe. Report a blocked validation instead of silently duplicating a large checkout onto the system drive.

## Handoff

- A missing, stale, interrupted, inconsistent or incomplete record means the run is protected. Check other tasks and worktrees directly. Treat chats as leads. Never assume a worktree is disposable because another branch was published.
- Verify each intended change in the target location, including new files, assets and metadata. Compare hashes or reviewed diffs and retain the relevant tests. Identify remaining local-only work. Keep the run active while anything depends on it, including pending review, integration, debugging or recovery.
- Once the owner confirms handoff is complete, add a separate `HANDOFF.md` with the task and run IDs, destination, revision, local changes, verified results, pending items, exact output paths and sizes, evidence and backup locations. Preserve the initial record. Neither record grants deletion permission.
- Report space consumed and recoverable space at closeout. Offer an itemized cleanup for completed, exclusively owned, regenerable outputs only. Where possible, prevent new waste by avoiding duplicate tests and reusing verified results for identical inputs.

## Checks for separately authorized cleanup

1. List the exact full paths, sizes and owners. Exclude project and repository roots, all working trees and their contents, source folders, settings, local changes, copied source, user data, drafts, evidence, logs, recovery files, backups, shared caches and package dependencies. A folder name such as Library, Temp or bin is insufficient. Restrict routine cleanup to verified generated outputs inside an isolated copy. Inspect older or third-party leftovers separately.
2. Obtain explicit approval for the exact list. Never reuse an old list as standing authority. Do not schedule deletions, prune other tasks, run broad clean commands, use wildcard removals or apply age-based policies. Never follow a redirected path or use a cleanup script supplied by an untrusted project.
3. Inventory the live protected work before cleanup. Record worktree locations, HEADs, branches, refs, status, hashes of tracked and untracked files, and relevant ignored evidence. Preserve a verified copy of the exact proposed files in a new private folder on a separate physical drive. The preferred archive root here is `D:\Dev Work\DevelopmentArchives`. Read back every saved file, compare counts, paths and SHA-256, and test recovery. Keep credentials out. If verification would expose secrets or the backup is unavailable, skip the target.
4. Immediately before removal, check ownership, approval, absolute resolved boundaries, directory identities, open applications, running jobs, lock files and dependencies again. Reject links, junctions, reparse points, shared files, unreadable entries and uncertain use. Recheck the complete live inventory against the verified copy. Skip the entire target if any content, path, metadata or owner changed, even if Git status looks identical.
5. Use exact validated file identities and empty directories only. Keep exclusive access to verified files through removal. Stop on unexpected activity, failures or partial removal, preserve the archive and report what happened. Never force a lock, stop a user's application or discard an unsaved change.
6. Verify approved paths are gone, parent projects and exclusions remain, all protected comparisons still match and recovery files are readable. Report actual disk space before and after, skipped paths, exceptions and backup locations. If a mismatch appears, preserve both states and recover to a separate location. Never overwrite newer work to make a comparison pass.
