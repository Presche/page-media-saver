"""Prepare the Windows workspace and open it in the default browser."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import venv


ROOT = Path(__file__).resolve().parent
CORE_IMPORTS = "import yt_dlp.extractor, gallery_dl.extractor, qrcode"


def check_python(executable, statement):
    try:
        result = subprocess.run([str(executable), "-E", "-c", statement], check=False,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15)
        return result.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def ready(executable):
    statement = CORE_IMPORTS
    if not shutil.which("ffmpeg"):
        statement += "\nimport imageio_ffmpeg"
    return check_python(executable, statement)


def project_runner():
    current = Path(sys.executable)
    if ready(current):
        return current
    folder = ROOT / ".venv"
    executable = folder / "Scripts/python.exe"
    try:
        if not executable.is_file():
            print("Creating the project Python environment...", flush=True)
            venv.EnvBuilder(with_pip=True).create(folder)
        if not check_python(executable, "import sys; raise SystemExit(sys.version_info < (3, 10))"):
            print("The project Python environment could not start. Opening with the current Python.", flush=True)
            return current
        if executable != current and ready(executable):
            return executable
        print("Installing missing workspace components...", flush=True)
        result = subprocess.run([str(executable), "-m", "pip", "install", "--disable-pip-version-check", "--no-input",
                                 "-r", str(ROOT / "requirements.txt")], cwd=ROOT, check=False, timeout=300)
        if result.returncode or not ready(executable):
            print("Setup is incomplete. Open Connection status in the workspace for details.", flush=True)
            return current
        return executable
    except (OSError, subprocess.SubprocessError) as error:
        print(f"Setup could not finish ({type(error).__name__}). Opening the workspace with the current Python.", flush=True)
        return current


def main():
    runner = project_runner()
    command = [str(runner), str(ROOT / "app.py"), "--port", "8766", "--lan", "--open"]
    if not os.environ.get("PAGE_MEDIA_PROXY"):
        command.extend(("--proxy", "auto"))
    print("Keep this window open while using Page Media Saver.", flush=True)
    try:
        return subprocess.call(command, cwd=ROOT)
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
