/* Handwrite-plot UI localization.
 *
 * The source interface is Russian. This file changes the visible text to
 * English when the user chooses English; all changes are made on the DOM, so
 * the HTML stays simple and the Russian version is always intact.
 */
(function () {
  'use strict';

  const EN = {
    'Handwrite-plot — рукописные листы для плоттера': 'Handwrite-plot — handwritten sheets for a plotter',
    'рукописные листы для плоттера': 'handwritten sheets for a plotter',
    'локальный сервер': 'local server',
    'документ не загружен': 'no document loaded',
    'Перетащите документ или нажмите Ctrl+V': 'Drop a document or press Ctrl+V',
    'DOCX или PDF · до 32 МБ': 'DOCX or PDF · up to 32 MB',
    'DOCX, PDF или TXT · до 32 МБ': 'DOCX, PDF or TXT · up to 32 MB',
    'DOCX, PDF, ODT, MD или TXT · до 32 МБ': 'DOCX, PDF, ODT, MD or TXT · up to 32 MB',
    'Документ': 'Document',
    'Текст': 'Text',
    'Ввести текст': 'Enter text',
    'Очистить': 'Clear',
    'введите текст': 'enter text',
    'Введите текст слева, чтобы увидеть раскладку': 'Enter text on the left to see the layout',
    'знаков': 'characters',
    'штрихов': 'strokes',
    'подъёмов': 'lifts',
    'м линии': 'm of line',
    'мин': 'min',
    'страница': 'page',
    'страницы': 'pages',
    'страниц': 'pages',
    'Выбрать файл': 'Choose file',
    'или открыть пример': 'or open the demo',
    'Лист': 'Sheet',
    'Строки': 'Ruling',
    'Почерк': 'Handwriting',
    'Плоттер': 'Plotter',
    'Формат листа': 'Sheet format',
    'Свой': 'Custom',
    'Ширина, мм': 'Width, mm',
    'Высота, мм': 'Height, mm',
    'Поля текста': 'Text margins',
    'Слева': 'Left',
    'Справа': 'Right',
    'Сверху': 'Top',
    'Снизу': 'Bottom',
    'Рамка': 'Frame',
    'по краю листа': 'at the sheet edge',
    'Отступ рамки, мм': 'Frame inset, mm',
    'Толщина, мм': 'Width, mm',
    'Рисовать линии строк': 'Draw ruled lines',
    'плоттер проведёт их пером': 'the plotter will draw them with the pen',
    'Количество строк': 'Line count',
    'Шаг строк, мм': 'Line pitch, mm',
    'Высота строчных, мм': 'X-height, mm',
    'Первая базовая, мм': 'First baseline, mm',
    'ставить первую строку автоматически': 'place the first line automatically',
    'Первая страница': 'First page',
    'Начать текст с строки': 'Start text at line',
    'Только для первого листа:': 'First sheet only:',
    'Заполнение поля': 'Field fill',
    'Сетка ещё не рассчитана': 'The grid is not calculated yet',
    'Подогнать шаг': 'Fit the pitch',
    'Строчные = ½ шага': 'X-height = ½ pitch',
    'Сбросить сетку': 'Reset grid',
    'Как считается высота': 'How the height is calculated',
    'Шаг × (строк − 1) + верхние выносные + нижние хвосты должны помещаться в поле между полями. Если не сходится, уменьшите шаг на сотые или число строк.':
      'Pitch × (lines − 1) + ascenders + descenders must fit between the margins. If it does not, reduce the pitch by hundredths or reduce the line count.',
    '+ свой SVG': '+ custom SVG',
    'Посадка букв': 'Letter fit',
    'Разброс посадки': 'Position jitter',
    '0,10 мм': '0.10 mm',
    'Наклон': 'Slant',
    'Межбуквенное, %': 'Letter spacing, %',
    'Пробел, +мм': 'Word space, +mm',
    'Связки и варианты': 'Joins and variants',
    'Соединять буквы': 'Join letters',
    'Соединять заглавные': 'Join capitals',
    'Варианты букв': 'Glyph variants',
    'Стиль вариантов букв': 'Glyph variant style',
    'новые (различнее)': 'new (more varied)',
    'старые (похожее)': 'classic (more similar)',
    'Умное сжатие интервалов': 'Smart spacing',
    'Абзацы': 'Paragraphs',
    'Пустых строк между': 'Blank lines between',
    'Красная строка, мм': 'First-line indent, mm',
    'Масштаб заголовков': 'Heading scale',
    'Выравнивание': 'Alignment',
    'по левому краю': 'left',
    'по центру': 'center',
    'по правому краю': 'right',
    'Переносить слова': 'Hyphenate words',
    'авто (ru/en)': 'auto (ru/en)',
    'русский': 'Russian',
    'Заполнять строки до правого края': 'Fill lines to the right margin',
    'Строка растягивается на доли миллиметра по буквам и пробелам, поэтому доходит до края без больших дыр. Последняя строка абзаца не растягивается.':
      'The line is tracked by fractions of a millimetre across letters and spaces, so it reaches the margin without large holes. The last line of a paragraph is not stretched.',
    'Учитывать жирный текст из документа': 'Honour bold text from the document',
    'В DOCX иногда весь текст помечен жирным. Выключено — двойной штрих у слов не рисуется.':
      'DOCX files sometimes mark all text as bold. When off, words are not drawn with a double stroke.',
    'Заголовки': 'Headings',
    'Утолщать заголовки': 'Bold headings',
    'H1 и H2+': 'H1 and H2+',
    'H1: строк до': 'H1: blank lines before',
    'H1: строк после': 'H1: blank lines after',
    'H2+: строк до': 'H2+: blank lines before',
    'H2+: строк после': 'H2+: blank lines after',
    'H1 — заголовок, H2+ — подзаголовок. Пустые строки считаются по сетке листа: например, до H1 — 2, до H2 — 1.':
      'H1 is a heading, H2+ is a subheading. Blank lines follow the sheet grid: for example 2 before H1 and 1 before H2.',
    'Работа с документом': 'Document handling',
    'Пропустить шапку': 'Skip the title block',
    'Начало текста (регулярка)': 'Text start (regex)',
    'Отступ у нумерованных пунктов': 'Indent numbered items',
    'Брать таблицы': 'Include tables',
    'Ориентация страниц': 'Page orientation',
    'Инвертировать X': 'Invert X',
    'Инвертировать Y': 'Invert Y',
    'Поворот листа': 'Sheet rotation',
    'Режим инверсии': 'Inversion mode',
    'Добавить варианты': 'Add variants',
    'Удалить шрифт': 'Delete font',
    'Сохранить все настройки в JSON-файл': 'Save all settings to a JSON file',
    'Загрузить настройки из JSON-файла': 'Load settings from a JSON file',
    'Встроенный шрифт нельзя удалить.': 'Built-in fonts cannot be deleted.',
    'Варианты можно добавлять только своим шрифтам.': 'Variants can only be added to custom fonts.',
    'Шрифт не найден.': 'Font not found.',
    'В JSON вариантов должен быть объект chars.': 'The variants JSON must contain a chars object.',
    'В файле нет ни одного варианта.': 'The file contains no variants.',
    'Файл вариантов больше 4 МБ.': 'The variants file is larger than 4 MB.',
    'Загружаю варианты…': 'Uploading variants…',
    'Нужен JSON-файл вариантов.': 'Choose a variants JSON file.',
    'основной': 'primary',
    'технический': 'technical',
    'личный': 'personal',
    'свой': 'custom',
    'загрузить свой SVG-шрифт': 'upload custom SVG font',
    'Всё помещается в лист': 'Fits within the sheet',
    'Нужен хотя бы один формат.': 'Select at least one output format (SVG, G-code or PDF).',
    'Выберите хотя бы один формат.': 'Select at least one output format (SVG, G-code or PDF).',
    'Выключить': 'Shut down',
    'Зеркально, в пределах листа': 'Mirror within the sheet',
    'Направление, минус X/Y': 'Direction, minus X/Y',
    'без преобразования': 'no transform',
    'страница без преобразования': 'page without transform',
    'Применять к': 'Apply to',
    'всем страницам': 'all pages',
    'нечётным': 'odd pages',
    'чётным': 'even pages',
    'выбранным': 'selected pages',
    'Страницы': 'Pages',
    'Инверсия X/Y меняет только G-code. «Зеркально» отражает содержимое листа: X = ширина − x. «Направление» меняет знак координат: X = −x, Y = −y — это полная смена направления осей, G92 для неё не нужен. G92 только переносит ноль в текущее положение пера и сам ось не инвертирует. Сначала поворот (90° — по часовой), затем инверсия осей станка. Нумерация страниц с 1-й.':
      'X/Y inversion changes only G-code. “Mirror” reflects the sheet content: X = width − x. “Direction” negates coordinates: X = −x, Y = −y — a full axis direction change that does not need G92. G92 only makes the current pen position zero; it does not invert an axis. Sheet rotation (90° is clockwise) is applied first, then machine axis inversion. Pages are numbered from 1.',
    'Скорости и перо': 'Feeds and pen',
    'Скорость XY, мм/мин': 'XY feed, mm/min',
    'Скорость Z, мм/мин': 'Z feed, mm/min',
    'Перо опущено, Z': 'Pen down, Z',
    'Перо поднято, Z': 'Pen up, Z',
    'Смещение X, мм': 'X offset, mm',
    'Смещение Y, мм': 'Y offset, mm',
    'Начало координат через G92 (необязательно)': 'G92 work origin (optional)',
    'G92 только делает текущее положение пера нулём; ось он не инвертирует. Для инверсии направления выберите режим «Направление» выше и оставьте G92 выключенным.':
      'G92 only makes the current pen position zero; it does not invert an axis. To invert the direction, choose “Direction” above and leave G92 off.',
    'G92 делает текущее положение пера нулём, а смещение не прибавляется к каждой точке. Перед запуском поставьте перо в начало листа. G92 сдвигает ноль, но не меняет направление оси.':
      'G92 makes the current pen position zero and the offset is not added to every point. Put the pen at the sheet origin before starting. G92 shifts the zero but does not change the axis direction.',
    'Смена оси на контроллере, команда': 'Controller axis command',
    'Если команда задана, она идёт в начале G-code, а инверсия X/Y формулой отключается. Направление меняет сама прошивка: GRBL — $3=3, Marlin — M92 со своими шагами.':
      'When set, the command is placed at the top of the G-code and formula X/Y inversion is disabled. The firmware changes the direction: GRBL — $3=3; Marlin — M92 with its own steps.',
    'Возврат в X0 Y0 после листа': 'Return to X0 Y0 after each sheet',
    'перо уже поднято': 'the pen is already up',
    'Оптимизация': 'Optimization',
    'Склеивать штрихи': 'Join strokes',
    'меньше подъёмов пера': 'fewer pen lifts',
    'Мостик, мм': 'Bridge, mm',
    'Упрощение, мм': 'Simplify, mm',
    'Толщина пера в SVG, мм': 'Pen width in SVG, mm',
    'Проверьте перед запуском': 'Check before plotting',
    'Ноль координат — левый верхний угол листа. «Зеркально» оставляет рисунок внутри листа (X = ширина − x), «Направление» отправляет отрицательные координаты (X = −x, Y = −y) и работает без G92. У повёрнутых страниц ширина и высота меняются местами — проверьте поле плоттера.':
      'The origin is the top-left corner of the sheet. “Mirror” keeps the drawing inside the sheet (X = width − x); “Direction” sends negative coordinates (X = −x, Y = −y) and works without G92. Rotated pages swap width and height; check the plotter field.',
    'Папка данных': 'Data folder',
    'Сохранить настройки': 'Save settings',
    'Открыть настройки': 'Open settings',
    'Сбросить настройки': 'Reset settings',
    'Настройки сохранены в файл': 'Settings saved to file',
    'Настройки загружены': 'Settings loaded',
    'Нужен JSON-файл настроек.': 'Choose a settings JSON file.',
    'Файл настроек слишком большой.': 'The settings file is too large.',
    'Не удалось прочитать JSON настроек.': 'Could not read the settings JSON.',
    'В файле нет настроек Handwrite-plot.': 'The file contains no Handwrite-plot settings.',
    'Предпросмотр': 'Preview',
    'Лист 1': 'Page 1',
    'Загрузите документ, чтобы увидеть раскладку': 'Load a document to see the layout',
    'Начните с документа': 'Start with a document',
    'Перетащите DOCX или PDF в панель слева либо вставьте файл через':
      'Drop a DOCX or PDF into the left panel, or paste a file with',
    'Посмотреть на примере': 'View the demo',
    'Раскладываю текст…': 'Laying out the text…',
    'Экспорт': 'Export',
    'Собрать листы': 'Build sheets',
    'Сгенерировать': 'Generate',
    'Готовлю…': 'Preparing…',
    'Один лист = один SVG, один G-code и один PDF. В архив также попадут настройки и общий PDF.':
      'One sheet = one SVG, one G-code and one PDF. The archive also contains settings and the combined PDF.',
    'Результат': 'Result',
    'Листы готовы': 'Sheets are ready',
    'Удалить работу': 'Delete job',
    'Сохранённые работы (data/jobs)': 'Saved jobs (data/jobs)',
    'Очистить все': 'Clear all',
    'Папка jobs пуста.': 'The jobs folder is empty.',
    'Работа удалена': 'Job deleted',
    'Удалить': 'Delete',
    'Показать в папке': 'Show in folder',
    'Сохранено:': 'Saved:',
    'Не удалось сохранить:': 'Failed to save:',
    'Скачивание начато:': 'Download started:',
    'Обновление': 'Update',
    'Доступна новая версия': 'New version available',
    'Доступно обновление': 'Update available',
    'Версия устарела': 'Version outdated',
    'На GitHub вышла новая версия Handwrite-plot.': 'A new version of Handwrite-plot is available on GitHub.',
    'Обратите внимание: при установке новой версии свои шрифты и файлы вариаций шрифтов нужно будет загрузить заново.':
      'Note: when updating to the new version, custom fonts and font variant files will need to be uploaded again.',
    'Обновить через GitHub': 'Update via GitHub',
    'Позже': 'Later',
    'Коротко': 'Quick guide',
    'Как это работает': 'How it works',
    '1. Документ.': '1. Document.',
    '2. Лист.': '2. Sheet.',
    '3. Почерк.': '3. Handwriting.',
    'Заголовки.': 'Headings.',
    'Масштаб.': 'Scale.',
    '4. Плоттер.': '4. Plotter.',
    'Всё работает локально: файлы не уходят в интернет. Результаты лежат в папке':
      'Everything runs locally: files never go to the internet. Results are stored in',
    'Завершение работы': 'Shut down',
    'Закрыть Handwrite-plot?': 'Close Handwrite-plot?',
    'Сервер остановится. Загруженные документы, шрифты и готовые листы сохранятся в папке':
      'The server will stop. Uploaded documents, fonts and generated sheets are kept in',
    'Сейчас идёт генерация — выключение прервёт её. Дождитесь окончания.':
      'Generation is running; shutting down will interrupt it. Wait until it finishes.',
    'Запустить снова:': 'Start again:',
    'Отмена': 'Cancel',
    'Сервер остановлен': 'Server stopped',
    'Handwrite-plot закрыт': 'Handwrite-plot closed',
    'Документы и готовые листы сохранены в папке':
      'Documents and generated sheets are saved in',
    'Чтобы начать снова, запустите': 'To start again, run'
  };

  const EN_ATTRS = {
    'Как это работает': 'How it works',
    'Помощь': 'Help',
    'Добавить варианты': 'Add variants',
    'Удалить шрифт': 'Delete font',
    'Сохранить все настройки в JSON-файл': 'Save all settings to a JSON file',
    'Загрузить настройки из JSON-файла': 'Load settings from a JSON file',
    'Открыть папку с данными': 'Open the data folder',
    'Закрыть Handwrite-plot': 'Close Handwrite-plot',
    'Выключить приложение': 'Close the application',
    'Загрузить документ': 'Load a document',
    'Заменить документ': 'Replace the document',
    'Настройки': 'Settings',
    'Повернуть лист': 'Rotate the sheet',
    'например $3=3 для GRBL': 'for example $3=3 for GRBL',
    'Показать/скрыть линии сетки': 'Show or hide the grid',
    'Линии сетки': 'Grid lines',
    'Уменьшить': 'Zoom out',
    'Масштаб, %': 'Zoom, %',
    'Масштаб в процентах': 'Zoom in percent',
    'Увеличить': 'Zoom in',
    'Вписать в окно': 'Fit to window',
    'Вписать': 'Fit',
    'Предыдущая страница': 'Previous page',
    'Следующая страница': 'Next page',
    'все': 'all',
    'Закрыть': 'Close'
  };

  const HELP_EN = `
    <p><b>1. Document.</b> Load a DOCX or PDF with a text layer, or paste a file with <b>Ctrl+V</b>. Scans without OCR will not work — the app does not recognise images.</p>
    <p><b>2. Sheet.</b> Choose the format, margins and frame. The “Ruling” tab controls line count and pitch, x-height and the optional start line on the first sheet.</p>
    <p><b>3. Handwriting.</b> Pick a bundled font or upload your own single-line SVG font. Joins, glyph variants and position jitter make the text look alive.</p>
    <p><b>Headings.</b> H1/H2+ bold can be switched off. Blank lines before and after headings are configured separately.</p>
    <p><b>Scale.</b> 100% is the physical sheet size at 96 dpi. Enter a zoom percentage manually or use “Fit”, which uses the smaller of the available width and height.</p>
    <p><b>4. Plotter.</b> Check axis direction and feeds. X and Y are inverted independently: “Mirror” reflects inside the sheet (X = width − x); “Direction” sends negative coordinates (X = −x, Y = −y) and does not need G92. G92 only makes the current pen position zero; it does not invert an axis. Sheet rotation ±90° is applied before machine axis inversion. The plotter can return to X0 Y0 after each sheet. In G-code Z=0 is pen up and Z=5 is pen down unless your machine is inverted.</p>
    <p class="muted">Everything runs locally. Stop the app with the power button in the top-right corner.</p>
  `;

  const HELP_RU = null;
  let helpOriginal = null;

  function getLang() {
    try {
      const stored = localStorage.getItem('pero.lang');
      if (stored === 'en' || stored === 'ru') return stored;
    } catch (_) {}
    const q = new URLSearchParams(location.search).get('lang');
    if (q === 'en' || q === 'ru') return q;
    return (navigator.language || 'en').toLowerCase().startsWith('ru') ? 'ru' : 'en';
  }

  const LANG = getLang();

  function preserveSpace(original, replacement) {
    const leading = original.match(/^\s*/)[0];
    const trailing = original.match(/\s*$/)[0];
    return leading + replacement + trailing;
  }

  function translateText(raw) {
    if (!raw) return raw;
    const key = raw.trim();
    if (!key) return raw;
    if (EN[key]) return preserveSpace(raw, EN[key]);

    // Dynamic messages produced by app.js and the engine.
    let m = key.match(/^Документ «(.*)» загружен$/);
    if (m) return preserveSpace(raw, `Document “${m[1]}” uploaded`);
    m = key.match(/^Шрифт «(.*)» добавлен$/);
    if (m) return preserveSpace(raw, `Font “${m[1]}” added`);
    m = key.match(/^Шрифт «(.*)» удалён$/);
    if (m) return preserveSpace(raw, `Font “${m[1]}” deleted`);
    m = key.match(/^Варианты для «(.*)» добавлены$/);
    if (m) return preserveSpace(raw, `Variants added for “${m[1]}”`);
    m = key.match(/^Удалить шрифт «(.*)»\?$/);
    if (m) return preserveSpace(raw, `Delete font “${m[1]}”?`);
    m = key.match(/^Настройки загружены, но шрифт «(.*)» не найден\.$/);
    if (m) return preserveSpace(raw, `Settings loaded, but font “${m[1]}” was not found.`);
    m = key.match(/^Лист (\d+)$/);
    if (m) return preserveSpace(raw, `Page ${m[1]}`);
    m = key.match(/^Лист (\d+) ·/);
    if (m) return preserveSpace(raw, key.replace(/^Лист /, 'Page '));
    m = key.match(/^Готово: (\d+) (?:лист|листа|листов)$/);
    if (m) return preserveSpace(raw, `Done: ${m[1]} page${m[1] === '1' ? '' : 's'}`);
    m = key.match(/^(\d+) (?:лист|листа|листов) готовы$/);
    if (m) return preserveSpace(raw, `${m[1]} pages ready`);
    m = key.match(/^(\d+) лист(?:а|ов)?$/);
    if (m) return preserveSpace(raw, `${m[1]} page${m[1] === '1' ? '' : 's'}`);
    m = key.match(/^(\d+) (?:страница|страницы|страниц)$/);
    if (m) return preserveSpace(raw, `${m[1]} page${m[1] === '1' ? '' : 's'}`);
    m = key.match(/·\s*(\d+) (?:страница|страницы|страниц)$/);
    if (m) return preserveSpace(raw, key.replace(/·\s*\d+ (?:страница|страницы|страниц)$/, `· ${m[1]} pages`));
    if (key.startsWith('Заменены отсутствующие символы:')) {
      return preserveSpace(raw, key.replace('Заменены отсутствующие символы:', 'Missing characters replaced:'));
    }
    if (key.startsWith('В шрифте нет')) {
      return preserveSpace(raw, key.replace('В шрифте нет', 'Font lacks'));
    }
    if (key.startsWith('Верх первой строки')) {
      return preserveSpace(raw, key.replace('Верх первой строки выходит за верхнее поле на', 'First line is above the top margin by'));
    }
    if (key.startsWith('Сетка не помещается')) {
      return preserveSpace(raw, key.replace('Сетка не помещается в поле: нужно', 'The grid does not fit: need'));
    }
    if (key.startsWith('Стартовая строка')) {
      return preserveSpace(raw, key.replace('Стартовая строка', 'Start line'));
    }
    m = key.match(/^Слишком длинных слов без переноса: (\d+)/);
    if (m) return preserveSpace(raw, `Overlong words force-wrapped across lines: ${m[1]}`);
    m = key.match(/^до (\d+) строк$/);
    if (m) return preserveSpace(raw, `up to ${m[1]} lines`);
    m = key.match(/^до (\d+) строк · рекоменд\. шаг ([\d.,]+) мм · низ ([\d.,]+) мм$/);
    if (m) return preserveSpace(raw, `up to ${m[1]} lines · suggested pitch ${m[2]} mm · bottom ${m[3]} mm`);
    m = key.match(/^рекоменд\. шаг ([\d.,]+) мм$/);
    if (m) return preserveSpace(raw, `suggested pitch ${m[1]} mm`);
    m = key.match(/^низ ([\d.,]+) мм$/);
    if (m) return preserveSpace(raw, `bottom ${m[1]} mm`);
    m = key.match(/^Шаг подогнан: ([\d.,]+) мм$/);
    if (m) return preserveSpace(raw, `Pitch fitted: ${m[1]} mm`);
    m = key.match(/^(.+) зн\.$/);
    if (m) return preserveSpace(raw, `${m[1]} chars`);
    m = key.match(/^(\d+) стр\.$/);
    if (m) return preserveSpace(raw, `${m[1]} pages`);
    m = key.match(/^(\d+) глифов · (\d+) вариантов$/);
    if (m) return preserveSpace(raw, `${m[1]} glyphs · ${m[2]} variants`);
    m = key.match(/^(\d+) глифов · без вариантов$/);
    if (m) return preserveSpace(raw, `${m[1]} glyphs · no variants`);
    m = key.match(/^(\d+) подъёмов$/);
    if (m) return preserveSpace(raw, `${m[1]} lifts`);
    m = key.match(/^(\d+) знаков · (\d+) подъёмов · ([\d.,]+) м линии$/);
    if (m) return preserveSpace(raw, `${m[1]} chars · ${m[2]} lifts · ${m[3]} m of line`);

    if (key.includes('Сервер не отвечает')) return preserveSpace(raw, 'The server is not responding. Start Handwrite-plot again.');
    if (key === 'Загружаю шрифт…') return preserveSpace(raw, 'Uploading font…');
    if (key === 'Открыт демонстрационный документ') return preserveSpace(raw, 'Demo document opened');
    if (key === 'Настройки сброшены') return preserveSpace(raw, 'Settings reset');
    if (key === 'Готово') return preserveSpace(raw, 'Done');
    if (key === 'Ошибка') return preserveSpace(raw, 'Error');
    if (key === 'Готовлю…') return preserveSpace(raw, 'Preparing…');
    if (key === 'Скачать ZIP') return preserveSpace(raw, 'Download ZIP');
    if (key === 'Скачать архив') return preserveSpace(raw, 'Download archive');
    if (key === 'Общий PDF') return preserveSpace(raw, 'Combined PDF');
    if (key === 'Все файлы') return preserveSpace(raw, 'All files');
    if (key === 'Нет файлов.') return preserveSpace(raw, 'No files.');
    if (key === 'Загрузите документ, чтобы увидеть раскладку') return preserveSpace(raw, 'Load a document to see the layout');
    if (key === 'документ не загружен') return preserveSpace(raw, 'no document loaded');

    // Units inside otherwise dynamic metadata such as "37,1 КБ".
    if (/\b(?:КБ|МБ|зн\.|стр\.|мин|ч)\b/.test(key)) {
      return preserveSpace(raw, key
        .replace(/\bКБ\b/g, 'KB')
        .replace(/\bМБ\b/g, 'MB')
        .replace(/\bзн\./g, 'chars')
        .replace(/\bстр\./g, 'pages')
        .replace(/\bмин\b/g, 'min')
        .replace(/\bч\b/g, 'h'));
    }
    return raw;
  }

  function translateTextNode(node) {
    const raw = node.nodeValue;
    if (!raw || !/[А-Яа-яЁё]/.test(raw)) return;
    const next = translateText(raw);
    if (next !== raw) node.nodeValue = next;
  }

  function translateAttrs(el) {
    for (const name of ['placeholder', 'title', 'aria-label']) {
      const raw = el.getAttribute && el.getAttribute(name);
      if (!raw || !/[А-Яа-яЁё]/.test(raw)) continue;
      const key = raw.trim();
      if (EN_ATTRS[key]) el.setAttribute(name, EN_ATTRS[key]);
    }
  }

  function translateTree(root) {
    if (!root) return;
    if (root.nodeType === Node.TEXT_NODE) {
      translateTextNode(root);
      return;
    }
    if (root.nodeType !== Node.ELEMENT_NODE && root.nodeType !== Node.DOCUMENT_NODE) return;
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
    let node = walker.nextNode();
    while (node) {
      if (node.nodeType === Node.TEXT_NODE) translateTextNode(node);
      else translateAttrs(node);
      node = walker.nextNode();
    }
  }

  function applySpecial() {
    if (LANG !== 'en') return;
    const help = document.querySelector('#helpModal .help-body');
    if (help) {
      if (helpOriginal === null) helpOriginal = help.innerHTML;
      help.innerHTML = HELP_EN;
    }
    const title = document.querySelector('title');
    if (title) title.textContent = EN[title.textContent.trim()] || title.textContent;
  }

  function updateLangButton() {
    const btn = document.getElementById('btnLang');
    if (!btn) return;
    btn.textContent = LANG === 'en' ? 'RU' : 'EN';
    btn.title = LANG === 'en' ? 'Русский интерфейс' : 'English interface';
    btn.setAttribute('aria-label', btn.title);
  }

  function init() {
    document.documentElement.lang = LANG;
    applySpecial();
    if (LANG === 'en') translateTree(document.body);
    updateLangButton();
    const btn = document.getElementById('btnLang');
    if (btn) {
      btn.addEventListener('click', () => {
        try { localStorage.setItem('pero.lang', LANG === 'en' ? 'ru' : 'en'); } catch (_) {}
        location.reload();
      });
    }
    if (LANG === 'en') {
      const observer = new MutationObserver(records => {
        for (const record of records) {
          if (record.type === 'characterData') translateTextNode(record.target);
          else if (record.type === 'childList') {
            for (const node of record.addedNodes) translateTree(node);
          }
        }
      });
      observer.observe(document.body, {childList: true, subtree: true, characterData: true});
    }
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
