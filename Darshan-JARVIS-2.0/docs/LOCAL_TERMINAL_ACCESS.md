# Local terminal access for DARSHAN JARVIS development

The GitHub connection lets ChatGPT inspect and change repository files on GitHub. It does not grant this browser chat direct access to a terminal running on your Rocky Linux laptop.

For local files, terminal commands and test execution, use the official Codex CLI. It runs on your computer and can authenticate with your ChatGPT account; an API key is not required for ChatGPT-account sign-in. Usage limits depend on the plan.

## Install on Rocky Linux

```bash
curl -fsSL https://chatgpt.com/codex/install.sh | sh
```

Open a new terminal if the `codex` command is not on PATH, then:

```bash
codex login
```

Complete the browser sign-in with your ChatGPT account. ChatGPT Go includes Codex with plan-specific usage limits. API-key sign-in is optional and uses separate API billing.

## Open the JARVIS repository with approvals enabled

```bash
cd ~/Works/Darshan-JARVIS-2.0
codex --sandbox workspace-write --ask-for-approval on-request
```

Inside Codex, use `/permissions` to review the active permission profile. The recommended setting is workspace-write with on-request approvals. This allows changes inside the selected repository and asks before actions outside the workspace or other restricted operations.

Do not use `--dangerously-bypass-approvals-and-sandbox` or `--yolo` on your daily-use laptop.

## Keep GitHub and local work in sync

The ChatGPT GitHub connection and Codex CLI are separate clients:

- ChatGPT can inspect repository branches and pull requests through the GitHub connection.
- Codex CLI can edit and test the working tree on your laptop.
- To make local changes visible in GitHub, commit them to a branch and push using your normal GitHub SSH or `gh auth login` credentials.
- Do not paste GitHub personal access tokens, Codex auth files or JARVIS `.env` secrets into chat or commit them to the repository.

The current ChatGPT GitHub connection can review the pushed branch and CI run.
