"""Build the demo DOCX shipped with PERO."""

import os

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "demo.docx")

doc = Document()
style = doc.styles["Normal"]
style.font.name = "Georgia"
style.font.size = Pt(11)

title = doc.add_heading("Рукописный лист для плоттера", level=0)
title.alignment = WD_ALIGN_PARAGRAPH.CENTER

doc.add_paragraph(
    "Этот документ показывает, как обычный текст превращается в живую "
    "рукописную страницу. Загрузите свой DOCX или PDF, настройте лист, "
    "строки и почерк — приложение разложит текст по линиям и подготовит "
    "файлы SVG и G-code для перьевого плоттера."
)

doc.add_heading("Что умеет ПЕРО", level=1)
doc.add_paragraph(
    "ПЕРО сохраняет структуру документа: заголовки, абзацы, списки и таблицы. "
    "Текст переносится по словам и слогам, а каждая буква ставится на строку "
    "с небольшим естественным разбросом. Соседние строчные буквы соединяются "
    "тонкой связкой — так же, как пишет рука."
)

doc.add_heading("Основные возможности", level=2)
for item in [
    "формат листа A4, A5, Letter или собственные размеры в миллиметрах;",
    "рамка с настраиваемым отступом и толщиной линии;",
    "количество строк, шаг сетки и высота строчных букв;",
    "выбор готового почерка или загрузка собственного SVG-шрифта;",
    "предпросмотр страницы до генерации и комплект SVG + G-code + PDF.",
]:
    p = doc.add_paragraph(item, style="List Bullet")
    p.paragraph_format.space_after = Pt(2)

doc.add_heading("Порядок работы", level=2)
for item in [
    "Загрузите документ и выберите почерк.",
    "Настройте поля, рамку и сетку строк.",
    "Проверьте предпросмотр и предупреждения.",
    "Сгенерируйте листы и скачайте архив.",
]:
    doc.add_paragraph(item, style="List Number")

doc.add_heading("Небольшая таблица", level=2)
table = doc.add_table(rows=1, cols=3)
table.style = "Light Grid Accent 1"
hdr = table.rows[0].cells
for i, text in enumerate(["Параметр", "Значение", "Зачем"]):
    hdr[i].text = text
for row in [
    ("Формат", "A4, 210 × 297 мм", "стандартный лист"),
    ("Строк", "28", "шаг 8,5 мм"),
    ("Почерк", "Nikita 4", "кириллица и латиница"),
]:
    cells = table.add_row().cells
    for i, text in enumerate(row):
        cells[i].text = text

doc.add_paragraph(
    "Главное — не бояться эксперимента. Даже если строка выйдет чуть неровной, "
    "она будет выглядеть живой. Именно для этого нужны разброс посадки, "
    "варианты букв и связки."
)

doc.save(OUT)
print("written", OUT)
