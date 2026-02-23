import subprocess
import time
import httpx
import sys


def main():
    proc = subprocess.Popen([sys.executable, "-m", "src.api.app"])
    try:
        time.sleep(1.5)
        r = httpx.get("http://127.0.0.1:8000/health", timeout=5)
        assert r.status_code == 200 and r.json().get("ok") is True
        print("OK /health")
    finally:
        proc.terminate()
        proc.wait(timeout=10)


if __name__ == "__main__":
    main()
