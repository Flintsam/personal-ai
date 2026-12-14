"""Cross-platform process launcher and registry manager for specialists (no AI)."""

from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import httpx
import psutil

REPO_ROOT = Path(__file__).resolve().parents[1]
REGISTRY_PATH = REPO_ROOT / "specialists.json"
LOGS_DIR = REPO_ROOT / "logs"
RUNNING_PATH = LOGS_DIR / "running.json"

LOCAL_HEADERS = {"X-Local-Client": "1"}
CREATE_TIME_TOLERANCE_S = 0.1
POLL_INTERVAL_S = 0.1


class LauncherError(RuntimeError):
    """Raised when a specialist lifecycle operation fails cleanly."""


def load_registry(registry_path: Path = REGISTRY_PATH) -> dict[str, dict[str, Any]]:
    """Load registered specialists and their folder/timeout settings from specialists.json."""
    with registry_path.open("r", encoding="utf-8") as fh:
        raw = json.load(fh)
    specialists = raw.get("specialists")
    if not isinstance(specialists, dict):
        raise LauncherError("Invalid specialists.json: expected 'specialists' object")
    return specialists


def load_specialist_config(spec_folder: Path) -> dict[str, Any]:
    """Read port, name, and model strictly from the specialist's own config.json."""
    config_path = spec_folder / "config.json"
    with config_path.open("r", encoding="utf-8") as fh:
        config = json.load(fh)
    for field in ("name", "model", "port"):
        if field not in config:
            raise LauncherError(f"Missing '{field}' in {config_path}")
    return config


def _get_spec_info(name: str) -> dict[str, Any]:
    """Resolve registry entry and config.json values for a registered specialist."""
    registry = load_registry()
    if name not in registry:
        raise LauncherError(f"Unknown specialist '{name}'")
    entry = registry[name]
    folder = (REPO_ROOT / entry["folder"]).resolve()
    config = load_specialist_config(folder)
    if config["name"] != name:
        raise LauncherError(
            f"Specialist name mismatch: registry has '{name}', config.json has '{config['name']}'"
        )
    return {
        "name": name,
        "folder": folder,
        "port": int(config["port"]),
        "model": str(config["model"]),
        "start_timeout_s": float(entry.get("start_timeout_s", 10.0)),
        "load_timeout_s": float(entry.get("load_timeout_s", 10.0)),
        "stop_timeout_s": float(entry.get("stop_timeout_s", 5.0)),
    }


def _ensure_runtime_dirs(spec_folder: Path | None = None) -> None:
    """Create logs/ and specialist memory/ and knowledge/ directories if missing."""
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    if spec_folder is not None:
        (spec_folder / "memory").mkdir(parents=True, exist_ok=True)
        (spec_folder / "knowledge").mkdir(parents=True, exist_ok=True)


def _load_running() -> dict[str, dict[str, Any]]:
    """Load logs/running.json safely; missing or corrupt files return an empty mapping."""
    if not RUNNING_PATH.exists():
        return {}
    try:
        with RUNNING_PATH.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {k: v for k, v in data.items() if isinstance(k, str) and isinstance(v, dict)}


def _save_running(data: dict[str, dict[str, Any]]) -> None:
    """Persist logs/running.json atomically so partial writes cannot corrupt state."""
    _ensure_runtime_dirs()
    tmp_path = RUNNING_PATH.with_suffix(".json.tmp")
    with tmp_path.open("w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)
    os.replace(tmp_path, RUNNING_PATH)


def _record_running(name: str, pid: int, create_time: float, port: int) -> None:
    """Save PID and process create time for a newly spawned specialist."""
    running = _load_running()
    running[name] = {
        "pid": pid,
        "create_time": create_time,
        "port": port,
    }
    _save_running(running)


def _remove_running(name: str) -> None:
    """Remove a specialist entry from logs/running.json if present."""
    running = _load_running()
    if name in running:
        del running[name]
        _save_running(running)


def _get_verified_process(entry: dict[str, Any] | None) -> psutil.Process | None:
    """Return the psutil.Process only if PID exists and its create_time matches running.json."""
    if not entry:
        return None
    pid = entry.get("pid")
    expected_create_time = entry.get("create_time")
    if not isinstance(pid, int) or not isinstance(expected_create_time, (int, float)):
        return None
    try:
        proc = psutil.Process(pid)
        if not proc.is_running() or proc.status() == psutil.STATUS_ZOMBIE:
            return None
        # Never touch a recycled PID whose OS create time differs from our recorded process.
        if abs(proc.create_time() - float(expected_create_time)) > CREATE_TIME_TOLERANCE_S:
            return None
        return proc
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        return None


def _is_port_free(port: int) -> bool:
    """Return True if 127.0.0.1:port can be bound cleanly."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        # Never set SO_REUSEADDR on Windows: it allows binding a port already in active use.
        if os.name != "nt":
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def _probe_status(port: int, timeout_s: float = 0.5) -> dict[str, Any] | None:
    """Query GET /status ignoring system proxies; return JSON dict on 200 else None."""
    url = f"http://127.0.0.1:{port}/status"
    try:
        with httpx.Client(trust_env=False, timeout=timeout_s) as client:
            resp = client.get(url)
        if resp.status_code != 200:
            return None
        data = resp.json()
        if isinstance(data, dict) and "name" in data and "state" in data:
            return data
        return None
    except (httpx.HTTPError, ValueError):
        return None


def _post_local(port: int, path: str, timeout_s: float = 2.0) -> dict[str, Any] | None:
    """Send a local POST with X-Local-Client: 1 and system proxies disabled."""
    url = f"http://127.0.0.1:{port}{path}"
    with httpx.Client(trust_env=False, timeout=timeout_s) as client:
        resp = client.post(url, headers=LOCAL_HEADERS)
    resp.raise_for_status()
    return resp.json()


def _kill_process_tree(pid: int, expected_create_time: float, wait_s: float = 5.0) -> None:
    """Verify create time and force-kill the process plus all descendants (needed for Windows venv)."""
    proc = _get_verified_process({"pid": pid, "create_time": expected_create_time})
    if proc is None:
        return

    try:
        # Windows .venv python.exe spawns a child python.exe that actually binds the port.
        targets = proc.children(recursive=True)
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        targets = []
    targets.append(proc)

    for target in targets:
        try:
            target.kill()
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass

    psutil.wait_procs(targets, timeout=wait_s)


def status() -> dict[str, dict[str, Any]]:
    """Return running state for every registered specialist using running.json and port probes."""
    registry = load_registry()
    running = _load_running()
    result: dict[str, dict[str, Any]] = {}

    for name in registry:
        info = _get_spec_info(name)
        port = info["port"]
        entry = running.get(name)
        proc = _get_verified_process(entry)
        remote = _probe_status(port)
        port_matches = remote is not None and remote.get("name") == name
        is_running = (proc is not None) or port_matches

        result[name] = {
            "running": is_running,
            "pid": proc.pid if proc is not None else None,
            "port": port,
            "state": remote.get("state") if port_matches else ("starting" if proc is not None else "stopped"),
            "model": info["model"],
        }
    return result


def start(name: str, env_overrides: dict[str, str] | None = None) -> dict[str, Any]:
    """Start one specialist, trigger /load, and wait until its state becomes 'ready'."""
    info = _get_spec_info(name)
    port = info["port"]
    folder: Path = info["folder"]

    # Refuse to start if any other registered specialist is running (via running.json or port).
    current = status()
    for other_name, other_info in current.items():
        if other_name != name and other_info["running"]:
            raise LauncherError(
                f"Cannot start '{name}': specialist '{other_name}' is already running; use switch instead"
            )

    if current.get(name, {}).get("running"):
        raise LauncherError(f"Specialist '{name}' is already running on port {port}")

    if not _is_port_free(port):
        raise LauncherError(f"Port {port} for specialist '{name}' is already in use")

    _ensure_runtime_dirs(folder)

    env = os.environ.copy()
    if env_overrides:
        env.update(env_overrides)

    popen = subprocess.Popen(
        [sys.executable, "server.py"],
        cwd=str(folder),
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    try:
        proc = psutil.Process(popen.pid)
        create_time = proc.create_time()
    except psutil.NoSuchProcess as exc:
        raise LauncherError(f"Specialist '{name}' exited immediately after launch") from exc

    _record_running(name, popen.pid, create_time, port)

    try:
        # Phase 1: wait for HTTP /status to answer with the expected specialist name.
        deadline = time.monotonic() + info["start_timeout_s"]
        started_status: dict[str, Any] | None = None
        while time.monotonic() < deadline:
            exit_code = popen.poll()
            if exit_code is not None:
                raise LauncherError(f"Specialist '{name}' exited early with code {exit_code}")
            probe = _probe_status(port)
            if probe is not None:
                if probe.get("name") != name:
                    raise LauncherError(
                        f"Port {port} answered for '{probe.get('name')}', expected '{name}'"
                    )
                started_status = probe
                break
            time.sleep(POLL_INTERVAL_S)

        if started_status is None:
            raise LauncherError(
                f"Timed out waiting for '{name}' /status on port {port} after {info['start_timeout_s']}s"
            )

        # Phase 2: trigger asynchronous /load and wait for state == 'ready'.
        try:
            _post_local(port, "/load", timeout_s=2.0)
        except httpx.HTTPError as exc:
            raise LauncherError(f"POST /load failed for '{name}': {exc}") from exc

        load_deadline = time.monotonic() + info["load_timeout_s"]
        while time.monotonic() < load_deadline:
            exit_code = popen.poll()
            if exit_code is not None:
                raise LauncherError(f"Specialist '{name}' exited during load with code {exit_code}")
            probe = _probe_status(port)
            if probe is not None and probe.get("name") == name and probe.get("state") == "ready":
                return {
                    "name": name,
                    "pid": popen.pid,
                    "port": port,
                    "state": "ready",
                    "model": probe.get("model", info["model"]),
                }
            time.sleep(POLL_INTERVAL_S)

        raise LauncherError(
            f"Timed out waiting for '{name}' to become ready after {info['load_timeout_s']}s"
        )
    except Exception:
        _kill_process_tree(popen.pid, create_time)
        _remove_running(name)
        raise


def stop(name: str) -> dict[str, Any]:
    """Stop a specialist gracefully via /shutdown, then force-kill its tree if needed."""
    info = _get_spec_info(name)
    port = info["port"]
    running = _load_running()
    entry = running.get(name)
    proc = _get_verified_process(entry)
    remote = _probe_status(port)
    port_matches = remote is not None and remote.get("name") == name

    if proc is None and not port_matches:
        # Clean up any stale running.json record without touching an unrelated PID.
        _remove_running(name)
        return {"name": name, "stopped": True, "forced": False}

    # Ask the specialist to shut down cleanly first.
    if port_matches or proc is not None:
        try:
            _post_local(port, "/shutdown", timeout_s=1.0)
        except httpx.HTTPError:
            pass

    deadline = time.monotonic() + info["stop_timeout_s"]
    while time.monotonic() < deadline:
        proc_alive = proc is not None and _get_verified_process(entry) is not None
        if not proc_alive and _is_port_free(port):
            _remove_running(name)
            return {"name": name, "stopped": True, "forced": False}
        time.sleep(POLL_INTERVAL_S)

    forced = False
    if proc is not None and entry is not None:
        _kill_process_tree(proc.pid, float(entry["create_time"]))
        forced = True

    # Wait briefly after force-kill for the OS to release the listening socket.
    port_deadline = time.monotonic() + 3.0
    while time.monotonic() < port_deadline:
        if _is_port_free(port):
            _remove_running(name)
            return {"name": name, "stopped": True, "forced": forced}
        time.sleep(POLL_INTERVAL_S)

    raise LauncherError(f"Failed to stop '{name}': port {port} is still in use")


def stop_all() -> dict[str, Any]:
    """Stop every registered or tracked specialist, reporting any failures."""
    registry = load_registry()
    running = _load_running()
    names = list(dict.fromkeys([*registry.keys(), *running.keys()]))

    stopped: list[str] = []
    errors: dict[str, str] = {}

    for name in names:
        if name not in registry:
            # Unknown leftover entry in running.json: drop only if not matching a live process,
            # or force-kill only if verified; here we only manage registered specialists cleanly.
            _remove_running(name)
            continue
        try:
            stop(name)
            stopped.append(name)
        except LauncherError as exc:
            errors[name] = str(exc)

    if errors:
        summary = "; ".join(f"{k}: {v}" for k, v in errors.items())
        raise LauncherError(f"Failed to stop all specialists ({summary})")

    return {"stopped": stopped}


def switch(name: str, env_overrides: dict[str, str] | None = None) -> dict[str, Any]:
    """Stop all running specialists, then start the requested specialist."""
    # Validate target before stopping whatever is currently running.
    _get_spec_info(name)
    stop_all()
    return start(name, env_overrides=env_overrides)


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for start, stop, switch, stop_all/stop-all, and status."""
    parser = argparse.ArgumentParser(description="Personal AI specialist process launcher")
    sub = parser.add_subparsers(dest="command", required=True)

    for cmd in ("start", "stop", "switch"):
        p = sub.add_parser(cmd)
        p.add_argument("name", help="Registered specialist name")

    sub.add_parser("stop-all")
    sub.add_parser("stop_all")
    sub.add_parser("status")

    args = parser.parse_args(argv)
    try:
        if args.command == "start":
            output = start(args.name)
        elif args.command == "stop":
            output = stop(args.name)
        elif args.command == "switch":
            output = switch(args.name)
        elif args.command in ("stop-all", "stop_all"):
            output = stop_all()
        else:
            output = status()
        print(json.dumps(output, indent=2))
        return 0
    except LauncherError as exc:
        print(json.dumps({"error": str(exc)}, indent=2), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
