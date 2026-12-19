# CamView

Простой веб-просмотрщик IP-камер и записей по HTTP. Написан на чистом Python, без сторонних библиотек.
A tiny web viewer for HTTP IP cameras and recorded videos. Pure Python standard library, no dependencies.

- **Камеры** — живое видео с камер, которые отдают MJPEG-поток или JPEG-снимок по HTTP/HTTPS.
  Логин и пароль камеры (Basic или Digest) остаются на сервере и в браузер не попадают.
- **Записи** — список видео и снимков из папки (новые сверху), просмотр с перемоткой в браузере.

## Запуск

Нужен Python 3.9+.

```bash
git clone <ссылка на этот репозиторий>
cd CamView
copy config.example.json config.json      # macOS / Linux: cp config.example.json config.json
# впиши в config.json адреса своих камер и папку с записями
python -m camview
```

Открой в браузере <http://localhost:8080>.

| Параметр | Что делает |
|---|---|
| `--config путь` | файл настроек (по умолчанию `config.json`) |
| `--port 8080` | порт |
| `--host 0.0.0.0` | открыть для всей домашней сети. **Пароля на вход нет**, поэтому не открывай доступ в интернет |

## config.json

```json
{
  "cameras": [
    {"name": "Вход", "url": "http://192.168.1.50/video.mjpg"},
    {"name": "Двор", "url": "http://admin:password@192.168.1.51/snapshot.jpg", "refresh": 2}
  ],
  "recordings_dir": "recordings"
}
```

- `url` — HTTP-адрес MJPEG-потока или снимка, его можно найти в инструкции камеры. RTSP не поддерживается.
- `refresh` — для камер, которые отдают только снимок: раз во сколько секунд его обновлять.
- `recordings_dir` — папка с записями (mp4, webm, mkv, avi, mov, jpg, png). Путь считается от `config.json`.

`config.json` уже есть в `.gitignore`, поэтому пароли камер не попадут на GitHub.

## Тесты

```bash
python -m unittest discover -s tests
```

## Лицензия

MIT — см. [LICENSE](LICENSE).
