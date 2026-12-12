# Wavelog HAMLOG Sync

[![Boosty](https://img.shields.io/badge/Boosty-Поддержать-F15F2C?style=for-the-badge&logo=boosty&logoColor=white)](https://boosty.to/alex_khmelenko/donate) [![DonationAlerts](https://img.shields.io/badge/DonationAlerts-%D0%9F%D0%BE%D0%B4%D0%B4%D0%B5%D1%80%D0%B6%D0%B0%D1%82%D1%8C-FF9B05?style=for-the-badge)](https://www.donationalerts.com/r/outsiderz)

[English](README.md)

Неофициальная односторонняя интеграция Wavelog → HAMLOG.online API v2. Кандидат версии 0.1.1. Python 3.10+ под Linux, без сторонних библиотек.

Передаёт новые QSO, хранит курсор, пересчитывает длину ADIF-полей в байтах UTF-8, последовательно обновляет одноразовые OAuth-токены. Авторизация HAMLOG через WWPass, без права удаления связей. При сбое DNS или отказе TCP-подключения повтор откладывается на пять минут. После успешной записи новых токенов возможна автоматическая разблокировка при прерывании процесса. При неопределённом результате обновления токена потребуется переподключение. Дубликаты сопоставляются сервером HAMLOG; гарантии exactly-once нет. При ошибке записи курсор не меняется, страница может быть отправлена повторно.

## Установка на Linux / виртуальную машину Proxmox

Выполнять внутри гостевой Linux, а не на гипервизоре. Установщик не перезаписывает существующую установку.

```sh
sudo bash install.sh
sudoedit /var/lib/wavelog-hamlog-sync/config.json
```

Укажи адрес Wavelog, ID профиля станции и свой позывной. Создай ключ API Wavelog только для чтения. Используй HTTPS или доверенную локальную сеть.

```sh
sudo -u wavelog-sync bash -c 'umask 077; read -rsp "Wavelog API key: " k; echo; test -n "$k" && printf "%s" "$k" > /var/lib/wavelog-hamlog-sync/wavelog.key'
sudo -u wavelog-sync python3 /opt/wavelog-hamlog-sync/sync.py connect
```

Открой выведенный адрес, введи код подключения, войди через WWPass, выбери свой позывной и предоставь доступ. После этого:

```sh
sudo systemctl start wavelog-hamlog-sync.service
sudo journalctl -u wavelog-hamlog-sync.service -n 30
sudo systemctl enable --now wavelog-hamlog-sync.timer
```

Таймер запускается через 60 секунд после окончания предыдущего сеанса. Для переподключения останови таймер, дождись окончания активного сервиса, снова выполни connect и включи таймер.

## Обновление и уведомления

Для стандартной установки systemd выполни `sudo bash upgrade.sh` из каталога новой версии. Скрипт остановит таймер, дождётся завершения службы, сохранит резервную копию программы и заменит только её, сохранив прежнее состояние таймера. Курсор, настройки, токены и API-ключ не перезаписываются. Для старых установок от root нужна отдельная миграция.

Опционально создай `/var/lib/wavelog-hamlog-sync/telegram.json` с полями `{"bot_token":"YOUR_BOT_TOKEN","chat_id":"YOUR_CHAT_ID"}`, владельцем wavelog-sync и правами 600 (для Docker — в каталоге state). При необходимости повторной авторизации отправляется одно уведомление на каждый сбой обновления токена. Неудачные попытки уведомления повторяются не чаще раза в час. Не добавляй файл в Git и не публикуй его содержимое.

## Docker

```sh
mkdir -m 700 state
cp config.example.json state/config.json
# Отредактируй state/config.json
read -rsp 'Wavelog API key: ' k; echo
(umask 077; printf '%s' "$k" > state/wavelog.key); unset k
sudo chown -R 10001:10001 state
sudo chmod 600 state/config.json state/wavelog.key
docker compose build
docker compose run --rm sync connect
docker compose run --rm sync once
docker compose up -d
```

Не запускай два экземпляра с одинаковыми токенами. Храни state отдельно от репозитория и обеспечь доступ UID 10001. При использовании rootless Docker права могут потребовать корректировки.

## Ограничения

Синхронизируются только новые ID, начиная с нуля. Редактирование и удаление старых QSO, подтверждения QSL, подпись HQSL не поддерживаются. Один профиль на экземпляр. Удаление курсора вызывает повторную отправку истории. Локальные тесты используют имитацию API; переносимую версию необходимо проверить в реальной среде.

```sh
python3 -m unittest discover -s tests -v
```

## Поддержать проект

Если интеграция оказалась полезной, можно поддержать её дальнейшую разработку на Boosty или DonationAlerts.

[![Boosty](https://img.shields.io/badge/Boosty-Поддержать-F15F2C?style=for-the-badge&logo=boosty&logoColor=white)](https://boosty.to/alex_khmelenko/donate) [![DonationAlerts](https://img.shields.io/badge/DonationAlerts-%D0%9F%D0%BE%D0%B4%D0%B4%D0%B5%D1%80%D0%B6%D0%B0%D1%82%D1%8C-FF9B05?style=for-the-badge)](https://www.donationalerts.com/r/outsiderz)
