"""Календарь событий на ~60 дней вперёд.

Источники (по приоритету):
1. ForexFactory — текущая неделя (точное время, прогноз).
2. Nasdaq economic calendar — ближайшие 7 дней (учитывает переносы).
3. Официальные графики ниже — дальше, с пометкой «по графику».
4. Nasdaq earnings — отчёты крупных компаний на 30 дней.

ГРАФИКИ НУЖНО ОБНОВЛЯТЬ РАЗ В ГОД (когда BLS/BEA публикуют даты на следующий год).
Проверено 09.10.2026: federalreserve.gov/monetarypolicy/fomccalendars.htm,
bls.gov/schedule/news_release/{cpi,ppi,empsit}.htm, bea.gov/news/schedule.
"""
import json
import queue
import re
import sys
import threading
import time
import urllib.request
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36"

# Решение ФРС: второй день заседания, 14:00 ET; * — с прогнозами (SEP)
FOMC = ["2026-10-28", "2026-12-09*", "2027-01-27", "2027-03-17*", "2027-04-28", "2027-06-09*",
        "2027-07-28", "2027-09-15*", "2027-10-27", "2027-12-08*"]
# Заседания Банка России по ключевой ставке (решение 13:30 МСК, пресс-конференция 15:00 МСК); проверено 10.10.2026 на cbr.ru/dkp/cal_mp
CBR = ["2026-10-23", "2026-12-18", "2027-02-12", "2027-03-19", "2027-04-30", "2027-06-11", "2027-07-30", "2027-09-10", "2027-10-22", "2027-12-17"]
MSKZ = ZoneInfo("Europe/Moscow")
# Встречи семи стран ОПЕК+ (Саудовская Аравия, Россия, Ирак, Кувейт, Казахстан, Алжир, Оман): каждое заявление называет только следующую дату
# 01.11 → следующая 29.11, заявление ОПЕК по ТАСС 01.11.2026 (tass.com/economy/2211539); часа нет, поэтому «весь день»
# 29.11.2026: ежемесячный формат семи стран закрыт; 43-я министерская встреча ОПЕК+ — 06.06.2027 (пресс-релиз opec.org 29.11.2026,
# может пройти раньше; комитет JMMC — раз в два месяца, дат не назвал)
OPEC = ["2026-11-01", "2026-11-29", "2027-06-06"]
SCHEDULE = [  # (дата, время ET, событие, важность)
    ("2026-10-14", "08:30", "Инфляция CPI", "High"),
    ("2026-11-10", "08:30", "Инфляция CPI", "High"),
    ("2026-12-10", "08:30", "Инфляция CPI", "High"),
    ("2026-10-15", "08:30", "Цены производителей PPI", "High"),
    ("2026-11-13", "08:30", "Цены производителей PPI", "High"),
    ("2026-12-15", "08:30", "Цены производителей PPI", "High"),
    ("2026-11-06", "08:30", "Рынок труда NFP и безработица", "High"),
    ("2026-12-04", "08:30", "Рынок труда NFP и безработица", "High"),
    ("2026-10-29", "08:30", "ВВП США, 3 кв. (первая оценка)", "High"),
    ("2026-11-25", "08:30", "ВВП США, 3 кв. (вторая оценка)", "Medium"),
    ("2026-12-23", "08:30", "ВВП США, 3 кв. (третья оценка)", "Medium"),
    ("2026-10-29", "08:30", "Доходы и расходы, инфляция PCE", "High"),
    ("2026-11-25", "08:30", "Доходы и расходы, инфляция PCE", "High"),
    ("2026-12-23", "08:30", "Доходы и расходы, инфляция PCE", "High"),
    # январь–февраль 2027 — проверено 08.12.2026: BLS (bls.gov/ces, empsit; CPI 11.02 подтверждён), BEA (bea.gov/news/schedule/next-year)
    ("2027-01-08", "08:30", "Рынок труда NFP и безработица", "High"),
    ("2027-01-13", "08:30", "Инфляция CPI", "High"),
    ("2027-01-28", "08:30", "Доходы и расходы, инфляция PCE", "High"),
    ("2027-02-05", "08:30", "Рынок труда NFP и безработица", "High"),
    ("2027-02-11", "08:30", "Инфляция CPI", "High"),
    ("2027-02-25", "08:30", "Доходы и расходы, инфляция PCE", "High"),
]
# последний день, до которого вписан график США: ближе 35 дней — сигнал владельцу «впиши следующие даты» (воркер watchCalendar)
SCHEDULE_END = max(d for d, *_ in SCHEDULE)

# Перевод и важность событий из живых календарей (ключ — начало английского названия)
RU = [
    ("Core CPI", "Инфляция CPI", "High"), ("CPI", "Инфляция CPI", "High"),
    ("Core PPI", "Цены производителей PPI", "High"), ("PPI", "Цены производителей PPI", "High"),
    ("Nonfarm Payrolls", "Рынок труда NFP", "High"), ("Non-Farm Employment Change", "Рынок труда NFP", "High"),
    ("Average Hourly Earnings m/m", "Средняя зарплата в час", "High"), ("Congressional Elections", "Выборы в Конгресс США", "High"), ("Unemployment Rate", "Уровень безработицы", "High"),
    ("Fed Interest Rate Decision", "Решение ФРС по ставке", "High"), ("FOMC Statement", "Заявление ФРС", "High"),
    ("FOMC Press Conference", "Пресс-конференция ФРС", "High"), ("FOMC Meeting Minutes", "Протокол заседания ФРС", "High"),
    ("Fed Chair", "Выступление главы ФРС", "High"),
    ("Federal Funds Rate", "Решение ФРС по ставке", "High"),
    ("Advance GDP Price Index", "Дефлятор ВВП США (первая оценка)", "Medium"), ("Advance GDP", "ВВП США (первая оценка)", "High"),
    ("Prelim GDP Price Index", "Дефлятор ВВП США (вторая оценка)", "Medium"), ("Prelim GDP", "ВВП США (вторая оценка)", "Medium"),
    ("Final GDP Price Index", "Дефлятор ВВП США (третья оценка)", "Low"), ("Final GDP", "ВВП США (третья оценка)", "Medium"),
    ("Employment Cost Index", "Индекс стоимости рабочей силы ECI", "Medium"),
    ("UoM Consumer Sentiment", "Настроения потребителей (Мичиган)", "Medium"),
    ("UoM Inflation Expectations", "Инфляционные ожидания (Мичиган)", "Medium"),
    ("Personal Income", "Доходы населения", "Low"), ("Personal Spending", "Расходы населения", "Low"),
    ("Core Durable Goods", "Базовые заказы товаров длительного пользования", "Medium"),
    ("Chicago PMI", "Деловая активность Чикаго (PMI)", "Low"), ("Richmond Manufacturing", "Промышленность ФРБ Ричмонда", "Low"),
    ("Empire State Manufacturing", "Промышленность штата Нью-Йорк", "Medium"),
    ("Goods Trade Balance", "Торговый баланс товарами", "Low"), ("Trade Balance", "Торговый баланс", "Low"),
    ("Wholesale Inventories", "Оптовые запасы", "Low"), ("Natural Gas Storage", "Запасы газа", "Low"),
    ("API Weekly", "Запасы нефти API", "Low"), ("ADP Weekly", "Занятость ADP за неделю", "Low"),
    ("S&P/CS Composite-20 HPI", "Цены на жильё Case-Shiller", "Low"), ("HPI", "Цены на жильё FHFA", "Low"),
    ("New Home Sales", "Продажи новостроек", "Low"), ("Pending Home Sales", "Незавершённые сделки с жильём", "Low"),
    ("Building Permits", "Разрешения на строительство", "Low"), ("Housing Starts", "Закладки новых домов", "Low"),
    ("Beige Book", "«Бежевая книга» ФРС", "Medium"), ("Treasury Currency Report", "Валютный доклад Минфина США", "Low"),
    ("Federal Budget Balance", "Бюджет США", "Low"), ("Industrial Production", "Промышленное производство", "Medium"),
    ("Import Prices", "Импортные цены", "Low"), ("Productivity", "Производительность труда", "Low"),
    ("Unit Labor Costs", "Удельные затраты на труд", "Low"), ("Consumer Credit", "Потребительский кредит", "Low"),
    ("Factory Orders", "Заказы промышленности", "Low"), ("Business Inventories", "Запасы компаний", "Low"),
    ("GDP", "ВВП США", "High"), ("Core PCE", "Базовая инфляция PCE", "High"), ("PCE", "Инфляция PCE", "Medium"),
    ("Core Retail Sales", "Базовые розничные продажи", "High"), ("Unemployment Claims", "Первичные заявки на пособие", "Medium"),
    ("Philly Fed Manufacturing Index", "Индекс деловой активности ФРБ Филадельфии", "Medium"),
    ("Flash Manufacturing PMI", "Деловая активность в промышленности (S&P Global, предв.)", "Medium"),
    ("Flash Services PMI", "Деловая активность в услугах (S&P Global, предв.)", "Medium"),
    ("S&P Global Manufacturing PMI", "Деловая активность в промышленности (S&P Global)", "Medium"),
    ("S&P Global Services PMI", "Деловая активность в услугах (S&P Global)", "Medium"),
    ("S&P Global Composite PMI", "Деловая активность, сводный индекс (S&P Global)", "Medium"),
    ("Retail Sales", "Розничные продажи", "High"), ("ISM Manufacturing PMI", "Деловая активность ISM (промышленность)", "High"),
    ("ISM Non-Manufacturing PMI", "Деловая активность ISM (услуги)", "High"), ("ISM Services PMI", "Деловая активность ISM (услуги)", "High"),
    ("Initial Jobless Claims", "Первичные заявки на пособие", "Medium"), ("JOLTS", "Вакансии JOLTS", "Medium"),
    ("ADP Nonfarm", "Занятость ADP", "Medium"), ("CB Consumer Confidence", "Доверие потребителей (CB)", "Medium"),
    ("Michigan Consumer Sentiment", "Настроения потребителей (Мичиган)", "Medium"),
    ("Crude Oil Inventories", "Запасы нефти EIA", "Medium"), ("FOMC Member", "Выступление члена ФРС", "Medium"),
    ("Durable Goods", "Заказы товаров длительного пользования", "Medium"), ("Existing Home Sales", "Продажи вторичного жилья", "Medium"),
]
ALL_DAY = ("Congressional Elections",)  # настоящего времени нет: ForexFactory ставит условное 10:16 ET
EARNINGS = {"NVDA": "Nvidia", "AAPL": "Apple", "MSFT": "Microsoft", "AMZN": "Amazon", "GOOGL": "Alphabet", "META": "Meta",
            "TSLA": "Tesla", "AVGO": "Broadcom", "NFLX": "Netflix", "AMD": "AMD", "ORCL": "Oracle", "PLTR": "Palantir",
            "JPM": "JPMorgan", "GS": "Goldman Sachs", "COIN": "Coinbase", "MSTR": "Strategy", "HOOD": "Robinhood", "INTC": "Intel"}


def _get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read())


def _et(day, hhmm):
    h, m = map(int, hhmm.split(":"))
    y, mo, d = map(int, day.split("-"))
    return datetime(y, mo, d, h, m, tzinfo=ET)


def _nasdaq(day, hhmm):
    """Поле gmt у Nasdaq — настоящий момент события на часах Нью-Йорка в день чтения, поэтому смещение берём сегодняшнее, а не на дату события.
    01.11 проверено: при чтении зимой NFP 06.03 и 06.11 — 08:30, EIA 29.10 — 09:30 (10:30 летнего), ФРС 28.10 — 13:00 (14:00 летнего);
    при чтении летом NFP 09.01 — 09:30. Сразу после перевода часов Nasdaq ещё несколько часов отдаёт старое, это ловит сверка в build."""
    h, m = map(int, hhmm.split(":"))
    y, mo, d = map(int, day.split("-"))
    return datetime(y, mo, d, h, m, tzinfo=timezone(datetime.now(ET).utcoffset()))


STAGE = {"Revised ": " (уточн.)", "Prelim ": " (предв.)", "Final ": " (оконч.)", "Flash ": " (предв.)"}


def translate(name):
    for en, ru, imp in RU:
        if name.startswith(en):
            return ru, imp
    for pre, tail in STAGE.items():  # «Revised UoM …», «Prelim …» — та же статистика, уточнённая или предварительная оценка
        if name.startswith(pre):
            ru, imp = translate(name[len(pre):])
            return (ru + tail if ru and tail not in ru else ru), imp
    return None, None


def _econ_rows(day):
    """Строки Nasdaq за настоящий день `day` (ГГГГ-ММ-ДД). 19.10 проверено: Nasdaq по запросу date=X отдаёт события дня X−1
    (по date=22.10, четверг, — заявки MBA и запасы нефти EIA, они всегда в среду; «Мичиган» по пятницам — по date=24.10, субботе).
    Из-за этого 15–16.10 одни и те же факты ушли дважды, а календарь ставил события на день позже."""
    nxt = (date.fromisoformat(day) + timedelta(days=1)).isoformat()
    rows = (_get(f"https://api.nasdaq.com/api/calendar/economicevents?date={nxt}").get("data") or {}).get("rows") or []
    mba = [r for r in rows if r.get("eventName", "").startswith("MBA Mortgage Applications")]
    if mba and date.fromisoformat(day).weekday() != 2:  # заявки MBA — по средам: если не среда, Nasdaq исправил сдвиг
        print(f"Календарь Nasdaq: заявки MBA выпали на {day} (не среда) — проверь сдвиг дат в _econ_rows", file=sys.stderr)
    return rows


def _calendar_rows(days, fetch, budget):
    """Даты по порядку, даже когда часть запросов не ответила. Не ждём зависший сокет при выходе."""
    start = time.monotonic()
    deadline = start + budget
    pending, done = queue.Queue(), queue.Queue()
    for day in days:
        pending.put(day)

    def worker():
        while time.monotonic() < deadline:
            try:
                day = pending.get_nowait()
            except queue.Empty:
                return
            try:
                rows = fetch(day)
            except Exception:
                rows = None
            done.put((day, rows))

    # 7 дней статистики + до 33 торговых дней × 20 с подряд не помещались вместе с ИИ в 20 минут.
    for _ in range(min(4, len(days))):
        threading.Thread(target=worker, daemon=True).start()
    ready = {}
    for _ in days:
        try:
            day, rows = done.get(timeout=max(0, deadline - time.monotonic()))
        except queue.Empty:
            break
        if rows is not None:
            ready[day] = rows
    print(f"Календарь Nasdaq: {fetch.__name__}, дней {len(ready)}/{len(days)}, {time.monotonic() - start:.1f} с", file=sys.stderr)
    return [(day, ready[day]) for day in days if day in ready]


def nasdaq_econ(days=7):
    out = []
    today = datetime.now(ET).date()
    dates = [(today + timedelta(days=i)).isoformat() for i in range(days)]
    for day, rows in _calendar_rows(dates, _econ_rows, 30):
        for r in rows:
            if r.get("country") != "United States":
                continue
            name = r.get("eventName", "")
            ru, imp = translate(name)
            m = re.match(r"(?:FOMC Member|Fed Chair|Fed Governor)\s+(\w+)", name)
            if ru and m:
                ru = f"{ru} ({m.group(1)})"
            t = (r.get("gmt") or "").strip()  # не GMT, см. _nasdaq
            if not ru or imp == "Low" or not t[:2].isdigit():  # мелкую статистику (Low) в календарь не берём, как и у ForexFactory
                continue
            clean = lambda v: "" if not v or "nbsp" in v else v.strip()
            out.append({"dt": _nasdaq(day, t[:5]), "title": ru, "impact": imp, "kind": "macro",
                        "forecast": clean(r.get("consensus")), "previous": clean(r.get("previous"))})
    return out


def eps_fmt(v):
    """Nasdaq пишет убыток в скобках: «($0.16)» → «−$0.16» (скобки читались как плюс, Coinbase 29.10)."""
    v = (v or "").strip()
    return "−" + v[1:-1].strip() if v.startswith("(") and v.endswith(")") else v


def _earnings_rows(day):
    data = _get(f"https://api.nasdaq.com/api/calendar/earnings?date={day.isoformat()}").get("data") or {}
    return data.get("rows") or []


def earnings(days=45):
    out = []
    today = datetime.now(ET).date()
    dates = [today + timedelta(days=i) for i in range(days)]
    for day, rows in _calendar_rows([d for d in dates if d.weekday() < 5], _earnings_rows, 60):
        for r in rows:
            sym = r.get("symbol")
            if sym in EARNINGS:
                when = {"time-pre-market": ("08:00", "до открытия"), "time-after-hours": ("16:05", "после закрытия")}.get(r.get("time"), ("09:30", ""))
                out.append({"dt": _et(day.isoformat(), when[0]), "title": f"Отчёт {EARNINGS[sym]} ({sym})",
                            "impact": "High" if sym in ("NVDA", "AAPL", "MSFT", "AMZN", "GOOGL", "META", "TSLA", "COIN", "MSTR") else "Medium",
                            "kind": "earnings", "forecast": eps_fmt(r.get("epsForecast")), "previous": "",
                            "note": when[1]})
    return out


def scheduled():
    out = []
    for d in FOMC:
        sep = d.endswith("*")
        d = d.rstrip("*")
        out.append({"dt": _et(d, "14:00"), "title": "Решение ФРС по ставке" + (" + прогнозы" if sep else ""), "impact": "High", "kind": "fed", "note": "по графику"})
        out.append({"dt": _et(d, "14:30"), "title": "Пресс-конференция главы ФРС", "impact": "High", "kind": "fed", "note": "по графику"})
    for d in CBR:
        y, mo, dd = map(int, d.split("-"))
        out.append({"dt": datetime(y, mo, dd, 13, 30, tzinfo=MSKZ), "title": "Решение Банка России по ключевой ставке", "impact": "High", "kind": "cbr", "note": "по графику"})
        out.append({"dt": datetime(y, mo, dd, 15, 0, tzinfo=MSKZ), "title": "Пресс-конференция главы Банка России", "impact": "High", "kind": "cbr", "note": "по графику"})
    for d, t, title, imp in SCHEDULE:
        out.append({"dt": _et(d, t), "title": title, "impact": imp, "kind": "macro", "note": "по графику"})
    for d in OPEC:
        y, mo, dd = map(int, d.split("-"))
        out.append({"dt": datetime(y, mo, dd, 9, 0, tzinfo=MSKZ), "title": "Встреча ОПЕК+", "impact": "High", "kind": "macro", "note": "весь день"})
    return out + ru_recurring() + crypto_recurring()


def opec_stale(today):
    """После последней встречи в OPEC следующей даты нет: её называет заявление ОПЕК, вписать вручную."""
    return OPEC[-1] < f"{today:%Y-%m-%d}"


def ru_recurring(days=60):
    """Регулярные события российского рынка (проверено 11.10.2026):
    - недельная инфляция Росстата — по средам вечером (19:00 МСК);
    - аукционы ОФЗ Минфина — по средам, сбор заявок 12:00–12:30 МСК (moex.com);
    - единый срок уплаты налогов — 28-е число месяца (НК РФ, ЕНП)."""
    out, today = [], datetime.now(MSKZ).date()
    for i in range(days):
        d = today + timedelta(days=i)
        if d.weekday() == 2:
            # Минфин 09.12.2026: программа выполнена, последние аукционы 16 и 23 декабря отменены.
            # https://max.ru/minfin/AaJbEc0TN1g (30 декабря в оставшемся графике также нет).
            if not date(2026, 12, 16) <= d <= date(2026, 12, 31):
                out.append({"dt": datetime(d.year, d.month, d.day, 12, 0, tzinfo=MSKZ), "title": "Аукционы ОФЗ Минфина", "impact": "Medium", "kind": "ru", "note": "по графику"})
            out.append({"dt": datetime(d.year, d.month, d.day, 19, 0, tzinfo=MSKZ), "title": "Недельная инфляция в России (Росстат)", "impact": "Medium", "kind": "ru", "note": "по графику"})
        if d.day == 28:
            out.append({"dt": datetime(d.year, d.month, d.day, 9, 0, tzinfo=MSKZ), "title": "Срок уплаты налогов — поддержка рубля", "impact": "Medium", "kind": "ru", "note": "весь день"})
    return out


LONDON = ZoneInfo("Europe/London")


def crypto_recurring(days=60):
    """Регулярные крипто-события (проверено 12.10.2026):
    - экспирация опционов и фьючерсов Deribit — последняя пятница месяца, 08:00 UTC (support.deribit.com); март/июнь/сентябрь/декабрь — квартальная;
    - экспирация фьючерсов на биткоин CME — последняя пятница месяца, 16:00 по Лондону; если это выходной в Великобритании
      и США (25 декабря) — предыдущий рабочий день (CME Rule 350)."""
    out, today = [], datetime.now(timezone.utc).date()
    end = today + timedelta(days=days)
    y, m = today.year, today.month
    while True:
        last = datetime(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1)
        fri = last - timedelta(days=(last.weekday() - 4) % 7)
        if fri.date() > end:
            break
        if fri.date() >= today - timedelta(days=2):
            q = m in (3, 6, 9, 12)
            out.append({"dt": datetime(fri.year, fri.month, fri.day, 8, 0, tzinfo=timezone.utc), "title": "Экспирация опционов на BTC и ETH (Deribit)" + (" — квартальная" if q else ""),
                        "impact": "High" if q else "Medium", "kind": "crypto", "note": "последняя пятница месяца"})
            cme = fri - timedelta(days=1) if (fri.month, fri.day) == (12, 25) else fri
            out.append({"dt": datetime(cme.year, cme.month, cme.day, 16, 0, tzinfo=LONDON), "title": "Экспирация фьючерсов на биткоин CME",
                        "impact": "Medium", "kind": "crypto", "note": "16:00 по Лондону"})
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def region(e):
    """Страна/тема события для флага в календаре: ru, us, oil, gold, crypto."""
    t = e.get("title", "")
    if e.get("kind") == "crypto":
        return "crypto"
    if e.get("kind") in ("cbr", "ru") or re.search(r"Росси|Росстат|Минфин|ОФЗ|рубл", t):
        return "ru"
    if re.search(r"нефт|ОПЕК|OPEC|EIA|буров", t, re.I):
        return "oil"
    if re.search(r"золот", t, re.I):
        return "gold"
    return "us"


def _norm(title):
    t = re.sub(r"\s*\(.*?\)", "", title).strip().lower()  # «Выступление главы ФРС (Warsh)» = «Выступление главы ФРС»
    for k in ("cpi", "ppi", "nfp", "ввп", "pce", "фрс по ставке", "банка россии по", "пресс-конференция главы банка", "пресс-конференция главы фрс"):
        if k in t:
            return k
    return t


DRIFT = []  # расхождения времени Nasdaq и ForexFactory в последней сборке


def nasdaq_drift(ff, nq):
    """Одно событие у двух источников в разное время: Nasdaq опять сдвинул поле gmt (01.11 так разошлись NFP 15:30 и 16:30)."""
    out, times = [], {(_norm(e["title"]), e["dt"].astimezone(ET).date()): e["dt"] for e in ff}
    for e in nq:
        t = times.get((_norm(e["title"]), e["dt"].astimezone(ET).date()))
        if t and "Выступление" not in e["title"] and abs((t - e["dt"]).total_seconds()) >= 1800:
            out.append(f'{e["title"]} {e["dt"].astimezone(ET):%d.%m}: Nasdaq {e["dt"].astimezone(ET):%H:%M} ET, ForexFactory {t.astimezone(ET):%H:%M} ET')
    return out


def build(ff_events, horizon_days=60, with_earnings=True):
    """ff_events — события ForexFactory этой недели (dt, title, impact, forecast, previous)."""
    global DRIFT
    now = datetime.now(timezone.utc)
    end = now + timedelta(days=horizon_days)
    merged, seen = [], set()

    def add(e, src):
        dt = e["dt"].astimezone(timezone.utc)
        if dt < now - timedelta(days=2) or dt > end:
            return
        key = (_norm(e["title"]), dt.date().isoformat())
        near = {(key[0], (dt.date() + timedelta(days=k)).isoformat()) for k in (-1, 0, 1)}
        if src in ("schedule", "nasdaq") and near & seen:
            return  # ForexFactory уже знает это событие (Nasdaq и график дают его со сдвигом на день)
        if key in seen:
            return
        seen.add(key)
        merged.append({**e, "dt": dt.isoformat(), "src": src})

    ff = []
    for e in ff_events:
        ru, imp = translate(e["title"])
        ev = {"dt": e["dt"], "title": ru or e["title"], "impact": "High" if imp == "High" else e.get("impact") or imp, "kind": "fed" if "ФРС" in (ru or "") else "macro",
              "forecast": e.get("forecast", ""), "previous": e.get("previous", "")}
        if e["title"] in ALL_DAY:
            ev.update(dt=e["dt"].astimezone(MSKZ).replace(hour=9, minute=0), note="весь день")
        else:
            ff.append(ev)
        add(ev, "ff")
    nq = nasdaq_econ()
    DRIFT = nasdaq_drift(ff, nq)
    for line in DRIFT:
        print("Календарь Nasdaq расходится:", line, file=sys.stderr)
    for e in nq:
        add(e, "nasdaq")
    if with_earnings:
        for e in earnings():
            add(e, "earnings")
    for e in scheduled():
        add(e, "schedule")
    merged.sort(key=lambda x: x["dt"])
    for e in merged:
        e["region"] = region(e)
    return merged


def _eps_num(v):
    v = (v or "").strip()
    return -float(v.strip("()$ ").replace(",", "")) if v.startswith("(") else float(v.strip("$ ").replace(",", ""))


def _quarter_end(s):
    """«Sep/2026» → 30.09.2026; не разобрали — None."""
    try:
        return (datetime.strptime("01/" + s, "%d/%b/%Y").date() + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    except (TypeError, ValueError):
        return None


EARN_HUGE = 300  # сюрприз больше — стоп и повторное чтение
EARN_RECHECK_H = 6
EARN_SAME_H = 24  # цифра равна прошлогодней: так бывает и честно, но проверяем ещё раз через сутки


def earn_gate(r, day, asof, now, memo):
    """Можно ли записать итог отчёта. None — можно; строка — почему ждём следующего чтения.
    01.11 (t-1793456056): все 12 отчётностей ушли с цифрой того же квартала 2025. Nasdaq в первые часы отдаёт в eps прошлогоднее значение
    при пустом surprise (Coinbase 1,44 — это Sep/2025; настоящая 0,28, surprise 275). Сами считать сюрприз нельзя: так неготовые данные и прошли."""
    m = memo.setdefault(f'{r["symbol"]}|{day}', {})
    eps, fc, sp = (r.get("eps") or "").strip(), (r.get("epsForecast") or "").strip(), (r.get("surprise") or "").replace("%", "").strip()
    if not eps:
        return "отчёта ещё нет"
    try:
        if asof and datetime.strptime(asof.strip(), "%a, %b %d, %Y").date().isoformat() != day:
            return f"Nasdaq отдал другой день: {asof}"
    except ValueError:
        return f"непонятная дата ответа: {asof}"
    et = now.astimezone(ET)
    if et.date().isoformat() == day and ((r.get("time") == "time-after-hours" and et.hour < 16) or (r.get("time") == "time-pre-market" and et.hour < 6)):
        return "время отчёта ещё не наступило"
    if not fc or fc.upper() == "N/A":
        return "нет прогноза"
    if not sp or sp.upper() == "N/A":
        return "пустой surprise: цифра ещё не настоящая"
    end, d = _quarter_end(r.get("fiscalQuarterEnding")), date.fromisoformat(day)
    if not end or not -3 <= (d - end).days <= 130 or (m.get("fiscal") and m["fiscal"] != r.get("fiscalQuarterEnding")):
        return f'квартал не тот: {r.get("fiscalQuarterEnding")}'
    try:
        a, f, s = _eps_num(eps), _eps_num(fc), float(sp)
    except ValueError:
        return f"цифры не читаются: {eps} / {fc} / {sp}"
    if f and abs((a - f) / abs(f) * 100 - s) > max(1.5, abs(s) * 0.03):
        return f"surprise {s} не сходится с EPS {eps} и прогнозом {fc}"
    if m.get("last") == eps:
        since = m.setdefault("same_at", now.isoformat())
        if now - datetime.fromisoformat(since) < timedelta(hours=EARN_SAME_H):
            return f"EPS равен прошлогоднему ({eps})"
    if abs(s) > EARN_HUGE:
        big = m.get("big") or {}
        if big.get("eps") != eps:
            m["big"] = {"eps": eps, "at": now.isoformat()}
            return f"сюрприз {s}%: читаю ещё раз через {EARN_RECHECK_H} ч"
        if now - datetime.fromisoformat(big["at"]) < timedelta(hours=EARN_RECHECK_H):
            return f"сюрприз {s}%: жду повторного чтения"
    return None


def released_earnings(now, memo):
    """Отчёты с настоящей цифрой. Смотрим 3 прошлых дня: пока цифра не готова, ждём (раньше окно в 8 ч закрывало день, и второго чтения не было)."""
    out = []
    et = now.astimezone(ET).date()
    for day in [et - timedelta(days=i) for i in range(3, -1, -1)]:
        if day.weekday() >= 5:
            continue
        d = day.isoformat()
        try:
            data = _get(f"https://api.nasdaq.com/api/calendar/earnings?date={d}").get("data") or {}
        except Exception as e:
            print("Отчёты Nasdaq: нет ответа за", d, str(e)[:100], file=sys.stderr)
            continue
        for r in data.get("rows") or []:
            sym = r.get("symbol")
            if sym not in EARNINGS:
                continue
            try:
                row = _earn_row(r, sym, d, data.get("asOf"), now, memo)
            except Exception as e:  # сомнение и сбой только задерживают итог: новости и выпуски идут дальше
                print("Отчёт", sym, d, "отложен, сбой проверки:", str(e)[:150], file=sys.stderr)
                continue
            if row:
                out.append(row)
    for k in [k for k in memo if k.split("|")[-1] < (et - timedelta(days=7)).isoformat()]:
        del memo[k]
    return out


def _earn_row(r, sym, d, asof, now, memo):
    """Строка Nasdaq → итог для записи или None, если цифру ещё ждём."""
    m = memo.setdefault(f"{sym}|{d}", {})
    if r.get("lastYearEPS"):  # до отчёта Nasdaq сам называет прошлогоднюю цифру и квартал: запоминаем для сверки
        m.update(last=r["lastYearEPS"].strip(), fiscal=r.get("fiscalQuarterEnding"))
    why = earn_gate(r, d, asof, now, memo)
    if why == "отчёта ещё нет":
        return None
    raw = f'{r.get("eps")}|{r.get("surprise")}|{r.get("epsForecast")}|{r.get("fiscalQuarterEnding")}|{asof}'
    if m.get("raw") != raw:  # журнал ответа Nasdaq: что именно он отдал при первом и следующих чтениях
        print(f"Nasdaq {sym} {d}: eps|surprise|прогноз|квартал|asOf = {raw}; прошлогодняя {m.get('last')}; {why or 'принято'}", file=sys.stderr)
        m["raw"] = raw
    if why:
        m.setdefault("wait_at", now.isoformat())
        m["why"] = why
        return None
    return {"key": f"{d}|earn|{sym}", "title": f"Отчёт {EARNINGS[sym]} ({sym})", "kind": "earnings",
            "dt": _et(d, "16:05").astimezone(timezone.utc).isoformat(), "eps": eps_fmt(r["eps"]), "forecast": eps_fmt(r["epsForecast"].strip()),
            "surprise": float(r["surprise"].replace("%", "")),
            "impact": "High" if sym in ("NVDA", "AAPL", "MSFT", "AMZN", "GOOGL", "META", "TSLA", "COIN", "MSTR") else "Medium"}


def released(now, hours=8, memo=None):
    """События, которые вышли за последние `hours` часов и уже имеют факт (Nasdaq); отчёты компаний — только прошедшие проверку earn_gate."""
    try:
        out = released_earnings(now, memo if memo is not None else {})
    except Exception as e:
        print("Отчёты: проверка не удалась, итоги подождут:", str(e)[:150], file=sys.stderr)
        out = []
    start = now - timedelta(hours=hours)
    days = sorted({start.astimezone(ET).date(), now.astimezone(ET).date()})
    for day in days:
        d = day.isoformat()
        try:
            rows = _econ_rows(d)
        except Exception:
            rows = []
        groups = {}
        for r in rows:
            if r.get("country") != "United States":
                continue
            ru, imp = translate(r.get("eventName", ""))
            t = (r.get("gmt") or "").strip()
            act = (r.get("actual") or "").replace("&nbsp;", "").strip()
            if imp not in ("High", "Medium") or not act or not t[:2].isdigit() or "Выступление" in (ru or ""):
                continue
            dt = _nasdaq(d, t[:5])
            if not (start <= dt.astimezone(timezone.utc) <= now):
                continue
            clean = lambda v: "" if not v or "nbsp" in v else v.strip()
            g = groups.setdefault((_norm(ru), t[:5]), {"title": ru, "dt": dt.astimezone(timezone.utc).isoformat(), "kind": "fed" if "ФРС" in ru else "macro", "impact": imp, "rows": []})
            g["rows"].append({"name": r["eventName"], "actual": act, "consensus": clean(r.get("consensus")), "previous": clean(r.get("previous"))})
        for (n, t), g in groups.items():
            out.append({**g, "key": f"{d}|{n}|{t}"})
    return out
