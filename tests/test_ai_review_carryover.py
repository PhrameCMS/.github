import importlib.util
import pathlib
import unittest
from unittest import mock

SCRIPT_PATH = pathlib.Path(__file__).resolve().parent.parent / "scripts" / "ai-review-carryover.py"
SPEC = importlib.util.spec_from_file_location("ai_review_carryover", SCRIPT_PATH)
assert SPEC is not None and SPEC.loader is not None
carryover = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(carryover)


class CanonicalDiffFingerprintTest(unittest.TestCase):
    def test_clean_rebase_with_shifted_lines_and_new_oids_matches(self) -> None:
        original = (
            "diff --git a/src/Foo.php b/src/Foo.php\n"
            "index 1111111..2222222 100644\n"
            "--- a/src/Foo.php\n"
            "+++ b/src/Foo.php\n"
            "@@ -10,4 +10,5 @@ class Foo\n"
            "     public function bar(): void\n"
            "     {\n"
            "+        echo 'hi';\n"
            "     }\n"
            " }\n"
        )
        rebased = (
            "diff --git a/src/Foo.php b/src/Foo.php\n"
            "index aaaaaaa..bbbbbbb 100644\n"
            "--- a/src/Foo.php\n"
            "+++ b/src/Foo.php\n"
            "@@ -48,4 +48,5 @@ class FooUpdated\n"
            "     public function bar(): void\n"
            "     {\n"
            "+        echo 'hi';\n"
            "     }\n"
            " }\n"
        )
        fp1 = carryover.compute_diff_fingerprint(original)
        fp2 = carryover.compute_diff_fingerprint(rebased)
        self.assertIsNotNone(fp1)
        self.assertEqual(fp1, fp2)

    def test_code_edit_invalidates_fingerprint(self) -> None:
        original = (
            "diff --git a/src/Foo.php b/src/Foo.php\n"
            "index 1111111..2222222 100644\n"
            "--- a/src/Foo.php\n"
            "+++ b/src/Foo.php\n"
            "@@ -10,3 +10,4 @@\n"
            "     {\n"
            "+        echo 'hi';\n"
            "     }\n"
        )
        edited = original.replace("echo 'hi';", "echo 'bye';")
        self.assertNotEqual(
            carryover.compute_diff_fingerprint(original),
            carryover.compute_diff_fingerprint(edited),
        )

    def test_whitespace_edit_invalidates_fingerprint(self) -> None:
        original = (
            "diff --git a/src/Foo.php b/src/Foo.php\n"
            "index 1111111..2222222 100644\n"
            "--- a/src/Foo.php\n"
            "+++ b/src/Foo.php\n"
            "@@ -10,3 +10,4 @@\n"
            "     {\n"
            "+        echo 'hi';\n"
            "     }\n"
        )
        edited = original.replace("+        echo 'hi';", "+    echo 'hi';")
        self.assertNotEqual(
            carryover.compute_diff_fingerprint(original),
            carryover.compute_diff_fingerprint(edited),
        )

    def test_context_line_change_invalidates_fingerprint(self) -> None:
        original = (
            "diff --git a/src/Foo.php b/src/Foo.php\n"
            "index 1111111..2222222 100644\n"
            "--- a/src/Foo.php\n"
            "+++ b/src/Foo.php\n"
            "@@ -10,3 +10,4 @@\n"
            "     public function a(): void\n"
            "+        return;\n"
            "     }\n"
        )
        adjacent_change = original.replace("public function a()", "public function b()")
        self.assertNotEqual(
            carryover.compute_diff_fingerprint(original),
            carryover.compute_diff_fingerprint(adjacent_change),
        )

    def test_mode_change_invalidates_fingerprint(self) -> None:
        original = (
            "diff --git a/bin/run.sh b/bin/run.sh\n"
            "index 1111111..2222222 100644\n"
            "--- a/bin/run.sh\n"
            "+++ b/bin/run.sh\n"
            "@@ -1 +1 @@\n"
            "-echo a\n"
            "+echo b\n"
        )
        executable = original.replace("100644", "100755")
        self.assertNotEqual(
            carryover.compute_diff_fingerprint(original),
            carryover.compute_diff_fingerprint(executable),
        )

    def test_binary_file_rebase_matches_but_content_change_invalidates(self) -> None:
        original = (
            "diff --git a/logo.png b/logo.png\n"
            "index 1111111..aaaaaaa 100644\n"
            "Binary files a/logo.png and b/logo.png differ\n"
        )
        rebased = (
            "diff --git a/logo.png b/logo.png\n"
            "index 2222222..aaaaaaa 100644\n"
            "Binary files a/logo.png and b/logo.png differ\n"
        )
        changed = (
            "diff --git a/logo.png b/logo.png\n"
            "index 2222222..bbbbbbb 100644\n"
            "Binary files a/logo.png and b/logo.png differ\n"
        )
        self.assertEqual(
            carryover.compute_diff_fingerprint(original),
            carryover.compute_diff_fingerprint(rebased),
        )
        self.assertNotEqual(
            carryover.compute_diff_fingerprint(original),
            carryover.compute_diff_fingerprint(changed),
        )

    def test_empty_diff_returns_none(self) -> None:
        self.assertIsNone(carryover.compute_diff_fingerprint(""))


class EvaluateCarryoverTest(unittest.TestCase):
    def test_allows_carryover_when_approved_and_fingerprint_matches(self) -> None:
        fp = "diff-v1:" + "a" * 64
        ok, _ = carryover.evaluate_carryover(
            authoritative_reviews=[{"id": 10, "state": "APPROVED"}],
            prior_check_run={"conclusion": "success", "external_id": fp},
            current_fingerprint=fp,
        )
        self.assertTrue(ok)

    def test_allows_carryover_when_human_approval_supersedes_earlier_changes_requested(self) -> None:
        fp = "diff-v1:" + "a" * 64
        ok, _ = carryover.evaluate_carryover(
            authoritative_reviews=[
                {"id": 10, "state": "CHANGES_REQUESTED"},
                {"id": 20, "state": "APPROVED"},
            ],
            prior_check_run={"conclusion": "success", "external_id": fp},
            current_fingerprint=fp,
        )
        self.assertTrue(ok)

    def test_allows_carryover_even_if_github_dismissed_review_on_rebase_when_check_and_fp_match(self) -> None:
        fp = "diff-v1:" + "a" * 64
        ok, _ = carryover.evaluate_carryover(
            authoritative_reviews=[{"id": 10, "state": "DISMISSED"}],
            prior_check_run={"conclusion": "success", "external_id": fp},
            current_fingerprint=fp,
        )
        self.assertTrue(ok)

    def test_blocks_when_no_authoritative_reviews(self) -> None:
        fp = "diff-v1:" + "a" * 64
        ok, _ = carryover.evaluate_carryover(
            authoritative_reviews=[],
            prior_check_run={"conclusion": "success", "external_id": fp},
            current_fingerprint=fp,
        )
        self.assertFalse(ok)

    def test_blocks_when_latest_review_is_changes_requested(self) -> None:
        fp = "diff-v1:" + "a" * 64
        ok, _ = carryover.evaluate_carryover(
            authoritative_reviews=[
                {"id": 10, "state": "APPROVED"},
                {"id": 20, "state": "CHANGES_REQUESTED"},
            ],
            prior_check_run={"conclusion": "success", "external_id": fp},
            current_fingerprint=fp,
        )
        self.assertFalse(ok)

    def test_blocks_when_fingerprint_differs(self) -> None:
        ok, _ = carryover.evaluate_carryover(
            authoritative_reviews=[{"id": 10, "state": "APPROVED"}],
            prior_check_run={"conclusion": "success", "external_id": "diff-v1:" + "a" * 64},
            current_fingerprint="diff-v1:" + "b" * 64,
        )
        self.assertFalse(ok)

    def test_blocks_legacy_check_run_without_fingerprint(self) -> None:
        ok, _ = carryover.evaluate_carryover(
            authoritative_reviews=[{"id": 10, "state": "APPROVED"}],
            prior_check_run={"conclusion": "success", "external_id": ""},
            current_fingerprint="diff-v1:" + "a" * 64,
        )
        self.assertFalse(ok)

    def test_blocks_when_prior_check_missing_or_failed(self) -> None:
        fp = "diff-v1:" + "a" * 64
        ok_missing, _ = carryover.evaluate_carryover(
            authoritative_reviews=[{"id": 10, "state": "APPROVED"}],
            prior_check_run=None,
            current_fingerprint=fp,
        )
        ok_failed, _ = carryover.evaluate_carryover(
            authoritative_reviews=[{"id": 10, "state": "APPROVED"}],
            prior_check_run={"conclusion": "action_required", "external_id": fp},
            current_fingerprint=fp,
        )
        self.assertFalse(ok_missing)
        self.assertFalse(ok_failed)

    def test_blocks_when_current_fingerprint_unavailable(self) -> None:
        fp = "diff-v1:" + "a" * 64
        ok, _ = carryover.evaluate_carryover(
            authoritative_reviews=[{"id": 10, "state": "APPROVED"}],
            prior_check_run={"conclusion": "success", "external_id": fp},
            current_fingerprint=None,
        )
        self.assertFalse(ok)


class EvaluateHumanReviewTest(unittest.TestCase):
    HEAD = "a" * 40

    def test_human_maintainer_approval_returns_success(self) -> None:
        for perm in ("write", "admin"):
            conclusion, _ = carryover.evaluate_human_review(
                review={
                    "user": {"login": "maintainer", "type": "User"},
                    "state": "APPROVED",
                    "commit_id": self.HEAD,
                },
                pr_author="contributor",
                live_head_sha=self.HEAD,
                reviewer_permission=perm,
            )
            self.assertEqual(conclusion, "success")

    def test_human_maintainer_changes_requested_returns_action_required(self) -> None:
        conclusion, _ = carryover.evaluate_human_review(
            review={
                "user": {"login": "maintainer", "type": "User"},
                "state": "CHANGES_REQUESTED",
                "commit_id": self.HEAD,
            },
            pr_author="contributor",
            live_head_sha=self.HEAD,
            reviewer_permission="write",
        )
        self.assertEqual(conclusion, "action_required")

    def test_rejects_self_review_bots_commented_low_perm_and_stale_commit(self) -> None:
        cases = [
            # Self review (case-insensitive)
            (
                {"user": {"login": "Alice", "type": "User"}, "state": "APPROVED", "commit_id": self.HEAD},
                "alice",
                "admin",
            ),
            # Bot review
            (
                {"user": {"login": "phramecms-ai-reviewer[bot]", "type": "Bot"}, "state": "APPROVED", "commit_id": self.HEAD},
                "alice",
                "admin",
            ),
            # Comment-only review
            (
                {"user": {"login": "bob", "type": "User"}, "state": "COMMENTED", "commit_id": self.HEAD},
                "alice",
                "admin",
            ),
            # Read-only / triage / non-collaborator
            (
                {"user": {"login": "bob", "type": "User"}, "state": "APPROVED", "commit_id": self.HEAD},
                "alice",
                "read",
            ),
            (
                {"user": {"login": "bob", "type": "User"}, "state": "APPROVED", "commit_id": self.HEAD},
                "alice",
                "none",
            ),
            # Stale commit_id
            (
                {"user": {"login": "bob", "type": "User"}, "state": "APPROVED", "commit_id": "b" * 40},
                "alice",
                "admin",
            ),
        ]
        for review, author, perm in cases:
            conclusion, _ = carryover.evaluate_human_review(
                review=review,
                pr_author=author,
                live_head_sha=self.HEAD,
                reviewer_permission=perm,
            )
            self.assertIsNone(conclusion, f"Expected None for case {review} / {perm}")


class ApiBoundaryFailClosedTest(unittest.TestCase):
    def test_compute_pr_diff_fingerprint_fails_closed_on_zero_or_300_files(self) -> None:
        with mock.patch.object(carryover, "api_request") as mock_api:
            mock_api.side_effect = [
                {"object": {"sha": "a" * 40}},
                {"files": []},
            ]
            self.assertIsNone(
                carryover.compute_pr_diff_fingerprint("tok", "PhrameCMS", "core", "main", "b" * 40)
            )

            mock_api.side_effect = [
                {"object": {"sha": "a" * 40}},
                {"files": [{}] * 300},
            ]
            self.assertIsNone(
                carryover.compute_pr_diff_fingerprint("tok", "PhrameCMS", "core", "main", "b" * 40)
            )

    def test_compute_pr_diff_fingerprint_fails_closed_on_http_406_diff(self) -> None:
        with mock.patch.object(carryover, "api_request") as mock_api:
            mock_api.side_effect = [
                {"object": {"sha": "a" * 40}},
                {"files": [{"filename": "src/Foo.php"}]},
                RuntimeError("GitHub API HTTP 406"),
            ]
            self.assertIsNone(
                carryover.compute_pr_diff_fingerprint("tok", "PhrameCMS", "core", "main", "b" * 40)
            )

    def test_verify_app_identity_rejects_wrong_slug_owner_or_contents_write(self) -> None:
        with mock.patch.object(carryover, "api_request") as mock_api:
            mock_api.return_value = {
                "slug": "other-app",
                "owner": {"login": "PhrameCMS"},
                "permissions": {"contents": "read", "checks": "write"},
            }
            with self.assertRaisesRegex(RuntimeError, "IDENTITY MISMATCH"):
                carryover.verify_app_identity("jwt")

            mock_api.return_value = {
                "slug": "phramecms-ai-reviewer",
                "owner": {"login": "PhrameCMS"},
                "permissions": {"contents": "write", "checks": "write"},
            }
            with self.assertRaisesRegex(RuntimeError, "PERMISSION INVARIANT VIOLATION"):
                carryover.verify_app_identity("jwt")

            mock_api.return_value = {
                "slug": "phramecms-ai-reviewer",
                "owner": {"login": "PhrameCMS"},
                "permissions": {"contents": "read", "checks": "read"},
            }
            with self.assertRaisesRegex(RuntimeError, "MISSING PERMISSIONS"):
                carryover.verify_app_identity("jwt")

            mock_api.return_value = {
                "slug": "phramecms-ai-reviewer",
                "owner": {"login": "PhrameCMS"},
                "permissions": {"contents": "read", "checks": "write"},
            }
            app = carryover.verify_app_identity("jwt")
            self.assertEqual(app["slug"], "phramecms-ai-reviewer")

    def test_list_authoritative_reviews_includes_human_maintainers_and_bot_only(self) -> None:
        reviews = [
            {"id": 1, "state": "APPROVED", "user": {"login": "outsider", "type": "User"}},
            {"id": 2, "state": "APPROVED", "user": {"login": "pr-author", "type": "User"}},
            {"id": 3, "state": "APPROVED", "user": {"login": "maintainer", "type": "User"}},
            {"id": 4, "state": "APPROVED", "user": {"login": "phramecms-ai-reviewer[bot]", "type": "Bot"}},
            {"id": 5, "state": "COMMENTED", "user": {"login": "maintainer", "type": "User"}},
        ]
        with mock.patch.object(carryover, "list_all_pr_reviews", return_value=reviews), mock.patch.object(
            carryover,
            "get_collaborator_permission",
            side_effect=lambda _t, _o, _r, user, _c: ("write", "maintain") if user == "maintainer" else ("read", "read"),
        ):
            result = carryover.list_authoritative_reviews("tok", "PhrameCMS", "core", 11, "pr-author")
            self.assertEqual([r["id"] for r in result], [3, 4])

    def test_fork_pr_rebase_carryover_succeeds_without_repo_match_restriction(self) -> None:
        before_sha = "1" * 40
        head_sha = "2" * 40
        fp = "diff-v1:" + "c" * 64

        def fake_api(_tok: str, method: str, path: str, payload: dict[str, object] | None = None, **_kw: object) -> object:
            if method == "GET" and path == "/repos/PhrameCMS/core/pulls/99":
                return {
                    "state": "open",
                    "user": {"login": "fork-contributor"},
                    "base": {"ref": "main"},
                    "head": {"sha": head_sha, "repo": {"full_name": "fork-contributor/core"}},
                }
            if method == "POST" and path == "/repos/PhrameCMS/core/check-runs":
                assert payload is not None
                self.assertEqual(payload["head_sha"], head_sha)
                self.assertEqual(payload["conclusion"], "success")
                self.assertEqual(payload["external_id"], fp)
                return {"id": 555, "html_url": "https://example.test/runs/555"}
            raise AssertionError(f"Unexpected API call: {method} {path}")

        with mock.patch.object(carryover, "api_request", side_effect=fake_api), mock.patch.object(
            carryover, "find_latest_bot_check_run", side_effect=[None, {"conclusion": "success", "external_id": fp}]
        ), mock.patch.object(
            carryover, "list_authoritative_reviews", return_value=[{"id": 77, "state": "APPROVED"}]
        ), mock.patch.object(
            carryover, "compute_pr_diff_fingerprint", return_value=fp
        ):
            rc = carryover.handle_synchronize(
                inst_token="tok",
                org="PhrameCMS",
                repo="core",
                pr_number=99,
                before_sha=before_sha,
                head_sha=head_sha,
            )
            self.assertEqual(rc, 0)

    def test_get_collaborator_permission_returns_none_on_404_and_propagates_5xx_or_network_errors(self) -> None:
        with mock.patch.object(
            carryover,
            "api_request",
            side_effect=carryover.GitHubApiError("Not found", status_code=404),
        ):
            cache: dict[str, tuple[str, str]] = {}
            self.assertEqual(
                carryover.get_collaborator_permission("tok", "PhrameCMS", "core", "ghost", cache),
                ("none", "none"),
            )
            self.assertEqual(cache["ghost"], ("none", "none"))

        with mock.patch.object(
            carryover,
            "api_request",
            side_effect=carryover.GitHubApiError("Rate limited", status_code=429),
        ):
            with self.assertRaises(carryover.GitHubApiError):
                carryover.get_collaborator_permission("tok", "PhrameCMS", "core", "maintainer")

        with mock.patch.object(
            carryover,
            "api_request",
            side_effect=carryover.GitHubApiError("Network timeout", status_code=None),
        ):
            with self.assertRaises(carryover.GitHubApiError):
                carryover.get_collaborator_permission("tok", "PhrameCMS", "core", "maintainer")

    def test_handle_pull_request_review_posts_approved_changes_requested_and_skips_duplicates_or_superseded(self) -> None:
        head_sha = "a" * 40
        fp = "diff-v1:" + "d" * 64

        # 1. Human APPROVED posts success + external_id=diff-v1:...
        posted: list[dict[str, object]] = []

        def fake_api_approved(_tok: str, method: str, path: str, payload: dict[str, object] | None = None, **_kw: object) -> object:
            if method == "GET" and path == "/repos/PhrameCMS/core/pulls/15":
                return {
                    "state": "open",
                    "user": {"login": "contributor"},
                    "base": {"ref": "main"},
                    "head": {"sha": head_sha},
                }
            if method == "GET" and path == "/repos/PhrameCMS/core/pulls/15/reviews/101":
                return {
                    "id": 101,
                    "state": "APPROVED",
                    "commit_id": head_sha,
                    "user": {"login": "maintainer", "type": "User"},
                }
            if method == "POST" and path == "/repos/PhrameCMS/core/check-runs":
                assert payload is not None
                posted.append(payload)
                return {"id": 901, "html_url": "https://example.test/runs/901"}
            raise AssertionError(f"Unexpected call: {method} {path}")

        with mock.patch.object(carryover, "api_request", side_effect=fake_api_approved), mock.patch.object(
            carryover, "get_collaborator_permission", return_value=("write", "maintain")
        ), mock.patch.object(
            carryover,
            "list_all_pr_reviews",
            return_value=[{"id": 101, "state": "APPROVED", "commit_id": head_sha, "user": {"login": "maintainer", "type": "User"}}],
        ), mock.patch.object(
            carryover, "find_latest_bot_check_run", return_value=None
        ), mock.patch.object(
            carryover, "compute_pr_diff_fingerprint", return_value=fp
        ):
            rc = carryover.handle_pull_request_review(
                inst_token="tok", org="PhrameCMS", repo="core", pr_number=15, review_id=101
            )
            self.assertEqual(rc, 0)
            self.assertEqual(len(posted), 1)
            self.assertEqual(posted[0]["conclusion"], "success")
            self.assertEqual(posted[0]["external_id"], fp)

        # 2. Duplicate Review ID already recorded on head -> idempotent skip (no POST)
        with mock.patch.object(carryover, "find_latest_bot_check_run", return_value={
            "conclusion": "success",
            "output": {"summary": "Review ID: `101`"},
        }), mock.patch.object(carryover, "api_request") as mock_post:
            res = carryover.post_human_review_check_run(
                inst_token="tok",
                org="PhrameCMS",
                repo="core",
                pr_number=15,
                base_ref="main",
                live_head_sha=head_sha,
                review={"id": 101, "user": {"login": "maintainer"}},
                conclusion="success",
                role_name="maintain",
            )
            self.assertTrue(res.get("skipped"))
            mock_post.assert_not_called()

        # 3. Human CHANGES_REQUESTED posts action_required without external_id
        posted_cr: list[dict[str, object]] = []
        with mock.patch.object(carryover, "find_latest_bot_check_run", return_value=None), mock.patch.object(
            carryover,
            "api_request",
            side_effect=lambda _t, m, p, payload=None, **_k: (posted_cr.append(payload) or {"id": 902, "html_url": "https://example.test/runs/902"}),
        ):
            carryover.post_human_review_check_run(
                inst_token="tok",
                org="PhrameCMS",
                repo="core",
                pr_number=15,
                base_ref="main",
                live_head_sha=head_sha,
                review={"id": 102, "user": {"login": "maintainer"}},
                conclusion="action_required",
                role_name="admin",
            )
            self.assertEqual(len(posted_cr), 1)
            self.assertEqual(posted_cr[0]["conclusion"], "action_required")
            self.assertNotIn("external_id", posted_cr[0])

        # 4. Out-of-order / superseded review (newer bot review id=200 exists) -> skipped (no POST)
        posted_stale: list[dict[str, object]] = []
        with mock.patch.object(carryover, "api_request", side_effect=fake_api_approved), mock.patch.object(
            carryover, "get_collaborator_permission", return_value=("write", "maintain")
        ), mock.patch.object(
            carryover,
            "list_all_pr_reviews",
            return_value=[
                {"id": 101, "state": "APPROVED", "commit_id": head_sha, "user": {"login": "maintainer", "type": "User"}},
                {"id": 200, "state": "CHANGES_REQUESTED", "commit_id": head_sha, "user": {"login": "phramecms-ai-reviewer[bot]", "type": "Bot"}},
            ],
        ), mock.patch.object(
            carryover, "post_human_review_check_run", side_effect=lambda **_k: posted_stale.append({})
        ):
            rc = carryover.handle_pull_request_review(
                inst_token="tok", org="PhrameCMS", repo="core", pr_number=15, review_id=101
            )
            self.assertEqual(rc, 0)
            self.assertEqual(posted_stale, [])

    def test_fork_bridge_preserves_newer_bot_review_and_posts_newer_human_review(self) -> None:
        head_sha = "b" * 40
        open_pr = {
            "number": 42,
            "user": {"login": "fork-dev"},
            "base": {"ref": "main"},
            "head": {"sha": head_sha},
        }

        # Case A: Human approved (id=100), then bot posted CHANGES_REQUESTED (id=200) -> MUST NOT overwrite bot check run!
        with mock.patch.object(carryover, "find_open_prs_by_head_sha", return_value=[open_pr]), mock.patch.object(
            carryover,
            "list_all_pr_reviews",
            return_value=[
                {"id": 100, "state": "APPROVED", "commit_id": head_sha, "user": {"login": "maintainer", "type": "User"}},
                {"id": 200, "state": "CHANGES_REQUESTED", "commit_id": head_sha, "user": {"login": "phramecms-ai-reviewer[bot]", "type": "Bot"}},
            ],
        ), mock.patch.object(
            carryover, "get_collaborator_permission", return_value=("admin", "admin")
        ), mock.patch.object(
            carryover, "post_human_review_check_run"
        ) as mock_post_human:
            rc = carryover.handle_workflow_run_fork_bridge(
                inst_token="tok", org="PhrameCMS", repo="core", head_sha=head_sha
            )
            self.assertEqual(rc, 0)
            mock_post_human.assert_not_called()

        # Case B: Bot posted CHANGES_REQUESTED (id=100), then human maintainer approved (id=200) -> posts success!
        with mock.patch.object(carryover, "find_open_prs_by_head_sha", return_value=[open_pr]), mock.patch.object(
            carryover,
            "list_all_pr_reviews",
            return_value=[
                {"id": 100, "state": "CHANGES_REQUESTED", "commit_id": head_sha, "user": {"login": "phramecms-ai-reviewer[bot]", "type": "Bot"}},
                {"id": 200, "state": "APPROVED", "commit_id": head_sha, "user": {"login": "maintainer", "type": "User"}},
            ],
        ), mock.patch.object(
            carryover, "get_collaborator_permission", return_value=("write", "maintain")
        ), mock.patch.object(
            carryover, "post_human_review_check_run", return_value={"ok": True}
        ) as mock_post_human:
            rc = carryover.handle_workflow_run_fork_bridge(
                inst_token="tok", org="PhrameCMS", repo="core", head_sha=head_sha
            )
            self.assertEqual(rc, 0)
            mock_post_human.assert_called_once()
            kwargs = mock_post_human.call_args.kwargs
            self.assertEqual(kwargs["conclusion"], "success")
            self.assertEqual(kwargs["review"]["id"], 200)
            self.assertEqual(kwargs["role_name"], "maintain")


if __name__ == "__main__":
    unittest.main()
