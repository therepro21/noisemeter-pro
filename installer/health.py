"""Read-only checks before and after the systemd switch."""
import json
from pathlib import Path
import sys
import time
import urllib.request
import yaml


def read(host, port, endpoint):
    host = {"0.0.0.0": "127.0.0.1", "::": "::1"}.get(host, host)
    if ":" in host:
        host = f"[{host}]"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(f"http://{host}:{port}/api/{endpoint}", timeout=2) as response:
        return json.load(response)


def main():
    config = yaml.safe_load(Path("/etc/noisemeter/config.yaml").read_text())
    web = config.get("web", {})
    address = web.get("host", "0.0.0.0"), int(web.get("port", 8090))
    if sys.argv[1] == "before":
        current = read(*address, "status")
        if current.get("recording"):
            raise SystemExit("Aufnahme läuft. Update später erneut starten.")
        print("audio" if current["available"] else "web")
        return
    version = Path("/opt/noisemeter-pro/VERSION").read_text().strip()
    previous = None
    deadline = time.monotonic() + 40
    while time.monotonic() < deadline:
        try:
            if read(*address, "config")["version"] != version:
                raise ValueError("Unexpected version")
            status = read(*address, "status")
            if sys.argv[1] == "web":
                return
            if status["available"] and status["updated_at"]:
                if previous and previous != status["updated_at"]:
                    return
                previous = status["updated_at"]
        except (OSError, ValueError, KeyError) as error:
            print(error, file=sys.stderr)
        time.sleep(1)
    raise SystemExit("Startprüfung fehlgeschlagen")


if __name__ == "__main__":
    main()
