# Настольная программа «ИТП-Конструктор»

Окно на Tauri (как Пульт), внутри — модуль схемы на Python (`itp_engine`), собранный в папку `engine` (`itp-engine.exe` и его библиотеки).
Программа запускает модуль при старте и обменивается с ним строками JSON через stdin/stdout. Сеть и
сервер не нужны.

```
desktop/
  ui/                 интерфейс (HTML, CSS, JS без сборщика); js/ — по разделам, порядок файлов в index.html
  lint_ui.sh          проверка интерфейса: оформление и ошибки (нужен Node.js)
  src-tauri/          окно программы на Rust, установщик NSIS, значки
  itp-engine.spec     сборка модуля схемы (PyInstaller)
  smoke_engine.py     проверка собранного модуля
```

## Установщик

GitHub Actions (`.github/workflows/desktop.yml`) собирает установщик на Windows при каждом push в
`main` и `desktop`. Сборки с `main` публикуются в Releases. Чтобы выпустить новую версию, поднимите
`version` в `desktop/src-tauri/tauri.conf.json`.

## Разработка интерфейса в браузере

```bash
python -m itp_engine --http 8765    # из корня репозитория
```

Откройте http://127.0.0.1:8765/ — тот же интерфейс с настоящим модулем схемы. Открыть, сохранить и
экспортировать в браузере можно только упрощённо: файловые диалоги есть в установленной программе.

Проверки экрана в браузере — `tests/test_ui.py`: `pip install -e .[dev] && playwright install chromium`, затем `pytest`.
