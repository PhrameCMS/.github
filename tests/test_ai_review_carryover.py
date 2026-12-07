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
            bot_reviews=[{"id": 10, "state": "APPROVED"}],
            prior_check_run={"conclusion": "success", "external_id": fp},
            current_fingerprint=fp,
        )
        self.assertTrue(ok)

    def test_allows_carryover_even_if_github_dismissed_review_on_rebase_when_check_and_fp_match(self) -> None:
        fp = "diff-v1:" + "a" * 64
        ok, _ = carryover.evaluate_carryover(
            bot_reviews=[{"id": 10, "state": "DISMISSED"}],
            prior_check_run={"conclusion": "success", "external_id": fp},
            current_fingerprint=fp,
        )
        self.assertTrue(ok)

    def test_blocks_when_latest_review_is_changes_requested(self) -> None:
        fp = "diff-v1:" + "a" * 64
        ok, _ = carryover.evaluate_carryover(
            bot_reviews=[
                {"id": 10, "state": "APPROVED"},
                {"id": 20, "state": "CHANGES_REQUESTED"},
            ],
            prior_check_run={"conclusion": "success", "external_id": fp},
            current_fingerprint=fp,
        )
        self.assertFalse(ok)

    def test_blocks_when_fingerprint_differs(self) -> None:
        ok, _ = carryover.evaluate_carryover(
            bot_reviews=[{"id": 10, "state": "APPROVED"}],
            prior_check_run={"conclusion": "success", "external_id": "diff-v1:" + "a" * 64},
            current_fingerprint="diff-v1:" + "b" * 64,
        )
        self.assertFalse(ok)

    def test_blocks_legacy_check_run_without_fingerprint(self) -> None:
        ok, _ = carryover.evaluate_carryover(
            bot_reviews=[{"id": 10, "state": "APPROVED"}],
            prior_check_run={"conclusion": "success", "external_id": ""},
            current_fingerprint="diff-v1:" + "a" * 64,
        )
        self.assertFalse(ok)

    def test_blocks_when_prior_check_missing_or_failed(self) -> None:
        fp = "diff-v1:" + "a" * 64
        ok_missing, _ = carryover.evaluate_carryover(
            bot_reviews=[{"id": 10, "state": "APPROVED"}],
            prior_check_run=None,
            current_fingerprint=fp,
        )
        ok_failed, _ = carryover.evaluate_carryover(
            bot_reviews=[{"id": 10, "state": "APPROVED"}],
            prior_check_run={"conclusion": "action_required", "external_id": fp},
            current_fingerprint=fp,
        )
        self.assertFalse(ok_missing)
        self.assertFalse(ok_failed)

    def test_blocks_when_current_fingerprint_unavailable(self) -> None:
        fp = "diff-v1:" + "a" * 64
        ok, _ = carryover.evaluate_carryover(
            bot_reviews=[{"id": 10, "state": "APPROVED"}],
            prior_check_run={"conclusion": "success", "external_id": fp},
            current_fingerprint=None,
        )
        self.assertFalse(ok)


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


if __name__ == "__main__":
    unittest.main()
