# AGENTS.md — `PhrameCMS/.github`

> Shared ecosystem rules: [`PhrameCMS/cms/docs/agentic-workflow.md`](https://git.itsup.dk/PhrameCMS/cms/src/branch/main/docs/agentic-workflow.md)

## Repository Purpose
`PhrameCMS/.github` hosts organization-wide CI infrastructure, including the pre-baked PHP 8.5 CI container image (`git.itsup.dk/phramecms/ci-php:8.5`) used by all PhrameCMS module repositories.

## Strict Boundaries (Non-Goals)
- **Zero PHP library or CMS application code** — keep module code in `PhrameCMS/<module>` repositories.
- **Zero secrets or tokens committed** — registry credentials are supplied solely via Forgejo Actions secrets (`CONTAINER_REGISTRY_USER`, `CONTAINER_REGISTRY_TOKEN`).

## Verification
Before pushing changes to `docker/ci-php/8.5/**`:
1. Build locally with `docker build -f docker/ci-php/8.5/Dockerfile -t git.itsup.dk/phramecms/ci-php:8.5 .`.
2. Run the extension, INI, Node 24, Composer, `git`, and `zstd` smoke checks inside the built container.
3. Verify `composer check` and PHPUnit PCOV XML coverage succeed against `PhrameCMS/core` inside the image.
