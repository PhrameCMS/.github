<p>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/PhrameCMS/.github/main/brand/logo-wordmark-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/PhrameCMS/.github/main/brand/logo-wordmark-light.svg">
    <img src="https://raw.githubusercontent.com/PhrameCMS/.github/main/brand/logo-wordmark-light.svg" alt="PhrameCMS" height="48">
  </picture>
</p>

# PhrameCMS

**AI-first, API-native, micro-kernel modular PHP 8.5 CMS.**

[Website](https://phramecms.org) · [Documentation](https://github.com/PhrameCMS/docs) · [Discussions](https://github.com/orgs/PhrameCMS/discussions) · [Starter Skeleton](https://github.com/PhrameCMS/skeleton) · [RFCs](https://github.com/PhrameCMS/cms/tree/main/docs/rfcs)

---

PhrameCMS is an open-source headless and hybrid Content Management System built on PHP 8.5. It combines structured content modeling, instant REST/OpenAPI APIs, Git-tracked configuration, and native Model Context Protocol (MCP) support with human-in-the-loop governance.

### Key Capabilities

- **Micro-Kernel & Modular Architecture** — PSR-7/11/14/15 foundation with a tagged DI container, topological DAG module loader, and a single typed `OperationBus` shared by HTTP, CLI, Admin UI, and MCP.
- **Structured Content & Git-Tracked Config** — Dynamic entity types, bundles, Drupal-inspired reusable fields, revisions, and workflow states, paired with deterministic JSON config sync (`export`, `diff`, `--dry-run`, atomic `import`, and rollback snapshots).
- **API-Native & Hybrid Ready** — Auto-generated JSON:API-style REST endpoints, dynamic OpenAPI 3.1 specs, an official typed PHP 8.5 SDK (`phramecms/php-sdk`), and a server-rendered Twig Admin UI with progressive theming.
- **AI-First Governance** — Native Stdio and Streamable HTTP MCP server, deny-by-default scoped AI Agent Tokens, immutable audit logging, and a Change Proposal queue where AI agents stage dry-run diffs for human approval.

---

## Quickstart

Requires **PHP `^8.5`** and **Composer `^2.8`** (or Docker Compose v2 via `./bin/dev`).

```bash
composer create-project phramecms/skeleton my-phrame-site
cd my-phrame-site
cp .env.example .env
./bin/phrame site:install --issue-agent-token --agent-name=dev-agent --agent-scopes='*'
composer serve
```

Then open **`http://127.0.0.1:8080/admin`** (or inspect **`http://127.0.0.1:8080/api/v1/openapi.json`**). See [`PhrameCMS/skeleton`](https://github.com/PhrameCMS/skeleton) for the local Docker setup (`./bin/dev up -d`) and MCP client configuration.

---

## Ecosystem Repositories

### Starting Points & Tooling

| Repository | Package | Purpose |
| :--- | :--- | :--- |
| [`PhrameCMS/skeleton`](https://github.com/PhrameCMS/skeleton) | `phramecms/skeleton` | Runnable PHP 8.5 starter project template (HTTP entrypoint, CLI, Stdio MCP, optional Docker dev stack) |
| [`PhrameCMS/cms`](https://github.com/PhrameCMS/cms) | `phramecms/cms` | Composer metapackage bundling `core` and all official modules, plus architecture docs & RFCs |
| [`PhrameCMS/php-sdk`](https://github.com/PhrameCMS/php-sdk) | `phramecms/php-sdk` | Official PHP 8.5 client SDK (PSR-18/17 Content, Config, Schema & OpenAPI clients + Symfony Bundle) |
| [`PhrameCMS/docs`](https://github.com/PhrameCMS/docs) | — | Community-contributable Markdown guides, cookbook recipes, and contract references |
| [phramecms.org](https://phramecms.org) | — | Official PhrameCMS website & docs portal (100% PHP 8.5 — powered by PhrameCMS + Symfony) |

### Core & Official Modules

| Repository | Package | Role |
| :--- | :--- | :--- |
| [`PhrameCMS/core`](https://github.com/PhrameCMS/core) | `phramecms/core` | Micro-kernel: PSR-11 DI + service tags, module DAG loader, PSR-14 events, `OperationBus` |
| [`PhrameCMS/logging`](https://github.com/PhrameCMS/logging) | `phramecms/logging` | Structured Monolog v3 operational logging, secret redaction, JSONL/DB sinks & CLI/MCP/Admin log diagnostics |
| [`PhrameCMS/database`](https://github.com/PhrameCMS/database) | `phramecms/database` | Database abstraction: `QueryBuilder`, `SchemaBuilder`, PDO & InMemory drivers |
| [`PhrameCMS/config`](https://github.com/PhrameCMS/config) | `phramecms/config` | Configuration management: active store, JSON export/import, schema validation, dry-run & rollback |
| [`PhrameCMS/routing`](https://github.com/PhrameCMS/routing) | `phramecms/routing` | PSR-7/15 HTTP router, middleware pipeline, RFC 9457 Problem Details error handling |
| [`PhrameCMS/entity`](https://github.com/PhrameCMS/entity) | `phramecms/entity` | Dynamic entity types, bundles, reusable fields, revisions, and workflow states |
| [`PhrameCMS/user`](https://github.com/PhrameCMS/user) | `phramecms/user` | Users, roles, granular RBAC, scoped AI Agent Tokens, auth guards & persistent audit trail |
| [`PhrameCMS/theme`](https://github.com/PhrameCMS/theme) | `phramecms/theme` | Shared Twig ACL, theme & asset registries, `StaticAssetResponder`, `site.settings`, and `HtmlResponder` |
| [`PhrameCMS/form`](https://github.com/PhrameCMS/form) | `phramecms/form` | Schema-driven form mapper, view builder, scoped widget contracts, `FormProcessor`, and `@form` partials |
| [`PhrameCMS/api`](https://github.com/PhrameCMS/api) | `phramecms/api` | Plug-and-play JSON:API-style REST endpoints & dynamic OpenAPI 3.1 generator |
| [`PhrameCMS/mcp`](https://github.com/PhrameCMS/mcp) | `phramecms/mcp` | Native MCP server (Stdio & Streamable HTTP) exposing schemas, content & config to AI agents |
| [`PhrameCMS/cli`](https://github.com/PhrameCMS/cli) | `phramecms/cli` | Structured `--json`-capable CLI discovering tagged module commands |
| [`PhrameCMS/admin`](https://github.com/PhrameCMS/admin) | `phramecms/admin` | Server-rendered Twig Admin UI for content, schema, config, access & audit governance |
| [`PhrameCMS/proposal`](https://github.com/PhrameCMS/proposal) | `phramecms/proposal` | AI-first Change Proposal queue: dry-run staging, optimistic concurrency & human approval |

---

## Community & Contributing

- **Ask questions, share ideas, or discuss RFCs** in [PhrameCMS Discussions](https://github.com/orgs/PhrameCMS/discussions).
- **Contribute code or documentation** — read our [Contributing Guide](https://github.com/PhrameCMS/.github/blob/main/CONTRIBUTING.md) and [Code of Conduct](https://github.com/PhrameCMS/.github/blob/main/CODE_OF_CONDUCT.md).
- **Report a security vulnerability** privately — see our [Security Policy](https://github.com/PhrameCMS/.github/blob/main/SECURITY.md).

All PhrameCMS packages are open source under the **MIT License**.
