# language: Python 3, file: diag.py, target: Windows 10/11
"""Local self-check used by the ``--diag`` command-line flag.

Steps, in order:
  1. config       - data files are valid (read-only; nothing is changed)
  2. discord-pipe - a Discord desktop IPC pipe (discord-ipc-0..9) exists
  3. discord-ipc  - the pypresence IPC handshake succeeds
  4. bridge       - the loopback bridge is reachable and answers /ping
  5. extension    - the browser helper protocol pairs: /activity is accepted
                    with the pairing key and rejected with a wrong key

Each result prints PASS or FAIL with an actionable fix. The same report is
written to ``<data_dir>/diag-report.txt`` when the data folder exists.
"""
from __future__ import annotations

import http.client
import json
import os
import secrets
from pathlib import Path

import applog
import paths
import storage
from bridge import BrowserTabStore, LocalBridge

log = applog.get_logger("diag")

IPC_PIPE_COUNT = 10


class Check:
    __slots__ = ("name", "ok", "detail", "fix")

    def __init__(self, name: str, ok: bool, detail: str, fix: str = ""):
        self.name = str(name)
        self.ok = bool(ok)
        self.detail = str(detail)
        self.fix = str(fix) if not ok else ""


def discord_pipe_names() -> list[str]:
    return [rf"\\.\pipe\discord-ipc-{index}" for index in range(IPC_PIPE_COUNT)]


def find_discord_pipe() -> str | None:
    """Return the first Discord IPC pipe that exists, or None."""
    if os.name != "nt":
        return None
    try:
        from presence import find_ipc_pipe

        return find_ipc_pipe()
    except Exception:
        return None


def check_config(data_dir: Path) -> Check:
    data_dir = Path(data_dir)
    problems = storage.check_config(data_dir)
    if problems:
        return Check(
            "config",
            False,
            "; ".join(problems),
            "Start Custom Discord RPCs once: damaged files are backed up and reset automatically. "
            "Then run --diag again.",
        )
    key_path = data_dir / storage.PAIRING_FILE
    if key_path.is_file():
        key_state = "pairing key present"
    else:
        key_state = "pairing key not created yet (the app creates it on first start)"
    return Check("config", True, f"data folder OK ({data_dir}); {key_state}")


def check_discord_pipe(pipe_probe=None) -> Check:
    if os.name != "nt":
        return Check("discord-pipe", False, "Windows named pipes are required", "Run --diag on Windows.")
    probe = pipe_probe or find_discord_pipe
    try:
        pipe = probe()
    except Exception as exc:
        return Check(
            "discord-pipe", False, f"pipe lookup failed ({type(exc).__name__})",
            "Run --diag again. If this keeps happening, open the logs folder and share app.log.",
        )
    if pipe:
        return Check("discord-pipe", True, f"found {pipe}")
    return Check(
        "discord-pipe",
        False,
        "no discord-ipc-0..9 pipe found",
        "Open the Discord desktop app and sign in. The browser version of Discord does not provide Rich Presence.",
    )


def _default_application_id(data_dir: Path) -> str:
    """Pick an Application ID without creating or changing any data file."""
    path = Path(data_dir) / storage.PRESETS_FILE
    presets = None
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            if isinstance(data, dict) and isinstance(data.get("presets"), list):
                presets = data["presets"]
        except Exception:
            presets = None
    if not presets:
        try:
            presets = storage.load_default_presets()
        except Exception:
            presets = []
    for preset in presets:
        if not isinstance(preset, dict):
            continue
        app_id = str(preset.get("application_id") or "").strip()
        if app_id:
            return app_id
    return ""


def check_discord_ipc(application_id: str, client_factory=None) -> Check:
    if not application_id:
        return Check(
            "discord-ipc", False, "no preset with an Application ID is available",
            "Start Custom Discord RPCs once so the default presets are created, then run --diag again.",
        )
    if client_factory is None:
        from presence import PypresenceClient

        client_factory = PypresenceClient
    client = None
    try:
        client = client_factory(str(application_id))
    except Exception as exc:
        message = str(exc).strip().replace("\n", " ")[:180]
        return Check(
            "discord-ipc",
            False,
            f"handshake failed ({type(exc).__name__}: {message})",
            "Open the Discord desktop app and sign in. If Discord is open, restart it and run --diag again.",
        )
    finally:
        if client is not None:
            try:
                client.close(clear=False)
            except Exception:
                pass
    return Check("discord-ipc", True, f"handshake succeeded with application {application_id}")


def _post_json(port: int, path: str, key: str, payload: dict) -> tuple[int, bytes]:
    body = json.dumps(payload).encode("utf-8")
    conn = http.client.HTTPConnection("127.0.0.1", int(port), timeout=3)
    try:
        conn.request(
            "POST",
            path,
            body=body,
            headers={
                "Content-Type": "application/json",
                "Content-Length": str(len(body)),
                "X-CustomRPC-Key": key,
            },
        )
        response = conn.getresponse()
        return response.status, response.read()
    finally:
        conn.close()


def _json_body(data: bytes) -> dict:
    try:
        parsed = json.loads(data)
    except Exception:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _extension_files(extension_dir: Path | None) -> tuple[bool, list[str]]:
    folder = Path(extension_dir) if extension_dir is not None else (paths.files_dir() / "extension")
    required = ("manifest.json", "worker.js", "popup.html", "popup.js")
    missing = [name for name in required if not (folder / name).is_file()]
    return (not missing), missing


def _extension_checks(port: int, key: str, extension_dir: Path | None, note: str = "") -> list[Check]:
    checks: list[Check] = []
    tabs = [{"id": 1, "url": "https://example.com/", "title": "Diagnostic tab"}]
    files_ok, missing = _extension_files(extension_dir)
    accepted = False
    detail = ""
    try:
        status, data = _post_json(port, "/activity", key, {"tabs": tabs})
        accepted = status == 200 and _json_body(data).get("count") == 1
        detail = "activity update accepted (HTTP 200, 1 tab)" if accepted else f"activity update returned HTTP {status}"
    except Exception as exc:
        detail = f"activity update failed ({type(exc).__name__})"
    wrong_key = "0" * 64 if key != "0" * 64 else "1" * 64
    rejected = False
    try:
        bad_status, _ = _post_json(port, "/activity", wrong_key, {"tabs": tabs})
        rejected = bad_status == 403
    except Exception:
        rejected = False
    ok = accepted and rejected and files_ok
    if not accepted:
        fix = "Restart Custom Discord RPCs and run --diag again."
    elif not rejected:
        fix = "The bridge accepted a wrong pairing key. Stop and report this security problem."
    elif not files_ok:
        fix = "Reinstall the app: the browser helper files are missing (" + ", ".join(missing) + ")."
    else:
        fix = ""
    if accepted and rejected and files_ok:
        detail = "browser helper protocol pairs with the pairing key; a wrong key is rejected (HTTP 403)"
        if note:
            detail += note
    elif accepted and rejected and not files_ok:
        detail = "protocol works, but extension files are missing: " + ", ".join(missing)
    elif accepted and not rejected:
        detail = "a wrong pairing key was not rejected"
    checks.append(Check("extension", ok, detail, fix))
    return checks


def check_bridge_and_extension(
    pairing_key: str,
    port: int = 0,
    extension_dir: Path | None = None,
    key_note: str = "",
) -> list[Check]:
    """Start a loopback bridge and test /ping plus the browser helper pairing protocol.

    When ``port`` is already in use, the existing listener is probed with /ping
    (no tab data is sent to it) and the pairing protocol runs on a temporary
    ephemeral port so a running app's tab snapshot is never changed.
    """
    results: list[Check] = []
    bridge = None
    try:
        bridge = LocalBridge(pairing_key, int(port), BrowserTabStore())
        bridge.start()
    except OSError:
        bridge = None
    if bridge is not None:
        try:
            status, data = _post_json(bridge.port, "/ping", pairing_key, {})
            ok = status == 200 and bool(_json_body(data).get("ok"))
            results.append(
                Check(
                    "bridge", ok,
                    f"127.0.0.1:{bridge.port} answered /ping" if ok
                    else f"expected HTTP 200 from /ping, got HTTP {status}",
                    "" if ok else "Check the app log for a bridge error, then run --diag again.",
                )
            )
            results.extend(_extension_checks(bridge.port, pairing_key, extension_dir, key_note))
        except OSError as exc:
            results.append(
                Check("bridge", False, f"could not reach 127.0.0.1:{bridge.port} ({type(exc).__name__})",
                      "Restart the PC and run --diag again.")
            )
            results.append(Check("extension", False, "skipped: the bridge did not answer",
                                 "Fix the bridge check first."))
        finally:
            bridge.stop()
        return results

    # The configured port is busy: probe the running listener, then test pairing on port 0.
    try:
        status, data = _post_json(int(port), "/ping", pairing_key, {})
        ok = status == 200 and bool(_json_body(data).get("ok"))
        if ok:
            detail = f"existing bridge on 127.0.0.1:{port} answered /ping"
        elif status == 403:
            detail = f"a listener on 127.0.0.1:{port} rejected the pairing key (HTTP 403)"
        else:
            detail = f"a listener on 127.0.0.1:{port} returned HTTP {status}"
        results.append(
            Check("bridge", ok, detail,
                  "" if ok else "Another program is using the port. Close it, or set CUSTOM_RPC_PORT "
                  "to a free port for both the app and the browser helper.")
        )
    except OSError as exc:
        results.append(
            Check("bridge", False, f"could not listen on or reach 127.0.0.1:{port} ({type(exc).__name__})",
                  "Close the program using that port, or set CUSTOM_RPC_PORT to a free port.")
        )
    temp = None
    try:
        temp = LocalBridge(pairing_key, 0, BrowserTabStore())
        temp.start()
        results.extend(_extension_checks(temp.port, pairing_key, extension_dir, key_note))
    except OSError as exc:
        results.append(Check("extension", False, f"could not start a temporary bridge ({type(exc).__name__})",
                             "Restart the PC and run --diag again."))
    finally:
        if temp is not None:
            temp.stop()
    return results


def run_diag(
    data_dir: Path,
    port: int = 0,
    *,
    out=print,
    client_factory=None,
    pipe_probe=None,
    pairing_key: str | None = None,
    extension_dir: Path | None = None,
) -> int:
    """Run every diagnostic step, print PASS/FAIL lines, and return 0 only when all pass."""
    data_dir = Path(data_dir)
    results: list[Check] = [check_config(data_dir)]
    results.append(check_discord_pipe(pipe_probe=pipe_probe))
    application_id = _default_application_id(data_dir)
    results.append(check_discord_ipc(application_id, client_factory=client_factory))

    key = pairing_key
    if key is None and (data_dir / storage.PAIRING_FILE).is_file():
        try:
            key = storage.load_or_create_pairing_key(data_dir)
        except storage.StorageError:
            key = None
    key_note = ""
    if key is None:
        key = secrets.token_hex(32)
        key_note = " (temporary key; the app creates pairing.key on first start)"
    results.extend(check_bridge_and_extension(key, port, extension_dir=extension_dir, key_note=key_note))

    lines = [f"{paths.APP_NAME} {paths.VERSION} diagnostics"]
    for result in results:
        lines.append(f"[{'PASS' if result.ok else 'FAIL'}] {result.name:<13} {result.detail}")
        if not result.ok and result.fix:
            lines.append(f"       fix: {result.fix}")
    passed = sum(1 for result in results if result.ok)
    failed = len(results) - passed
    lines.append(f"{passed} passed, {failed} failed")
    for line in lines:
        out(line)
    log.info("Diagnostics finished: %d passed, %d failed", passed, failed)

    if data_dir.is_dir():
        try:
            (data_dir / "diag-report.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
        except OSError:
            log.warning("Could not write the diagnostic report file")
    return 0 if failed == 0 else 1
