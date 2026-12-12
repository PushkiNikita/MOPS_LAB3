"""Генерация отчёта по лабораторной работе 3-2 в формате DOCX.

Отчёт посвящён ПРИРАЩЕНИЮ относительно 3-1-2: восстановлению реального журнала
ТОР, доработкам ядра и проверке сценария. Базовые материалы 3-1-1/3-1-2 в
отчёте не повторяются.

Запуск:
    python tools/make_report.py
"""

from __future__ import annotations

import sys
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Cm, Inches, Pt, RGBColor

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
REPORT = ROOT / "report"
FIG = REPORT / "diagrams"
SHOTS = REPORT / "screenshots"
CONFIG = ROOT / "order_approval" / "config_tor"

FONT = "Times New Roman"
BODY_SIZE = Pt(14)
LINE_SPACING = 1.5
FIRST_LINE = Cm(1.25)
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _force_font(run) -> None:
    run.font.name = FONT
    rfonts = run._r.get_or_add_rPr().get_or_add_rFonts()
    for tag in ("ascii", "hAnsi", "cs", "eastAsia"):
        rfonts.set(_W + tag, FONT)


def set_base_style(doc: Document) -> None:
    styles_el = doc.styles.element
    dd = styles_el.find(_W + "docDefaults")
    if dd is not None:
        rpr = dd.find(_W + "rPrDefault")
        if rpr is not None:
            rpr_inner = rpr.find(_W + "rPr")
            if rpr_inner is not None:
                rfonts = rpr_inner.find(_W + "rFonts")
                if rfonts is None:
                    from docx.oxml import OxmlElement

                    rfonts = OxmlElement("w:rFonts")
                    rpr_inner.insert(0, rfonts)
                for tag in ("ascii", "hAnsi", "cs", "eastAsia", "asciiTheme",
                            "hAnsiTheme", "eastAsiaTheme", "cstheme"):
                    rfonts.attrib.pop(_W + tag, None)
                for tag in ("ascii", "hAnsi", "cs", "eastAsia"):
                    rfonts.set(_W + tag, FONT)
                for tag in ("sz", "szCs"):
                    el = rpr_inner.find(_W + tag)
                    if el is None:
                        from docx.oxml import OxmlElement

                        el = OxmlElement("w:" + tag)
                        rpr_inner.append(el)
                    el.set(_W + "val", "28")
        ppr_def = dd.find(_W + "pPrDefault")
        if ppr_def is not None:
            ppr = ppr_def.find(_W + "pPr")
            if ppr is not None:
                sp = ppr.find(_W + "spacing")
                if sp is not None:
                    sp.set(_W + "line", "360")
                    sp.set(_W + "lineRule", "auto")
                    sp.set(_W + "after", "0")

    style = doc.styles["Normal"]
    style.font.name = FONT
    style.font.size = BODY_SIZE
    rfonts = style.element.get_or_add_rPr().get_or_add_rFonts()
    for tag in ("ascii", "hAnsi", "cs", "eastAsia"):
        rfonts.set(_W + tag, FONT)
    pf = style.paragraph_format
    pf.space_after = Pt(0)
    pf.space_before = Pt(0)
    pf.line_spacing = LINE_SPACING
    pf.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY


def add_title_center(doc, text, size=14, bold=True, italic=False, space=0):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.first_line_indent = Cm(0)
    p.paragraph_format.line_spacing = LINE_SPACING
    if space:
        p.paragraph_format.space_before = Pt(space)
    run = p.add_run(text)
    run.bold = bold
    run.italic = italic
    run.font.size = Pt(size)
    _force_font(run)
    return p


def add_para(doc, text, first_line=True, align=None, size=14, bold=False, italic=False):
    p = doc.add_paragraph()
    p.paragraph_format.first_line_indent = FIRST_LINE if first_line else Cm(0)
    p.paragraph_format.line_spacing = LINE_SPACING
    p.paragraph_format.space_after = Pt(0)
    p.alignment = align if align is not None else WD_ALIGN_PARAGRAPH.JUSTIFY
    run = p.add_run(text)
    run.font.size = Pt(size)
    run.bold = bold
    run.italic = italic
    _force_font(run)
    return p


def add_heading(doc, text, level=1, align=None):
    h = doc.add_heading(text, level=level)
    h.paragraph_format.first_line_indent = Cm(0)
    h.paragraph_format.line_spacing = LINE_SPACING
    h.paragraph_format.space_before = Pt(24 if level == 1 else 10)
    h.paragraph_format.space_after = Pt(0)
    if align is not None:
        h.alignment = align
    for run in h.runs:
        run.font.size = Pt(14)
        run.font.bold = True
        run.font.color.rgb = RGBColor(0, 0, 0)
        _force_font(run)
    return h


def add_code(doc, code: str):
    p = doc.add_paragraph()
    p.paragraph_format.left_indent = Pt(18)
    p.paragraph_format.first_line_indent = Cm(0)
    p.paragraph_format.line_spacing = 1.0
    p.paragraph_format.space_after = Pt(6)
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    run = p.add_run(code)
    run.font.name = "Consolas"
    run.font.size = Pt(9)
    rfonts = run._r.get_or_add_rPr().get_or_add_rFonts()
    for tag in ("ascii", "hAnsi", "cs", "eastAsia"):
        rfonts.set(_W + tag, "Consolas")
    return p


def add_figure(doc, path: Path, caption: str, width_in: float = 6.3):
    if path.exists():
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.first_line_indent = Cm(0)
        p.paragraph_format.line_spacing = 1.0
        p.paragraph_format.space_after = Pt(0)
        p.add_run().add_picture(str(path), width=Inches(width_in))
    cap = doc.add_paragraph()
    cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    cap.paragraph_format.first_line_indent = Cm(0)
    cap.paragraph_format.line_spacing = LINE_SPACING
    run = cap.add_run(caption)
    run.font.size = Pt(14)
    run.italic = True
    _force_font(run)


def add_table(doc, headers, rows, caption=None, widths=None):
    if caption:
        p = doc.add_paragraph()
        p.paragraph_format.first_line_indent = Cm(0)
        p.paragraph_format.line_spacing = LINE_SPACING
        p.paragraph_format.space_after = Pt(0)
        r = p.add_run(caption)
        r.font.size = Pt(14)
        _force_font(r)
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    hdr = table.rows[0].cells
    for i, h in enumerate(headers):
        hdr[i].text = ""
        para = hdr[i].paragraphs[0]
        para.paragraph_format.first_line_indent = Cm(0)
        para.paragraph_format.line_spacing = 1.0
        run = para.add_run(h)
        run.bold = True
        run.font.size = Pt(12)
        _force_font(run)
    for row in rows:
        cells = table.add_row().cells
        for i, value in enumerate(row):
            cells[i].text = ""
            para = cells[i].paragraphs[0]
            para.paragraph_format.first_line_indent = Cm(0)
            para.paragraph_format.line_spacing = 1.0
            run = para.add_run(str(value))
            run.font.size = Pt(12)
            _force_font(run)
    if widths:
        for row in table.rows:
            for i, w in enumerate(widths):
                row.cells[i].width = Inches(w)
    doc.add_paragraph()
    return table


def title_page(doc: Document) -> None:
    add_title_center(doc, "МИНОБРНАУКИ РОССИИ")
    add_title_center(doc, "САНКТ-ПЕТЕРБУРГСКИЙ ГОСУДАРСТВЕННЫЙ")
    add_title_center(doc, "ЭЛЕКТРОТЕХНИЧЕСКИЙ УНИВЕРСИТЕТ")
    add_title_center(doc, "«ЛЭТИ» ИМ. В.И. УЛЬЯНОВА (ЛЕНИНА)")
    add_title_center(doc, "Кафедра Информационных систем")
    doc.add_paragraph()
    doc.add_paragraph()
    add_title_center(doc, "ЗАДАНИЕ №3", size=16)
    add_title_center(doc, "по дисциплине «Модели объектов и процессов информационных систем»")
    add_title_center(doc, "Тема: Задание 3-2. Восстановление и исполнение процессов ТОР")
    for _ in range(4):
        doc.add_paragraph()
    add_title_center(doc, "Студенты:", bold=False)
    table = doc.add_table(rows=1, cols=5)
    table.style = "Table Grid"
    hdr = ["Группа", "ФИО", "Подпись / Исп.", "Оценка", "Подпись преп."]
    for i, h in enumerate(hdr):
        run = table.rows[0].cells[i].paragraphs[0].add_run(h)
        run.bold = True
        run.font.size = Pt(10)
    for grp, name in [("2374", "Дудин Н.О."), ("2373", "Литвинов Е.Н."),
                      ("2373", "Петрова В.И."), ("2373", "Чистополов С.А.")]:
        cells = table.add_row().cells
        cells[0].text = grp
        cells[1].text = name
    doc.add_paragraph()
    p = doc.add_paragraph()
    p.add_run("Преподаватель                                              _____________________   (Дубенецкий В.А.)")
    doc.add_paragraph()
    add_title_center(doc, "Санкт-Петербург", bold=False)
    add_title_center(doc, "2026", bold=False)
    doc.add_page_break()


def main() -> int:
    doc = Document()
    set_base_style(doc)
    for section in doc.sections:
        section.left_margin = Cm(3)
        section.right_margin = Cm(1.5)
        section.top_margin = Cm(2)
        section.bottom_margin = Cm(2)

    title_page(doc)

    # --- Аннотация ----------------------------------------------------------
    add_heading(doc, "АННОТАЦИЯ", level=1, align=WD_ALIGN_PARAGRAPH.CENTER)
    add_para(doc,
        "Отчёт является продолжением отчётов по заданиям 3-1-1 и 3-1-2 и описывает "
        "заключительную работу 3-2: восстановление исполняемой модели объектов и "
        "взаимодействующих процессов по реальному журналу технического обслуживания "
        "и ремонта (ТОР). В качестве образца выбран журнал ТО и ремонта насосов, "
        "компрессоров и испарителей (ГОСТ Р 54982-2012, Приложение Ц).")
    add_para(doc,
        "Движок, разработанный в 3-1-2, развит общими механизмами: наследованием "
        "параметров классов, общим шаблоном процесса для подвидов оборудования, "
        "строгой композицией физических узлов, изменением технических замеров по "
        "ходу процесса и журнальными метаданными команд. Все правила предметной "
        "области заданы конфигурацией и не зашиты в код обработчика. Прежние "
        "обязательные проверки 3-1-1 и 3-1-2 сохранены и продолжают проходить.")
    add_para(doc,
        "Ключевые слова: журнал ТОР, циклический процесс, наследование параметров, "
        "строгая композиция, взаимодействующие процессы, событие, JSONL-лог.")

    add_heading(doc, "SUMMARY", level=1, align=WD_ALIGN_PARAGRAPH.CENTER)
    add_para(doc,
        "This report continues assignments 3-1-1 and 3-1-2 and describes the final "
        "work 3-2: restoring an executable model of objects and interacting "
        "processes from a real maintenance and repair (TOR) journal. The chosen "
        "sample is the journal of maintenance and repair of pumps, compressors and "
        "vaporizers (GOST R 54982-2012, Appendix C). The 3-1-2 engine is extended "
        "with generic mechanisms: class parameter inheritance, a shared process "
        "template for equipment subtypes, strict composition of physical nodes, "
        "in-process measurement updates and command journal metadata. All domain "
        "rules are defined by configuration and are not hard-coded in the handler. "
        "The former mandatory checks of 3-1-1 and 3-1-2 are preserved and still pass.")

    # --- Содержание ---------------------------------------------------------
    add_heading(doc, "СОДЕРЖАНИЕ", level=1, align=WD_ALIGN_PARAGRAPH.CENTER)
    toc = [
        "1. Задание, образец журнала и цель работы",
        "2. Восстановленная модель по журналу",
        "   2.1. Таблица соответствия «элемент документа → элемент модели»",
        "   2.2. Структура классов оборудования и его узлов",
        "   2.3. Состав процессов и схема обмена событиями",
        "   2.4. Диаграммы состояний процессов",
        "3. Ограничения версии 3-1-2 и принятые доработки ядра",
        "   3.1. Что именно ограничивало движок 3-1-2",
        "   3.2. Добавленные механизмы и их реализация",
        "   3.3. Диаграмма классов программы",
        "4. Реализация и конфигурация",
        "   4.1. Фрагменты конфигурации и журнал",
        "   4.2. Веб-интерфейс (удобство демонстрации)",
        "5. Тестирование и демонстрация работы",
        "Выводы",
    ]
    for line in toc:
        add_para(doc, line, first_line=False, align=WD_ALIGN_PARAGRAPH.LEFT)

    # --- 1 ------------------------------------------------------------------
    add_heading(doc, "1. Задание, образец журнала и цель работы", level=1)
    add_para(doc,
        "Цель работы — научиться восстанавливать по реальному журналу ТОР "
        "исполняемую модель объектов и взаимодействующих процессов, загрузить её в "
        "движок из 3-1-2 (доработав ядро там, где прежних возможностей не хватило) "
        "и получить воспроизводимый цифровой JSONL-лог.")
    add_para(doc,
        "В отличие от прямого пути 3-1-1/3-1-2, здесь задача обратная: бумажный "
        "журнал — это свёрнутый лог реальных работ. Одна широкая строка журнала "
        "описывает целый цикл обслуживания единицы оборудования: вывод в ремонт, "
        "выявленные дефекты, их устранение и подписи исполнителя и проверяющего.")
    add_para(doc,
        "Выбран образец варианта 3 — журнал технического обслуживания и ремонта "
        "насосов, компрессоров, испарителей (ГОСТ Р 54982-2012, Приложение Ц). В "
        "журнале пять учебных записей за год по трём агрегатам: насос Н-1 и "
        "компрессор К-2 встречаются дважды (плановое обслуживание и ремонт), насос "
        "Н-3 — один раз. Столбцы «Выявленные дефекты» и «Дата устранения дефектов» "
        "в бланке разнесены, что упрощает выделение контролируемых параметров.")
    add_para(doc,
        "Из записей журнала видны два подвида оборудования (насос жидкой фазы и "
        "газовый компрессор) с разными допусками температуры корпуса, два типа "
        "физических узлов (приводной электродвигатель и подшипниковый узел вала) и "
        "две подписи — исполнителя и проверяющего (старшего механика).")

    doc.add_page_break()

    # --- 2 ------------------------------------------------------------------
    add_heading(doc, "2. Восстановленная модель по журналу", level=1)

    add_heading(doc, "2.1. Таблица соответствия «элемент документа → элемент модели»", level=2)
    add_para(doc,
        "Перед описанием процессов приведена таблица соответствия: каждая графа "
        "исходного бланка отнесена либо к классу, либо к объекту, либо к "
        "метаданным JSONL-лога. Придумывать искусственный объект «запись журнала» "
        "не требуется: исполнитель и проверяющий задаются пользователями и ролями, "
        "а даты, вид работ и замечания — это метаданные команд.")
    add_table(
        doc,
        ["Элемент бланка Приложения Ц", "Куда ложится в модели"],
        [
            ["Наименование объекта (шапка)", "Общие реквизиты по умолчанию в описании базового класса и подвидов"],
            ["Наименование работ (ТО-1, ТО-2, ремонт)", "Метаданные команды (work) в JSONL-логе"],
            ["Марка, тип, год, зав. №, поз. по схеме", "Индивидуальный паспорт объекта агрегата (brand, year, serial_no, position)"],
            ["Сроки по графику / фактически", "Метаданные команды (plan_date, fact_date)"],
            ["Выявленные дефекты", "Технические замеры объекта/узла (casing_temp, insulation, vibration) + текст в метаданных (note)"],
            ["Дата устранения дефектов", "Переход устранения дефекта (fix_defect/repair) с изменением замера «было → стало»; дата — в метаданных"],
            ["Подписи: исполнитель / проверяющий", "Пользователи и должностные роли; сами подписи — ролевые переходы в JSONL-логе"],
            ["Эл. двигатель ЭД, подшипниковый узел ПУ", "Физические узлы строгой композиции со своими процессами и замерами"],
        ],
        caption="Таблица 1. Соответствие граф журнала ТОР восстановленной модели",
        widths=[2.6, 3.6],
    )

    add_heading(doc, "2.2. Структура классов оборудования и его узлов", level=2)
    add_para(doc,
        "Оборудование описано одним базовым классом pump_unit (насосно-компрессорный "
        "агрегат СУГ) с общим паспортом и двумя подвидами: liquid_pump (насос "
        "жидкой фазы, температура корпуса не выше 60 °C) и gas_compressor (газовый "
        "компрессор, температура корпуса не выше 80 °C). Подвиды наследуют общий "
        "паспорт и переопределяют только допуск температуры корпуса. Физические "
        "узлы — electric_motor (изоляция не менее 5,0 МОм) и bearing_unit "
        "(виброскорость не более 4,5 мм/с) — входят в агрегат строгой композицией.")
    add_figure(doc, FIG / "classes_tor.png",
               "Рис. 1. Классы предметной области: наследование подвидов и строгая композиция узлов",
               width_in=5.6)

    add_heading(doc, "2.3. Состав процессов и схема обмена событиями", level=2)
    add_para(doc,
        "На одном агрегате одновременно работают несколько связанных процессов: "
        "основной процесс агрегата (общий шаблон базового класса, применимый к обоим "
        "подвидам) и дочерние циклические процессы на каждом узле состава. Связь "
        "между ними — та же строгая композиция, что и у объектов: агрегат адресует "
        "узлы по параметрам-составам motors и bearings, а узел находит владельца по "
        "обратной связи owner.")
    add_code(doc,
        "Агрегат  --maintenance_started / recheck_required-->  узлы (motors, bearings)\n"
        "Узлы    --node_fault-------------------------------->   агрегат (owner)")
    add_para(doc,
        "Событие maintenance_started рассылается узлам при начале планового ТОиР и "
        "при автоматическом переходе агрегата в ТОиР по сбою узла. Событие "
        "recheck_required агрегат отправляет узлам при возврате работы по "
        "замечаниям проверяющего. Обратное событие node_fault узел отправляет "
        "владельцу при фиксации сбоя.")

    add_heading(doc, "2.4. Диаграммы состояний процессов", level=2)
    add_para(doc,
        "Процесс агрегата циклический: эксплуатация → ТОиР → проверка → "
        "эксплуатация; конечное состояние — только вывод из эксплуатации. В "
        "состоянии «В эксплуатации» две роли: начать ТОиР может исполнитель, а "
        "вывести агрегат из эксплуатации — проверяющий. Приёмка (sign_check) "
        "проверяет параметры агрегата и состояние узлов состава.")
    add_figure(doc, FIG / "state_equipment.png",
               "Рис. 2. Диаграмма состояний процесса «Эксплуатация и ТОиР агрегата»",
               width_in=6.3)
    add_para(doc,
        "Процессы узлов одинаковы по структуре: исправен → сбой → ревизия → "
        "стендовое испытание → исправен. В состояние «Исправен» ведут два разных "
        "действия: для простого обхода достаточно внешнего осмотра, но приёмка "
        "агрегата требует именно стендового испытания — так проверка последнего "
        "решения (last_action) решает задачу предметной области.")
    add_figure(doc, FIG / "state_node.png",
               "Рис. 3. Диаграммы состояний процессов узлов (электродвигатель, подшипниковый узел)",
               width_in=5.9)
    add_figure(doc, FIG / "sequence_tor.png",
               "Рис. 4. Последовательность взаимодействия процессов агрегата и узлов",
               width_in=5.6)

    doc.add_page_break()

    # --- 3 ------------------------------------------------------------------
    add_heading(doc, "3. Ограничения версии 3-1-2 и принятые доработки ядра", level=1)
    add_heading(doc, "3.1. Что именно ограничивало движок 3-1-2", level=2)
    add_para(doc,
        "Перенос журнала ТОР вскрыл пять ограничений прежней версии. Каждое "
        "закрыто общим механизмом, не привязанным к предметной области.")
    add_table(
        doc,
        ["Ограничение 3-1-2", "Почему мешало", "Принятая доработка"],
        [
            ["Нет наследования параметров",
             "Общий паспорт агрегата пришлось бы дублировать в каждом подвиде",
             "ObjectClass.parent и учёт цепочки родителей в ClassRegistry"],
            ["Шаблон строго на один класс",
             "Общий процесс агрегата не применялся бы к подвидам",
             "resolve_template: поиск шаблона по классу и его предкам"],
            ["Состав без владения",
             "Один физический узел мог попасть в два агрегата; циклам не мешало",
             "Param.strict: единственный владелец, запрет циклов, обратная связь owner"],
            ["Замеры не менялись в процессе",
             "Фактическая толщина/температура/изоляция фиксируются по ходу работ",
             "Блок set перехода: обновление параметра (литерал или из meta), запись «было → стало»"],
            ["Нет журнальных метаданных",
             "Даты, вид работ и замечания некуда было положить",
             "Поле meta команды в записи журнала"],
            ["Связь только именованная",
             "Адресовать узлы по составу, не дублируя связи, было нельзя",
             "Context.refs: имя ищется и среди связей, и среди параметров-составов"],
        ],
        caption="Таблица 2. Ограничения версии 3-1-2 и принятые доработки",
        widths=[1.8, 2.2, 2.4],
    )

    add_heading(doc, "3.2. Добавленные механизмы и их реализация", level=2)
    add_para(doc,
        "Наследование параметров. У класса появилось поле parent. Метод "
        "ClassRegistry.params собирает параметры от корневого предка к классу, а "
        "переопределение выполняется по идентификатору: параметр подкласса "
        "заменяет унаследованный (допуск температуры корпуса у подвидов). Метод "
        "is_subclass с учётом цепочки родителей сохранён и для предиката класса.")
    add_para(doc,
        "Общий шаблон для подвидов. Метод ProcessEngine.resolve_template ищет "
        "шаблон сначала по точному классу объекта, затем по его предкам. Поэтому "
        "шаблон базового класса pump_unit обслуживает и насосы, и компрессоры, а у "
        "узлов остаются свои шаблоны. Поле template_class экземпляра хранит базовый "
        "класс, по которому запущен процесс.")
    add_para(doc,
        "Строгая композиция. У параметра-состава появились флаги strict и inverse. "
        "Загрузчик проверяет, что узел входит ровно в один агрегат (иначе — "
        "ConfigurationError), что нет циклов владения, и создаёт у узла обратную "
        "связь owner на владельца. Обычная (нестрогая) составность 3-1-2 сохранена.")
    add_para(doc,
        "Изменение замеров по ходу процесса. Переход может содержать блок set: "
        "список записей «параметр → значение». Значение задаётся литералом "
        "конфигурации либо берётся из метаданных команды по ключу. Успешный переход "
        "обновляет значение объекта и запоминает Change (было → стало); сервис "
        "кладёт изменения в запись журнала полем changes.")
    add_para(doc,
        "Журнальные метаданные и разрешение ссылок. Команды start и action "
        "принимают необязательный блок meta; он не влияет на логику процесса, но "
        "сохраняется в записи журнала. Context.refs единообразно разрешает имя "
        "адресата — сначала среди именованных связей объекта, затем среди "
        "параметров-составов его класса. Благодаря этому предикаты связанного "
        "процесса и отправка событий работают по узлам состава без дублирования "
        "связей в конфигурации.")

    add_heading(doc, "3.3. Диаграмма классов программы", level=2)
    add_para(doc,
        "На обновлённой диаграмме классов (рис. 5) видно, что изменения локальны и "
        "не ломают прежнюю архитектуру: ObjectClass получил поле parent, Param — "
        "поля strict и inverse, Transition — поле sets, ProcessInstance/движок — "
        "изменения замеров (Change), Context — операцию refs. Класс `Change` "
        "описывает изменение технического замера. Остальные части (шаблон, условия "
        "ДНФ, агрегаторы, журнал) сохранены.")
    add_figure(doc, FIG / "classes_program.png",
               "Рис. 5. Диаграмма классов программы (с добавлениями 3-2)", width_in=6.4)

    doc.add_page_break()

    # --- 4 ------------------------------------------------------------------
    add_heading(doc, "4. Реализация и конфигурация", level=1)
    add_heading(doc, "4.1. Фрагменты конфигурации и журнал", level=2)
    add_para(doc,
        "Наследование и строгая композиция задаются в classes.yaml:")
    add_code(doc,
        "- id: pump_unit\n"
        "  parameters:\n"
        "    - { id: casing_temp, type: decimal, min: 0, max: 100 }\n"
        "    - { id: motors,   type: electric_motor, strict: true, inverse: owner }\n"
        "    - { id: bearings, type: bearing_unit,   strict: true, inverse: owner }\n"
        "- id: liquid_pump            # подвид: переопределяет допуск\n"
        "  parent: pump_unit\n"
        "  parameters:\n"
        "    - { id: casing_temp, type: decimal, min: 0, max: 60 }\n"
        "- id: gas_compressor\n"
        "  parent: pump_unit\n"
        "  parameters:\n"
        "    - { id: casing_temp, type: decimal, min: 0, max: 80 }")
    add_para(doc,
        "Условие приёмки агрегата проверяет параметры и состояние узлов состава, а "
        "также последнее действие каждого узла; блок set обновляет замер из "
        "метаданных команды:")
    add_code(doc,
        "predicates:\n"
        "  - { id: temp_in_range, parameter: casing_temp, operator: in_range }\n"
        "  - { id: motors_serviceable, process: motors, field: state,\n"
        "      operator: '=', value: serviceable, aggregate: all }\n"
        "  - { id: motors_tested, process: motors, field: last_action,\n"
        "      operator: '=', value: bench_test, aggregate: all }\n"
        "transitions:\n"
        "  - { from: maintenance, action: record_defect, to: maintenance,\n"
        "      set: [ { param: casing_temp, meta: casing_temp } ] }\n"
        "  - { from: inspection, action: sign_check, to: operating,\n"
        "      condition: [[has_serial, temp_in_range, motors_count_ok, bearings_count_ok,\n"
        "                   motors_serviceable, motors_tested, bearings_serviceable, bearings_tested]] }")
    add_para(doc,
        "Узел-электродвигатель фиксирует сбой и сообщает владельцу событием "
        "node_fault, а замеры изоляции приходят из метаданных команд:")
    add_code(doc,
        "transitions:\n"
        "  - from: serviceable\n"
        "    action: record_fault\n"
        "    to: fault\n"
        "    emit: [ { event: node_fault, to: owner } ]\n"
        "    set:  [ { param: insulation, meta: insulation } ]")
    add_para(doc,
        "Журнал остаётся в формате JSONL. Записи команды и события различаются "
        "полем kind; изменения замеров пишутся полем changes, а журнальные "
        "метаданные — полем meta (таблица 3).")
    add_table(
        doc,
        ["Поле", "Запись команды (kind: command)", "Запись события (kind: event)"],
        [
            ["id / cause", "идентификатор команды", "id записи события / id-источник (cause)"],
            ["command / event", "исходное сообщение", "имя события, source, object"],
            ["meta", "метаданные журнала ТОР (даты, вид работ, замечания)", "—"],
            ["changes", "изменённые замеры «было → стало»", "то же при обновлении замера"],
            ["state_before / state_after", "состояние до и после", "состояние до и после"],
            ["result / reason", "accepted / rejected / error и причина", "то же для доставки"],
        ],
        caption="Таблица 3. Поля записей журнала (добавления 3-2 выделены)",
        widths=[1.7, 2.4, 2.4],
    )

    add_heading(doc, "4.2. Веб-интерфейс (удобство демонстрации)", level=2)
    add_para(doc,
        "Как и в 3-1-2, к системе приложен веб-интерфейс на стандартной библиотеке "
        "Python (http.server), который поднимается на конфигурации ТОР командой "
        "run_tor_web.py. Он использует тот же сервис orderproc.service и "
        "показывает объекты с их техническими замерами, состояние процессов, "
        "связи узлов и журнал записей команд и событий. Веб-слой только отображает "
        "состояние; вся бизнес-логика остаётся в движке.")

    doc.add_page_break()

    # --- 5 ------------------------------------------------------------------
    add_heading(doc, "5. Тестирование и демонстрация работы", level=1)
    add_para(doc,
        "Всего 91 автотест, все проходят (рис. 6). Прежние обязательные проверки "
        "3-1-1 и 3-1-2 (63 теста) сохранены без изменений; добавлены 28 тестов на "
        "доработки ядра и сценарий журнала ТОР (таблица 4).")
    add_figure(doc, SHOTS / "tests.png",
               "Рис. 6. Результаты автоматических тестов (pytest)", width_in=6.3)
    add_table(
        doc,
        ["Группа", "Сценарий", "Ожидаемый результат"],
        [
            ["Ядро 3-2", "Наследование и переопределение", "подкласс наследует параметры; допуск корпуса у подвидов разный"],
            ["Ядро 3-2", "Общий шаблон для подвидов", "шаблон базового класса применяется к объектам подклассов"],
            ["Ядро 3-2", "Строгая композиция", "обратная связь owner; два владельца и циклы — ошибка конфигурации"],
            ["Ядро 3-2", "Изменение замеров", "переход фиксирует замер из meta; в журнале «было → стало»"],
            ["Ядро 3-2", "Метаданные команды", "meta (даты, вид работ, замечания) сохраняются в журнале"],
            ["Ядро 3-2", "Разрешение ссылок по составу", "предикаты и emit работают по параметрам-составам"],
            ["Журнал ТОР", "Плановое ТО без дефектов", "цикл эксплуатация → ТОиР → приёмка → эксплуатация"],
            ["Журнал ТОР", "Выявление и устранение дефекта", "замер фиксируется и устраняется (было → стало)"],
            ["Журнал ТОР", "Повторный цикл над единицей", "сбой узла → ТОиР → замечания → доработка → приёмка"],
            ["Журнал ТОР", "Разные подвиды", "насос и компрессор работают в одной сессии по общему шаблону"],
            ["Журнал ТОР", "Взаимодействие агрегат↔узлы", "события maintenance_started/recheck_required/node_fault и условия приёмки"],
            ["Журнал ТОР", "Отказы", "роль, приёмка без стенда, повторный запуск — с причиной в логе"],
        ],
        caption="Таблица 4. Дополнительные сценарии тестирования 3-2",
        widths=[1.2, 2.3, 2.9],
    )
    add_para(doc,
        "На рис. 7 приведён демонстрационный прогон (python run_tor_demo.py). "
        "Видно, как плановое ТО завершается приёмкой (cmd-8), как сбой подшипникового "
        "узла (cmd-9) автоматически выводит агрегат из эксплуатации в ТОиР и порождает "
        "событие node_fault, как фиксируются замеры «42 → 64 → 44» и «2,3 → 6,4 → 2,1», "
        "как замечание проверяющего (cmd-16) рассылает узлам recheck_required и как "
        "завершается повторная приёмка (cmd-20).")
    add_figure(doc, SHOTS / "demo.png",
               "Рис. 7. Демонстрация сценария журнала ТОР", width_in=6.4)
    add_para(doc,
        "На рис. 8 приведён фрагмент JSONL-журнала: записи команд и порождённых ими "
        "событий, поле meta с координатами журнала и поле changes с изменениями замеров. "
        "По полю cause запись события связана с породившей её командой.")
    add_figure(doc, SHOTS / "log.png",
               "Рис. 8. Фрагмент JSONL-журнала: команды, события и изменения замеров", width_in=6.4)

    # --- Выводы -------------------------------------------------------------
    add_heading(doc, "Выводы", level=1, align=WD_ALIGN_PARAGRAPH.CENTER)
    add_para(doc,
        "По реальному журналу ТОР восстановлена исполняемая модель объектов и "
        "взаимодействующих циклических процессов и воспроизведён сценарий записей "
        "журнала с получением цифрового JSONL-лога. Модель объектов (классы с "
        "паспортами и допусками, конкретные агрегаты и их физические узлы) и "
        "процессы (общий процесс агрегата и процессы узлов) заданы конфигурацией.")
    add_para(doc,
        "Ограничения версии 3-1-2 закрыты общими механизмами без хардкода "
        "предметной области: наследованием параметров, общим шаблоном для подвидов, "
        "строгой композицией узлов с обратной связью, изменением замеров по ходу "
        "процесса и журнальными метаданными команд. В коде движка нет ни одного "
        "названия класса, параметра, узла или состояния выбранного журнала.")
    add_para(doc,
        "Прежние обязательные проверки 3-1-1 и 3-1-2 сохранены и проходят вместе с "
        "новыми: всего 91 тест. Демонстрационный прогон и тесты подтверждают, что "
        "движок оказался достаточно универсальным: внедрение новой предметной "
        "области потребовало точечных, переиспользуемых доработок ядра, а не "
        "переписывания обработчика переходов.")

    out = REPORT / "MOPS_LAB3.docx"
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        doc.save(str(out))
    except PermissionError:
        print(
            f"\nНе удалось сохранить отчёт: файл занят.\n"
            f"Закройте '{out.name}' (он открыт в Word или другом редакторе) "
            f"и запустите сборку отчёта снова."
        )
        return 1
    print(f"Отчёт сохранён: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
