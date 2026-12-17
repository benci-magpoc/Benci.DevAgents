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
