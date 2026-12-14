"""Direct multimodal requests. Credentials stay in memory and HTTP headers."""
import getpass
import http.client
import sys
import warnings
import json
import math
import os
from pathlib import Path
import re
import time

from . import keychain
from .models import SUITE_MODELS

DEFAULTS = {
    "openai": ("OPENAI_API_KEY", "gpt-5.4-mini"),
    "anthropic": ("ANTHROPIC_API_KEY", "claude-sonnet-4-6"),
    "google": ("GEMINI_API_KEY", "gemini-3.8-flash"),
}
EFFORTS = ("low", "medium", "high")


def options(parser):
    parser.add_argument("--keychain", action="store_true",
                        help="Read saved API keys for providers missing environment keys")
    parser.add_argument("--provider", choices=(*DEFAULTS, "codex"), help="Restrict the suite to one provider")
    parser.add_argument("--rates", nargs=2, type=float, metavar=("INPUT", "OUTPUT"),
                        help="Estimate USD cost using prices per million tokens")
    parser.add_argument("--model", help="Override the direct API model ID")
    parser.add_argument("--effort", choices=EFFORTS, help="Run a single API effort")


def prompt_keys(names, action):
    if not sys.stdin.isatty():
        raise SystemExit("Interactive setup needs a terminal. Set " +
                         " or ".join(DEFAULTS[p][0] for p in names) + " instead.")
    keys = {}
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        for provider in names:
            try:
                entered = getpass.getpass(f"{provider} API key (Enter to {action}): ").strip()
            except (getpass.GetPassWarning, EOFError):
                raise SystemExit("Cannot read keys securely from this terminal.") from None
            if entered:
                if not re.fullmatch(r"[!-~]+", entered):
                    raise SystemExit("Invalid API key format.")
                keys[provider] = entered
    return keys


def manage(provider, forget):
    if provider == "codex":
        raise SystemExit("Codex uses its own login.")
    names = [provider] if provider else list(DEFAULTS)
    store = keychain.native_store(required=True)
    if forget:
        for name in names:
            if keychain.access(store, name, "get_password") is not None:
                keychain.access(store, name, "delete_password")
                print(f"Removed saved {name} key.")
        print("Environment variables are unchanged.")
        return
    keys = prompt_keys(names, "leave unchanged")
    for name, value in keys.items():
        keychain.access(store, name, "set_password", value)
        print(f"Saved {name} key.")
    if not keys:
        print("No changes.")


def credentials(names, *, preview=False, use_keychain=False):
    keys = {p: os.environ.get(DEFAULTS[p][0], "") for p in names}
    if "google" in keys and not keys["google"]:
        keys["google"] = os.environ.get("GOOGLE_API_KEY", "")
    if use_keychain and not all(keys.values()):
        store = keychain.native_store(required=True)
        for provider in names:
            if not keys[provider]:
                keys[provider] = keychain.access(store, provider, "get_password")
    if preview and not any(keys.values()):
        print("No credentials found. Previewing the full selection without verifying access.")
        return dict.fromkeys(names)
    if not any(keys.values()):
        print("No credentials found. Enter keys for this run only or use suite.py --configure to save.")
        keys = prompt_keys(names, "skip")
    if any(v and not re.fullmatch(r"[!-~]+", v) for v in keys.values()):
        raise SystemExit("Invalid API key format.")
    if not any(keys.values()):
        raise SystemExit("No provider selected.")
    return {p: v for p, v in keys.items() if v}


def select(args, legacy, prior=None):
    saved = None
    if prior:
        path = prior / "run.json"
        saved = json.loads(path.read_text()) if path.exists() else {}
    provider = args.provider or (saved.get("provider", "codex") if prior else "openai")
    if saved is not None and provider != saved.get("provider", "codex"):
        raise SystemExit("Retry requires the original provider.")
    if provider == "codex":
        if args.model or args.effort or args.rates:
            raise SystemExit("--model, --rates and --effort are for direct APIs only.")
        return legacy, None
    _, default = DEFAULTS[provider]
    previous = (saved or {}).get("configs")
    model = args.model or (previous[0][0] if previous else default)
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,119}", model):
        raise SystemExit("Invalid model ID.")
    efforts = [args.effort] if args.effort else ([e for _, e in previous] if previous else EFFORTS)
    configs = [(model, e) for e in efforts]
    if previous and previous != [list(c) for c in configs]:
        raise SystemExit("Retry requires the original model and efforts.")
    if args.rates and any(not math.isfinite(rate) or rate < 0 for rate in args.rates):
        raise SystemExit("Rates must be finite and nonnegative.")
    keys = credentials([provider], use_keychain=args.keychain)
    return configs, Client(provider, keys[provider], args.rates)


def endpoint(provider, key):
    if provider == "openai":
        return "api.openai.com", {"Authorization": "Bearer " + key}
    if provider == "anthropic":
        return "api.anthropic.com", {"x-api-key": key, "anthropic-version": "2023-06-01"}
    if provider == "google":
        return "generativelanguage.googleapis.com", {"x-goog-api-key": key}
    raise ValueError("Unknown provider")


def request(provider, key, model, effort, prompt, images):
    host, headers = endpoint(provider, key)
    if provider == "openai":
        parts = [{"type": "input_text", "text": prompt}]
        parts.extend({"type": "input_image", "image_url": "data:image/png;base64," + p}
                     for p in images)
        return (host, "/v1/responses", headers,
                dict(model=model, store=False, reasoning=dict(effort=effort),
                     input=[dict(role="user", content=parts)]))
    if provider == "anthropic":
        parts = [dict(type="text", text=prompt)]
        parts.extend(dict(type="image", source=dict(type="base64", media_type="image/png", data=p))
                     for p in images)
        return (host, "/v1/messages", headers,
                dict(model=model, max_tokens=16384, thinking=dict(type="adaptive"),
                     output_config=dict(effort=effort), messages=[dict(role="user", content=parts)]))
    parts = [dict(text=prompt)]
    parts.extend(dict(inlineData=dict(mimeType="image/png", data=p)) for p in images)
    return (host, f"/v1beta/models/{model}:generateContent", headers, dict(contents=[dict(role="user", parts=parts)],
            generationConfig=dict(thinkingConfig=dict(thinkingLevel=effort.upper()))))


def extract(provider, data):
    if provider == "openai":
        parts = [p for msg in data.get("output", []) if msg["type"] == "message"
                 for p in msg["content"] if p["type"] == "output_text"]
    elif provider == "anthropic":
        parts = [p for p in data.get("content", []) if p["type"] == "text"]
    else:
        parts = [p for c in data.get("candidates", [])[:1]
                 for p in c.get("content", {}).get("parts", []) if not p.get("thought")]
    return "".join(p.get("text", "") for p in parts).encode()


class Client:
    def __init__(self, provider, key, rates=None):
        self.rates = rates
        self.provider = provider
        self._key = key

    def predict(self, model, effort, prompt, images, timeout, metadata):
        host, path, headers, body = request(self.provider, self._key, model, effort, prompt, images)
        conn = http.client.HTTPSConnection(host, timeout=timeout)
        start = time.monotonic()
        try:
            conn.request("POST", path, json.dumps(body), {"Content-Type": "application/json", **headers})
            response = conn.getresponse()
            if response.status != 200:
                raise RuntimeError(f"{self.provider} {model} HTTP {response.status}. Check key, model, effort and quota.")
            data = json.load(response)
        except TimeoutError:
            raise
        except (OSError, http.client.HTTPException, ValueError):
            raise RuntimeError(f"{self.provider} connection or response error") from None
        finally:
            conn.close()
        elapsed = time.monotonic() - start
        usage = data.get("usage", data.get("usageMetadata", {}))
        counts = {k: v for k, v in usage.items() if isinstance(v, int)}
        record = dict(provider=self.provider, model=model, effort=effort,
                      elapsed_s=elapsed, usage=counts)
        if self.rates:
            inputs = counts.get("input_tokens", counts.get("promptTokenCount"))
            outputs = counts.get("output_tokens", counts.get("candidatesTokenCount"))
            if inputs is not None and outputs is not None:
                inputs += counts.get("cache_read_input_tokens", 0) + counts.get("cache_creation_input_tokens", 0)
                outputs += counts.get("thoughtsTokenCount", 0)
                record.update(rates_per_million=self.rates,
                              estimated_usd=(inputs*self.rates[0] + outputs*self.rates[1])/1e6)
        metadata.write_text(json.dumps(record, indent=2))
        if elapsed > timeout:
            raise TimeoutError
        return extract(self.provider, data)


def suite_plan(args, legacy):
    prior = args.retry
    saved = None
    if prior:
        path = prior / "run.json"
        saved = json.loads(path.read_text()) if path.exists() else {}
    if args.provider == "codex" or (prior and saved.get("provider", "codex") == "codex"):
        return select(args, legacy, prior)
    if args.model and not args.provider:
        raise SystemExit("Specify --provider with --model.")
    if args.rates and not args.model:
        raise SystemExit("Use --rates with one explicit --provider and --model.")
    if args.rates and any(not math.isfinite(r) or r < 0 for r in args.rates):
        raise SystemExit("Invalid rates.")
    if saved is not None:
        settings = saved["configs"]
        owners = saved.get("providers") or {m: saved["provider"] for m, _ in settings}
        names = list(dict.fromkeys(owners.values()))
        if args.provider and names != [args.provider]:
            raise SystemExit("Retry requires the original providers.")
        if any((args.model and args.model != m) or (args.effort and args.effort != e)
               for m, e in settings):
            raise SystemExit("Retry requires the original models and efforts.")
    else:
        names = [args.provider] if args.provider else list(DEFAULTS)
    keys = credentials(names, preview=args.plan, use_keychain=args.keychain)
    if prior and len(keys) != len(names):
        raise SystemExit("Missing retry credentials. Set environment keys or use --keychain for saved keys.")
    clients = {p: Client(p, key, args.rates) for p, key in keys.items()}
    if not prior:
        owners = {m: p for p in clients
                  for m in ([args.model] if args.model else SUITE_MODELS[p])}
        settings = [(m, e) for m in owners for e in ([args.effort] if args.effort else EFFORTS)]
    if any(not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,119}", m) or e not in EFFORTS
           for m, e in settings):
        raise SystemExit("Invalid model ID or effort.")
    return settings, {m: clients[p] for m, p in owners.items()}
