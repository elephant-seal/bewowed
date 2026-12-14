"""BeWOWed credentials in native stores only. Never use a file fallback."""
import sys


def native_store(required=False):
    try:
        if sys.platform == "darwin":
            from keyring.backends.macOS import Keyring
        elif sys.platform == "win32":
            from keyring.backends.Windows import WinVaultKeyring as Keyring
        elif sys.platform.startswith("linux"):
            from keyring.backends.SecretService import Keyring
        else:
            raise RuntimeError
        if Keyring.priority > 0:
            return Keyring()
    except ImportError:
        if required:
            raise SystemExit("Install keyring in this environment with uv pip install keyring.") from None
    except RuntimeError:
        pass
    if required:
        raise SystemExit("Native credential store unavailable. Check your OS keychain or use environment variables.")
    return None


def access(store, provider, action, *args):
    # Separate services prevent credential collisions on Windows.
    try:
        return getattr(store, action)(f"BeWOWed.{provider}", "api-key", *args)
    except Exception:
        # Backend exceptions can contain account details.
        raise SystemExit(f"Unable to {action} for {provider}. Check OS keychain permissions.") from None
