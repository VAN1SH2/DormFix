# DormFix

Сервис заявок на ремонт в общежитиях. Жильцы подают заявки с фотографиями на сайте или через Telegram. Мастера берут заявки в работу, коменданты управляют заявками, комнатами и заселением. Главный администратор управляет комендантами.

| Папка | Содержимое |
| --- | --- |
| `dormfix-api/` | FastAPI, миграции PostgreSQL и интеграционные тесты |
| `dormfix-web/` | Кабинеты жильца, мастера, коменданта и главного администратора |
| `dormfix-telegram/` | Бот, работающий через API DormFix |
| `DormFix-avatar.png` | Аватар бота |

## Запуск API

Установите Python и PostgreSQL. Создайте пустую базу и пользователя с правом создавать в ней таблицы. В PowerShell из корня репозитория выполните:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r .\dormfix-api\requirements.txt
Copy-Item .\dormfix-api\.env.example .\dormfix-api\.env
```

Укажите параметры подключения и секреты в `dormfix-api/.env`. Сгенерируйте отдельное значение для каждого из `AUTH_TOKEN_SECRET`, `PHONE_LOOKUP_SECRET` и `TELEGRAM_SERVICE_SECRET` с помощью `secrets.token_urlsafe(32)`. Для `PHONE_ENCRYPTION_KEY` используйте `cryptography.fernet.Fernet.generate_key().decode()`.

```powershell
Set-Location .\dormfix-api
..\.venv\Scripts\python.exe -m app.setup migrate
..\.venv\Scripts\python.exe -m app.setup commandant
..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Документация API доступна по адресу [127.0.0.1:8000/docs](http://127.0.0.1:8000/docs). Для создания главного администратора используйте команду `python -m app.setup superadmin` из папки API.

Кабинеты и API размещаются на одном адресе. Подробности есть в [документации кабинетов](dormfix-web/README.md) и [документации бота](dormfix-telegram/README.md). При запуске бота через `run.py` задайте в окружении токен нового бота, адрес API и тот же `TELEGRAM_SERVICE_SECRET`, что и на сервере.
