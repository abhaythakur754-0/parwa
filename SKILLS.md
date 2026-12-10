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
