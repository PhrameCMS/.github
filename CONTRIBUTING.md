# Contributing to PhrameCMS

Thank you for your interest in contributing to **PhrameCMS**! Every contribution—whether it is a bug report, documentation improvement, test case, RFC, or pull request—helps make the ecosystem better.

By participating in this project, you agree to abide by our [Code of Conduct](CODE_OF_CONDUCT.md).

---

## Where to Contribute

PhrameCMS is organized as a modular ecosystem of focused repositories:

- **Core & Official Modules** (see the [organization overview](profile/README.md#core--official-modules) and [`PhrameCMS/cms`](https://github.com/PhrameCMS/cms#included-modules)) — PHP 8.5 libraries and modules.
- **Starter Template** ([`PhrameCMS/skeleton`](https://github.com/PhrameCMS/skeleton)) — runnable project skeleton, CLI entrypoints, and optional local Docker dev stack.
- **Client SDK** ([`PhrameCMS/php-sdk`](https://github.com/PhrameCMS/php-sdk)) — PSR-18/17 PHP client and optional Symfony Bundle.
- **Documentation** ([`PhrameCMS/docs`](https://github.com/PhrameCMS/docs)) — guides, cookbook recipes, and technical references.
- **Architecture & RFCs** ([`PhrameCMS/cms`](https://github.com/PhrameCMS/cms)) — ecosystem architecture docs and [RFC proposals](https://github.com/PhrameCMS/cms/tree/main/docs/rfcs).

If you are not sure where a topic belongs, start a thread in [PhrameCMS Discussions](https://github.com/orgs/PhrameCMS/discussions).

---

## Prerequisites

- **PHP `^8.5`** (with `pdo_sqlite`, `mbstring`, `json`, `intl`, `sodium`, and `pcov` for coverage)
- **Composer `^2.8`**
- **Git**

---

## Development Workflow

1. **Discuss larger changes first** — Before implementing new features, architectural changes, or contract modifications, check existing issues/RFCs or open a thread in [PhrameCMS Discussions](https://github.com/orgs/PhrameCMS/discussions).
2. **Respect repository boundaries** — Read the target repository's `AGENTS.md` (if present) and [`PhrameCMS/cms/docs/architecture.md`](https://github.com/PhrameCMS/cms/blob/main/docs/architecture.md) to keep module dependencies clean and acyclic.
3. **Create a focused branch** from `main`:
   ```bash
   git checkout -b feat/short-description
   ```
4. **Follow coding & quality standards** — All PHP repositories enforce strict types (`declare(strict_types=1);`), **PER-CS**, **PHPStan level `max`**, and **PHPUnit** tests with zero external database dependencies required for unit runs.
5. **Run local checks before opening a PR**:
   - For PHP packages and `skeleton`:
     ```bash
     composer install
     composer check
     ```
   - For `PhrameCMS/cms` (cross-module E2E suite):
     ```bash
     composer --working-dir=tests/e2e install
     composer --working-dir=tests/e2e check
     ```
   - For `PhrameCMS/docs`:
     ```bash
     php scripts/validate.php
     php tests/validate_test.php
     ```
6. **Use Conventional Commits** for commit messages and PR titles (e.g., `feat(entity): ...`, `fix(routing): ...`, `docs(guides): ...`, `chore(ci): ...`).
7. **Open a Pull Request** targeting `main` with a clear summary of what changed, why, and how it was verified.

---

## Security & Secret Hygiene

- Never commit `.env` files, SQLite databases, API keys, AI Agent Tokens, passwords, or private keys.
- Never report security vulnerabilities in public issues or pull requests. Please follow our [Security Policy](SECURITY.md).
