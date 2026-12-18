"""Manages optional local Hindsight Engine startup when using a localhost HINDSIGHT_BASE_URL."""

from __future__ import annotations

import atexit
import os
import socket
import subprocess
import sys
import time
import urllib.request
from urllib.parse import urlparse


class HindsightRuntime:
    """Starts the official local hindsight-api server (pg0 + Groq) for localhost URLs."""

    def __init__(self) -> None:
        self._proc: subprocess.Popen[str] | None = None

    @staticmethod
    def is_local_url(base_url: str) -> bool:
        """Return True when HINDSIGHT_BASE_URL points to localhost/127.0.0.1."""
        parsed = urlparse(base_url or "")
        return (parsed.hostname or "").lower() in ("127.0.0.1", "localhost")

    @staticmethod
    def _port_open(host: str, port: int) -> bool:
        try:
            with socket.create_connection((host, port), timeout=0.5):
                return True
        except OSError:
            return False

    @staticmethod
    def _wait_ready(base_url: str, timeout: float = 120.0) -> bool:
        deadline = time.time() + timeout
        health_url = f"{base_url.rstrip('/')}/health"
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(health_url, timeout=2.0) as resp:
                    if resp.status == 200:
                        return True
            except Exception:
                pass
            time.sleep(0.5)
        return False

    def ensure_running(self) -> dict[str, str]:
        """Start local hindsight-api subprocess if HINDSIGHT_BASE_URL is local and stopped."""
        base_url = os.getenv("HINDSIGHT_BASE_URL", "http://127.0.0.1:8888").strip()
        if not self.is_local_url(base_url):
            return {"mode": "cloud", "url": base_url, "status": "external"}

        parsed = urlparse(base_url)
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or 8888

        if (self._proc is not None and self._proc.poll() is None) or self._port_open(host, port):
            return {"mode": "local", "url": base_url, "status": "running"}

        groq_key = os.getenv("GROQ_API_KEY", "").strip()
        if not groq_key:
            return {"mode": "local", "url": base_url, "status": "missing_groq_key"}

        # Use separate Groq model buckets from chat (openai/gpt-oss-120b) to avoid TPM contention
        hs_model = os.getenv("HINDSIGHT_LLM_MODEL", "openai/gpt-oss-20b").strip() or "openai/gpt-oss-20b"
        consolidation_model = (
            os.getenv("HINDSIGHT_CONSOLIDATION_MODEL", "qwen/qwen3.8-27b").strip()
            or "qwen/qwen3.8-27b"
        )

        env = os.environ.copy()
        env["HINDSIGHT_API_DATABASE_URL"] = env.get("HINDSIGHT_API_DATABASE_URL", "pg0")
        env["HINDSIGHT_API_LLM_PROVIDER"] = "groq"
        env["HINDSIGHT_API_LLM_API_KEY"] = groq_key
        env["HINDSIGHT_API_LLM_MODEL"] = hs_model
        env["HINDSIGHT_API_RETAIN_LLM_MODEL"] = hs_model
        env["HINDSIGHT_API_CONSOLIDATION_LLM_MODEL"] = consolidation_model
        env["HINDSIGHT_API_LLM_GROQ_SERVICE_TIER"] = env.get(
            "HINDSIGHT_API_LLM_GROQ_SERVICE_TIER", "on_demand"
        )
        env["HINDSIGHT_API_HOST"] = host
        env["HINDSIGHT_API_PORT"] = str(port)
        env["HINDSIGHT_API_LOG_LEVEL"] = "warning"

        scripts_dir = os.path.dirname(sys.executable)
        exe_path = os.path.join(scripts_dir, "hindsight-api.exe")
        if os.path.exists(exe_path):
            cmd = [exe_path]
        else:
            cmd = [sys.executable, "-m", "hindsight_api.main"]

        self._proc = subprocess.Popen(
            cmd,
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            text=True,
        )
        atexit.register(self.stop)

        if not self._wait_ready(f"http://{host}:{port}", timeout=120.0):
            self.stop()
            raise RuntimeError("Local Hindsight Engine failed to start within 120 seconds.")

        return {"mode": "local", "url": f"http://{host}:{port}", "status": "started"}

    def stop(self) -> None:
        """Terminate the local hindsight-api subprocess cleanly."""
        if self._proc is not None and self._proc.poll() is None:
            try:
                self._proc.terminate()
                self._proc.wait(timeout=10)
            except Exception:
                try:
                    self._proc.kill()
                except Exception:
                    pass
        self._proc = None
