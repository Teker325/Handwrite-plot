# Handwrite-plot

Локальное приложение для превращения DOCX/PDF в рукописные листы для перьевого
плоттера. Настройки листа, сетки, почерка и G-code меняются в одном окне;
предпросмотр обновляется сразу; на выходе — SVG, G-code, PDF и ZIP.

Приложение работает на Windows 11 x64 в отдельном окне Electron. Внутри
запускается локальный Python-сервер; браузер и адресная строка не нужны.

![Интерфейс Handwrite-plot](docs/screenshot.png)

## AI assistance

Проект разработан с существенной помощью ИИ-ассистента. Человек-автор проверял,
редактировал, тестировал код и отвечает за проект и сборки. Подробности —
в [AI.md](AI.md).

## Готовые сборки

- `Handwrite-plot-1.0.1-portable.zip` — распаковать и запустить `Handwrite-plot.exe`.
- `Handwrite-plot-1.0.1-setup.exe` — установщик.
- `Handwrite-plot-1.0.1-source.zip` — исходники одним архивом.

В установщике приложение ставится в
`%LOCALAPPDATA%\Programs\Handwrite-plot`, поэтому папка данных доступна для
записи. Все документы, шрифты и готовые листы лежат рядом с программой:
`resources\Handwrite-server\data`.

## Возможности

- **Документ** — DOCX/PDF кнопкой, перетаскиванием или вставкой из буфера
  через **Ctrl+V** (до 32 МБ).
- **Лист** — A4, A5, Letter, 203×282 или свои размеры; ориентация, поля,
  рамка и печать линий строк.
- **Строки** — количество, шаг, высота строчных, первая базовая линия,
  автоподбор шага и старт текста с выбранной строки первой страницы.
- **Почерк** — четыре готовых шрифта и загрузка своего SVG-шрифта; разброс
  посадки, наклон, межбуквенные интервалы, пробелы, связки, варианты букв,
  абзацы, переносы и выравнивание.
- **Заполнение строк** — строка растягивается на доли миллиметра по буквам и
  пробелам и доходит до правого края; последняя строка абзаца не растягивается.
- **Заголовки** — отдельное утолщение H1/H2+, пустые строки до и после.
- **Жирный текст из документа** — можно не превращать жирные фрагменты DOCX в
  двойной штрих плоттера.
- **Плоттер** — скорости XY/Z, положения пера, инверсия X/Y, поворот листа
  на ±90° для всех/чётных/нечётных/выбранных страниц, возврат в X0 Y0.
- **G92** — текущее положение пера становится нулём, смещение не прибавляется
  к каждой точке.
- **Смена оси на контроллере** — команда прошивки в начале G-code; инверсия
  X/Y формулой при этом отключается.
- **Предпросмотр** — физический масштаб, ручной процент и «Вписать».

## Запуск из исходников

Нужны Python 3.12 x64, Node.js 20+ и npm.

```powershell
pip install -r requirements.txt -r requirements-build.txt
npm.cmd --prefix electron install
.\build.ps1
```

`build.ps1` собирает Python-sidecar, Electron-приложение, portable ZIP и
установщик (если установлен Inno Setup).

Для обычного локального сервера без Electron:

```powershell
.\run.ps1
```

Приложение откроется на `http://127.0.0.1:8765`.

## Проверки

```powershell
python -m unittest discover -s tests -v
```

23 теста: разбор SVG-шрифта, границы листа, трансформации страниц, возврат в
ноль, заголовки, первая страница, переносы, межбуквенные интервалы, жирный
текст и строка G-code.

## Структура

```
Handwrite-plot/
  server.py          HTTP-сервер, загрузка, задания, выдача файлов
  engine.py          шрифты, раскладка, SVG и G-code
  web/               интерфейс
  assets/fonts/      готовые однолинейные SVG-шрифты
  assets/app.ico     иконка приложения
  vendor/pyphen/     встроенные словари переносов
  samples/           демонстрационный DOCX
  electron/          оболочка Electron: main.js, preload.js, package.json
  Handwrite-server.spec  сборка Python-сервера для Electron
  packaging/         скрипт Inno Setup
  build.ps1          сборка EXE, portable ZIP и установщика
  tests/             unit-тесты движка
```

## Публикация на GitHub

Исходники коммитятся в обычный репозиторий, а готовые ZIP и установщик
прикладываются к **Releases**. Git не примет файл больше 100 МБ; лимит одного
ассета релиза — 2 ГБ.

```powershell
git init
git add .
git status   # не должно быть data/, release/, dist*/, node_modules/
git commit -m "Handwrite-plot 1.0.1"
git branch -M main
git remote add origin https://github.com/ВАШ_НИК/handwrite-plot.git
git push -u origin main
```

Релиз:

```powershell
gh release create v1.0.1 .\Handwrite-plot-1.0.1-portable.zip `
  .\installer\Handwrite-plot-1.0.1-setup.exe `
  .\Handwrite-plot-1.0.1-source.zip `
  --title "Handwrite-plot 1.0.1" --notes "Первая версия"
```

Без Git и GitHub CLI: создайте репозиторий на github.com, загрузите содержимое
распакованного `Handwrite-plot-1.0.1-source.zip` через **Add file → Upload files**,
затем создайте **Releases → Draft a new release** и приложите ZIP и установщик.

## Лицензии

- Код проекта — **AGPL-3.0**, см. [LICENSE](LICENSE).
- **PyMuPDF** — AGPL-3.0 или коммерческая лицензия Artifex.
- **python-docx** — MIT.
- **lxml** — BSD-3-Clause.
- **pyphen** — GPL/LGPL/MPL (tri-license).
- **Electron/Chromium/Node.js** — MIT и BSD-подобные лицензии.
- Шрифты в `assets/fonts` — см. происхождение конкретного шрифта.

Подробнее — в [THIRD_PARTY.md](THIRD_PARTY.md).
