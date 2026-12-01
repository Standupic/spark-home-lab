#!/bin/bash
# Диагностика WireGuard / доступа к spark. Запуск на Mac.
set -u

HOST="192.168.1.184"
WAN_IP="94.29.46.223"
WG_PORT="51820"

echo "=== Сеть Mac ==="
ifconfig 2>/dev/null | grep -E "utun|inet 192\.168" | head -8
route -n get "$HOST" 2>/dev/null | egrep "interface:|gateway:|flags:"

echo ""
echo "=== VPN (utun) ==="
if ifconfig 2>/dev/null | grep -q "^utun"; then
  echo "Есть utun — если SSH не идёт, выключите WireGuard для теста LAN."
  ifconfig 2>/dev/null | grep -A2 "^utun"
else
  echo "utun не виден — VPN выключен."
fi

echo ""
echo "=== До сервера (LAN) ==="
ping -c 1 -W 2 "$HOST" 2>&1 | tail -2
nc -z -G 5 "$HOST" 22 2>&1 && echo "TCP 22: open" || echo "TCP 22: closed/timeout"
nc -z -G 5 "$HOST" 30400 2>&1 && echo "TCP 30400: open" || echo "TCP 30400: closed/timeout"

echo ""
echo "=== WAN UDP (нужен VPN endpoint) ==="
echo "Endpoint должен быть: ${WAN_IP}:${WG_PORT}"
# Mac nc UDP limited
echo "Проверьте с LTE: WireGuard → Latest Handshake"

echo ""
echo "=== Конфиг ноутбука (ожидание) ==="
echo "AllowedIPs = 192.168.1.0/24, 10.66.66.0/24  (НЕ 0.0.0.0/0)"
echo "Без DNS = 192.168.1.1 в [Interface]"
