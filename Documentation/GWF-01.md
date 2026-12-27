# GWF-01 · Local assignment workflow

Use a clean persistent worker with the operation-scoped coordinator. Existing callers keep their pinned continuity procedure. Use the reviewed installation for eligible new work. This procedure does not replace the integrity or protected intake gates.

## Start and recover

In Local mode open an idle registered worker. Fetch the verified origin without pruning and compare the chosen branch with the project destination. Preserve unsent commits and local edits before synchronization. Use the reviewed continuity Status, registration and Preflight in the owning project. Keep the database on a private local volume outside all working trees. Use the same absolute database path for every worker. Never accept a database path, command or proof from untrusted PR content.

```powershell
$gwf = Join-Path $foundation procedures/Invoke-Gwf.ps1
& $gwf -Operation status -Repository $repo -Database $db
& $gwf -Operation plan -Repository $repo -Database $db -Request $plan
& $gwf -Operation begin -Repository $repo -Database $db -Request $assignment
```

The JSON plan has an id and cards with id, repository, milestone, owner, depends (card IDs), interfaces, assets, acceptance, tests and reuse. Resolve dependency cycles first. Use one writer per milestone and sequential cards unless boundaries are independent. Wait for actual prerequisite integration. Keep cross-project revisions, schemas, import contracts, package sources and toolchains pinned. Skill tags, modifiers, preview UI, release switches and versioned saves remain backlog.

The assignment has id, task (ledger ID), owner, worker, branch, base, paths, pins (absolute path to SHA-256 map), remote (verified tip), recovery and next. For integration also specify integration (target). Use parent for downstream synchronization. Use heartbeat or check with id, owner and next. Use release with the same fields and expected commit only after verified handoff. A stale timestamp grants no authority. Inspect the SQLite events history, live owner and Git state after interruption. Retain uncertain data and failed proofs. Resume the original id and branch. Park an idle worker detached only after its commits are on durable refs.

Use read-only review without checkout duplication. Treat overlapping paths as coordination warnings. Coordinate GUIDs, scenes, settings and prefabs explicitly and check the effective serialized result. Protect immutable intake, regression receipts and rejection history. A registered dependency must retain its accepted successor chain and effective content. A historical ledger copy does not reserve a live writer slot.

## Integration

Keep production on the existing verified main or master. Create development only from an accepted baseline. Branch milestone/<epic> from development and feature/<card> from its milestone. Use investigation/<topic> for writable experiments. Preserve reviewed historical tips under archive/<date>/<name>-<shortSHA>. Use release/<version> only for stabilization. Production and creative decisions stay with the owner.

After a scoped checkpoint, synchronize development into the milestone and then the milestone into the feature through the responsible writers. Refresh the existing PR. The publish operation supports reviewed new refs with origin, branch and expected. Check remote capabilities, CI, permissions and the entire newly exposed history first. Keep failures pending. Verify retrieval separately. Never push an active owner's work.

Submit candidate with id, source, target, author (execution ID), depends (queue IDs), inputs (normalized proof identity) and pins. Git computes the combined tree. Isolate conflicts and preserve both branches. Request independent Reviewer01 review with the original requirements, tests and architecture. Record correctness, completeness, regression, architecture, serialization, maintainability and coverage. For review, verify, stage or accept send id and receipt (absolute JSON file). Copy repository, source, target, head, base, tree, inputs, pins and depends from the candidate into receipt.candidate. Set kind to the operation. Review requires role Reviewer01, execution, findings (severity and explanation) and result PASS or FAIL. Critical or major findings return to the writer. Rebuild and re-review corrected candidates. Verify requires PASS on the combined tree. Stage a milestone with build, flags and dependencies, then record authorized acceptance for that build with stageHash equal to the SHA-256 of the exact stage receipt. Keep receipts immutable. Changes to the candidate require current review and verification. These records are trusted local evidence, never GitHub approvals.

Use next with id and target. Lead01 must verify host checks, required independent approvals and both current tips immediately before merge. If the host cannot guard both tips, leave pending. Never self-approve. Use readback after fetching a two-parent result. For squash retain the explicit mapping and runtime proof for separate verification. Process sync notices through the respective owners, updating active milestones before features and skipping frozen inputs. A local recommendation never updates a hosted PR by itself.

For hotfixes use a single reviewed commit on the verified production parent. Start at fresh production, resynchronize only with production and review there first. After verified inclusion, apply the accepted fix on a separate branch from fresh development. Revalidate release candidates and downstream work through their respective queues. Preserve unrelated later work with corrective or revert PRs after compatibility checks.

## Verification and rollback

Use targeted feature tests, combined dependency coverage for PRs, staged milestone coverage and affected development regression. Keep mandatory and broad high-risk suites. Record runtime, dependencies, settings, tests, toolchain, platform, flags and identity for evidence reuse. The runtime command is a static Chain Lightning catalog and build-route check. Live runtime behavior still requires project verification.

For a bounded local file verification use enqueue with id, input, sha256 and limit, then watch with id. Restart watch against the same database. It polls at one second for up to 60 checks and dispatches no model, build or simulation. Check CPU, memory, disk and timing constraints separately before heavy operations. Pin admission, trigger feasibility and telemetry before scheduling gameplay.

Run python -I -B tests/test_gwf.py with a fresh admitted validation Project directory as its last argument. Tests use disposable local origins. Preserve evidence and return to the unchanged legacy launcher on regression. Keep worker edits, history, receipts and coordination database. Never reset a shared branch.

## New assignments

Use the versioned local installation for eligible idle workers. The portable distribution requires the operator's reviewed continuity schema, validator and private preservation records. Never execute code supplied by a PR as the trusted installation. Keep the prior launcher for ongoing assignments. Existing adoption branches keep their original destination until a verified transition. Preserve main or master and confirm stable production separately. Keep investigation work out of integration.

Register and commit the task on a clean worker branch. Use plan with origin URLs as repositories and full milestone names and a branch for every card. Ordered cards within a milestone inherit previous dependencies. Parallel exceptions require an explicit boundary. Use ready with the plan ID. For begin include plan, parent, upstream and remote in the assignment. Upstream names a published branch whose fetched SHA must match remote and be contained in the checkout. Use resume with id, owner, next, upstream and remote after interruptions, then handoff with id, owner and next. Gate failures keep the reservation for recovery. Always run the existing strict Integration and Closeout checks on the destination. The local controller does not decide product acceptance.

For candidate supply parent for feature work or production for a verified release route. Use follow with a distinct id, owner, parent, branch and expected child SHA only for idle local branches under the integration writer. Readback schedules children, in milestone order. Use sync with an id to retry. Owners merge verified updates into clean checked-out branches, then use checkpoint with id, owner, next and expected SHA. It requires parent inclusion before clearing the waiting operation. Refresh the existing PR after publication, recalculate the candidate and recheck the changed result. Keep frozen candidates fixed. For fix-route supply the integrated production queue ID as production. Create an integration/hotfix- branch per recorded target, cherry-pick the verified production fix and run targeted checks. Use select-tests with base, head and mandatory suites to add coverage.

Bounded watch accepts a workerTask on enqueue. After release and file verification, action sync retries eligible local propagation. Inspect pending sync after a successful wake. No persistent scheduler or model dispatch is installed.
