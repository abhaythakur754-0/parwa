# ECC — Engineering Workflow for PARWA

**Purpose:** A durable, ECC-inspired operating playbook for AI coding agents and human contributors working in this repository. It adapts useful engineering practices from [Everything Claude Code (ECC)](https://github.com/affaan-m/everything-claude-code) to PARWA's architecture and constraints. It is not an installation of ECC and does not imply that native hooks, independent subagents, or automatic background learning are available.

This file complements `CLAUDE.md` and `AGENTS.md`. Read all three before substantive repository work. Follow the user's explicit instructions, project-specific safeguards, and security requirements; this playbook does not authorize broader changes.

## 1. Standard task loop

For each coding task, follow this cycle. Scale the depth to the risk and size of the change; do not turn a one-line documentation correction into a full-repository audit.

1. **Understand the request.** Restate the intended outcome internally, identify assumptions, inspect the current repository state, and check whether the requested capability already exists.
2. **Trace before changing.** Read the relevant code, callers, tests, configuration, and documentation. For source-code changes, read the relevant modules, trace their callers and data flow, inspect existing tests and configuration, and identify affected paths before editing. Use repository search and the available source files directly; do not block a task on an unavailable optional analysis tool.
3. **Set a small plan.** Identify the smallest affected surface, expected behavior, risks, and the checks that will prove the change is correct.
4. **Test the behavior.** For a bug, create or identify a regression test that fails for the reported cause. For a feature or non-trivial behavior change, define the success check before implementation. Reuse existing fixtures and patterns.
5. **Implement minimally.** Fix the root cause, not only the visible symptom. Prefer existing helpers and dependencies. Avoid unrelated refactors, speculative abstractions, and duplicate implementations.
6. **Review the result.** Inspect the complete diff and assess correctness, maintainability, security, tenant boundaries, failure handling, and user impact as applicable.
7. **Verify.** Run the narrowest relevant test first, then broader checks required by the affected surface. Check formatting, lint, types, build, integration, browser, and security tests where relevant. Do not claim a check passed unless it actually ran and passed.
8. **Record durable knowledge.** Update the relevant runbook, architecture note, test, or audit tracker when the change affects how the product is operated or understood. Do not create duplicate documentation just to repeat existing information.

## 2. Review lenses

Use these as deliberate review passes. They are perspectives for a reviewer; they are not proof that separate agents ran.

- **Architecture / senior-engineer pass:** Is the change in the correct layer? Does an existing component already solve it? Are boundaries between PARWA and Jarvis preserved?
- **Security pass:** Check authentication and authorization, tenant isolation, secrets handling, input validation, database permissions, RLS, credential lifecycle, logging, and failure paths whenever the change touches those areas.
- **QA pass:** Check normal, invalid, empty, expired, duplicate, retry, and failure cases that apply. Ensure a regression test would catch the original failure.
- **Product pass:** Confirm the behavior supports the customer-care product promise and does not silently add cost, operational burden, or misleading user-facing claims.

Do not claim independent or parallel subagent review unless the environment actually ran separate agents and returned their findings.

## 3. PARWA engineering guardrails

- **Respect the two pipelines.** Keep the PARWA customer-care pipeline and Jarvis admin/monitoring pipeline separate. Trace the current implementation before changing either.
- **Protect tenant boundaries.** Every data lookup, tool call, integration, background task, and restore path must preserve tenant scoping and least privilege.
- **Treat integrations as real external systems.** Do not mark a provider connected or credentials verified based only on local configuration or a simulated response. Validate through the actual provider flow when the environment permits; otherwise state what remains unverified.
- **Protect credentials and customer data.** Never put secrets, access tokens, private customer data, or production database contents in source control, logs, test fixtures, or chat. Use placeholders in examples.
- **Separate automated tests from operational proof.** Mocked tests and green CI do not prove that live OAuth, S3 uploads, scheduled jobs, production backups, or disaster recovery work. Record real-world verification separately.
- **Preserve recovery safety.** For backup/restore, migration, credential-encryption, and destructive data work, establish a safe backup and an isolated validation path before touching production data.
- **Keep customer-facing claims evidence-based.** Do not label a feature production-ready merely because it builds or passes unit tests.

## 4. Testing and verification policy

Choose checks based on the change, not by blindly rerunning every test in the repository.

- Run the smallest relevant regression test first.
- Run the relevant module or service suite after the focused test passes.
- Run broader backend, frontend, integration, security, build, or end-to-end suites when the changed surface warrants them.
- For database, authentication, tenant isolation, integrations, billing, or restore changes, include the applicable authorization and cross-tenant negative cases.
- For deployment or infrastructure changes, verify the actual target environment and runtime configuration where access exists.
- After pushing, verify GitHub Actions for the exact commit SHA being reported. A previous green run does not validate a newer commit.
- If a tool, dependency, secret, environment, or permission prevents a check, record the exact blocker and mark the check **not run** or **unverified**. Never convert a skipped check into a pass.
- Avoid repetitive audits. Consult the existing test results and audit tracker, reuse valid evidence, and rerun only what changed or what has become stale.

## 5. Git and change discipline for PARWA

- Work directly on `main`; do not create branches unless the user explicitly authorizes a branch for that task.
- Inspect the current branch, working tree, and latest commit before editing or pushing.
- Do not overwrite concurrent work. Re-fetch the target file or state if its version may have changed.
- Test locally before pushing whenever the required local environment is available.
- Keep commits focused and explain what was changed and what was verified.
- Do not force-push, rewrite shared history, or perform destructive Git operations without explicit authorization.
- If local execution is unavailable, say so clearly. Do not describe GitHub-only inspection as local testing. Do not push unverified implementation changes unless the user explicitly authorizes that alternative.

## 6. Tool and environment honesty

Use only tools that are actually available and authorized in the current environment.

- Do not claim terminal, filesystem, browser, cloud-console, or production access unless the relevant tool is connected and a successful operation confirms it.
- Do not claim work continued in the background. Complete the available work in the current session or state what is blocked.
- A role-based review by one assistant is not equivalent to genuinely independent reviewers.
- A CI result proves only the checks that ran in that workflow. State the scope of the evidence.
- Never ask the user to paste passwords, API secrets, private keys, access tokens, or production credentials into chat.

## 7. Progress and completion reporting

For multi-step work, give a brief plan and meaningful updates. Keep the user informed without repeating completed work or cycling through the same checklist.

At completion, report:

1. **Changed:** exact files or behavior changed.
2. **Verified:** exact commands/checks run and whether they passed.
3. **Not verified:** important checks blocked by missing access, environment, credentials, or external systems.
4. **Repository state:** branch and commit SHA, and CI result for that SHA when applicable.
5. **Next blocker:** only the smallest concrete next action, if one remains.

Use precise status labels such as **passed**, **failed**, **not run**, and **unverified**. Production readiness is a conclusion supported by evidence, not a default status.

## 8. Documentation and continuity

- Treat repository documentation and tests as the durable project memory across chats and contributors.
- Before repeating a task, inspect the current implementation, commit history, tests, and audit tracker to determine what is already complete.
- Update existing documentation in place when possible. Keep one authoritative tracker for each audit or operational stage.
- Record decisions, limitations, and follow-up actions without copying secrets or sensitive production data.
- Do not assume an AI assistant's conversational memory is a substitute for repository instructions or committed project documentation.

---

**Reference:** [Everything Claude Code (ECC)](https://github.com/affaan-m/everything-claude-code). This playbook is a PARWA-specific adaptation of workflow ideas, not a claim that ECC itself is installed or running here.
