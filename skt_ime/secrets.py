from __future__ import annotations

import os
import subprocess
import sys
from typing import Protocol


class SecretStore(Protocol):
    def set(self, name: str, value: str) -> None: ...
    def get(self, name: str) -> str | None: ...
    def delete(self, name: str) -> None: ...


class EnvironmentSecretStore:
    """Development backend. Production uses an operating-system credential store."""
    def __init__(self, prefix: str = "SKT_IME_SECRET_"):
        self.prefix = prefix

    def _key(self, name: str) -> str:
        return self.prefix + name.upper().replace("-", "_")

    def set(self, name: str, value: str) -> None:
        os.environ[self._key(name)] = value

    def get(self, name: str) -> str | None:
        return os.environ.get(self._key(name))

    def delete(self, name: str) -> None:
        os.environ.pop(self._key(name), None)


class MacOSKeychainStore:
    def __init__(self, service: str = "SKT-IME"):
        self.service = service

    def set(self, name: str, value: str) -> None:
        subprocess.run(["security", "add-generic-password", "-U", "-s", self.service, "-a", name, "-w", value], check=True, capture_output=True)

    def get(self, name: str) -> str | None:
        result = subprocess.run(["security", "find-generic-password", "-s", self.service, "-a", name, "-w"], capture_output=True, text=True)
        return result.stdout.rstrip("\n") if result.returncode == 0 else None

    def delete(self, name: str) -> None:
        subprocess.run(["security", "delete-generic-password", "-s", self.service, "-a", name], check=False, capture_output=True)


class KeyringSecretStore:
    """Uses the platform backend selected by the installed keyring package."""
    def __init__(self, service: str = "SKT-IME"):
        try:
            import keyring
        except ImportError as exc:
            raise RuntimeError("keyring package is required for OS credential storage") from exc
        self._keyring = keyring
        self.service = service

    def set(self, name: str, value: str) -> None:
        self._keyring.set_password(self.service, name, value)

    def get(self, name: str) -> str | None:
        return self._keyring.get_password(self.service, name)

    def delete(self, name: str) -> None:
        self._keyring.delete_password(self.service, name)


def system_secret_store() -> SecretStore:
    """Return a system credential backend, failing closed when unavailable."""
    try:
        return KeyringSecretStore()
    except RuntimeError:
        if sys.platform == "darwin":
            return MacOSKeychainStore()
        raise RuntimeError("an operating-system credential backend is required")
