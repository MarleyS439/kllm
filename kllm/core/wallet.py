# SPDX-License-Identifier: LicenseRef-KLLM-Proprietary
"""
Secrets in KDE Wallet (KWallet), never in a file.

KLLM keeps its own API keys in the "KLLM" folder of the network wallet. It can also read the keys the Kepler assistant
saved in its "Kepler" folder, so a key typed once serves both apps. Values go to kwallet-query through standard input,
never on the command line (which other programs can see). With the wallet closed, KDE itself asks for its password,
so these calls can block: run them outside the GUI thread.
"""
import shutil
import subprocess
from typing import List, Optional

FOLDER = "KLLM"
KEPLER_FOLDER = "Kepler"
_DBUS = ["gdbus", "call", "--session", "--dest", "org.kde.kwalletd6", "--object-path", "/modules/kwalletd6", "--method"]
# Time to type the wallet password when it is closed
_TIMEOUT = 120


class WalletError(RuntimeError):
    """KWallet is not available or refused the operation."""


def _dbus(method: str, *args: str) -> str:
    try:
        return subprocess.run([*_DBUS, f"org.kde.KWallet.{method}", *args], capture_output=True, text=True,
                              timeout=_TIMEOUT).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def _wallet() -> str:
    """Name of the wallet used for network passwords (usually "kdewallet")."""
    return _dbus("networkWallet").strip("(),'") or "kdewallet"


def available() -> bool:
    return bool(shutil.which("kwallet-query"))


def _query(folder: str, args: List[str], value: Optional[str] = None) -> subprocess.CompletedProcess:
    if not available():
        raise WalletError("kwallet-query is not installed")
    try:
        return subprocess.run(["kwallet-query", "-f", folder, *args, _wallet()], input=value, capture_output=True,
                              text=True, timeout=_TIMEOUT)
    except (OSError, subprocess.SubprocessError) as exc:
        raise WalletError(f"KWallet did not answer ({exc.__class__.__name__})") from None


def read(key: str, folder: str = FOLDER) -> Optional[str]:
    """The stored value, or None when there is none (or KWallet is not available)."""
    try:
        result = _query(folder, ["-r", key])
    except WalletError:
        return None
    return result.stdout.removesuffix("\n") if result.returncode == 0 else None


def entries(folder: str = FOLDER) -> List[str]:
    """Names of the entries in a folder (no values)."""
    try:
        result = _query(folder, ["-l"])
    except WalletError:
        return []
    return [line.strip() for line in result.stdout.splitlines() if line.strip()] if result.returncode == 0 else []


def write(key: str, value: str, folder: str = FOLDER) -> None:
    """Store (or replace) the value. Raises WalletError."""
    result = _query(folder, ["-w", key], value)
    if result.returncode != 0:
        raise WalletError("KWallet refused to save (is the wallet disabled, or was the password not typed?)")


def remove(key: str, folder: str = FOLDER) -> bool:
    """Delete the value; True when there was one."""
    handle = _dbus("open", _wallet(), "0", "kllm").strip("(),")
    if not handle.lstrip("-").isdigit() or int(handle) < 0:
        return False
    try:
        return _dbus("removeEntry", handle, folder, key, "kllm") == "(0,)"
    finally:
        _dbus("close", handle, "false", "kllm")
