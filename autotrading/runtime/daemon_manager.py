from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
import urllib.request
import webbrowser
from dataclasses import dataclass
from pathlib import Path

from autotrading.config import RuntimeConfig
from autotrading.store.repository import TradingStore


@dataclass
class DaemonStatus:
    status: str
    pid: int | None
    web_url: str
    last_error: str | None = None


class DaemonManager:
    def __init__(self, runtime: RuntimeConfig):
        self.runtime = runtime
        self.pid_dir = Path(runtime.pid_dir)
        self.pid_file = self.pid_dir / "autotrading.pid"
        self.web_url = f"http://{runtime.web_host}:{runtime.web_port}"
        self.store = TradingStore(runtime.database_path)
        self.startup_wait_seconds = 5.0

    def status(self) -> DaemonStatus:
        pid = self._read_pid()
        running = pid is not None and self._pid_running(pid)
        stored = self.store.get_service_status()
        return DaemonStatus(
            status="running" if running else "stopped",
            pid=pid if running else None,
            web_url=stored.get("web_url") or self.web_url,
            last_error=stored.get("last_error"),
        )

    def start(self, runtime_config_path: Path, *, no_open: bool = False) -> DaemonStatus:
        current = self.status()
        if current.status == "running":
            if not no_open:
                webbrowser.open(current.web_url)
            return current
        self.pid_dir.mkdir(parents=True, exist_ok=True)
        self.store.upsert_service_status(
            service_name="daemon",
            status="starting",
            web_url=self.web_url,
            pid=None,
            last_error=None,
        )
        log_dir = Path(self.runtime.daemon_log_dir)
        log_dir.mkdir(parents=True, exist_ok=True)
        stdout = (log_dir / "daemon.out.log").open("ab")
        stderr = (log_dir / "daemon.err.log").open("ab")
        try:
            subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "autotrading.cli",
                    "daemon",
                    "foreground",
                    "--runtime-config",
                    str(runtime_config_path),
                ],
                stdout=stdout,
                stderr=stderr,
                start_new_session=True,
            )
        finally:
            stdout.close()
            stderr.close()
        if not no_open and self.runtime.auto_open_web:
            webbrowser.open(self.web_url)
        return self._wait_for_startup()

    def stop(self) -> DaemonStatus:
        pid = self._read_pid()
        if pid is not None and self._pid_running(pid):
            os.kill(pid, signal.SIGTERM)
            self._wait_for_process_exit(pid)
        if self.pid_file.exists():
            self.pid_file.unlink()
        self.store.upsert_service_status(
            service_name="daemon",
            status="stopped",
            web_url=self.web_url,
            pid=None,
            last_error=None,
        )
        return self.status()

    def write_pid(self) -> None:
        self.pid_dir.mkdir(parents=True, exist_ok=True)
        self.pid_file.write_text(str(os.getpid()), encoding="utf-8")

    def open_web(self) -> None:
        webbrowser.open(self.status().web_url)

    def render_launchd_plist(self, *, runtime_config_path: Path) -> str:
        log_dir = Path(self.runtime.daemon_log_dir)
        return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>com.autotrading.daemon</string>
  <key>ProgramArguments</key>
  <array>
    <string>{sys.executable}</string>
    <string>-m</string>
    <string>autotrading.cli</string>
    <string>daemon</string>
    <string>foreground</string>
    <string>--runtime-config</string>
    <string>{runtime_config_path}</string>
  </array>
  <key>RunAtLoad</key><true/>
  <key>StandardOutPath</key><string>{log_dir / "daemon.out.log"}</string>
  <key>StandardErrorPath</key><string>{log_dir / "daemon.err.log"}</string>
</dict>
</plist>
"""

    def _read_pid(self) -> int | None:
        if not self.pid_file.exists():
            return None
        text = self.pid_file.read_text(encoding="utf-8").strip()
        return int(text) if text.isdigit() else None

    def _pid_running(self, pid: int) -> bool:
        try:
            os.kill(pid, 0)
        except OSError:
            return False
        return True

    def _wait_for_startup(self) -> DaemonStatus:
        deadline = time.monotonic() + self.startup_wait_seconds
        while time.monotonic() < deadline:
            status = self.status()
            if status.status == "running" and self._web_responding():
                return status
            time.sleep(0.1)
        status = self.status()
        if status.status != "running" or not self._web_responding():
            stored = self.store.get_service_status()
            if stored.get("status") in {"starting", "running"}:
                return DaemonStatus(
                    status="starting",
                    pid=status.pid,
                    web_url=stored.get("web_url") or self.web_url,
                    last_error=stored.get("last_error"),
                )
        return status

    def _wait_for_process_exit(self, pid: int) -> None:
        deadline = time.monotonic() + 10.0
        while time.monotonic() < deadline:
            if not self._pid_running(pid):
                return
            time.sleep(0.1)

    def _web_responding(self) -> bool:
        try:
            with urllib.request.urlopen(f"{self.web_url}/healthz", timeout=0.5) as response:
                return response.status == 200
        except Exception:
            return False
