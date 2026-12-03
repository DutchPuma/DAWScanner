import json
import os
import tempfile
import unittest
from unittest import mock

import licensing

DAY = 86400
T0 = 1_800_000_000.0


class FakePolar:
    """Nagebootste Polar-API: onthoudt wat er gevraagd is en antwoordt vast."""

    def __init__(self, activate=(200, {"id": "act-1"}), validate=(200, {"status": "granted", "expires_at": None}),
                 deactivate=(204, {})):
        self.answers = {"activate": activate, "validate": validate, "deactivate": deactivate}
        self.calls = []
        self.offline = False

    def __call__(self, url, payload):
        action = url.rsplit("/", 1)[-1]
        self.calls.append((action, payload))
        if self.offline:
            raise OSError("geen netwerk")
        return self.answers[action]


class LicensingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "sub", "license.json")
        env = mock.patch.dict(os.environ, {"DAWSCANNER_POLAR_ORG": "org-123",
                                           "DAWSCANNER_POLAR_BENEFIT": "",
                                           "DAWSCANNER_LICENSE_API": "https://example.test"})
        env.start()
        self.addCleanup(env.stop)

    def activate(self, polar=None, key="ABCD-1234-EFGH-5678"):
        polar = polar or FakePolar()
        return licensing.activate(key, path=self.path, post=polar, now=T0), polar

    # -- gratis zonder sleutel --
    def test_no_key_is_free_and_free_features_are_allowed(self):
        info = licensing.status(path=self.path, now=T0)
        self.assertEqual(info["tier"], "free")
        self.assertTrue(licensing.allowed("library", path=self.path, now=T0))
        self.assertFalse(licensing.allowed("render_studio", path=self.path, now=T0))

    def test_unknown_feature_is_never_locked(self):
        self.assertTrue(licensing.allowed("iets-nieuws", path=self.path, now=T0))

    # -- activeren --
    def test_activate_stores_activation_and_unlocks_pro(self):
        state, polar = self.activate()
        self.assertEqual(state["activation_id"], "act-1")
        self.assertEqual([c[0] for c in polar.calls], ["activate", "validate"])
        sent = polar.calls[0][1]
        self.assertEqual(sent["organization_id"], "org-123")
        self.assertEqual(sent["key"], "ABCD-1234-EFGH-5678")
        self.assertIn("label", sent)
        info = licensing.status(path=self.path, now=T0)
        self.assertEqual(info["tier"], "pro")
        self.assertEqual(info["key"], "ABCD…5678")
        self.assertTrue(licensing.allowed("render_studio", path=self.path, now=T0))

    def test_activate_trims_whitespace(self):
        state, _ = self.activate(key="  ABCD-1234-EFGH-5678\n")
        self.assertEqual(state["key"], "ABCD-1234-EFGH-5678")

    def test_activate_unknown_key_gives_plain_message_and_saves_nothing(self):
        polar = FakePolar(activate=(404, {"detail": "Not found"}))
        with self.assertRaises(licensing.LicenseError) as ctx:
            licensing.activate("FOUT", path=self.path, post=polar, now=T0)
        self.assertIn("bestaat niet", str(ctx.exception))
        self.assertFalse(os.path.exists(self.path))

    def test_activation_limit_is_explained(self):
        polar = FakePolar(activate=(403, {"detail": "License key activation limit reached"}))
        with self.assertRaises(licensing.LicenseError) as ctx:
            licensing.activate("KEY-KEY-KEY", path=self.path, post=polar, now=T0)
        self.assertIn("maximale aantal computers", str(ctx.exception))

    def test_activate_offline_is_explained(self):
        polar = FakePolar()
        polar.offline = True
        with self.assertRaises(licensing.LicenseError) as ctx:
            licensing.activate("KEY-KEY-KEY", path=self.path, post=polar, now=T0)
        self.assertIn("internet", str(ctx.exception))

    def test_empty_key_is_refused_before_network(self):
        polar = FakePolar()
        with self.assertRaises(licensing.LicenseError):
            licensing.activate("   ", path=self.path, post=polar, now=T0)
        self.assertEqual(polar.calls, [])

    def test_missing_organization_is_a_clear_error(self):
        with mock.patch.dict(os.environ, {"DAWSCANNER_POLAR_ORG": ""}), \
             mock.patch.object(licensing, "POLAR_ORGANIZATION_ID", ""):
            with self.assertRaises(licensing.LicenseError) as ctx:
                licensing.activate("KEY-KEY-KEY", path=self.path, post=FakePolar(), now=T0)
        self.assertIn("niet ingesteld", str(ctx.exception))

    def test_benefit_id_is_sent_when_configured(self):
        with mock.patch.dict(os.environ, {"DAWSCANNER_POLAR_BENEFIT": "ben-9"}):
            _, polar = self.activate()
        self.assertEqual(polar.calls[1][1]["benefit_id"], "ben-9")

    # -- offline marge --
    def test_pro_survives_offline_within_grace(self):
        self.activate()
        later = T0 + (licensing.OFFLINE_GRACE_DAYS - 1) * DAY
        polar = FakePolar()
        polar.offline = True
        licensing.refresh(path=self.path, post=polar, now=later)
        info = licensing.status(path=self.path, now=later)
        self.assertEqual(info["tier"], "pro")
        self.assertGreaterEqual(info["offline_days_left"], 0)

    def test_pro_pauses_after_grace_and_returns_after_check(self):
        self.activate()
        later = T0 + (licensing.OFFLINE_GRACE_DAYS + 1) * DAY
        info = licensing.status(path=self.path, now=later)
        self.assertEqual(info["tier"], "free")
        self.assertIn("gepauzeerd", info["reason"])
        licensing.refresh(path=self.path, post=FakePolar(), now=later)
        self.assertEqual(licensing.status(path=self.path, now=later)["tier"], "pro")

    def test_refresh_is_rate_limited(self):
        self.activate()
        polar = FakePolar()
        licensing.refresh(path=self.path, post=polar, now=T0 + 3600)
        self.assertEqual(polar.calls, [])
        licensing.refresh(path=self.path, post=polar, now=T0 + 3600, force=True)
        self.assertEqual(len(polar.calls), 1)

    def test_server_error_changes_nothing(self):
        self.activate()
        later = T0 + 2 * DAY
        licensing.refresh(path=self.path, post=FakePolar(validate=(503, {})), now=later)
        self.assertEqual(licensing.status(path=self.path, now=later)["tier"], "pro")

    # -- intrekken en verlopen --
    def test_revoked_key_falls_back_to_free(self):
        self.activate()
        later = T0 + 2 * DAY
        licensing.refresh(path=self.path, post=FakePolar(validate=(200, {"status": "revoked"})), now=later)
        info = licensing.status(path=self.path, now=later)
        self.assertEqual(info["tier"], "free")
        self.assertIn("niet meer geldig", info["reason"])

    def test_expired_license_is_free(self):
        polar = FakePolar(validate=(200, {"status": "granted", "expires_at": "2027-01-01T00:00:00Z"}))
        self.activate(polar)
        after = licensing._parse_time("2027-01-02T00:00:00Z")
        self.assertEqual(licensing.status(path=self.path, now=after)["tier"], "free")

    # -- vrijgeven --
    def test_deactivate_clears_local_state(self):
        self.activate()
        polar = FakePolar()
        self.assertTrue(licensing.deactivate(path=self.path, post=polar))
        self.assertEqual(polar.calls[0][1]["activation_id"], "act-1")
        self.assertFalse(os.path.exists(self.path))
        self.assertEqual(licensing.status(path=self.path, now=T0)["tier"], "free")

    # -- opslag --
    def test_corrupt_file_is_treated_as_free(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with open(self.path, "w") as handle:
            handle.write("{kapot")
        self.assertEqual(licensing.status(path=self.path, now=T0)["tier"], "free")

    def test_state_file_is_private(self):
        self.activate()
        if os.name == "posix":
            self.assertEqual(os.stat(self.path).st_mode & 0o777, 0o600)
        with open(self.path) as handle:
            self.assertEqual(json.load(handle)["activation_id"], "act-1")

    def test_pro_and_free_features_do_not_overlap(self):
        self.assertFalse(set(licensing.PRO_FEATURES) & set(licensing.FREE_FEATURES))


if __name__ == "__main__":
    unittest.main()
