# PhrameCMS `.github`

Organization-wide CI infrastructure and pre-baked container images for the `PhrameCMS` ecosystem.

## Pre-baked PHP 8.5 CI Image

- **Registry URL:** `git.itsup.dk/phramecms/ci-php:8.5` (also tagged with immutable commit tags `8.5-<short-sha>`)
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
The [`build-ci-php.yml`](.github/workflows/build-ci-php.yml) workflow builds and smoke-tests the image on PRs, and publishes updated `:8.5` and `:8.5-<short-sha>` tags on pushes to `main`, weekly on Mondays at 04:00 UTC, or via manual `workflow_dispatch`.

Required Actions secrets (org-wide or repo-level):
- `CONTAINER_REGISTRY_USER` — Forgejo username with package write access
- `CONTAINER_REGISTRY_TOKEN` — Personal Access Token with `write:package` and `read:package` scopes

### Local Build & Smoke Test
```bash
docker build -f docker/ci-php/8.5/Dockerfile -t git.itsup.dk/phramecms/ci-php:8.5 .
docker run --rm git.itsup.dk/phramecms/ci-php:8.5 php -v
```
