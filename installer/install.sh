#!/usr/bin/env bash
set -euo pipefail
if [[ $EUID -ne 0 ]]; then echo "Bitte mit sudo ausführen: sudo bash installer/install.sh"; exit 1; fi
SOURCE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APP_DIR=/opt/noisemeter-pro
echo "Installiere NoiseMeter Pro nach $APP_DIR ..."
apt-get update
apt-get install -y python3-venv python3-pip portaudio19-dev ffmpeg alsa-utils git
id -u noisemeter >/dev/null 2>&1 || useradd --system --home /var/lib/noisemeter --create-home --groups audio noisemeter
install -d -o noisemeter -g noisemeter /var/lib/noisemeter/audio /var/lib/noisemeter/reports /var/lib/noisemeter/calibration /etc/noisemeter
STAGE=$(mktemp -d /opt/noisemeter-stage.XXXXXX)
trap 'rm -rf -- "$STAGE"' EXIT
chmod 755 "$STAGE"
cp -a "$SOURCE_DIR/VERSION" "$SOURCE_DIR/backend" "$SOURCE_DIR/requirements.txt" "$STAGE/"
python3 -m venv "$STAGE/venv"
"$STAGE/venv/bin/pip" install --upgrade pip setuptools wheel
"$STAGE/venv/bin/pip" install --upgrade --upgrade-strategy eager -r "$STAGE/requirements.txt"
"$STAGE/venv/bin/python" -m pip check
(cd "$STAGE" && venv/bin/python -c 'import backend.app, sounddevice')
"$STAGE/venv/bin/python" -m pip list
(cd "$STAGE" && venv/bin/python -m unittest discover -s "$SOURCE_DIR/tests")
trap - EXIT
if systemctl is-active --quiet noisemeter.service; then systemctl stop noisemeter.service; fi

PREVIOUS=$(mktemp -d /opt/noisemeter-previous.XXXXXX)
if [[ -e "$APP_DIR" ]]; then mv "$APP_DIR" "$PREVIOUS/app"; fi
mv "$STAGE" "$APP_DIR"
sed -i "1s|^#!$STAGE/|#!$APP_DIR/|" "$APP_DIR"/venv/bin/pip*


if [[ ! -f /etc/noisemeter/config.yaml ]]; then install -m 660 -o root -g noisemeter "$SOURCE_DIR/config/config.example.yaml" /etc/noisemeter/config.yaml; fi
if grep -q '^  port: 8080$' /etc/noisemeter/config.yaml; then
  sed -i '/^web:/,/^[^ ]/s/^  port: 8080$/  port: 8090/' /etc/noisemeter/config.yaml
  echo "Bestehenden Standard-Webport von 8080 auf 8090 migriert."
fi
install -m 644 "$SOURCE_DIR/systemd/noisemeter.service" /etc/systemd/system/noisemeter.service
install -m 755 "$SOURCE_DIR/installer/update.sh" /usr/local/sbin/noisemeter-update
install -m 644 "$SOURCE_DIR/systemd/noisemeter-update.service" /etc/systemd/system/noisemeter-update.service
install -m 644 "$SOURCE_DIR/systemd/noisemeter-update.path" /etc/systemd/system/noisemeter-update.path
systemctl daemon-reload
systemctl enable --now noisemeter-update.path
check_service() {
  systemctl enable --now noisemeter.service || return 1
  "$APP_DIR/venv/bin/python" - <<'PY'
import socket, time, yaml
with open("/etc/noisemeter/config.yaml") as source:
    web = yaml.safe_load(source).get("web", {})
host = web.get("host", "0.0.0.0")
host = {"0.0.0.0": "127.0.0.1", "::": "::1"}.get(host, host)
for attempt in range(30):
    try:
        with socket.create_connection((host, int(web.get("port", 8090))), timeout=1):
            break
    except OSError:
        time.sleep(1)
else:
    raise SystemExit("Webinterface nicht erreichbar")
PY
}
if ! check_service; then
  systemctl stop noisemeter.service || true
  mv "$APP_DIR" "$PREVIOUS/failed"
  if [[ -d "$PREVIOUS/app" ]]; then
    mv "$PREVIOUS/app" "$APP_DIR"
    systemctl start noisemeter.service
  fi
  exit 1
fi
rm -rf -- "$PREVIOUS"
IP=$(hostname -I | awk '{print $1}')
PORT=$("$APP_DIR/venv/bin/python" -c 'import yaml; print(yaml.safe_load(open("/etc/noisemeter/config.yaml")).get("web", {}).get("port", 8090))')
echo "Fertig. Weboberfläche: http://${IP:-raspberrypi.local}:$PORT"
