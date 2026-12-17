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
