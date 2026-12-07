#!/usr/bin/env python3
"""Synchronize human maintainer PR reviews and carry forward `AI Code Review` Check Runs
across clean rebases / base-branch merges for both same-repo and external fork PRs.

Supported GitHub Actions events:
1. `pull_request_target` (`synchronize`):
   Carries forward a prior `success` `AI Code Review` Check Run (from either
   `phramecms-ai-reviewer[bot]` or a human maintainer with write/maintain/admin
   permission) ONLY when the canonical PR diff (`diff-v1:<sha256>`) is byte-for-byte
   unchanged and the latest authoritative review is not `CHANGES_REQUESTED`.
2. `pull_request_review` (`submitted`):
   When a human reviewer (`user.type == "User"`, not the PR author) with
   `write`/`maintain`/`admin` permission submits `APPROVED` or `CHANGES_REQUESTED`
   on the PR's current head commit, posts the corresponding `AI Code Review` Check Run
   (`success` with `diff-v1:<sha256>` external_id, or `action_required`).
3. `workflow_run` (fork PR bridge for `pull_request_review`):
   Because GitHub withholds secrets from `pull_request_review` on external forks,
   this bridge runs on `main` with secrets, locates the open PR(s) matching
   `workflow_run.head_sha` via the live GitHub API, and applies the exact same
   human maintainer review check without reading any fork code or artifacts.

Security invariants:
1. Never checks out or executes code from any target PR (same-repo or fork).
2. Verifies via `GET /app` that the GitHub App is `phramecms-ai-reviewer` owned by
   `PhrameCMS` with `contents != write` before minting a repository-scoped token
   with only `contents: read`, `pull_requests: read`, `checks: write`, `metadata: read`.
3. Verifies human reviewer permissions directly via GitHub's collaborator permission API
   (`permission in {"admin", "write"}`, which covers `write`, `maintain`, and `admin`).
4. Fails closed on any diff change, conflict resolution, `CHANGES_REQUESTED` review,
   missing `diff-v1:` fingerprint, empty diff, or >=300-file / oversized diff.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

API_BASE = "https://api.github.com"
API_VERSION = "2022-11-28"
EXPECTED_ORG = "PhrameCMS"
EXPECTED_APP_SLUG = "phramecms-ai-reviewer"
EXPECTED_BOT_LOGIN = f"{EXPECTED_APP_SLUG}[bot]"
CHECK_RUN_NAME = "AI Code Review"
FINGERPRINT_PREFIX = "diff-v1:"
MAX_COMPARE_FILES = 300
ALLOWED_HUMAN_PERMISSIONS = {"admin", "write"}

REPO_RE = re.compile(r"^[a-zA-Z0-9._-]+$")
SHA_RE = re.compile(r"^[0-9a-f]{40}$")
INDEX_LINE_RE = re.compile(r"^index ([0-9a-f]+)\.\.([0-9a-f]+)(?: ([0-7]+))?$")
HUNK_HEADER_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+\d+(?:,\d+)? @@(?: .*)?$")


class GitHubApiError(RuntimeError):
    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def mint_jwt(app_id: str, private_key_pem: str) -> str:
    now = int(time.time())
    header = b64url(json.dumps({"alg": "RS256", "typ": "JWT"}, separators=(",", ":")).encode())
    payload = b64url(
        json.dumps(
            {"iat": now - 60, "exp": now + 300, "iss": str(app_id)},
            separators=(",", ":"),
        ).encode()
    )
    signing_input = f"{header}.{payload}".encode("ascii")

    tmp_path: str | None = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", delete=False) as tmp:
            tmp_path = tmp.name
            os.chmod(tmp_path, 0o600)
            tmp.write(private_key_pem)
        sig = subprocess.check_output(
            ["openssl", "dgst", "-sha256", "-sign", tmp_path],
            input=signing_input,
            stderr=subprocess.PIPE,
        )
    except subprocess.CalledProcessError as exc:
        raise RuntimeError(
            f"Failed to sign GitHub App JWT with openssl: {exc.stderr.decode(errors='replace').strip()}"
        ) from None
    finally:
        if tmp_path and os.path.exists(tmp_path):
            os.unlink(tmp_path)

    return f"{header}.{payload}.{b64url(sig)}"


def api_request(
    token: str,
    method: str,
    path: str,
    payload: dict[str, Any] | None = None,
    accept: str = "application/vnd.github+json",
) -> Any:
    url = f"{API_BASE}{path}"
    body_bytes = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        url,
        data=body_bytes,
        method=method,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": accept,
            "X-GitHub-Api-Version": API_VERSION,
            "Content-Type": "application/json",
            "User-Agent": "PhrameCMS-AI-Reviewer-Carryover/2.0",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            raw = resp.read().decode("utf-8")
            if accept != "application/vnd.github+json":
                return raw
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")
        raise GitHubApiError(
            f"GitHub API HTTP {exc.code} on {method} {path}: {err_body}",
            status_code=exc.code,
        ) from None
    except urllib.error.URLError as exc:
        raise GitHubApiError(f"GitHub API network error on {method} {path}: {exc.reason}") from None


def canonicalize_unified_diff(diff_text: str) -> str:
    """Normalize a unified git diff so clean rebases produce an identical string.

    Must remain byte-for-byte identical to `post-ai-review.py`.
    """
    raw_sections: list[list[str]] = []
    current: list[str] | None = None

    for raw_line in diff_text.splitlines():
        if raw_line.startswith("diff --git "):
            if current is not None:
                raw_sections.append(current)
            current = [raw_line]
            continue
        if current is not None:
            current.append(raw_line)

    if current is not None:
        raw_sections.append(current)

    normalized_sections: list[list[str]] = []
    for sec in raw_sections:
        is_binary = any(
            line.startswith("Binary files ") or line == "GIT binary patch"
            for line in sec[1:]
        )
        out: list[str] = [sec[0]]
        in_hunk = False
        for line in sec[1:]:
            if not in_hunk:
                match = INDEX_LINE_RE.match(line)
                if match:
                    new_oid, mode = match.group(2), match.group(3)
                    if is_binary:
                        out.append(f"binary-oid {new_oid}" + (f" {mode}" if mode else ""))
                    elif mode:
                        out.append(f"index-mode {mode}")
                    continue
                if HUNK_HEADER_RE.match(line):
                    in_hunk = True
                    out.append("@@")
                    continue
                out.append(line)
            else:
                if HUNK_HEADER_RE.match(line):
                    out.append("@@")
                    continue
                out.append(line)
        normalized_sections.append(out)

    normalized_sections.sort(key=lambda lines: lines[0])
    return "\n".join("\n".join(sec) for sec in normalized_sections)


def compute_diff_fingerprint(diff_text: str) -> str | None:
    canonical = canonicalize_unified_diff(diff_text)
    if not canonical:
        return None
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return f"{FINGERPRINT_PREFIX}{digest}"


def compute_pr_diff_fingerprint(
    token: str,
    org: str,
    repo: str,
    base_ref: str,
    head_sha: str,
) -> str | None:
    encoded_ref = urllib.parse.quote(base_ref, safe="/")
    ref_data = api_request(token, "GET", f"/repos/{org}/{repo}/git/ref/heads/{encoded_ref}")
    base_tip_sha = ((ref_data.get("object") or {}).get("sha")) if isinstance(ref_data, dict) else None
    if not isinstance(base_tip_sha, str) or not base_tip_sha:
        return None

    compare_path = f"/repos/{org}/{repo}/compare/{base_tip_sha}...{head_sha}"
    try:
        compare_meta = api_request(token, "GET", compare_path)
    except RuntimeError:
        return None

    files = compare_meta.get("files") if isinstance(compare_meta, dict) else None
    if not isinstance(files, list) or len(files) == 0 or len(files) >= MAX_COMPARE_FILES:
        return None

    try:
        diff_text = api_request(
            token,
            "GET",
            compare_path,
            accept="application/vnd.github.v3.diff",
        )
    except RuntimeError:
        return None

    if not isinstance(diff_text, str):
        return None
    return compute_diff_fingerprint(diff_text)


def verify_app_identity(jwt_token: str) -> dict[str, Any]:
    app = api_request(jwt_token, "GET", "/app")
    slug = app.get("slug")
    owner = (app.get("owner") or {}).get("login")
    perms = app.get("permissions") or {}

    if slug != EXPECTED_APP_SLUG or owner != EXPECTED_ORG:
        raise RuntimeError(
            f"IDENTITY MISMATCH: authenticated as `{slug}` (owner `{owner}`) "
            f"instead of `{EXPECTED_APP_SLUG}` (owner `{EXPECTED_ORG}`)."
        )
    if perms.get("contents") == "write":
        raise RuntimeError(
            "PERMISSION INVARIANT VIOLATION: AI Reviewer GitHub App must not hold `contents: write`."
        )
    if perms.get("checks") != "write":
        raise RuntimeError(
            f"MISSING PERMISSIONS: AI Reviewer App requires `checks: write`, got {perms}."
        )
    return app


def mint_installation_token(jwt_token: str, org: str, repo: str) -> str:
    install = api_request(jwt_token, "GET", f"/repos/{org}/{repo}/installation")
    installation_id = install.get("id")
    if not installation_id:
        raise RuntimeError(f"Could not resolve GitHub App installation for {org}/{repo}.")

    resp = api_request(
        jwt_token,
        "POST",
        f"/app/installations/{installation_id}/access_tokens",
        {
            "repositories": [repo],
            "permissions": {
                "contents": "read",
                "pull_requests": "read",
                "checks": "write",
                "metadata": "read",
            },
        },
    )
    token = resp.get("token")
    if not isinstance(token, str) or not token:
        raise RuntimeError("GitHub did not return an installation access token.")
    return token


def get_collaborator_permission(
    token: str,
    org: str,
    repo: str,
    username: str,
    cache: dict[str, tuple[str, str]] | None = None,
) -> tuple[str, str]:
    """Return `(permission, role_name)` for a repository collaborator.

    In GitHub's REST API, `write`, `maintain`, and `admin` roles return
    `permission` in `{"write", "admin"}` (`maintain` maps to `permission="write"`
    with `role_name="maintain"`), while `triage`/`read` return `"read"` and
    non-collaborators return `"none"`.
    """
    key = username.lower()
    if cache is not None and key in cache:
        return cache[key]

    encoded_user = urllib.parse.quote(username, safe="")
    try:
        data = api_request(token, "GET", f"/repos/{org}/{repo}/collaborators/{encoded_user}/permission")
    except GitHubApiError as exc:
        if exc.status_code == 404:
            result = ("none", "none")
            if cache is not None:
                cache[key] = result
            return result
        raise

    perm = str(data.get("permission") or "none").lower() if isinstance(data, dict) else "none"
    role = str(data.get("role_name") or perm).lower() if isinstance(data, dict) else perm
    result = (perm, role)
    if cache is not None:
        cache[key] = result
    return result


def list_all_pr_reviews(token: str, org: str, repo: str, pr_number: int) -> list[dict[str, Any]]:
    reviews: list[dict[str, Any]] = []
    page = 1
    while True:
        batch = api_request(
            token,
            "GET",
            f"/repos/{org}/{repo}/pulls/{pr_number}/reviews?per_page=100&page={page}",
        )
        if not isinstance(batch, list) or not batch:
            break
        for review in batch:
            if isinstance(review, dict):
                reviews.append(review)
        if len(batch) < 100:
            break
        page += 1
    return reviews


def list_authoritative_reviews(
    token: str,
    org: str,
    repo: str,
    pr_number: int,
    pr_author: str,
    perm_cache: dict[str, tuple[str, str]] | None = None,
) -> list[dict[str, Any]]:
    """Return reviews authored by `phramecms-ai-reviewer[bot]` or human maintainers."""
    if perm_cache is None:
        perm_cache = {}
    authoritative: list[dict[str, Any]] = []
    for review in list_all_pr_reviews(token, org, repo, pr_number):
        state = review.get("state")
        if state not in {"APPROVED", "CHANGES_REQUESTED", "DISMISSED"}:
            continue
        user = review.get("user") or {}
        login = str(user.get("login") or "")
        user_type = str(user.get("type") or "")
        if login == EXPECTED_BOT_LOGIN:
            authoritative.append(review)
            continue
        if user_type == "User" and login and login.lower() != pr_author.lower():
            perm, _ = get_collaborator_permission(token, org, repo, login, perm_cache)
            if perm in ALLOWED_HUMAN_PERMISSIONS:
                authoritative.append(review)
    return authoritative


def find_latest_bot_check_run(
    token: str,
    org: str,
    repo: str,
    sha: str,
) -> dict[str, Any] | None:
    encoded_name = urllib.parse.quote(CHECK_RUN_NAME)
    data = api_request(
        token,
        "GET",
        f"/repos/{org}/{repo}/commits/{sha}/check-runs?check_name={encoded_name}&per_page=100",
    )
    runs = data.get("check_runs") if isinstance(data, dict) else None
    if not isinstance(runs, list):
        return None
    bot_runs = [
        run
        for run in runs
        if isinstance(run, dict)
        and ((run.get("app") or {}).get("slug")) == EXPECTED_APP_SLUG
        and run.get("status") == "completed"
    ]
    if not bot_runs:
        return None
    return max(bot_runs, key=lambda r: int(r.get("id") or 0))


def evaluate_carryover(
    *,
    authoritative_reviews: list[dict[str, Any]],
    prior_check_run: dict[str, Any] | None,
    current_fingerprint: str | None,
) -> tuple[bool, str]:
    """Pure decision function for rebase carryover."""
    if not authoritative_reviews:
        return False, "No prior authoritative (bot or human maintainer) review found on this PR."

    latest_review = max(authoritative_reviews, key=lambda r: int(r.get("id") or 0))
    if latest_review.get("state") == "CHANGES_REQUESTED":
        return False, "Latest authoritative review is CHANGES_REQUESTED."

    if not prior_check_run:
        return False, "Previous head commit has no completed AI Code Review check run."

    if prior_check_run.get("conclusion") != "success":
        return (
            False,
            f"Previous AI Code Review conclusion was `{prior_check_run.get('conclusion')}`, not `success`.",
        )

    prior_fp = prior_check_run.get("external_id")
    if not isinstance(prior_fp, str) or not prior_fp.startswith(FINGERPRINT_PREFIX):
        return (
            False,
            "Previous AI Code Review check run does not carry a `diff-v1:` fingerprint (legacy review); fresh review required.",
        )

    if not current_fingerprint:
        return (
            False,
            "Could not compute a verified canonical diff fingerprint for the new head commit (empty or >=300 files); failing closed.",
        )

    if current_fingerprint != prior_fp:
        return (
            False,
            f"PR diff changed (`{prior_fp[:20]}...` -> `{current_fingerprint[:20]}...`); fresh review required.",
        )

    return True, f"Canonical PR diff unchanged (`{current_fingerprint}`)."


def evaluate_human_review(
    *,
    review: dict[str, Any],
    pr_author: str,
    live_head_sha: str,
    reviewer_permission: str,
) -> tuple[str | None, str]:
    """Pure decision function for human maintainer `pull_request_review` events.

    Returns `(conclusion, reason)` where `conclusion` is `"success"`,
    `"action_required"`, or `None` (ignore review).
    """
    user = review.get("user") or {}
    login = str(user.get("login") or "")
    user_type = str(user.get("type") or "")
    state = str(review.get("state") or "")
    commit_id = str(review.get("commit_id") or "")

    if user_type != "User" or not login:
        return None, f"Ignoring non-human review from `{login or 'unknown'}` (type=`{user_type}`)."

    if login.lower() == pr_author.lower():
        return None, f"Ignoring self-review from PR author `@{login}`."

    if state not in {"APPROVED", "CHANGES_REQUESTED"}:
        return None, f"Ignoring review state `{state}` from `@{login}`."

    if reviewer_permission.lower() not in ALLOWED_HUMAN_PERMISSIONS:
        return (
            None,
            f"Ignoring review from `@{login}` with insufficient repository permission `{reviewer_permission}`.",
        )

    if commit_id != live_head_sha:
        return (
            None,
            f"Ignoring stale review on `{commit_id[:12]}` (PR head is `{live_head_sha[:12]}`).",
        )

    if state == "APPROVED":
        return "success", f"Human maintainer `@{login}` approved `{live_head_sha[:12]}`."

    return "action_required", f"Human maintainer `@{login}` requested changes on `{live_head_sha[:12]}`."


def post_human_review_check_run(
    *,
    inst_token: str,
    org: str,
    repo: str,
    pr_number: int,
    base_ref: str,
    live_head_sha: str,
    review: dict[str, Any],
    conclusion: str,
    role_name: str,
) -> dict[str, Any]:
    review_id = int(review.get("id") or 0)
    reviewer_login = str((review.get("user") or {}).get("login") or "")
    review_marker = f"Review ID: `{review_id}`"

    existing = find_latest_bot_check_run(inst_token, org, repo, live_head_sha)
    if existing:
        existing_summary = str(((existing.get("output") or {}).get("summary")) or "")
        if review_marker in existing_summary and existing.get("conclusion") == conclusion:
            return {"ok": True, "skipped": True, "reason": f"Review {review_id} already recorded on {live_head_sha[:12]}."}

    diff_fp: str | None = None
    check_payload: dict[str, Any] = {
        "name": CHECK_RUN_NAME,
        "head_sha": live_head_sha,
        "status": "completed",
        "conclusion": conclusion,
    }

    if conclusion == "success":
        if base_ref:
            diff_fp = compute_pr_diff_fingerprint(inst_token, org, repo, base_ref, live_head_sha)
            if diff_fp:
                check_payload["external_id"] = diff_fp
        title = f"Approved PR #{pr_number} ({live_head_sha[:12]}) by @{reviewer_login}"
        fp_line = (
            f"- **Canonical Diff Fingerprint**: `{diff_fp}`\n"
            if diff_fp
            else "- **Canonical Diff Fingerprint**: *unavailable (empty or >=300 files; clean-rebase carryover disabled)*\n"
        )
        summary = (
            f"## Human Maintainer Review\n\n"
            f"- **Verdict**: `APPROVED`\n"
            f"- **Reviewer**: `@{reviewer_login}` (role: `{role_name}`)\n"
            f"- **Reviewed Commit**: `{live_head_sha[:12]}`\n"
            f"- **{review_marker}**\n"
            f"{fp_line}"
        )
    else:
        title = f"Changes requested on PR #{pr_number} ({live_head_sha[:12]}) by @{reviewer_login}"
        summary = (
            f"## Human Maintainer Review\n\n"
            f"- **Verdict**: `CHANGES_REQUESTED`\n"
            f"- **Reviewer**: `@{reviewer_login}` (role: `{role_name}`)\n"
            f"- **Reviewed Commit**: `{live_head_sha[:12]}`\n"
            f"- **{review_marker}**\n"
        )

    check_payload["output"] = {"title": title, "summary": summary}
    check_result = api_request(
        inst_token,
        "POST",
        f"/repos/{org}/{repo}/check-runs",
        check_payload,
    )
    return {
        "ok": True,
        "mode": "human_review",
        "repo": f"{org}/{repo}",
        "pr": pr_number,
        "head_sha": live_head_sha,
        "reviewer": reviewer_login,
        "role": role_name,
        "review_id": review_id,
        "conclusion": conclusion,
        "diff_fingerprint": diff_fp,
        "check_run_id": check_result.get("id"),
        "check_url": check_result.get("html_url"),
    }


def handle_synchronize(
    *,
    inst_token: str,
    org: str,
    repo: str,
    pr_number: int,
    before_sha: str,
    head_sha: str,
) -> int:
    if not SHA_RE.match(before_sha) or not SHA_RE.match(head_sha):
        raise RuntimeError(f"Invalid BEFORE_SHA or HEAD_SHA (`{before_sha}` / `{head_sha}`).")

    pr_data = api_request(inst_token, "GET", f"/repos/{org}/{repo}/pulls/{pr_number}")
    if pr_data.get("state") != "open":
        print(f"PR #{pr_number} is not open; skipping carryover.")
        return 0

    pr_author = str(((pr_data.get("user") or {}).get("login")) or "")
    base_ref = (pr_data.get("base") or {}).get("ref")

    existing_head_check = find_latest_bot_check_run(inst_token, org, repo, head_sha)
    if existing_head_check and existing_head_check.get("conclusion") == "success":
        print(f"Commit {head_sha[:12]} already has a green AI Code Review check run; nothing to do.")
        return 0

    authoritative_reviews = list_authoritative_reviews(inst_token, org, repo, pr_number, pr_author)
    prior_check_run = find_latest_bot_check_run(inst_token, org, repo, before_sha)
    current_fp = (
        compute_pr_diff_fingerprint(inst_token, org, repo, base_ref, head_sha)
        if isinstance(base_ref, str) and base_ref
        else None
    )

    should_carry, reason = evaluate_carryover(
        authoritative_reviews=authoritative_reviews,
        prior_check_run=prior_check_run,
        current_fingerprint=current_fp,
    )

    if not should_carry:
        print(f"Not carrying over AI Code Review for {org}/{repo}#{pr_number}: {reason}")
        return 0

    assert current_fp is not None
    summary = (
        f"## AI Code Review — Rebase Carryover\n\n"
        f"- **Verdict**: `APPROVED` *(carried forward)*\n"
        f"- **Previous Approved Commit**: `{before_sha[:12]}`\n"
        f"- **New Head Commit**: `{head_sha[:12]}`\n"
        f"- **Canonical Diff Fingerprint**: `{current_fp}`\n\n"
        f"The canonical PR diff against `{base_ref}` is byte-for-byte unchanged after rebase / branch update, "
        f"so the prior approval remains valid."
    )

    check_result = api_request(
        inst_token,
        "POST",
        f"/repos/{org}/{repo}/check-runs",
        {
            "name": CHECK_RUN_NAME,
            "head_sha": head_sha,
            "status": "completed",
            "conclusion": "success",
            "external_id": current_fp,
            "output": {
                "title": f"Approved PR #{pr_number} ({head_sha[:12]}) — carried over from {before_sha[:12]}",
                "summary": summary,
            },
        },
    )

    print(
        json.dumps(
            {
                "ok": True,
                "mode": "rebase_carryover",
                "carried_over": True,
                "repo": f"{org}/{repo}",
                "pr": pr_number,
                "from_sha": before_sha,
                "to_sha": head_sha,
                "diff_fingerprint": current_fp,
                "check_run_id": check_result.get("id"),
                "check_url": check_result.get("html_url"),
            },
            indent=2,
        )
    )
    return 0


def find_latest_authoritative_verdict_on_head(
    token: str,
    org: str,
    repo: str,
    pr_number: int,
    pr_author: str,
    live_head_sha: str,
    perm_cache: dict[str, tuple[str, str]] | None = None,
) -> dict[str, Any] | None:
    """Find the highest-ID authoritative verdict (`APPROVED` or `CHANGES_REQUESTED`)
    targeting `live_head_sha` across both `phramecms-ai-reviewer[bot]` and human
    maintainers (`write`/`maintain`/`admin`, excluding PR author).
    """
    if perm_cache is None:
        perm_cache = {}

    candidates: list[dict[str, Any]] = []
    for review in list_all_pr_reviews(token, org, repo, pr_number):
        if str(review.get("commit_id") or "") != live_head_sha:
            continue
        state = str(review.get("state") or "")
        if state not in {"APPROVED", "CHANGES_REQUESTED"}:
            continue

        user = review.get("user") or {}
        login = str(user.get("login") or "")
        user_type = str(user.get("type") or "")

        if login == EXPECTED_BOT_LOGIN:
            candidates.append(
                {
                    "review": review,
                    "is_bot": True,
                    "conclusion": "success" if state == "APPROVED" else "action_required",
                    "role_name": "bot",
                }
            )
            continue

        if user_type == "User" and login and login.lower() != pr_author.lower():
            perm, role_name = get_collaborator_permission(token, org, repo, login, perm_cache)
            conclusion, _ = evaluate_human_review(
                review=review,
                pr_author=pr_author,
                live_head_sha=live_head_sha,
                reviewer_permission=perm,
            )
            if conclusion:
                candidates.append(
                    {
                        "review": review,
                        "is_bot": False,
                        "conclusion": conclusion,
                        "role_name": role_name,
                    }
                )

    if not candidates:
        return None

    return max(candidates, key=lambda item: int(item["review"].get("id") or 0))


def handle_pull_request_review(
    *,
    inst_token: str,
    org: str,
    repo: str,
    pr_number: int,
    review_id: int,
) -> int:
    pr_data = api_request(inst_token, "GET", f"/repos/{org}/{repo}/pulls/{pr_number}")
    if pr_data.get("state") != "open":
        print(f"PR #{pr_number} is not open; ignoring review {review_id}.")
        return 0

    pr_author = str(((pr_data.get("user") or {}).get("login")) or "")
    live_head_sha = str(((pr_data.get("head") or {}).get("sha")) or "")
    base_ref = str(((pr_data.get("base") or {}).get("ref")) or "")

    review = api_request(inst_token, "GET", f"/repos/{org}/{repo}/pulls/{pr_number}/reviews/{review_id}")
    reviewer_login = str(((review.get("user") or {}).get("login")) or "")
    reviewer_type = str(((review.get("user") or {}).get("type")) or "")

    perm_cache: dict[str, tuple[str, str]] = {}
    perm, role_name = ("none", "none")
    if reviewer_type == "User" and reviewer_login and reviewer_login.lower() != pr_author.lower():
        perm, role_name = get_collaborator_permission(inst_token, org, repo, reviewer_login, perm_cache)

    conclusion, reason = evaluate_human_review(
        review=review,
        pr_author=pr_author,
        live_head_sha=live_head_sha,
        reviewer_permission=perm,
    )
    if not conclusion:
        print(f"Skipping review {review_id} on {org}/{repo}#{pr_number}: {reason}")
        return 0

    latest_verdict = find_latest_authoritative_verdict_on_head(
        inst_token, org, repo, pr_number, pr_author, live_head_sha, perm_cache
    )
    if latest_verdict and int(latest_verdict["review"].get("id") or 0) > review_id:
        newer_id = int(latest_verdict["review"].get("id") or 0)
        print(
            f"Skipping review {review_id} on {org}/{repo}#{pr_number}: "
            f"superseded on {live_head_sha[:12]} by newer authoritative review {newer_id}."
        )
        return 0

    result = post_human_review_check_run(
        inst_token=inst_token,
        org=org,
        repo=repo,
        pr_number=pr_number,
        base_ref=base_ref,
        live_head_sha=live_head_sha,
        review=review,
        conclusion=conclusion,
        role_name=role_name,
    )
    print(json.dumps(result, indent=2))
    return 0


def find_open_prs_by_head_sha(
    token: str,
    org: str,
    repo: str,
    head_sha: str,
) -> list[dict[str, Any]]:
    matched: list[dict[str, Any]] = []
    page = 1
    while True:
        batch = api_request(
            token,
            "GET",
            f"/repos/{org}/{repo}/pulls?state=open&per_page=100&page={page}",
        )
        if not isinstance(batch, list) or not batch:
            break
        for pr in batch:
            if isinstance(pr, dict) and ((pr.get("head") or {}).get("sha")) == head_sha:
                matched.append(pr)
        if len(batch) < 100:
            break
        page += 1
    return matched


def handle_workflow_run_fork_bridge(
    *,
    inst_token: str,
    org: str,
    repo: str,
    head_sha: str,
) -> int:
    if not SHA_RE.match(head_sha):
        raise RuntimeError(f"Invalid HEAD_SHA for workflow_run bridge: `{head_sha}`.")

    open_prs = find_open_prs_by_head_sha(inst_token, org, repo, head_sha)
    if not open_prs:
        print(f"No open PR found matching head SHA {head_sha[:12]}; nothing to do.")
        return 0

    perm_cache: dict[str, tuple[str, str]] = {}
    for pr_data in open_prs:
        pr_number = int(pr_data.get("number") or 0)
        pr_author = str(((pr_data.get("user") or {}).get("login")) or "")
        base_ref = str(((pr_data.get("base") or {}).get("ref")) or "")
        live_head_sha = str(((pr_data.get("head") or {}).get("sha")) or "")

        latest_verdict = find_latest_authoritative_verdict_on_head(
            inst_token, org, repo, pr_number, pr_author, live_head_sha, perm_cache
        )
        if not latest_verdict:
            print(f"No authoritative review on head {live_head_sha[:12]} for {org}/{repo}#{pr_number}.")
            continue

        if latest_verdict["is_bot"]:
            bot_review_id = int(latest_verdict["review"].get("id") or 0)
            print(
                f"Latest authoritative review on {live_head_sha[:12]} for {org}/{repo}#{pr_number} "
                f"is {EXPECTED_BOT_LOGIN} review {bot_review_id}; preserving bot check run."
            )
            continue

        result = post_human_review_check_run(
            inst_token=inst_token,
            org=org,
            repo=repo,
            pr_number=pr_number,
            base_ref=base_ref,
            live_head_sha=live_head_sha,
            review=latest_verdict["review"],
            conclusion=str(latest_verdict["conclusion"]),
            role_name=str(latest_verdict["role_name"]),
        )
        print(json.dumps(result, indent=2))
    return 0


def main() -> int:
    app_id = os.environ.get("AI_REVIEWER_APP_ID", "").strip()
    private_key = os.environ.get("AI_REVIEWER_PRIVATE_KEY", "").strip()
    event_name = os.environ.get("GITHUB_EVENT_NAME", "pull_request_target").strip()
    org = os.environ.get("TARGET_ORG", "").strip()
    repo = os.environ.get("TARGET_REPO", "").strip()
    pr_raw = os.environ.get("PR_NUMBER", "").strip()
    before_sha = os.environ.get("BEFORE_SHA", "").strip()
    head_sha = os.environ.get("HEAD_SHA", "").strip()
    review_id_raw = os.environ.get("REVIEW_ID", "").strip()

    if not app_id or not private_key:
        print(
            "::notice::AI_REVIEWER_APP_ID or AI_REVIEWER_PRIVATE_KEY secret is not available in this event "
            "(for fork pull_request_review runs, AI Review Fork Bridge handles it from main); skipping."
        )
        return 0

    if org != EXPECTED_ORG:
        raise RuntimeError(f"Refusing to run for unexpected org `{org}` (expected `{EXPECTED_ORG}`).")
    if not repo or not REPO_RE.match(repo) or ".." in repo:
        raise RuntimeError(f"Invalid TARGET_REPO: `{repo}`.")

    jwt_token = mint_jwt(app_id, private_key)
    verify_app_identity(jwt_token)
    inst_token = mint_installation_token(jwt_token, org, repo)

    if event_name == "workflow_run":
        return handle_workflow_run_fork_bridge(
            inst_token=inst_token,
            org=org,
            repo=repo,
            head_sha=head_sha,
        )

    if not pr_raw.isdigit() or int(pr_raw) < 1:
        raise RuntimeError(f"Invalid PR_NUMBER: `{pr_raw}`.")
    pr_number = int(pr_raw)

    if event_name == "pull_request_review":
        if not review_id_raw.isdigit() or int(review_id_raw) < 1:
            raise RuntimeError(f"Invalid REVIEW_ID: `{review_id_raw}`.")
        return handle_pull_request_review(
            inst_token=inst_token,
            org=org,
            repo=repo,
            pr_number=pr_number,
            review_id=int(review_id_raw),
        )

    if event_name == "pull_request_target":
        return handle_synchronize(
            inst_token=inst_token,
            org=org,
            repo=repo,
            pr_number=pr_number,
            before_sha=before_sha,
            head_sha=head_sha,
        )

    print(f"Unsupported GITHUB_EVENT_NAME `{event_name}`; skipping.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
