"""Offline regression tests. No connection to a real panel or GitHub."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "baota-panel"))
import bt_api as bt
import deploy
import rustsite


class TestSkill(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.file = self.base / "plugin.zip"
        self.file.write_bytes(b"fixture")
        self.opts = SimpleNamespace(target="rustidc", apply=True, accept_https=True,
                                    domain="idc.example.com", email="me@example.com", zip=self.file, upgrade_manager=False, project=None, app_zip=self.file,
                                    app_sha256=hashlib.sha256(self.file.read_bytes()).hexdigest(), allow_build=False)
        self.panel = Mock()
        self.panel.url.hostname = "panel.example.com"
        self.panel.system.return_value = {"version": "13.0.0"}

    def test_user_paths_and_no_overwrite(self):
        env = dict(os.environ, HOME=str(self.base), USERPROFILE=str(self.base))
        args = [sys.executable, "-B", str(ROOT / "install.py"), "both"]
        subprocess.run(args, check=True, env=env, capture_output=True)
        subprocess.run(args, check=True, env=env, capture_output=True)
        for directory in (".claude", ".agents"):
            pkg = self.base / directory / "skills/baota-panel"
            self.assertTrue((pkg / "SKILL.md").is_file())
            self.assertFalse((pkg / "servers.json").exists())
            subprocess.run([sys.executable, "-B", str(pkg / "deploy.py"), "--help"], check=True, env=env, capture_output=True)
        old = pkg / "bt_api.py"
        old.write_text("customized")
        self.assertNotEqual(subprocess.run(args, env=env, capture_output=True).returncode, 0)
        self.assertEqual(old.read_text(), "customized")

    def test_signing_redaction_and_config(self):
        for addr in ["http://panel.example.com", "https://panel.example.com/login", "https://u:p@panel.example.com"]:
            with self.assertRaises(bt.Error):
                bt.parse_origin(addr)
        with patch("time.time", return_value=1234567890):
            body = bt.signed_params("abc", {"action": "test"})
        self.assertEqual(body["request_token"], hashlib.md5(b"1234567890900150983cd24fb0d6963f7d28e17f72").hexdigest())
        with self.assertRaises(bt.Error):
            bt.signed_params("abc", {"request_time": 1})
        for item in [{"data": [{"private_key": "canary", "ticket": "canary", "env": {"A": "canary"}}]},
                     "Authorization: Bearer canary", "DATABASE_PASSWORD=canary", "mysql://u:canary@db"]:
            self.assertNotIn("canary", str(bt.redact(item)))
        secret = self.base / "test.key"
        bt.store_private(secret, "demo")
        self.assertEqual(bt.private_value(secret), "demo")
        if os.name == "posix":
            secret.chmod(0o644)
            with self.assertRaises(bt.Error):
                bt.private_value(secret)

    def test_upload_ticket_and_saved_ca(self):
        ticket = self.base / "ticket.json"
        data = {"ticket": "c" * 32, "size": 1536}
        bt.store_private(ticket, json.dumps(data))
        self.assertEqual(rustsite.read_ticket(ticket), data)
        for bad in (dict(data, op="restart"), dict(data, size=True), dict(data, ticket="x")):
            ticket.write_text(json.dumps(bad))
            with self.assertRaises(bt.Error):
                rustsite.read_ticket(ticket)
        conf = self.base / "servers.json"
        conf.write_text(json.dumps({"servers": {"demo": {"panel_url": "https://panel.example.com"}}}))
        cert = str(self.base / "ca.crt")
        with patch.dict(os.environ, {"BT_PANEL_SERVERS_FILE": str(conf), "BT_CA_FILE": cert}):
            self.assertEqual(bt.server_config("demo")["ca_file"], cert)

    def test_wrong_package_or_existing_plugin(self):
        for version in (None, "2.6.0", "2.9.0"):
            with self.assertRaises(bt.Error):
                deploy.install_plugin(self.panel, version, self.file, False)
        deploy.install_plugin(self.panel, deploy.VERSION, self.file, False)
        self.panel.call.assert_not_called()

    def test_staging_conflict_and_unsafe_response(self):
        with patch.object(deploy, "package", return_value=b"fixture"):
            self.panel.call.side_effect = [[dict(filename="temp")],
                dict(PATH=deploy.PANEL + "/temp", DIR=["another-plugin"], FILES=[])]
            with self.assertRaises(bt.Error):
                deploy.install_plugin(self.panel, None, self.file, False)
            self.panel.call.side_effect = [[], dict(name="rustsite", versions=deploy.VERSION,
                                                   tmp_path="/tmp/other", old_version="0")]
            with self.assertRaises(bt.Error):
                deploy.install_plugin(self.panel, None, self.file, False)
        self.assertNotIn("/plugin?action=input_zip", str(self.panel.call.call_args_list))

    def test_readonly_and_existing_domain(self):
        self.opts.apply = False
        self.panel.call.return_value = []
        deploy.deploy(self.panel, self.opts)
        self.assertEqual(self.panel.call.call_count, 1)
        self.opts.apply = True
        self.opts.accept_https = False
        with self.assertRaises(bt.Error):
            deploy.deploy(self.panel, self.opts)
        self.opts.accept_https = True
        with patch.object(deploy, "plugin_version", return_value=deploy.VERSION), patch.object(
            rustsite, "call", return_value=dict(managerVersion=deploy.VERSION, appSchemas=[1], sites=[dict(domain=self.opts.domain)])) as run:
            with self.assertRaises(bt.Error):
                deploy.deploy(self.panel, self.opts)
            self.assertEqual(run.call_count, 1)

    def test_import_install_and_tls_retry(self):
        self.panel.call.side_effect = [[], [], dict(name="rustsite", versions=deploy.VERSION,
            tmp_path=deploy.PANEL+"/temp/rustsite", old_version="0"), [], dict(status=True),
            [dict(filename="rustsite")], dict(data=json.dumps(dict(name="rustsite", versions=deploy.VERSION)))]
        app = dict(id="rustidc", schema=1, access="website", mysql=True,
                   fields=[dict(env=k, firstBoot=True) for k in ("RUSTIDC_ADMIN_EMAIL", "RUSTIDC_ADMIN_PASSWORD")])
        site = dict(domain=self.opts.domain, revision="rev", kind="website", app=app, version="0.1.0")
        view = dict(managerVersion=deploy.VERSION, appSchemas=[1], sites=[])
        preview = dict(app=app, cargo=False, version="0.1.0", mysql="8.4.13", fingerprint=self.opts.app_sha256)
        with patch.object(deploy, "package", return_value=b"manager"), \
             patch.object(deploy, "password_for", return_value="hidden-fixture"), patch.object(
             rustsite, "upload", return_value={"ticket":"t", "size":7}), patch.object(
             rustsite, "call", side_effect=[view, preview, site, bt.Error("pending")]) as run:
            with self.assertRaisesRegex(bt.Error, "pending"):
                deploy.deploy(self.panel, self.opts)
            self.assertEqual([x.args[1]["op"] for x in run.call_args_list],
                             ["overview", "appInspect", "appInstall", "appHttps"])
        self.opts.target = "https"
        view["sites"] = [site]
        with patch.object(deploy, "plugin_version", return_value=deploy.VERSION), \
             patch.object(deploy, "public_check") as check, patch.object(rustsite, "call",
             side_effect=[view, dict(https=True, domain=self.opts.domain), dict(healthy=True)]) as run:
            deploy.deploy(self.panel, self.opts)
            self.assertEqual([x.args[1]["op"] for x in run.call_args_list], ["overview", "appHttps", "probe"])
            check.assert_called_once_with(self.opts.domain, "0.1.0")

    def test_manager_version_is_independent(self):
        for version in ("3.0.0", "3.10.0", "4.0.0"):
            deploy.install_plugin(self.panel, version, self.file, True)
        with patch.object(deploy, "plugin_version", return_value="2.7.0"):
            for self.opts.upgrade_manager in (False, True):
                with self.assertRaises(bt.Error):
                    deploy.deploy(self.panel, self.opts)
        self.panel.call.assert_not_called()

    def test_newer_manager_and_internal_application(self):
        self.opts.target = "app"
        self.opts.domain = self.opts.email = self.opts.inputs_file = None
        self.opts.project = "pulse"
        self.opts.accept_https = False
        view = dict(managerVersion="4.0.0", appSchemas=[1, 2], sites=[])
        app = dict(id="pulse", schema=1, access="internal", fields=[])
        preview = dict(app=app, version="1.5.0", fingerprint=self.opts.app_sha256, cargo=False)
        site = dict(domain="pulse", app=app, version="1.5.0", port=12345, kind="project")
        with patch.object(deploy, "plugin_version", return_value="4.0.0"), \
             patch.object(rustsite, "upload", return_value={"ticket":"t", "size":7}), \
             patch.object(rustsite, "call", side_effect=[view, preview, site, {"healthy":True}]) as run:
            deploy.deploy(self.panel, self.opts)
            self.assertEqual([x.args[1]["op"] for x in run.call_args_list],
                             ["overview", "appInspect", "appInstall", "probe"])
            self.assertNotIn("database", run.call_args_list[2].args[1])
        self.panel.call.assert_not_called()

    def test_reject_swapped_apps_and_bad_release_metadata(self):
        self.opts.app_sha256 = "0" * 64
        with self.assertRaises(bt.Error):
            deploy.application_package(self.opts)
        self.opts.app_zip = self.opts.app_sha256 = None
        with patch("http.client.HTTPSConnection") as conn:
            reply = conn.return_value.getresponse.return_value
            reply.status = 200
            reply.read.return_value = b'{"tag_name":"v3.0.0","assets":[{"name":"rustsite.zip"}]}'
            with self.assertRaises(bt.Error):
                deploy.application_package(self.opts)
        self.panel.call.assert_not_called()

    def test_public_readiness_must_be_real(self):
        reply = Mock(status=200)
        with patch("http.client.HTTPSConnection") as conn:
            conn.return_value.getresponse.return_value = reply
            for lab, ok in [(True, True), (False, False)]:
                reply.read.return_value = json.dumps(dict(lab=lab, ok=ok, version="0.1.0")).encode()
                with self.assertRaises(bt.Error):
                    deploy.public_check(self.opts.domain, "0.1.0")


if __name__ == "__main__":
    unittest.main()
