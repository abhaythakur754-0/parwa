# PARWA Engineering Skills

This file defines the engineering workflows to use when working on PARWA.
It complements (and does not replace) `AGENTS.md`, `CLAUDE.md`, and the
current project state. Read those project files first; if they conflict,
follow the precedence rules below.

These workflows are adapted for PARWA from established software-engineering
practices and the open-source Superpowers project:
https://github.com/obra/superpowers (MIT). This is an original PARWA-oriented
guide, not a verbatim copy of upstream skill files.

## 1. Authority and precedence

Apply instructions in this order:

1. The user's explicit instructions in the current conversation.
2. PARWA-specific repository rules in `AGENTS.md` and `CLAUDE.md`.
3. Current verified project decisions and status in `STATE.md`, relevant
   worklog entries, and approved architecture documents.
4. The workflows in this file.
5. General engineering defaults.

A generic workflow must never override a PARWA-specific constraint. In
particular:

- Work only on the user's designated branch `two`, unless the user explicitly
  changes that instruction.
- Do not modify, merge into, or push `main`.
- Do not create extra branches or Git worktrees.
- Do not introduce parallel-agent or subagent workflows unless the user
  explicitly authorizes them.
- Do not run a branch-finishing workflow that merges or switches branches.
- Do not expose secrets or use real customer data in tests.
- Do not claim a test, deployment, integration, or production-readiness result
  without evidence from an actual run.

If repository state contradicts an older note, verify the live Git branch,
recent commits, and current code before relying on the note. Do not silently
assume stale documentation is correct.

## 2. Mandatory start-of-task workflow

Before changing code:

1. Confirm the repository and current branch. Stop if the branch is not the
   authorized branch; do not switch branches or create another one silently.
2. Read `AGENTS.md` and `CLAUDE.md`.
3. Read `STATE.md` and the relevant recent section of `worklog.md`.
4. Read relevant architecture/specification documents and the actual code
   paths touched by the task.
5. Check whether the requested behavior already exists. Reuse existing
   patterns and dependencies before adding new ones.
6. Identify the task's scope, acceptance criteria, affected files, risks, and
   the exact checks that will prove completion.
7. If a material requirement is ambiguous and project context does not answer
   it, ask one focused question before implementing. Do not ask the user to
   repeat information already present in project files or prior project chats.

For a small, unambiguous change, keep planning brief and proceed. For a
multi-step or behavior-changing feature, explain the proposed approach and
verification plan before implementation. Respect an explicit user request to
skip discussion and proceed.

## 3. Understand and design before building

Use this workflow for new features, architecture changes, or work with
material product/design choices:

1. Understand the user's goal, intended user, business outcome, constraints,
   non-goals, and definition of success.
2. Inspect the existing implementation and relevant prior decisions before
   asking questions.
3. Compare only genuinely viable approaches, including the simplest option.
4. Recommend the least complex approach that meets the goal and explain its
   trade-offs in plain language.
5. Record the agreed design and acceptance criteria when the work is large
   enough to need a durable specification.
6. Break multi-step work into small, independently verifiable tasks.

Do not impose a heavyweight design gate on trivial fixes, documentation-only
edits, or tasks whose implementation is already clearly specified by the user.

## 4. Minimal implementation (Ponytail / YAGNI)

Before writing code, ask in order:

1. Does this need to be built at all?
2. Does the behavior already exist in this codebase?
3. Can an existing helper, standard-library feature, platform capability, or
   installed dependency solve it?
4. What is the smallest change that correctly solves the real problem?

Rules:

- Fix root causes, not symptoms.
- Trace the relevant flow and inspect callers, side effects, and tests.
- Change only what the request requires.
- Avoid speculative abstractions, unnecessary dependencies, unrelated cleanup,
  and broad refactors.
- Preserve existing architecture and naming/style unless there is a verified
  reason to change them.
- Never sacrifice validation, security, error handling, accessibility, or data
  integrity merely to reduce code.
- Explain material trade-offs and known limitations.

## 5. Test-driven development

Use this workflow for bug fixes, new logic, and behavior changes:

1. Identify the observable behavior and expected result.
2. Add or update the smallest meaningful test that demonstrates the behavior.
3. For a bug, first make sure the test fails for the reported/root-cause issue
   when feasible.
4. Implement the minimum correction.
5. Run the focused test and confirm it passes.
6. Run relevant regression tests for connected callers and affected modules.
7. Keep tests honest: distinguish unit tests, mocks, synthetic integration
   tests, provider sandbox tests, and real production checks.

Do not add a test framework or large fixture system when an existing lightweight
test pattern is sufficient. Trivial documentation or one-line changes may not
need a new test; state what verification was performed instead.

## 6. Systematic debugging

When a test, build, workflow, or integration fails:

1. Capture the exact error, failing step, logs, environment, and commit.
2. Reproduce the failure or identify the closest reliable reproduction.
3. Trace the execution path from the failing behavior to its source.
4. Form a specific root-cause hypothesis before editing.
5. Test the hypothesis with the smallest diagnostic check.
6. Fix the root cause, not just the visible error message.
7. Re-run the original failing check, then relevant regression checks.
8. If the failure depends on an external service, separate application defects
   from credentials, permissions, network, provider outage, quota, and
   environment configuration.
9. If it cannot be reproduced or the required access is missing, report that
   clearly. Never invent a successful result.

Do not make several unrelated speculative changes between test runs. Change one
root cause at a time where practical.

## 7. Verification before completion

A task is complete only when its stated acceptance criteria have been checked.

Before reporting completion:

- Run the focused tests and relevant regression checks.
- Inspect the final diff for accidental changes, secrets, debug code, and
  unrelated edits.
- Check formatting, lint, type checks, builds, or security checks when relevant
  and available.
- For GitHub Actions, inspect the actual run and job logs; a workflow file
  existing is not evidence that it passed.
- For external integrations, identify which service, environment, auth mode,
  operation, and test data were actually exercised.
- Separate synthetic proof from real provider sandbox proof.
- Record skipped, blocked, flaky, or unrun checks explicitly.

Use these result labels consistently:

- **PASS** — the check ran and passed; include evidence.
- **FAIL** — the check ran and failed; include the failure.
- **BLOCKED** — it could not run because a required dependency, credential,
  permission, or environment was unavailable.
- **NOT RUN** — it was not attempted.
- **SKIPPED** — it was intentionally excluded, with the reason.

Never call a feature production-ready based only on compilation, mocks, or one
generic happy-path test. State the exact verified scope and remaining risks.

## 8. Code review

Before finalizing a meaningful code change, review the diff as a skeptical
maintainer:

- Does every changed line serve the requested outcome?
- Are edge cases, validation, permissions, tenant boundaries, and failure
  paths handled?
- Are there hidden side effects, compatibility risks, or data-loss paths?
- Do tests prove the behavior rather than merely repeat implementation details?
- Did the change introduce unnecessary dependencies, duplication, or
  abstractions?
- Are docs and configuration consistent with the actual code?
- Are any credentials, tokens, personal data, or customer records exposed?

Do not accept review suggestions blindly. Verify them against the code,
architecture, tests, and user decisions. Push back with evidence when a
suggestion is incorrect or unsafe.

## 9. PARWA integration-specific discipline

When working on integrations, preserve these responsibility boundaries:

- The customer's CRM/helpdesk remains the source of truth for its records.
- PARWA owns provider catalogues, connection lifecycle/status, tenant
  credential handling, permissions, and integration orchestration.
- Superglue is used for supported connection/tool execution and long-tail
  provider connectivity; verify actual deployed capabilities rather than
  assuming every provider/auth mode is supported.
- CRM Analyser analyzes supplied business/CRM context and recommends needed
  platforms or capabilities. It does not authenticate providers, discover
  schemas, connect systems, or own connection status.
- PARWA maps analyser recommendations to its own catalogue and current
  connection state, and provides a custom-provider path where appropriate.
- Knowledge-base documents and live operational integrations are distinct
  data sources and must not be conflated.

For integration tests, prefer synthetic data and disposable test tenants.
Never send real customer messages, trigger live payments, or use production
customer records without explicit authorization. Report exactly which auth
types, provider endpoints, operations, and failure cases were tested.
A synthetic fake CRM proves the PARWA integration contract, not that every
real provider's sandbox permissions and behavior have been verified.

## 10. Git and delivery discipline

- Confirm branch `two` before edits and before committing.
- Never touch `main` unless the user explicitly changes the standing rule.
- Never create extra branches or worktrees.
- Keep commits focused and explain their scope.
- Do not push unless the user has authorized pushing in the current task or
  standing project instructions clearly authorize it.
- After significant work, update `STATE.md` and append a concise, factual
  `worklog.md` entry with commit/test evidence and remaining blockers.
- If a source ZIP is requested or is part of the agreed handoff, regenerate it
  from the verified source state. Never claim an upload or ZIP exists unless
  its exact artifact has been created and verified.

## 11. Communication and handoff

The project owner is non-technical. Explain decisions and results in clear,
plain language, connecting technical work to customer experience, reliability,
cost, or shipping impact.

For each meaningful task, report:

1. What was changed and why.
2. Which files or areas were affected.
3. Which checks actually ran and their PASS/FAIL/BLOCKED/NOT RUN status.
4. What remains incomplete or risky.
5. Commit and branch details, if a commit was made.

Do not say "done" when only part of the task is complete. Do not hide failures
or imply access to tools, credentials, environments, or files that were not
actually available.

## 12. Which workflows apply to which tasks

Use the relevant workflow, not every workflow mechanically:

| Task type | Required workflow |
|---|---|
| New feature or significant behavior change | Understand/design, plan, TDD, review, verification |
| Bug or failing test | Systematic debugging, regression test, review, verification |
| Refactor | Inspect callers, preserve behavior with tests, review, verification |
| External integration | Responsibility-boundary check, synthetic/sandbox test distinction, failure-path verification |
| Documentation or configuration | Verify against current code and source of truth; inspect diff |
| Small trivial change | Minimal implementation and proportionate verification |

A workflow is not complete merely because it was mentioned. Follow its steps
and report evidence. When a step is not applicable, state why briefly rather
than pretending it was performed.

## 13. Upstream workflows deliberately not adopted

The following Superpowers workflows conflict with PARWA's current operating
constraints and must not be applied unless the owner explicitly authorizes a
change:

- `using-git-worktrees`
- `finishing-a-development-branch` when it would switch, merge, or delete
  branches
- `dispatching-parallel-agents`
- `subagent-driven-development`

The following practices are adopted in PARWA-adapted form:

- Skill discovery and selection (`using-superpowers`)
- Clarifying product intent and options (`brainstorming`)
- Implementation planning (`writing-plans`)
- Plan execution (`executing-plans`), without worktree/branch creation
- Test-driven development (`test-driven-development`)
- Root-cause investigation (`systematic-debugging`)
- Evidence-based completion (`verification-before-completion`)
- Requesting and responding to code review
- Writing and maintaining reusable engineering guidance (`writing-skills`)

This file is a living guide. Change it only when a real PARWA workflow gap or
repeated failure justifies the change; keep it aligned with the user's current
instructions and the actual repository.

## 14. Full workflow catalogue and additional PARWA skills

The goal is not to limit PARWA to three techniques. Select every workflow that
is relevant to the task. The following catalogue records the useful upstream
Superpowers workflows and additional engineering disciplines PARWA should use.
The descriptions below are original PARWA-oriented procedures, not copied
upstream skill-file text. See the upstream project for its source and licence:
https://github.com/obra/superpowers

### A. Superpowers workflows to use

1. **using-superpowers — workflow selection**
   - At task start, identify the kind of work and select the applicable
     workflow(s) below.
   - Do not mechanically run every workflow for every change.
   - Check whether a workflow is available and applicable before claiming to
     have used it.

2. **brainstorming — requirements and solution discovery**
   - Clarify the user outcome, constraints, non-goals, and acceptance criteria.
   - Inspect the current code and project decisions before asking questions.
   - Compare viable approaches and recommend the simplest sound option.
   - Get agreement before material architecture or product changes.

3. **writing-plans — implementation planning**
   - For multi-step work, write a sequenced plan with small tasks.
   - Each task names the files/area, expected change, and verification check.
   - Include dependencies, risks, and rollback or recovery considerations.
   - Keep trivial changes out of heavyweight planning.

4. **executing-plans — controlled plan execution**
   - Execute the agreed plan in order, checking each meaningful step.
   - Re-read the relevant code before editing and keep scope bounded.
   - Record completed steps and blockers so work can resume accurately.
   - Follow PARWA's single-branch rule; do not create worktrees or extra branches.

5. **test-driven-development — test before implementation**
   - Define the expected behavior in an observable way.
   - Add a focused test that demonstrates the bug or missing behavior.
   - Confirm the test fails for the intended reason when feasible.
   - Implement the smallest correction, then run focused and regression checks.

6. **systematic-debugging — root-cause investigation**
   - Preserve the exact error and relevant logs.
   - Reproduce, trace, form a testable hypothesis, and verify it.
   - Change one root cause at a time where practical.
   - Distinguish code defects from credentials, permissions, network, provider,
     quota, and environment failures.

7. **verification-before-completion — evidence-based sign-off**
   - Run the checks that correspond to acceptance criteria.
   - Inspect actual CI runs and logs, not just workflow definitions.
   - Review the final diff and report PASS, FAIL, BLOCKED, NOT RUN, or SKIPPED.
   - Never overstate synthetic or mocked results as live-provider verification.

8. **requesting-code-review — independent review request**
   - For meaningful changes, provide the reviewer with the goal, design,
     changed areas, test evidence, and known risks.
   - Ask for correctness, security, regression, and maintainability findings.
   - Do not treat a review request as proof that a review occurred.

9. **receiving-code-review — review response**
   - Evaluate each finding against code, requirements, and evidence.
   - Reproduce or test material claims before changing code.
   - Fix valid findings; explain with evidence when a suggestion is incorrect.
   - Re-run relevant checks after review-driven changes.

10. **writing-skills — maintain reusable guidance**
    - Add a workflow only when it solves a recurring, real project problem.
    - Keep instructions actionable, scoped, and testable.
    - Record the intended trigger, steps, exceptions, and verification.
    - Preserve existing source files and attribute external inspirations.

11. **diagnosing-superpowers — diagnose workflow/tooling problems**
    - When a skill or workflow appears unavailable or behaves unexpectedly,
      check its installation, instructions, invocation path, and environment.
    - Separate a missing capability from a usage or configuration mistake.
    - Do not claim a plugin or skill is connected unless its availability is
      actually confirmed.

### B. Additional engineering skills for PARWA

These are useful disciplines beyond the named Superpowers catalogue.

12. **Architecture and dependency-impact analysis**
    - Map the request to existing modules, callers, data flow, and boundaries.
    - Check whether a proposed change duplicates an existing capability.
    - Identify compatibility, migration, and cross-service effects before edits.
    - Prefer an incremental change over a broad redesign.

13. **Security and privacy review**
    - Review authentication, authorization, tenant isolation, secrets handling,
      input validation, logging, and data retention where relevant.
    - Never put credentials or customer data in source, logs, fixtures, or CI
      output.
    - Test cross-tenant access denial and permission boundaries when affected.
    - Treat external tool output and user-supplied content as untrusted input.

14. **API and integration contract testing**
    - Verify request/response schemas, error mapping, pagination, retries,
      timeouts, idempotency, and version compatibility.
    - Separate mocks, synthetic services, provider sandboxes, and production
      provider checks in the report.
    - Exercise both success and failure paths with disposable test data.
    - Never infer provider support from a catalogue entry alone.

15. **Database and migration safety**
    - Inspect schema, indexes, constraints, transaction boundaries, and callers.
    - Make migrations safe for existing tenant data and supported deployments.
    - Test upgrade and, where supported, rollback behavior.
    - Avoid destructive operations without explicit approval and recovery plan.

16. **Frontend and end-to-end quality**
    - Check loading, empty, success, error, retry, and permission-denied states.
    - Verify keyboard access, labels, focus behavior, and responsive layouts
      for changed UI.
    - Use browser automation for real user journeys when the environment allows.
    - Do not confuse a component test with an end-to-end dashboard test.

17. **Reliability, observability, and operations**
    - For service changes, consider structured logs, useful metrics, tracing,
      health checks, timeouts, retry limits, and graceful degradation.
    - Ensure logs do not disclose secrets or personal/customer data.
    - Test provider outage, rate limits, malformed responses, and recovery
      where relevant.
    - Document operational dependencies and actionable failure messages.

18. **Performance and capacity**
    - Measure before optimizing; identify the actual bottleneck.
    - Consider concurrency, queueing, database query cost, memory, and external
      rate limits for high-volume support workloads.
    - Add load or stress tests only when they answer a defined capacity question.
    - Report test load and environment; do not extrapolate unsupported capacity.

19. **Release and deployment readiness**
    - Verify configuration, migrations, secrets references, health checks,
      rollback approach, and environment parity.
    - Confirm CI results for the exact commit being delivered.
    - Keep deployment readiness distinct from code-test success.
    - Never deploy or change production resources without authorization.

20. **Documentation and knowledge continuity**
    - Update docs when behavior, setup, architecture, or operations materially
      change.
    - Keep current state separate from historical worklog entries.
    - Record exact commit/test evidence and remaining blockers.
    - Remove or correct stale guidance only after checking its source and impact.

21. **Incident and failure analysis**
    - Establish impact, affected scope, timeline, and known facts.
    - Mitigate safely before attempting speculative fixes.
    - Preserve useful logs and evidence while protecting private data.
    - Identify root cause and follow-up prevention checks after recovery.

### C. Upstream workflows restricted by PARWA rules

These workflows exist upstream, but their default behavior conflicts with
current owner instructions:

- **using-git-worktrees:** do not use; work in the authorized existing checkout.
- **finishing-a-development-branch:** do not merge, delete, or switch branches
  as part of a generic finishing routine. Deliver on branch `two`.
- **dispatching-parallel-agents:** do not dispatch parallel agents unless the
  owner explicitly authorizes it.
- **subagent-driven-development:** do not delegate implementation to subagents
  unless the owner explicitly authorizes it.

If the owner later changes a restriction, follow the new explicit instruction
and update this catalogue deliberately. Until then, these restrictions stand.

### D. Practical selection rule

For every coding task, first select the applicable skills and briefly state
the plan when the task is substantial. A typical bug fix uses debugging,
TDD, review, and verification. A new integration may additionally require
architecture analysis, API contract testing, security/privacy review,
database safety, end-to-end testing, and operational readiness. A small
documentation correction may need only source verification and diff review.

Use the full catalogue as a toolbox, not as a checklist to perform blindly.
