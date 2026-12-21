# Handwrite-plot

Локальное приложение для превращения DOCX/PDF в рукописные листы для перьевого
плоттера. Настройки листа, сетки, почерка и G-code меняются в одном окне;
предпросмотр обновляется сразу; на выходе — SVG, G-code, PDF и ZIP.

Приложение работает на **Windows x64** и **Linux x86_64** в отдельном окне
Electron. Внутри запускается локальный Python-сервер; браузер и адресная строка
не нужны.

![Интерфейс Handwrite-plot](docs/screenshot.png)

## AI assistance

Проект разработан с существенной помощью ИИ-ассистента. Человек-автор проверял,
редактировал, тестировал код и отвечает за проект и сборки. Подробности —
в [AI.md](AI.md).

## Версии

В репозитории лежит **версия для GitHub**: в ней только **Czizh Pen**,
**Czizh Pen 2** и **Hershey Sans**. Личные шрифты автора (Никита 4, Никита 5,
Захар, Захар 2, Дима) в Git не попадают.

**Личная версия** собирается локально скриптом `build-personal.ps1`: он
добавляет эти пять шрифтов (вместе с их вариациями) в `data/fonts` портативной
сборки и создаёт отдельные portable-архив и установщик. Личные шрифты лежат в
`personal/fonts`, эта папка исключена через `.gitignore`.

## Готовые сборки

### Windows (x64)

- `Handwrite-plot-1.0.3-portable.zip` — распаковать и запустить `Handwrite-plot.exe`.
- `Handwrite-plot-1.0.3-setup.exe` — установщик Windows.

### Linux (x86_64)

- `Handwrite-plot-1.0.3-linux-x64.tar.gz` — портативный архив Linux; распаковать и запустить `./run-handwrite-plot.sh`.
- `Handwrite-plot-1.0.3-x86_64.AppImage` — один исполняемый файл AppImage (`chmod +x` и запуск).
- `Handwrite-plot-1.0.3-amd64.deb` — пакет для Debian / Ubuntu / Mint (`sudo apt install ./Handwrite-plot-1.0.3-amd64.deb`).

### Исходники

- `Handwrite-plot-1.0.3-source.zip` — исходники одним архивом.

На Windows установщик ставит программу в `%LOCALAPPDATA%\Programs\Handwrite-plot`,
а данные хранятся в `resources\Handwrite-server\data`. На Linux портативная
сборка `.tar.gz` хранит `data` внутри своей папки, а `.deb` и `.AppImage` — в
`~/.config/Handwrite-plot/data`.

## Возможности

- **Документ** — DOCX/PDF кнопкой, перетаскиванием или вставкой из буфера
  через **Ctrl+V** (до 32 МБ).
- **Лист** — A4, A5, Letter, 203×282 или свои размеры; ориентация, поля,
  рамка и печать линий строк.
- **Строки** — количество, шаг, высота строчных, первая базовая линия,
  автоподбор шага и старт текста с выбранной строки первой страницы.
- **Почерк** — три готовых шрифта (Czizh Pen, Czizh Pen 2 и Hershey Sans) и
  загрузка своего SVG-шрифта; разброс посадки, наклон, умные парные интервалы,
  межбуквенные интервалы, пробелы, связки (включая строчную `р` и заглавную `Р`),
  варианты букв с процедурной вариацией формы каждого вхождения, абзацы, переносы
  и выравнивание. Свои шрифты можно удалять из списка, а для отдельного шрифта —
  загрузить JSON с вариантами.
- **Пресеты настроек** — сохранение и загрузка всех параметров создания (шрифт,
  лист, строки, почерк, плоттер, форматы экспорта и страницы) в одном JSON-файле.
- **Заполнение строк** — строка растягивается на доли миллиметра по буквам и
  пробелам и доходит до правого края; последняя строка абзаца не растягивается.
  Короткие строки остаются с естественным правым краем, а не разъезжаются на
  всю ширину листа.
- **Заголовки** — отдельное утолщение H1/H2+, пустые строки до и после.
- **Жирный текст из документа** — можно не превращать жирные фрагменты DOCX в
  двойной штрих плоттера.
- **Плоттер** — скорости XY/Z, положения пера, поворот листа на ±90° для
  всех/чётных/нечётных/выбранных страниц, возврат в X0 Y0.
- **Инверсия осей** — X и Y инвертируются независимо в двух режимах:
  **«Зеркально»** оставляет рисунок внутри листа (`X = ширина − x`), а
  **«Направление»** отправляет отрицательные координаты (`X = −x`, `Y = −y`) —
  это полная смена направления осей, G92 для неё не нужен.
- **G92 (необязательно)** — текущее положение пера становится нулём. Он только
  сдвигает ноль и не инвертирует ось. По умолчанию выключен.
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
установщик (если установлен Inno Setup) для Windows.

На Linux (x86_64):

```bash
python3 -m pip install -r requirements.txt -r requirements-build.txt
npm --prefix electron install
./build-linux.sh
```

`build-linux.sh` собирает Python-sidecar, Electron-приложение, портативный
архив `.tar.gz`, пакет `.deb` и (при наличии `appimagetool`) `.AppImage`.

Для обычного локального сервера без Electron:

```powershell
.\run.ps1   # Windows
./run.sh    # Linux
```

Приложение откроется на `http://127.0.0.1:8765`.

## Проверки

```powershell
python -m unittest discover -s tests -v
```

Набор тестов покрывает разбор SVG-шрифта, границы листа, трансформации страниц,
возврат в ноль, заголовки, смещение первой страницы, переносы, межбуквенные
интервалы, жирный текст, латинские шрифты, локальный API и генерацию G-code.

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
git commit -m "Handwrite-plot 1.0.2"
git branch -M main
git remote add origin https://github.com/ВАШ_НИК/handwrite-plot.git
git push -u origin main
```

Релиз:

```powershell
gh release create v1.0.2 .\Handwrite-plot-1.0.2-portable.zip `
  .\installer\Handwrite-plot-1.0.2-setup.exe `
  .\Handwrite-plot-1.0.2-source.zip `
  --title "Handwrite-plot 1.0.2" --notes "Версия 1.0.2"
```

Без Git и GitHub CLI: создайте репозиторий на github.com, загрузите содержимое
распакованного `Handwrite-plot-1.0.2-source.zip` через **Add file → Upload files**,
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
