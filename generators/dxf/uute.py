"""Проект узла учёта тепловой энергии (УУТЭ): пояснительная записка DOCX по п. 44 Правил коммерческого учёта.

Всё — из того же расчёта, что схема ИТП. Чертежи — uutesheets.py, числа — metering.py. Чего программа знать не может
(договор, план подключения, формы и требования ТСО), в документе названо прямо.
"""
from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

from . import metering
from .album import curve
from .calcparams import f
from .report import Docx

RULES = ("Правила коммерческого учёта тепловой энергии, теплоносителя (постановление Правительства РФ "
         "от 18.11.2013 № 1034)")
METHOD = "Методика осуществления коммерческого учёта (приказ Минстроя России от 17.03.2014 № 99/пр)"


def _n(x: float | None, d: int = 2) -> str:
    return "—" if x is None else f(x, d)


def composition(sheet: Any) -> list[tuple[str, str, str]]:
    """Что требует п. 44 Правил и где это в проекте."""
    plan = "чертежи, «План узла учёта»" if sheet.plan else "нет: не задано помещение ИТП"
    return [("а", "Договор теплоснабжения, акты разграничения, расчётные нагрузки", "раздел 1; копии приложить"),
            ("б", "План подключения потребителя к тепловой сети", "приложить: выдаёт ТСО или раздел ТС"),
            ("в", "Принципиальная схема теплового пункта с узлом учёта", "чертежи, «Принципиальная схема»"),
            ("г", "План теплового пункта с датчиками и кабелями", plan),
            ("д", "Электрические и монтажные схемы подключения", "чертежи, «Схема соединений», «Монтажные схемы»"),
            ("е", "Настроечная база данных тепловычислителя: зима и лето", "раздел 8"),
            ("ж", "Схема пломбирования", "раздел 9; чертежи, «Схема узла учёта»"),
            ("з", "Формулы расчёта тепловой энергии и теплоносителя", "раздел 4"),
            ("и", "Почасовые расходы теплоносителя: зима и лето", "раздел 3"),
            ("к", "Суточное и месячное теплопотребление", "раздел 3"),
            ("л", "Формы отчётных ведомостей", "раздел 11"),
            ("м", "Монтажные схемы расходомеров и датчиков", "чертежи, «Монтажные схемы»"),
            ("н", "Спецификация оборудования и материалов", "чертежи, «Спецификация»")]


def _general(doc: Docx, sheet: Any) -> None:
    m, hy = sheet.model, sheet.hydro
    mt, extra = m.metering, m.project.model_extra or {}
    doc.h("1. Общие данные")
    rows = [["Показатель", "Значение"],
            ["Объект", ", ".join(x for x in (m.project.object, m.project.address) if x)],
            ["Теплоснабжающая организация", extra.get("tso") or "—"],
            ["Технические условия", extra.get("tu_no") or "—"],
            ["Договор теплоснабжения", mt.contract or "указать"],
            ["Граница балансовой принадлежности", mt.boundary or "указать по акту разграничения"],
            ["Расчётная тепловая нагрузка", f"{f(metering.load_total(sheet), 3)} Гкал/ч "
                                            f"({f(metering.load_total(sheet) / metering.GCAL, 0)} кВт)"],
            ["Температурный график сети", f"{curve(m)} °C" if curve(m) else "—"],
            ["Давление в точке подключения P1 / P2", f"{_n(hy.p1)} / {_n(hy.p2)} МПа"],
            ["Система теплоснабжения", "закрытая; отопление — " + ", ".join(dict.fromkeys(
                "независимое" if c.independent else "зависимое" for c in m.circuits)) + " присоединение"],
            ["Требования ТСО к учёту", mt.demands or "уточнить в ТСО"],
            ["Передача данных в ТСО", mt.remote or "уточнить в ТСО"]]
    doc.table(rows, [3600, 5900])
    doc.p(f"Узел учёта стоит на вводе в ИТП (п. 30 Методики). Основание: {RULES}; {METHOD}.")
    if metering.load_total(sheet) < metering.SMALL:
        doc.p(f"Нагрузка меньше {f(metering.SMALL, 1)} Гкал/ч. При типовом проектном решении изготовителя "
              f"теплосчётчика "
              "разработка и согласование проекта не требуются (п. 39(1) Правил); при независимом присоединении "
              "расходомер "
              "на обратном трубопроводе можно не ставить, если есть счётчик подпитки (п. 34).")
    doc.h("Состав проекта по п. 44 Правил", 2)
    doc.table([["П. 44", "Что должно быть", "Где"], *[list(r) for r in composition(sheet)]], [700, 5000, 3800])


def _devices(doc: Docx, sheet: Any, root: Path) -> None:
    doc.h("2. Приборы узла учёта")
    ds = metering.devices(sheet)
    calc = metering.chosen(sheet, root, "INLET.heat_calc")
    rows = [["Обозн.", "Прибор", "Место", "Марка", "Сигнал"]]
    rows += [[d.tag, d.name, d.place, d.marka or "не подобран", d.signal] for d in ds]
    rows.append(["ТВ", "Тепловычислитель", "шкаф учёта", metering.marka(sheet, "INLET.heat_calc") or "не подобран",
                 calc["links"] if calc else "—"])
    doc.table(rows, [850, 2350, 2300, 2500, 1500])
    lo, hi = metering.meter_range(sheet)
    a = sheet.analysis.meter
    doc.p(f"Расходомеры DN {metering.meter_dn(sheet) or '—'}, диапазон {f(lo, 3)}–{f(hi, 1)} м³/ч. Расходы узла учёта: "
          + "; ".join(f"{n[0].lower()}{n[1:]} — {f(q, 2)}" for n, q in a.flows)
          + " м³/ч. Наименьший и наибольший расходы должны "
          "оставаться в диапазоне прибора (п. 45 Правил).")
    if calc:
        doc.p(f"{calc['model']}: питание — {calc['power']}; корпус {calc['gab']} мм; архив — {calc['arch'][0]} "
              f"часовых, "
              f"{calc['arch'][1]} суточных и {calc['arch'][2]} месячных записей (п. 128 Методики требует 60 суток, "
              "6 месяцев и 3 года).")
    doc.p("Электронные приборы — в отдельном запираемом шкафу (п. 47 Правил). На время поверки вместо расходомеров — "
          "монтажные вставки той же длины (п. 48). Спускники — на подающем трубопроводе после расходомера, на "
          "обратном — "
          "до него (п. 46). Приборы должны быть внесены в Федеральный информационный фонд по обеспечению единства "
          "измерений и иметь действующую поверку (п. 33).")
    ms = sheet.scene["meters"] if sheet.scene else []
    if ms:
        doc.h("Прямые участки", 2)
        doc.table([["Расходомер", "DN", "До: нужно / есть, м", "После: нужно / есть, м", "Вывод"]]
                  + [[x["code"], x["dn"], f"{f(x['need'][0], 2)} / {f(x['have'][0], 2)}",
                      f"{f(x['need'][1], 2)} / {f(x['have'][1], 2)}",
                      "достаточно" if x["ok"] else f"не хватает {f(x['short'], 2)} м"] for x in ms],
                  [1700, 900, 2500, 2500, 1900])
        a_, b_ = ms[0]["times"]
        doc.p(f"Принято {a_} DN до и {b_} DN после расходомера"
              + (" — по руководству изготовителя." if all(x["sure"] for x in ms) else
                 " с запасом: сверьте с приложением к руководству принятого прибора."))


def _flows(doc: Docx, sheet: Any, root: Path) -> None:
    us = metering.units(sheet)
    doc.h("3. Расходы теплоносителя и теплопотребление")
    doc.h("Почасовой расход сетевой воды", 2)
    doc.table([["Установка", "Зима, т/ч", "Точка излома, т/ч", "Лето, т/ч", "Зима, Гкал/ч", "Лето, Гкал/ч"]]
              + [[u.name, f(u.g_winter, 2), f(u.g_break, 2), f(u.g_summer, 2), f(u.q_winter * metering.GCAL, 3),
                  f(u.q_summer * metering.GCAL, 3)] for u in us]
              + [["Всего", *(f(sum(getattr(u, k) for u in us), 2) for k in ("g_winter", "g_break", "g_summer")),
                  f(sum(u.q_winter for u in us) * metering.GCAL, 3),
                  f(sum(u.q_summer for u in us) * metering.GCAL, 3)]], [2900, 1300, 1400, 1200, 1400, 1300])
    pts = metering.points(sheet)
    if pts:
        doc.table([["Режим узла учёта", "G, т/ч", "V, м³/ч", "t1, °C", "t2, °C"]]
                  + [[p.name, f(p.g, 2), f(p.v, 2), f(p.t1, 0), f(p.t2, 0)] for p in pts],
                  [3900, 1400, 1400, 1400, 1400])
        doc.p("Через расходомер воды может идти меньше суммы по установкам: при двухступенчатой схеме ГВС обратная "
              "вода "
              "отопления греет I ступень.")
    doc.h("Суточное и месячное теплопотребление, Гкал", 2)
    table = metering.monthly(sheet, root)
    if table is None:
        doc.p("Не посчитано: для города объекта в программе нет климатических данных.")
        return
    head = ["Месяц", "tн, °C", "Отопл., сут"] + [f"{u.name}: сутки / месяц" for u in us] + ["Всего за месяц"]
    rows: list[list[Any]] = [head]
    sums = [0.0] * len(us)
    for r in table:
        cells = []
        for n, (day, month) in enumerate(r["units"]):
            sums[n] += month or 0.0
            cells.append("—" if month is None else f"{f(day, 2)} / {f(month, 1)}")
        rows.append([r["month"], f(r["t"], 1), r["heat_days"], *cells, f(sum(x[1] or 0 for x in r["units"]), 1)])
    rows.append(["Год", "", sum(r["heat_days"] for r in table),
                 *("—" if u.q_mean is None and u.kind == "gvs" else f(s, 0) for u, s in zip(us, sums, strict=True)),
                 f(sum(sums), 0)])
    w = 6300 // (len(us) + 1)
    doc.table(rows, [1300, 900, 1000, *[w] * (len(us) + 1)])
    m = sheet.model
    clim = metering.climate(root, m.project.city)
    assert clim is not None
    doc.p(f"Отопление и вентиляция: Q = Qр·(tв − tн)/(tв − tр)·24·n, tв = {f(m.metering.t_in, 0)} °C, "
          f"tр = {f(sheet.hydro.t_design, 0)} °C, работа круглосуточная. Средние месячные температуры и "
          f"отопительный период {clim['days']} сут — СП 131.13330.2025, табл. 7.1 и 5.1, г. {m.project.city}. Период "
          "разнесён по месяцам приближённо. ГВС — по среднечасовой нагрузке, летом с поправкой на температуру холодной "
          "воды; отключение на ремонт сетей не учтено.")


def _formulas(doc: Docx, sheet: Any) -> None:
    makeup = any(d.key == "MU.mu_meter" for d in metering.devices(sheet))
    doc.h("4. Формулы расчёта")
    doc.p("Тепловая энергия за отчётный период, Гкал (закрытая система, разд. V Методики):")
    doc.p("Q = Σ [M1·(h1 − h2)" + (" + Mп·(h2 − hхв)" if makeup else "") + "]·10⁻³ ± Qтп + Qнс", bold=True, center=True)
    rows = [["Обозначение", "Величина"],
            ["M1, M2", "масса теплоносителя в подающем и обратном трубопроводах за час, т: M = V·ρ(t, P)"],
            ["h1, h2", "удельная энтальпия воды в подающем и обратном трубопроводах по t и P, ккал/кг"]]
    if makeup:
        rows += [["Mп", "масса воды на подпитку независимых контуров по счётчику FE3, т"],
                 ["hхв", "энтальпия холодной воды на источнике, ккал/кг; температура — по договору"]]
    rows += [["Qтп", "потери от границы балансовой принадлежности до узла учёта, раздел 6; знак — по месту узла"],
             ["Qнс", "теплота за время нештатных ситуаций, по Методике и договору"]]
    doc.table(rows, [1700, 7800])
    doc.p("Расход M2 — для контроля: разность M1 − M2 сравнивают с подпиткой, чтобы увидеть утечку, подмес или "
          "несанкционированный разбор (п. 31 Методики).")
    if makeup:
        doc.p("Воду на подпитку берут из обратного трубопровода до расходомера FE2, поэтому она входит в M1 и не "
              "входит "
              "в M2.")
    doc.p("Запись формулы сверить с договором теплоснабжения: слагаемые потерь и подпитки ТСО может считать отдельно.",
          italic=True)


def _accuracy(doc: Docx, sheet: Any) -> None:
    doc.h("5. Допускаемая погрешность теплосчётчика")
    pts = metering.points(sheet)
    top = metering.meter_range(sheet)[1]
    doc.table([["Режим", "G, м³/ч", "t1 − t2, °C", "Ef, %", "Et, %", "Ec, %", "E, %"]]
              + [[p.name, f(p.v, 2), f(p.t1 - p.t2, 0), *(f(e, 2) for e in (p.ef, p.et, p.ec, p.total))] for p in pts],
              [3300, 1100, 1300, 950, 950, 950, 950])
    doc.p(f"Для водяных систем — теплосчётчик не ниже класса 2 (п. 115 Методики): расход Ef = 2 + 0,02·Gmax/G, не "
          f"больше "
          f"5 %; температуры Et = 0,5 + 3·Δtmin/Δt; вычислитель Ec = 0,5 + Δtmin/Δt. Gmax = {f(top, 1)} м³/ч, "
          f"Δtmin = {f(metering.DT_MIN, 0)} °C. Это допускаемые значения; погрешность принятых приборов — по их "
          f"описаниям "
          "типа и свидетельствам о поверке.")


def _losses(doc: Docx, sheet: Any) -> None:
    doc.h("6. Потери от границы балансовой принадлежности до узла учёта")
    x = metering.losses(sheet)
    if x is None:
        doc.p("Узел учёта стоит на границе балансовой принадлежности: потерь до него нет."
              if sheet.model.metering.boundary_m == 0 else
              "Длина трубопроводов от границы до узла учёта не указана — потери не посчитаны.")
        return
    doc.table([["Трубопровод", "DN", "Изоляция, мм", "Поток, Вт/м", "Потери, Гкал/ч"]]
              + [[c, dn, f(iso, 0), f(q, 1), f(g, 5)] for c, dn, iso, q, g in x["rows"]],
              [1900, 1300, 2000, 2000, 2300])
    doc.p(f"Длина {f(x['length'], 1)} м; воздух вокруг труб 5 °C (допущение); температура воды — наибольшая. Всего "
          f"{f(x['q'], 5)} Гкал/ч. В договор вносятся потери, согласованные с ТСО.")


def _cables(doc: Docx, sheet: Any) -> None:
    doc.h("7. Кабельные линии")
    doc.table([["Прибор", "Назначение", "Жилы и сечение, мм²", "Длина, м"]]
              + [[d.tag, f"{d.name.lower()}, {d.place}: {d.signal}", d.cores, d.length or "по месту"]
                 for d in metering.devices(sheet)], [1100, 4700, 2300, 1400])
    doc.p("Длина — по трассе на плане с запасом 15 %. Сечение и предельную длину проверить по руководствам приборов; "
          "сигнальные кабели вести отдельно от силовых, экран заземлять со стороны шкафа, датчики и шкаф "
          "присоединить к "
          "системе уравнивания потенциалов.")


def _setup(doc: Docx, sheet: Any, root: Path) -> None:
    doc.h("8. Настроечная база тепловычислителя")
    doc.table([["Параметр", "Зима", "Лето"], *[list(r) for r in metering.base(sheet, root)]], [3900, 2800, 2800])
    doc.p("Номера параметров в меню — по руководству принятого тепловычислителя.")
    doc.h("9. Пломбирование")
    doc.table([["№", "Место", "Что пломбируется"], *[list(r) for r in metering.seals(sheet)]], [700, 4600, 4200])
    doc.p("Пломбы ставит представитель ТСО при вводе узла учёта в эксплуатацию (п. 71 Правил). Номера — на чертеже "
          "«Схема узла учёта».")


def _operation(doc: Docx, sheet: Any) -> None:
    doc.h("10. Ввод в эксплуатацию")
    days = "7 суток, потому что есть горячее водоснабжение" if sheet.model.gvs else "3 суток"
    doc.p("Комиссии представляют согласованный проект, паспорт узла учёта, схему трубопроводов от границы балансовой "
          "принадлежности, свидетельства о поверке, базу настроечных параметров, схему пломбирования и почасовые "
          f"ведомости непрерывной работы за {days} (п. 64 Правил). Документы подают не позже чем за 10 рабочих дней "
          "(п. 65).")
    doc.h("11. Форма отчётной ведомости")
    makeup = any(d.key == "MU.mu_meter" for d in metering.devices(sheet))
    head = ["Дата", "Q, Гкал", "M1, т", "M2, т", *(["Mп, т"] if makeup else []), "t1, °C", "t2, °C", "P1, МПа", "P2, "
                                                                                                                "МПа",
            "Тр, ч", "Код НС"]
    w = 9500 // len(head)
    doc.table([head, *[[""] * len(head) for _ in range(4)], ["Итого", *[""] * (len(head) - 1)]], [w] * len(head))
    doc.p("Тр — время штатной работы, НС — нештатная ситуация. Итоговую форму задаёт договор теплоснабжения.")


def write(sheet: Any, root: Path, path: Path, app_version: str) -> Path:
    m, doc = sheet.model, Docx()
    doc.p("ПРОЕКТ УЗЛА УЧЁТА ТЕПЛОВОЙ ЭНЕРГИИ", bold=True, center=True, size=32)
    doc.p("Пояснительная записка", center=True)
    doc.p(f"{m.project.code}.УУТЭ · {m.project.object}", center=True, bold=True)
    doc.p(f"{m.project.organization} · {m.version} · {date.today().strftime('%d.%m.%Y')} · ИТП-Конструктор "
          f"{app_version}",
          center=True, italic=True, size=18)
    _general(doc, sheet)
    _devices(doc, sheet, root)
    _flows(doc, sheet, root)
    _formulas(doc, sheet)
    _accuracy(doc, sheet)
    _losses(doc, sheet)
    _cables(doc, sheet)
    _setup(doc, sheet, root)
    _operation(doc, sheet)
    todo = metering.remarks(sheet, root)
    doc.h("12. Уточнить до согласования")
    for n, s in enumerate(todo or ["Замечаний программы нет."], 1):
        doc.p(f"{n}. {s}" if todo else s)
    sg = m.project.signatures
    doc.h("Подписи")
    doc.table([["Должность", "Фамилия", "Подпись", "Дата"], ["Разработал", sg.get("Разраб.", ""), "", ""],
               ["Проверил", sg.get("Пров.", ""), "", ""], ["ГИП", sg.get("ГИП", ""), "", ""]], [2600, 2800, 2200, 1800])
    out = path if path.suffix.lower() == ".docx" else path.with_name(path.name + ".docx")
    doc.save(out)
    return out
