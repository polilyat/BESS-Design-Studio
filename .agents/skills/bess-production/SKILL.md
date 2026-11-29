---
name: bess-production
description: Develop and verify a BESS Design Studio Windows release candidate using ECC planning, architecture, end-to-end testing and independent final review. Use when Codex owns delivery across desktop, engineering core and packaging.
---

# BESS production delivery

Developer workflow for Codex. Start from the repository root. Read SYSTEM_DESIGN.md sections 1.1–1.4, docs/DESIGN_WORKSPACE.md and docs/QUY_TRINH_NGHIEM_THU.md. Preserve concurrent work and use a separate clean worktree per coding agent. Keep existing user model choices and weekly stop limit.

The references directory contains seven role and skill documents from Affaan Mustafa's ECC v2.1.0, commit 4da6deac1888690e7fb8572d097ee23db630f7a0, with its MIT license. These are on-demand role briefs for the host's available agents. Project acceptance rules govern the timing of final review.

1. **Scope and baseline.** Use [planner](references/planner.md) to map every intended commercial claim to evidence, dependencies, owner and acceptance case. Inspect what the current build actually supports. Run its normal desktop entry point, record the build identity and reproduce workflow friction before editing. Estimate work remaining and revise the estimate after baseline.
2. **Design and implement.** Use [architect](references/architect.md) for changes crossing UI, backend, worker or storage. Implement general project creation and versioned engineering contracts. Exercise CAD, SLD, thermal, adjacent Chat and export. For visual hierarchy consult the Unslop design study (https://github.com/heydamir/unslop); preserve approved product colors and use real engineering objects as visual focus. Implement each change through its normal entry point.
3. **Verify.** Use [verification loop](references/verification-loop.md), [E2E role](references/e2e-runner.md) and [E2E techniques](references/e2e-testing.md). Select supported host tools. Follow the repository's build and native Windows acceptance procedures. Run two independent projects on the packaged candidate, both approval/hold paths, revision conflict, undo/reopen, and compare UI/API/export units, values and IDs. Mark unexecuted checks explicitly.
4. **Package and recover.** Use [deployment patterns](references/deployment-patterns.md) and docs/STUDIO_WINDOWS_BUILD.md. Verify installation, upgrade and restore on the target environment, ownership of temporary data, and traceability of signed project packages. Treat publication and other external actions as separate decisions.
5. **Independent review after completion.** Once implementation is frozen and all three QA layers have evidence, give [code reviewer](references/code-reviewer.md) and the diff/commit/build/evidence matrix to an independent read-only reviewer in the main task. Reviewers return substantiated findings and retest scope. An engineering conclusion requires domain evidence. Release claims and commercial authorization follow SYSTEM_DESIGN.md. Stop at the weekly limit with a resumable checkpoint.
