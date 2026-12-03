# Google Calendar + Google Tasks для omalauncher

Виджет для [omalauncher](https://github.com/SimonSchubert/omalauncher) на базе `market-cipriandrei10-google-calendar.owl`, дополненный поддержкой **Google Tasks** (мультиаккаунт, цвета по аккаунтам, сортировка по списку/аккаунту/сроку, мультифильтр по аккаунтам и спискам, отметка выполнения, создание задач, офлайн-кеш) и переведённый на русский язык.

## Состав
- `market-cipriandrei10-google-calendar.owl` — виджет (плитка + полноэкранный режим: `план`, `задачи`, `+`, `настр.`)
- `gtasks.py` — CLI-хелпер для Google Tasks API (только стандартная библиотека Python, без сторонних зависимостей)
- `install.sh` — скрипт установки в `~/.config/omalauncher/widgets/` и `~/.config/owl-gtasks/`

## Установка
```bash
chmod +x install.sh
./install.sh
```

Зависимости для календаря (iCal):
```bash
pacman -S python python-icalendar python-recurring-ical-events
```

## Подключение Google Tasks
1. В [Google Cloud Console](https://console.cloud.google.com/) включите **Google Tasks API**, настройте *OAuth consent screen* (добавьте нужные Gmail в **Test users**) и создайте OAuth-клиент типа **Desktop app**, скачайте `client_secret.json`.
2. Подключите один или несколько аккаунтов:
   ```bash
   python3 ~/.config/owl-gtasks/gtasks.py auth личный /путь/к/client_secret.json
   python3 ~/.config/owl-gtasks/gtasks.py auth рабочий
   ```
3. Цвет каждого аккаунта меняется во вкладке **настр.** нажатием на цветной кружок.

> Файлы `client_secret.json` и `accounts.json` хранятся локально в `~/.config/owl-gtasks/` с правами `600` и исключены из git через `.gitignore`.
