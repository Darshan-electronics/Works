# JARVIS Project Engineer

Project Engineer is the codebase-level debug/repair workflow behind Text Chat **PLAN / DEBUG / EXECUTE**, Voice Mode and the Engineering Workbench Copilot.

## What happens when you ask JARVIS to debug or change code

1. Natural-language requests such as "there is some error in the project", "debug the voice recognition code", "fix this bug" or "change the master code" route to the `project_engineer` agent tool.
2. JARVIS walks the full `Darshan-JARVIS-2.0/` source tree, indexing eligible code, tests, documentation and configuration files. It excludes generated/runtime trees, dependency folders, model files, environment files, credentials, logs and workspace data.
3. It parses every eligible Python source file for syntax errors, searches source contents for identifiers/terms from the request, inspects a bounded set of the most relevant entry points and tests, and includes the full file inventory in its analysis context.
4. The configured model receives the user's exact request plus the selected code context and proposes up to four complete file replacements. It may return no patch when the request is vague or there is not enough evidence; it must not invent a requirement.
5. The dashboard shows the complete bounded unified diff in Permission Guardian. No file changes before the user approves that exact proposal.
6. After approval, the backend verifies the feature branch, confirms that each target file still matches its original SHA-256, refuses files with pre-existing Git changes, writes only the approved existing source files, then runs the normal JARVIS self-audit.
7. If post-change checks fail, every touched file is restored from its captured original content. If the checks pass, the files remain changed locally and uncommitted so the user can inspect `git diff`.

## Example prompts

- "There is some error in the JARVIS project. Find it and fix it."
- "Debug the voice recognition failure. Trace it through the UI, API, speech service, dependencies and tests."
- "The Text Chat request returns HTTP 500. Find the root cause and prepare a repair."
- "Change the master code so the Engineering Copilot uses the project-aware agent."
- "Review the full project and identify why this test is failing: [paste traceback]"

For a specific runtime error, include the complete traceback and the action that caused it. For a requested feature, state the expected behaviour and current behaviour. If there is no evidence or acceptance criterion, Project Engineer reports its findings and asks for more detail rather than making a speculative code rewrite.

## Scope and constraints

- The scan root is the local `Darshan-JARVIS-2.0/` project. It scans up to 700 eligible source/documentation/config files and reports whether the inventory was truncated.
- The model gets a bounded context of selected relevant files, test files and project-wide search hits; it does not receive generated dependencies, environment files or private runtime data.
- Only files selected into the inspected context can be included in a patch.
- Up to four existing files may be changed per proposal; each file and the total diff are size-limited.
- File types are allowlisted. New files, deletions, renames, symlinks, secrets, environment files, credentials and dependency/runtime folders are not supported by this repair path.
- Local repair is restricted to the `jarvis/reliability-foundation` feature branch. The default `main`/`master` branch is never modified.
- A changed target file with uncommitted Git changes is rejected. JARVIS will not overwrite existing user changes.
- No arbitrary shell command is generated or executed. The post-change tests come from the existing fixed self-audit runner.
- The approved patch is applied only to the local checkout. It is not committed or pushed automatically; inspect the diff and commit/push it deliberately.
- Source review is local-only by default when `AI_PROVIDER=ollama`. If a cloud provider is selected, JARVIS refuses to send source code to it unless `JARVIS_ALLOW_CLOUD_CODE_REVIEW=true` is explicitly configured.
- If tests fail after an approved patch, JARVIS rolls back the touched files and reports the failed checks.

This is a controlled project repair agent, not unrestricted self-modification of the operating system or arbitrary repositories.
