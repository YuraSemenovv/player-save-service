# Player Save Service

Учебное хранилище профиля, прогресса и инвентаря для многопользовательской игры.
Сервер принимает HTTP-запросы, обрабатывает игровые награды и хранит состояние в SQLite.
Для запуска нужен Python 3.10 или новее.

```powershell
python -m player_saves.server --db players.sqlite --port 8000
python -m unittest discover -s tests -v
```

Сервер слушает только `127.0.0.1`. POST-запросы принимают `application/json`.
Защищённые маршруты требуют заголовок `Authorization: Bearer <token>`.

| Метод и путь | Тело запроса | Результат |
| --- | --- | --- |
| GET /health | — | Статус сервера |
| POST /v1/players | `{"handle":"player_one"}` | HTTP 201, ключ и профиль |
| GET /v1/player | — | Текущее сохранение |
| POST /v1/player/quests | `{"action":"training","revision":0}` | Сохранение после начисления награды |

Поддерживаются задания `training` и `dungeon`. При устаревшей версии сервер
возвращает HTTP 409 и код `version_conflict`. Перед повторной записью нужно загрузить
текущее сохранение. Сервер отдаёт ключ только при регистрации.

Лицензия MIT.
