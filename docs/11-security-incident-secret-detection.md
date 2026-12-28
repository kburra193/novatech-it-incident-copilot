# Security incident: secret detected in commit f8f1834

Fictional portfolio project. The detection itself was real.

## Summary

| Item | Detail |
|---|---|
| Detected | 2026-12-27, by GitGuardian, in commit `f8f1834` (Phase 3) |
| Finding | A JSON Web Token in `backend/tests/test_redaction.py`, line 24 of that commit |
| Classification | **Fabricated redaction test fixture.** Not a credential |
| Impact | None identified. Nothing to revoke or rotate |
| Status | Remediated in commit `a3b5072`; [secret scan run 52199691906](https://github.com/kburra193/novatech-it-incident-copilot/actions/runs/52199691906) succeeded |
| GitGuardian alert | **Awaiting manual resolution** by the repository owner, as a verified synthetic test credential |

## Verification

- The signature part is 12 characters; an HS256 signature is 43. The application could not accept it.
- It carries only a placeholder `sub` claim; the application also requires `sid`, `iss`, `aud`, `iat` and `exp`.
- It does not verify against the local `JWT_SECRET`, which does not appear in the commit.
- No row in the local demo database contains it. It was the only JWT-shaped string in the repository history.

## Root cause

- The fixture was written as a literal, so it looked like a secret to any scanner.
- The pre-commit check reused the application's own redaction patterns. It **did** report matches in that file; they were accepted as test fixtures without opening each value.
- There was no dedicated secret scanner, commit hook or CI check.

## Remediation

- Secret-shaped test values are now assembled when the tests run. The test data is identical, value for value, to the committed version.
- The one finding left in history is listed in [.gitleaksignore](../.gitleaksignore) by commit, file, rule and line. No path, directory or rule is excluded.
- History was **not** rewritten and nothing was force-pushed. The fake token stays in `f8f1834`.
- The GitGuardian alert is awaiting manual resolution as a verified synthetic test credential. Pushing the fix does not close it.

## Preventive controls

| Control | Where |
|---|---|
| Scan of staged changes before each commit; blocks if the scanner is missing | [.githooks/pre-commit](../.githooks/pre-commit) |
| Full-history scan on every push and pull request, scanner version and checksum pinned | [secret-scan.yml](../.github/workflows/secret-scan.yml) |
| Allowlist limited to individually verified findings | [.gitleaksignore](../.gitleaksignore) |
| Rule: every scanner match is opened and verified before it is accepted or allowlisted | This document |

Verified with Gitleaks 8.30.1: random artificial secrets (a JWT, a GitHub token and a private key) blocked a commit in a throwaway clone, and the hook blocked when Gitleaks was unavailable. The GitHub Actions workflow first ran on `a3b5072` and succeeded, including the full-history scan.

## Remaining limitations

- Pattern and entropy scanning misses secrets with no recognisable shape. Gitleaks did **not** flag the synthetic passwords, keys and connection string in the frozen evaluation files, so a real value in such a form could also pass.
- The hook is local: it must be enabled in each clone and can be skipped with `--no-verify`. CI detects a leak only after it has been pushed.
- A `gitleaks:allow` comment or an edit to the allowlist, hook or workflow can bypass the controls, so those changes need review. No branch protection is configured by this repository.
- Ignored local files (`.env`, development credentials) hold real local secrets and are protected only by `.gitignore`.
