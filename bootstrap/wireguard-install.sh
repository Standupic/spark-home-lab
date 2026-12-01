#!/bin/bash
# Run on spark server (192.168.1.184) with: bash wireguard-install.sh
# Requires sudo password once.

set -euo pipefail

IFACE="${WG_OUT_IFACE:-enP7s7}"  # default route on spark-a1fa
SETUP_DIR="${HOME}/wireguard-setup"

if [[ ! -f "${SETUP_DIR}/wg0.conf" ]]; then
  echo "Missing ${SETUP_DIR}/wg0.conf — copy from admin home first."
  exit 1
fi

if dpkg -l wireguard-tools 2>/dev/null | grep -q ^ii; then
  echo "wireguard-tools already installed"
elif ls "${SETUP_DIR}"/*.deb &>/dev/null; then
  sudo dpkg -i "${SETUP_DIR}"/*.deb
else
  sudo apt-get update
  sudo DEBIAN_FRONTEND=noninteractive apt-get install -y wireguard
fi

echo 'net.ipv4.ip_forward=1' | sudo tee /etc/sysctl.d/99-wireguard.conf
sudo sysctl -p /etc/sysctl.d/99-wireguard.conf

sudo cp "${SETUP_DIR}/wg0.conf" /etc/wireguard/wg0.conf
sudo chmod 600 /etc/wireguard/wg0.conf

# Patch outbound interface if needed
sudo sed -i "s/POSTROUTING -o eth0/POSTROUTING -o ${IFACE}/g" /etc/wireguard/wg0.conf
sudo sed -i "s/POSTROUTING -o eno1/POSTROUTING -o ${IFACE}/g" /etc/wireguard/wg0.conf

sudo systemctl enable wg-quick@wg0
sudo systemctl restart wg-quick@wg0

if command -v ufw >/dev/null 2>&1 && sudo ufw status | grep -qi active; then
  sudo ufw allow 51820/udp
fi

sudo wg show
ss -uln | grep 51820 || true

echo "WireGuard server started. Import ${SETUP_DIR}/laptop.conf on your notebook."
