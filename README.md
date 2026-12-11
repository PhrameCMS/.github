# PhrameCMS `.github`

Organization-wide GitHub profile, default community health files, Discussions hub, and CI infrastructure for the `PhrameCMS` ecosystem.

## Organization Profile & Community Health Files

- **Public Organization Profile**: [`profile/README.md`](profile/README.md) & [`profile/logo.svg`](profile/logo.svg) (rendered on [github.com/PhrameCMS](https://github.com/PhrameCMS))
- **Canonical Brand Assets**: [`brand/`](brand/) hosts the official **Prism Kernel** vector marks (`logo-mark.svg`, `logo-mark-dark.svg`, `logo-badge.svg`, `logo-mono-light.svg`, `logo-mono-dark.svg`), dual-tone horizontal wordmarks (`logo-wordmark-light.svg`, `logo-wordmark-dark.svg`), `social-preview.svg`, and deterministic raster exports in `brand/exports/` (regenerable via `./brand/export.sh`).
- **Default Community Health Files** (inherited automatically by all `PhrameCMS/*` repositories unless overridden):
  - [`CONTRIBUTING.md`](CONTRIBUTING.md)
  - [`SECURITY.md`](SECURITY.md)
  - [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md)
  - [`SUPPORT.md`](SUPPORT.md)
- **Organization Discussions**: Hosted via this repository at [github.com/orgs/PhrameCMS/discussions](https://github.com/orgs/PhrameCMS/discussions).

## Pre-baked PHP 8.5 CI Image

- **Registry URL:** `ghcr.io/phramecms/ci-php:8.5` (also tagged with commit-SHA tags `8.5-<short-sha>`, refreshed when rebuilt on the same commit)
- **Dockerfile:** [`docker/ci-php/8.5/Dockerfile`](docker/ci-php/8.5/Dockerfile)
- **PHP INI defaults:** [`docker/ci-php/8.5/conf.d/99-phrame-ci.ini`](docker/ci-php/8.5/conf.d/99-phrame-ci.ini)

### What's Included
- **PHP 8.5 CLI** (`php:8.5-cli-bookworm`)
- **Extensions:** `mbstring`, `pdo`, `pdo_sqlite`, `pdo_pgsql`, `pdo_mysql`, `json`, `pcov`, `intl`, `zip`, `bcmath`, `sodium`, `curl`, `openssl`, `xml`, `opcache`
- **PHP INI:** `memory_limit=512M`, `date.timezone=UTC`, `pcov.enabled=1`, `pcov.directory=src`
- **Composer v2** (`COMPOSER_ALLOW_SUPERUSER=1`, `COMPOSER_NO_INTERACTION=1`)
- **Node.js 24** (for `actions/checkout@v7` and `actions/cache@v6`)
- **Tools:** `git`, `bash`, `curl`, `zstd`/`unzstd`, `tar`, `unzip`, `jq`, `patch`, `openssh-client`

### Automated Builds
The [`build-ci-php.yml`](.github/workflows/build-ci-php.yml) workflow builds the image with `load: true` and runs a local `docker run --rm` runtime smoke test on PRs (without pushing to GHCR). On pushes to `main`, weekly on Mondays at 04:00 UTC (with `pull: true` and `no-cache: true`), or via manual `workflow_dispatch` (with an optional `no_cache` boolean input), it pushes a candidate `:8.5-<short-sha>` tag, runs `verify` against the exact pushed digest, and promotes the verified digest to `:8.5` only after `verify` passes.

Authentication to `ghcr.io` uses the built-in GitHub Actions `GITHUB_TOKEN` with `packages: write` — no custom registry secrets are required.

### Local Build & Smoke Test
```bash
docker build -f docker/ci-php/8.5/Dockerfile -t ghcr.io/phramecms/ci-php:8.5 .
docker run --rm ghcr.io/phramecms/ci-php:8.5 php -v
```
