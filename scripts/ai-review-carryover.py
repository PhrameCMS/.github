#!/usr/bin/env python3
"""Carry forward a `phramecms-ai-reviewer[bot]` `AI Code Review` Check Run across
clean rebases or base-branch merges ONLY when the canonical PR diff is byte-for-byte
unchanged.

Security invariants:
1. Runs from the trusted base branch via `pull_request_target` without checking out
   or executing any code from the target Pull Request.
2. Verifies via `GET /app` that the GitHub App is `phramecms-ai-reviewer` owned by
   `PhrameCMS` with `contents != write` before minting a repository-scoped token
   with only `contents: read`, `pull_requests: read`, `checks: write`, `metadata: read`.
3. Fails closed on any diff change, conflict resolution, `CHANGES_REQUESTED` review,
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

REPO_RE = re.compile(r"^[a-zA-Z0-9._-]+$")
SHA_RE = re.compile(r"^[0-9a-f]{40}$")
INDEX_LINE_RE = re.compile(r"^index ([0-9a-f]+)\.\.([0-9a-f]+)(?: ([0-7]+))?$")
HUNK_HEADER_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+\d+(?:,\d+)? @@(?: .*)?$")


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
            "User-Agent": "PhrameCMS-AI-Reviewer-Carryover/1.0",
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
        raise RuntimeError(f"GitHub API HTTP {exc.code} on {method} {path}: {err_body}") from None
    except urllib.error.URLError as exc:
        raise RuntimeError(f"GitHub API network error on {method} {path}: {exc.reason}") from None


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


def list_bot_reviews(token: str, org: str, repo: str, pr_number: int) -> list[dict[str, Any]]:
    bot_reviews: list[dict[str, Any]] = []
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
            login = ((review.get("user") or {}).get("login")) if isinstance(review, dict) else None
            state = review.get("state") if isinstance(review, dict) else None
            if login == EXPECTED_BOT_LOGIN and state in {"APPROVED", "CHANGES_REQUESTED", "DISMISSED"}:
                bot_reviews.append(review)
        if len(batch) < 100:
            break
        page += 1
    return bot_reviews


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
    bot_reviews: list[dict[str, Any]],
    prior_check_run: dict[str, Any] | None,
    current_fingerprint: str | None,
) -> tuple[bool, str]:
    """Pure decision function for unit testing and runtime enforcement."""
    if not bot_reviews:
        return False, "No prior phramecms-ai-reviewer[bot] review found on this PR."

    latest_review = max(bot_reviews, key=lambda r: int(r.get("id") or 0))
    if latest_review.get("state") == "CHANGES_REQUESTED":
        return False, "Latest phramecms-ai-reviewer[bot] review is CHANGES_REQUESTED."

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
            f"PR diff changed (`{prior_fp[:20]}...` -> `{current_fingerprint[:20]}...`); fresh AI Code Review required.",
        )

    return True, f"Canonical PR diff unchanged (`{current_fingerprint}`)."


def main() -> int:
    app_id = os.environ.get("AI_REVIEWER_APP_ID", "").strip()
    private_key = os.environ.get("AI_REVIEWER_PRIVATE_KEY", "").strip()
    org = os.environ.get("TARGET_ORG", "").strip()
    repo = os.environ.get("TARGET_REPO", "").strip()
    pr_raw = os.environ.get("PR_NUMBER", "").strip()
    before_sha = os.environ.get("BEFORE_SHA", "").strip()
    head_sha = os.environ.get("HEAD_SHA", "").strip()

    if not app_id or not private_key:
        print(
            "::notice::AI_REVIEWER_APP_ID or AI_REVIEWER_PRIVATE_KEY secret is not configured; "
            "skipping AI Code Review carryover."
        )
        return 0

    if org != EXPECTED_ORG:
        raise RuntimeError(f"Refusing to run for unexpected org `{org}` (expected `{EXPECTED_ORG}`).")
    if not repo or not REPO_RE.match(repo) or ".." in repo:
        raise RuntimeError(f"Invalid TARGET_REPO: `{repo}`.")
    if not pr_raw.isdigit() or int(pr_raw) < 1:
        raise RuntimeError(f"Invalid PR_NUMBER: `{pr_raw}`.")
    pr_number = int(pr_raw)
    if not SHA_RE.match(before_sha) or not SHA_RE.match(head_sha):
        raise RuntimeError(f"Invalid BEFORE_SHA or HEAD_SHA (`{before_sha}` / `{head_sha}`).")

    jwt_token = mint_jwt(app_id, private_key)
    verify_app_identity(jwt_token)
    inst_token = mint_installation_token(jwt_token, org, repo)

    pr_data = api_request(inst_token, "GET", f"/repos/{org}/{repo}/pulls/{pr_number}")
    if pr_data.get("state") != "open":
        print(f"PR #{pr_number} is not open; skipping carryover.")
        return 0

    head_info = pr_data.get("head") or {}
    base_info = pr_data.get("base") or {}
    head_repo_full_name = (head_info.get("repo") or {}).get("full_name")
    base_ref = base_info.get("ref")

    if head_repo_full_name != f"{org}/{repo}":
        print(f"Refusing carryover for external fork `{head_repo_full_name}`.")
        return 0

    existing_head_check = find_latest_bot_check_run(inst_token, org, repo, head_sha)
    if existing_head_check and existing_head_check.get("conclusion") == "success":
        print(f"Commit {head_sha[:12]} already has a green AI Code Review check run; nothing to do.")
        return 0

    bot_reviews = list_bot_reviews(inst_token, org, repo, pr_number)
    prior_check_run = find_latest_bot_check_run(inst_token, org, repo, before_sha)
    current_fp = (
        compute_pr_diff_fingerprint(inst_token, org, repo, base_ref, head_sha)
        if isinstance(base_ref, str) and base_ref
        else None
    )

    should_carry, reason = evaluate_carryover(
        bot_reviews=bot_reviews,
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
        f"so the prior `phramecms-ai-reviewer[bot]` approval remains valid."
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


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
