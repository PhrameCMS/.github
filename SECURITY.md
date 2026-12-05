# Security Policy

Security is a core design pillar of **PhrameCMS**—especially around RBAC, deny-by-default MCP authentication, scoped AI Agent Tokens, `OperationBus` policy enforcement, configuration sync, and Admin UI session handling.

---

## Reporting a Vulnerability

**Please do not report security vulnerabilities through public GitHub issues, pull requests, or Discussions.**

Instead, please report them privately using **GitHub Private Vulnerability Reporting**:

1. Navigate to the affected repository under [`github.com/PhrameCMS`](https://github.com/PhrameCMS) (or [`PhrameCMS/core`](https://github.com/PhrameCMS/core) if the issue spans multiple repositories).
2. Open the **Security** tab.
3. Click **Advisories** → **Report a vulnerability**.

### What to Include

To help us triage and remediate the issue quickly, please include:

- The affected repository/package and version or commit SHA
- A clear description of the vulnerability and its potential impact
- Minimal, reproducible steps or a proof-of-concept (without targeting production systems you do not own)
- Any suggested mitigation or patch, if you have one

---

## Response Process

- We aim to acknowledge private vulnerability reports within **72 hours**.
- Once confirmed, we will work on a fix in a private security advisory workspace and coordinate a disclosure timeline with the reporter before publishing an advisory and release.

---

## Supported Versions

PhrameCMS is currently in active pre-1.0 development. Security fixes are applied to the `main` branch and the latest `0.x` release of each official package.
