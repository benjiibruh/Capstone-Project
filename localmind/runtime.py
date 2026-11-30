"""I start the local AI helper without downloading anything."""
import ctypes
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import urllib.request
from threading import Lock

_startup_lock = Lock()


def project_home():
    if getattr(sys, "frozen", False):
        folder = Path(sys.executable).resolve().parent
        return folder.parent if folder.name.lower() == "dist" else folder
    return Path(__file__).resolve().parent.parent


def helper_ready():
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            raise ValueError("Local helper redirects are prohibited.")

    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        with opener.open("http://127.0.0.1:11434/api/tags", timeout=1) as response:
            return isinstance(json.load(response).get("models"), list)
    except (OSError, ValueError):
        return False


def ensure_local_helper(progress=lambda message: None, cancel=None, timeout=30):
    with _startup_lock:
        if cancel is not None and cancel.is_set():
            return False
        if helper_ready():
            return True
        home = project_home()
        candidates = [
            home / "runtime" / "ollama" / "ollama.exe",
            home / "dist" / "runtime" / "ollama" / "ollama.exe",
            Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe",
            Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Ollama" / "ollama.exe",
        ]
        executable = next((str(p) for p in candidates if p.is_file()), None) or shutil.which("ollama")
        if not executable:
            raise RuntimeError(
                "Ollama is not installed or the portable runtime is missing. Open Settings > "
                "First-time setup help. You can still scan for course filename suggestions and edit other files manually."
            )
        log_dir = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "localmind"
        log_dir.mkdir(parents=True, exist_ok=True)
        log = log_dir / "ollama-startup.log"
        env = os.environ.copy()
        env.update(OLLAMA_HOST="127.0.0.1:11434", OLLAMA_NO_CLOUD="1", PYINSTALLER_RESET_ENVIRONMENT="1")
        models = home / "runtime" / "models"
        if models.is_dir():
            env["OLLAMA_MODELS"] = str(models)
        progress("Starting local AI helper on this computer…")
        frozen = getattr(sys, "frozen", False) and os.name == "nt"
        try:
            if frozen:
                ctypes.windll.kernel32.SetDllDirectoryW(None)
            with log.open("a", encoding="utf-8") as output:
                output.write("\nStarting local Ollama: " + executable + "\n")
                output.flush()
                process = subprocess.Popen(
                    [executable, "serve"], env=env, cwd=str(Path(executable).parent),
                    stdin=subprocess.DEVNULL, stdout=output, stderr=output,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
        except OSError as exc:
            raise RuntimeError(f"Ollama could not start: {exc}. Startup details: {log}") from exc
        finally:
            if frozen:
                ctypes.windll.kernel32.SetDllDirectoryW(sys._MEIPASS)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if cancel is not None and cancel.is_set():
                return False
            if helper_ready():
                return True
            if process.poll() is not None:
                # I check again in case another launch started the helper.
                if helper_ready():
                    return True
                raise RuntimeError(f"The local AI helper stopped during startup. Startup details: {log}")
            time.sleep(0.25)
        raise RuntimeError(f"The local AI helper did not become ready within {timeout} seconds. Startup details: {log}")
