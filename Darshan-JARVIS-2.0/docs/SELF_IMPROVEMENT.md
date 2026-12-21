# JARVIS Self-Improvement and GitHub Approval

## Purpose

JARVIS can run a read-only self-audit, prepare a one-file GitHub patch proposal, show the complete diff and apply that exact diff to the existing feature branch after the user explicitly approves it.

This is not unrestricted self-modification. JARVIS cannot silently write its own source, commit to the default branch, modify secrets, or change a file after the proposal was reviewed.

## User flow

1. Ask JARVIS to "fix yourself", "audit yourself" or "find bugs in your own code", or open the **Self-Modification** workspace.
2. JARVIS routes the request to a self-audit plan. The user approves running the checks.
3. The audit runs Python unit tests, Python compilation, Electron main JavaScript syntax, dashboard JavaScript syntax, shell syntax for every script and Git whitespace checks. It also reports the current branch and working-tree status.
4. To prepare a source change, provide the repository-relative path, reason and proposed complete file content in the GitHub patch form. The backend fetches the current feature-branch file, computes a unified diff and stores a local pending proposal. No GitHub write happens at this stage.
5. Review the full diff, path, reason and branch. Click **APPROVE & PUSH THIS PATCH** only for the exact change you want.
6. The backend verifies the proposal ID, exact approval phrase, unchanged source blob SHA, repository and target branch, then creates one GitHub Contents API commit.
7. GitHub Actions runs against the updated branch / draft PR. Review the CI result and PR diff before merging.

## Protected target

- Repository: `Darshan-electronics/Works`
- Branch: `jarvis/reliability-foundation`
- Default branch `main` / `master`: prohibited
- Only files under `Darshan-JARVIS-2.0/` with approved source/documentation extensions are eligible.
- `.env`, virtual environments, node_modules, workspace data, models, logs, credentials, keys and generated runtime data are blocked.
- One file per proposal; each patch has its own separate approval.
- The source file's GitHub blob SHA is checked again at approval time. If another commit changed the file after proposal creation, the patch is rejected and must be regenerated.
- Approval IDs are single-use. Rejected or applied proposals cannot be replayed.
- The GitHub token is never stored in proposal records or emitted in logs/responses.

## GitHub authentication

The service first reads `GITHUB_TOKEN` from the local process environment / JARVIS `.env`. If not present, it attempts to use GitHub CLI's encrypted credential store via `gh auth token`.

Recommended setup:

```bash
gh auth login
gh auth status
```

The authenticated GitHub identity needs write access to repository Contents on `Darshan-electronics/Works`. For a fine-grained token, grant access only to this repository and the **Contents: Read and write** permission. Do not paste tokens into ChatGPT, JARVIS prompts, source files or Git commits.

If using a token in `.env`, keep the file local, ignored by Git and readable only by your account. Never share the token value.

## API

All routes require the JARVIS bearer token:

- `GET /self-improvement/status` — repository, branch, auth availability and pending count.
- `POST /self-improvement/audit` — fixed read-only checks; no source edits or GitHub writes.
- `POST /self-improvement/proposals` — prepare one-file proposal with `path`, `reason`, `new_content`.
- `GET /self-improvement/proposals` — list pending GitHub proposals.
- `GET /self-improvement/proposals/{id}` — get proposal metadata and diff.
- `POST /self-improvement/proposals/{id}/decision` — reject or approve; approval requires the exact phrase shown by the server.

## Current limitation

The approval and application path is implemented, but autonomous code-writing from a broad natural-language goal is not considered reliable enough to run without review. The first self-audit is read-only. A proposed file body must be supplied through the proposal form or a future code-review agent that generates a patch from a specific finding. No claim is made that every bug has already been identified or fixed.

After every approved commit, review CI and the GitHub PR. Keep PR #1 in draft until the target Rocky Linux installation and regression tests have been checked.
