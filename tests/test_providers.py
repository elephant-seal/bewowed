import argparse
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from bewowed import providers
import suite
import sweep


class ProviderTests(unittest.TestCase):
    @patch("bewowed.keychain.native_store", return_value=None)
    def test_credentials(self, store):
        with patch.dict(os.environ, {}, clear=True), patch("sys.stdin.isatty", return_value=True), \
                patch("getpass.getpass", side_effect=["a", "", "g"]):
            self.assertEqual(providers.credentials(providers.DEFAULTS), {"openai": "a", "google": "g"})
            self.assertFalse(os.environ)
        with patch.dict(os.environ, {}, clear=True), patch("sys.stdin.isatty", return_value=False):
            with self.assertRaisesRegex(SystemExit, "OPENAI_API_KEY"):
                providers.credentials(["openai"])

        store.assert_not_called()

    def test_keychain_flag(self):
        parser = argparse.ArgumentParser()
        providers.options(parser)
        args = parser.parse_args(["--keychain", "--provider", "openai"])
        args.plan = False
        args.retry = None
        with patch.dict(os.environ, {}, clear=True), patch("bewowed.keychain.native_store") as native:
            native.return_value.get_password.return_value = "saved"
            providers.select(args, [])
            providers.suite_plan(args, [])
            self.assertEqual(native.return_value.get_password.call_count, 2)
            native.return_value.set_password.assert_not_called()

    def test_persistent_setup_priority_and_forget(self):
        saved = {}
        with patch("bewowed.keychain.native_store") as native, \
                patch("getpass.getpass", side_effect=["one", "", "three"]), \
                patch("sys.stdin.isatty", return_value=True), patch.dict(os.environ, {}, clear=True), \
                patch.object(suite, "setup") as setup, patch("builtins.print") as output:
            store = native.return_value
            store.set_password.side_effect = lambda service, user, key: saved.update({service:key})
            store.get_password.side_effect = lambda service, user: saved.get(service)
            store.delete_password.side_effect = lambda service, user: saved.pop(service)
            with patch("sys.argv", ["suite.py", "--configure"]):
                suite.main()
            self.assertEqual(providers.credentials(providers.DEFAULTS, use_keychain=True), {"openai":"one", "google":"three"})
            os.environ["OPENAI_API_KEY"] = "override"
            self.assertEqual(providers.credentials(["openai"], use_keychain=True), {"openai":"override"})
            with patch("sys.argv", ["suite.py", "--forget", "--provider", "google"]):
                suite.main()
            self.assertEqual(saved, {"BeWOWed.openai":"one"})
            with patch("sys.argv", ["suite.py", "--forget"]):
                suite.main()
            self.assertFalse(saved)
            self.assertEqual(os.environ["OPENAI_API_KEY"], "override")
            setup.assert_not_called()
            self.assertNotIn("three", str(output.call_args_list))

    def test_same_user_context(self):
        images = ["Zmlyc3Q=", "c2Vjb25k"]
        for tier, instruction in [("synthetic", sweep.demo), ("arkit", sweep.arkit.PROMPT)]:
            prompt = instruction + sweep.response_format + '{"id":"room"}'
            for provider in providers.DEFAULTS:
                with self.subTest(provider=provider, tier=tier):
                    _, _, _, body = providers.request(provider, "test", "model", "low", prompt, images)
                    self.assertFalse({"instructions", "system", "systemInstruction", "tools"} & body.keys())
                    field = {"openai":"input", "anthropic":"messages", "google":"contents"}[provider]
                    message, = body[field]
                    self.assertEqual(message["role"], "user")
                    text, *parts = message.get("content", message.get("parts"))
                    self.assertEqual(text["text"], prompt)
                    if provider == "openai":
                        actual = [part["image_url"].split(",", 1)[1] for part in parts]
                    elif provider == "anthropic":
                        actual = [part["source"]["data"] for part in parts]
                    else:
                        actual = [part["inlineData"]["data"] for part in parts]
                    self.assertEqual(actual, images)

    def test_static_suite_and_retry(self):
        parser = argparse.ArgumentParser()
        providers.options(parser)
        args = parser.parse_args([])
        args.retry = None
        args.plan = False
        env = {name: "placeholder" for name, _ in providers.DEFAULTS.values()}
        with patch.dict(os.environ, env, clear=True), \
                patch("http.client.HTTPSConnection", side_effect=AssertionError):
            settings, clients = providers.suite_plan(args, [])
            self.assertEqual(len(settings), 36)
            self.assertEqual(len(clients), 12)
            for provider, models in providers.SUITE_MODELS.items():
                self.assertEqual(len(models), 4)
                for model in models:
                    self.assertEqual(clients[model].provider, provider)
            with TemporaryDirectory() as d:
                args.retry = Path(d)
                (args.retry / "run.json").write_text(json.dumps(dict(provider="multiple",
                    providers={m:c.provider for m,c in clients.items()}, configs=settings)))
                with patch.dict(providers.SUITE_MODELS, {}, clear=True):
                    again, routed = providers.suite_plan(args, [])
                self.assertEqual(again, [list(x) for x in settings])
                self.assertEqual(set(routed), set(clients))

    def test_offline_plan(self):
        for env, count in [({}, 540), ({"OPENAI_API_KEY": "test"}, 180)]:
            with patch.dict(os.environ, env, clear=True), \
                    patch("bewowed.keychain.native_store", return_value=None), \
                    patch("sys.argv", ["suite.py", "--plan"]), \
                    patch("http.client.HTTPSConnection", side_effect=AssertionError), \
                    patch("getpass.getpass", side_effect=AssertionError), \
                    patch("builtins.print") as output:
                suite.main()
                output.assert_any_call(f"Up to {count} inference requests", flush=True)

    def test_api_runs(self):
        result = dict(id="room", v=1, objects=[])
        answer = json.dumps(result)
        line = json.dumps(dict(id="room", views=[dict(png="firstPNG"), dict(png="secondPNG")]))
        for provider, response in {
            "openai": dict(output=[dict(type="message", content=[dict(type="output_text", text=answer)])]),
            "anthropic": dict(content=[dict(type="thinking"), dict(type="text", text=answer)]),
            "google": dict(candidates=[dict(content=dict(parts=[dict(thought=True, text="skip"), dict(text=answer)]))]),
        }.items():
            with self.subTest(provider=provider), TemporaryDirectory() as tmp, \
                    patch("http.client.HTTPSConnection") as connect:
                response.update(usage=dict(input_tokens=10, output_tokens=5))
                stream = io.BytesIO(json.dumps(response).encode())
                stream.status = 200
                conn = connect.return_value
                conn.getresponse.return_value = stream
                client = providers.Client(provider, "secret-key", [1, 2])
                sweep.run((("model", "low"), 0, line), Path(tmp), client=client)
                _, path, body, headers = conn.request.call_args.args
                self.assertIn("secret-key", str(headers))
                self.assertNotIn("secret-key", path + body)
                self.assertLess(body.index("firstPNG"), body.index("secondPNG"))
                directory = Path(tmp) / "model-low"
                self.assertEqual(json.loads((directory/"0").read_text()), result)
                meta = (directory/"0.usage.json").read_text()
                self.assertNotIn("secret-key", meta)
                self.assertEqual(json.loads(meta)["estimated_usd"], 0.00002)

    def test_retry(self):
        parser = argparse.ArgumentParser()
        providers.options(parser)
        with TemporaryDirectory() as tmp, patch.dict(os.environ, GEMINI_API_KEY="test"):
            prior = Path(tmp)
            (prior/"run.json").write_text(json.dumps(dict(provider="google", configs=[["custom", "low"]])))
            configs, client = providers.select(parser.parse_args([]), [], prior)
            self.assertEqual(configs, [("custom", "low")])
            self.assertEqual(client.provider, "google")
            with self.assertRaises(SystemExit):
                providers.select(parser.parse_args(["--provider", "openai"]), [], prior)

    def test_http_error(self):
        with patch("http.client.HTTPSConnection") as connect:
            connect.return_value.getresponse.return_value.status = 401
            with self.assertRaisesRegex(RuntimeError, "HTTP 401"):
                providers.Client("google", "secret").predict("model", "low", "", [], 120, None)
