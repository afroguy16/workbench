import unittest

from ovue.http.auth import extract_token, is_authorized


class AuthTests(unittest.TestCase):
    def test_reads_x_ovue_secret(self):
        self.assertEqual(extract_token({"X-Ovue-Secret": " abc "}), "abc")

    def test_reads_bearer_token(self):
        self.assertEqual(extract_token({"Authorization": "Bearer abc"}), "abc")

    def test_no_token(self):
        self.assertEqual(extract_token({}), "")

    def test_matching_secret_authorizes(self):
        self.assertTrue(is_authorized({"X-Ovue-Secret": "s3cret"}, "s3cret"))

    def test_wrong_secret_is_rejected(self):
        self.assertFalse(is_authorized({"X-Ovue-Secret": "nope"}, "s3cret"))

    def test_unset_secret_never_authorizes(self):
        self.assertFalse(is_authorized({"X-Ovue-Secret": ""}, ""))


if __name__ == "__main__":
    unittest.main()
