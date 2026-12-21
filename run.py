"""Convenience script to launch both the FastAPI backend and Streamlit frontend."""

import subprocess
import sys
import time
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent


def main() -> None:
    python_exe = sys.executable

    backend_cmd = [
        python_exe,
        "-m",
        "uvicorn",
        "backend.main:app",
        "--host",
        "127.0.0.1",
        "--port",
        "8000",
    ]
    frontend_cmd = [
        python_exe,
        "-m",
        "streamlit",
        "run",
        str(ROOT_DIR / "frontend" / "app.py"),
        "--server.port",
        "8501",
    ]

    print("Starting FastAPI backend at http://127.0.0.1:8000 ...")
    backend_proc = subprocess.Popen(backend_cmd, cwd=ROOT_DIR)

    # Give FastAPI a brief moment to initialize feedback.db and start listening.
    time.sleep(2)

    print("Starting Streamlit frontend at http://localhost:8501 ...")
    frontend_proc = subprocess.Popen(frontend_cmd, cwd=ROOT_DIR)

    try:
        while True:
            if backend_proc.poll() is not None:
                print("Backend process stopped.")
                break
            if frontend_proc.poll() is not None:
                print("Frontend process stopped.")
                break
            time.sleep(0.5)
    except KeyboardInterrupt:
        print("\nShutting down services...")
    finally:
        for proc in (frontend_proc, backend_proc):
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()


if __name__ == "__main__":
    main()
