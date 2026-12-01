# WireGuard для SSH к spark (homelab)

Секреты **не** хранятся в git. После установки конфиги лежат на сервере в `~/wireguard-setup/`.

## Роутер (ручной шаг, если проброс ещё не сделан)

`http://192.168.1.1` (МГТС: учётка провайдера **telecomadmin**) → **Forward Rules → IPv4 Port Mapping** → WAN `1_TR069_INTERNET_R_VID_30`:

**Статус (проверено):** правило `spark` → `192.168.1.184`, **UDP 51820:51820** уже есть на `PortMapping.1`.

| Поле | Значение |
|------|----------|
| Protocol | **UDP** |
| External | 51820 |
| Internal host | 192.168.1.184 |
| Internal | 51820 |

## Сервер (один раз, нужен пароль sudo)

На сервере уже лежат: `wg0.conf`, `laptop.conf`, `.deb` (offline), `install.sh`.

```bash
ssh admin@192.168.1.184
bash ~/wireguard-setup/install.sh
```

Скрипт ставит пакеты из `~/wireguard-setup/*.deb`, включает `wg-quick@wg0`, открывает UDP 51820 в ufw (если активен).

Импорт на ноутбук: файл `~/wireguard-setup/laptop.conf` (скопировать с сервера, не коммитить).

Проверка с LTE: VPN On → `ssh admin@192.168.1.184`.

WAN Endpoint при смене IP: обновить строку `Endpoint` в `laptop.conf`.

## Диагностика (Mac)

```bash
bash bootstrap/wireguard-check.sh
```

**Проверено (роутер):** UDP `51820:51820` → `192.168.1.184`, WAN ~`94.29.46.223`.

**Клиент:** `AllowedIPs` только `192.168.1.0/24, 10.66.66.0/24`; не использовать `0.0.0.0/0`; лучше без `DNS = 192.168.1.1`.

**Блокер сейчас:** с Mac в LAN **нет TCP** на `192.168.1.184:22` и `:30400` (таймаут) → на spark **не отвечают сервисы** или хост в сети «мёртв» по L3. Нужен физический доступ / консоль: `sudo wg show`, `systemctl status ssh`, `bash ~/wireguard-setup/install.sh`.
