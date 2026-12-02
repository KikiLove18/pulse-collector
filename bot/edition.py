"""Выпуски для бота и канала: утро / вечер (4 главные новости) и срочные новости днём (до 2 в день).

Формат одного сообщения: карточка-картинка сверху (превью ссылки) + полный текст новостей, как в приложении.
"""
import base64
import json
import os
import re
import sys
import tempfile
import urllib.request
from datetime import datetime, timedelta, timezone

from PIL import Image

from bot import cards, factcheck, photos, prompts, sources

MSK = timezone(timedelta(hours=3))
THEMES = ", ".join(cards.THEMES)
# Юрист 15.10: каждое сообщение в чат — с пометкой кодом, не через ИИ (выпуски персональные, ст. 6.1 39-ФЗ)
NOT_ADVICE = "Не инвестрекомендация."


def not_advice(html):
    """Дописать пометку, если ИИ её пропустил."""
    return html if "рекомендаци" in html else html.rstrip() + f"\n\n<i>{NOT_ADVICE}</i>"
DAY_NEWS_PER_DAY = 12    # днём — всего за сутки (сервер присылает человеку его лимит: 4 или 10, по его рынкам)
DAY_NEWS_GAP_MIN = 40    # не чаще, чем раз в 40 минут
FEED_PER_RUN = 6         # в ленту приложения — до 6 заметных новостей за каждую проверку (каждые 30 минут)
FEED_SHARE = 2           # доля источника: сверх лимита до 2 записей за проверку от источников, которых сутки не было в Ленте
SHARE_AFTER_H = 24
FEED_CARDS = 3           # карточки-картинки к Ленте: до 3 за проверку, только imp ≥ 2 (Инженер 16.10: ≤ 5 мин на запуск, ~7 МБ/сутки)
FEED_TAG = {"us": "Рынок США", "crypto": "Криптовалюта", "commodities": "Сырьё", "ru": "Россия", "x": "Что говорят"}
FEED_THEME = {"us": "wallst", "crypto": "crypto", "commodities": "oil", "ru": "kremlin", "x": "whitehouse"}
URGENT_PER_DAY = 1
# 24.10: к «ЦБ сохранил ставку 14%» ИИ дал фон fed (здание ФРС) — новостям про Россию американские фоны и фото не ставим
US_THEMES = {"fed", "capitol", "whitehouse", "wallst"}
RU_RE = re.compile(r"\bЦБ\b|Банк[аеу]? России|Мосбирж|рубл|Минфин|Росси|\bРФ\b|ОФЗ|Набиуллин", re.I)
US_RE = re.compile(r"ФРС|США|Уорш|Трамп|S&P|Nasdaq|Dow", re.I)


def is_ru(block, title):
    return block == "ru" or (bool(RU_RE.search(title or "")) and not US_RE.search(title or ""))


def pick_theme(theme, block="", title="", default="wallst"):
    """Тема фона от ИИ с проверкой: неизвестная → default; Россия с фоном США → kremlin."""
    t = theme if theme in cards.THEMES else default
    return "kremlin" if t in US_THEMES and is_ru(block, title) else t
MONTHS = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября", "декабря"]
SENT_ICON = {"pos": "🟢", "neg": "🔴", "neu": "⚪️"}

PICK = """Ты — выпускающий редактор. Дан список новостей с номерами и котировки.
Пиши «криптовалюта» или «криптовалюты»; слово «крипта» не используй.
Выбери 4 самые важные для рынков (разные темы, если возможно) и придумай обложку-карточку для первой.
Верни СТРОГО JSON без ```:
{"pick": [номер, номер, номер, номер],
 "cover": {"title": "заголовок обложки до 70 знаков", "tag": "1–2 слова: ФРС / Криптовалюта / Нефть / Рынок США / Золото…",
   "theme": "один из: THEMES", "sent": "pos|neg|neu",
   "metrics": [{"value": "короткое число, напр. −$485 млн", "label": "2–3 слова"}],
   "photo": ["2–3 англ. слова: что конкретно изображить", "более общий запрос", "1–2 слова: самое общее"]}}
metrics — 2–3 штуки, ТОЛЬКО числа из входных данных.
photo — запросы для поиска фото на Wikimedia Commons: предмет или место из новости, без имён людей и брендов-логотипов.
Пример для новости про дата-центр: ["data center servers", "server room", "servers"]; про нефть в Ормузском проливе: ["oil tanker strait", "oil tanker", "tanker"]. theme: fed — ФРС/ставки; wallst — акции и индексы; oil, tanker — нефть и Ближний Восток;
gold — золото; capitol, whitehouse — политика США и Трамп; port — торговля и пошлины; dollar — доллар и инфляция; tech — ИИ и техкомпании; crypto — криптовалюта; kremlin — Россия: ЦБ РФ, Мосбиржа, рубль, Кремль.
""".replace("THEMES", THEMES)

NEWS_NOW = """Ты — выпускающий редактор сервиса новостей для трейдеров и инвесторов. Дан список свежих новостей (последние ~30–60 минут).
Пиши «криптовалюта» или «криптовалюты»; слово «крипта» не используй.
Подписчики получают днём до 4 отдельных сообщений — только по-настоящему важные новости, в момент их выхода.
Выбери ОДНУ новость, если она достойна отдельного сообщения прямо сейчас: заметно двигает или может двинуть цены —
ставки и заявления ЦБ/ФРС, вышедшие макроданные, крупные компании и их отчёты, нефть и ОПЕК+, крупные движения криптовалют,
решения регуляторов, санкции и геополитика с влиянием на рынки. Рутина, аналитика, прогнозы блогеров, мелкие компании, реклама — НЕ отправлять.
Если сомневаешься — send=false.
urgent=true — ТОЛЬКО исключительное (не чаще раза в несколько дней): решение Банка России или ФРС по ставке, неожиданное решение регулятора
с сильной реакцией рынка, обвал или взлёт индекса, BTC или нефти на 5%+, крупная военная эскалация, взлом биржи на $100 млн+.
Верни СТРОГО JSON без ```:
{"send": true|false, "urgent": true|false, "pick": номер, "title": "заголовок до 80 знаков",
 "text": "2–3 предложения по-русски с цифрами: что произошло и что это обычно значит для рынка; главное следствие оберни в <u></u>",
 "meaning": "что это значит: 1–2 предложения до 220 знаков — следствие для рынков и обычного инвестора, без советов «покупать/продавать»",
 "icon": "значок рынка: 🇺🇸 США, 🇷🇺 Россия, 🛢 нефть, 🥇 золото, ₿ криптовалюта или 1 эмодзи темы",
 "sent": "pos|neg|neu", "block": "us|crypto|commodities|ru|x", "tag": "1–2 слова", "theme": "один из: THEMES",
 "metrics": [{"value": "...", "label": "..."}], "photo": ["2–3 англ. слова: предмет или место из новости", "более общий запрос", "1–2 слова: самое общее"],
 "person": {"en": "главный человек новости — имя и фамилия по-английски, как в Википедии, напр. Jensen Huang", "ru": "как по-русски, напр. Дженсен Хуанг"} или null,
 "feed": [{"pick": номер, "title": "заголовок до 90 знаков", "text": "2–3 коротких предложения по-русски, 200–300 знаков: что произошло — с цифрами (сколько, на сколько %, по сравнению с чем); главное следствие для рынка — в <u></u>", "block": "us|crypto|commodities|ru|x", "sent": "pos|neg|neu", "icon": "1 эмодзи-флаг или тема",
           "theme": "фон карточки, один из: THEMES", "imp": 1|2|3, "also": [номера других новостей списка о том же событии],
           "metrics": [{"value": "до 16 знаков, единица сокращена, напр. +3%, $190 млрд, 42,6 млн барр.", "label": "2–3 слова: что это"}],
           "person": {"en": "...", "ru": "..."} или null}]}
photo — для поиска фото на Wikimedia Commons, без имён людей. theme для новостей о России (ЦБ РФ, рубль, Мосбиржа) — только kremlin, fed — только ФРС США. Никаких советов «покупай/продавай». Цифры только из входных данных.
feed — ВСЕГДА (даже при send=false): до 6 самых заметных новостей из списка для ленты приложения — разные темы, без рутины и рекламы, дубли склеивай.
Текст в feed — коротко и по делу: цифры и главный факт, без вводных слов, общих фраз и пересказа фона.
Только факты из входных данных, ничего не додумывай.
metrics (и в feed, и для чата) — 1–3 плашки на картинку: главные цифры новости, только числа из текста новости; нет цифр — 1–2 коротких ФАКТА
из новости (value: «Конгресс США», «отставка», «запрет экспорта»; label: «где», «что»). Пустой список — нельзя.
person — если новость о конкретном человеке (глава компании, ЦБ, министр, президент, инвестор) — он, иначе null; только люди, названные в новости. value — не длиннее 16 знаков, единицу сокращай («42,6 млн барр.»), полная единица — в label; длиннее не поместится, такую цифру не покажем.
Одно событие — ОДНА запись в feed. pick — самый надёжный источник: официальный (ЦБ, ФРС, Минфин, биржа, сама компания) >
крупные СМИ (Reuters, Bloomberg, CNBC, Интерфакс, ТАСС, РИА, РБК, Коммерсант, Ведомости) > Telegram-каналы > X. Остальные новости о том же — в also.
«УЖЕ В ЛЕНТЕ» ниже — то, что уже показано за сутки: такое событие не добавляй снова, кроме случая, когда появились НОВЫЕ факты
(решение принято, вышли цифры, реакция рынка) — тогда заголовок начни с того, что нового.
imp — сила влияния на рынок: 3 — двигает рынок целиком (ставки ЦБ/ФРС, макроданные, ОПЕК+, санкции, движение индекса/BTC/нефти 3%+);
2 — заметно для отрасли, крупной компании или актива; 1 — фон, контекст.
""".replace("THEMES", THEMES)


PICK, NEWS_NOW = PICK + prompts.RU_ONLY + prompts.SAME_FACTS, NEWS_NOW + prompts.RU_ONLY + prompts.SAME_FACTS
# 02.12: Лента выдала «Гендиректор Nvidia Тим Тейтер» (он главный юрист) — список должностей и сюда
_ROLES = "\n" + prompts.COMMON[prompts.COMMON.index("АКТУАЛЬНЫЕ ДОЛЖНОСТИ"):prompts.COMMON.index("Если в новостях должность")] + \
    "Должности переводи точно: General Counsel — главный юрист, CFO — финансовый директор, Chair — председатель совета; не превращай их в «гендиректора»."
PICK, NEWS_NOW = PICK + _ROLES, NEWS_NOW + _ROLES
SHARE_RULE = """
Пункты с меткой [ДОЛЯ] — источник сутки не попадал в ленту. Добавь их в feed СВЕРХ лимита в 6, отдельной записью со своим pick, важность imp — по правде (обычно 1), если это новость о рынках, экономике, компаниях или крипте. Реклама, поздравления, опросы, обучающие и личные посты, повтор уже показанного — пропусти. Метку в текст не пиши."""


_NUM = re.compile(r"(?<![\w./:#=-])([-−+]?)(\d+)\.(\d+)(?!\.\d|\d|/)(\s?(?:%|п\.\s?п|б\.\s?п|\$|₽|руб|млн|млрд|трлн|тыс|долл|барр|x\b|×))?")
_MINUS = re.compile(r"(^|[\s(«])-(?=\d)")


def ru_numbers(text):
    """«5.098%» → «5,098%», «-2.14%» → «−2,14%» (19.10: ИИ копировал котировки с точкой, а таблицы цен — с запятой).
    Даты «19.10» и «19.10.2026», ссылки и время не трогаем."""
    def num(m):
        sign, a, b, unit = m.group(1), m.group(2), m.group(3), m.group(4) or ""
        if not unit and len(b) == 2 and int(a) <= 31 and 1 <= int(b) <= 12 and not sign:
            return m.group(0)  # похоже на дату «19.10»
        return ("−" if sign in "-−" and sign else sign) + a + "," + b + unit
    return _MINUS.sub(lambda m: m.group(1) + "−", _NUM.sub(num, text))


def ru_numbers_deep(x, skip=("url", "link", "dt", "at", "ts", "key", "href")):
    """То же для ответа ИИ в JSON («Влияние», итоги событий) — кроме ссылок, дат и ключей."""
    if isinstance(x, str):
        return ru_numbers(x)
    if isinstance(x, list):
        return [ru_numbers_deep(i, skip) for i in x]
    if isinstance(x, dict):
        return {k: v if k in skip else ru_numbers_deep(v, skip) for k, v in x.items()}
    return x


def _fix_json(s):
    """Битый ответ ИИ (29.10 запуск 40887278689 — лишняя запятая, новости за полчаса пропали): убираем висячие запятые,
    экранируем кавычки и переносы внутри текста; что не спасти — отрезаем до последнего целого элемента верхних уровней
    (недописанную новость не публикуем) и закрываем скобки. Не вышло — ValueError."""
    out, stack, cuts, in_str, i = [], [], [], False, 0
    while i < len(s):
        c = s[i]
        if in_str:
            if c == "\\":
                out.append(s[i:i + 2])
                i += 2
                continue
            if c == '"':
                rest = s[i + 1:i + 40].lstrip()
                if rest and rest[0] not in ",:}]":  # кавычка внутри текста, а не конец строки
                    c = '\\"'
                else:
                    in_str = False
            elif c in "\n\r\t":
                c = "\\n"
            out.append(c)
        else:
            if c == '"':
                in_str = True
            elif c in "{[":
                stack.append(c)
            elif c in "}]":
                while out and (out[-1].isspace() or out[-1] == ","):
                    out.pop()
                if not stack:
                    break
                stack.pop()
            out.append(c)
            if c in ",}]" and len(stack) <= 2:
                cuts.append((len(out), list(stack)))
        i += 1
    close = {"{": "}", "[": "]"}
    tries = [(len(out), stack)] if not in_str else []
    for n, st in tries + cuts[::-1][:60]:
        try:
            return json.loads("".join(out[:n]).rstrip().rstrip(",") + "".join(close[x] for x in st[::-1]), strict=False)
        except ValueError:
            continue
    raise ValueError("ответ ИИ не удалось починить")


def _json(raw):
    raw = re.sub(r"^```(?:json)?|```$", "", raw.strip()).strip()
    start = raw.index("{")
    try:
        return json.loads(raw[start:raw.rindex("}") + 1])
    except ValueError as e:
        data = _fix_json(raw[start:])
        print(f"ИИ: битый JSON починен ({str(e)[:80]})", file=sys.stderr)
        return data


def _ask_json(ask_ai, system, user):
    """Ответ ИИ как JSON: не разобрался даже после починки — один повтор запроса."""
    try:
        return _json(ask_ai(system, user))
    except ValueError as e:
        print(f"ИИ: ответ не разобрать ({str(e)[:80]}) — повторяю запрос", file=sys.stderr)
        return _json(ask_ai(system, user))


def _post(path, payload):
    url, secret = os.environ.get("INGEST_URL"), os.environ.get("INGEST_SECRET")
    if not (url and secret):
        return None
    req = urllib.request.Request(url.replace("/api/ingest", path), data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json", "Authorization": f"Bearer {secret}",
                                          "User-Agent": "Mozilla/5.0 (market-digest-bot)"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


def upload_card(card, card_id, date_label):
    path = os.path.join(tempfile.gettempdir(), f"{card_id}.jpg")
    cards.render(card, path, date_label)
    b64 = base64.b64encode(open(path, "rb").read()).decode()
    res = _post("/api/card", {"id": card_id, "b64": b64})
    return (res or {}).get("url"), path


def feed_cards(out, now, dry):
    """Картинка к важным новостям Ленты — как в Телеграме (фон темы + заголовок + цифры), но 960×540: в D1 ~100 КБ вместо ~800.
    Включается переменной FEED_CARDS=on (чистку карточек старше 7 дней делает сервер при каждой новой)."""
    themes = [o.pop("_theme", None) for o in out]  # служебное поле — на сервер не уходит
    persons = [o.pop("_person", None) for o in out]
    # лицо — только если человек назван в самой новости (по фамилии), иначе ИИ мог «додумать» — тогда значок рынка
    persons = [p if isinstance(p, dict) and str(p.get("ru") or "").split()
               and str(p["ru"]).split()[-1][:5].lower() in (o["title"] + " " + o["text"]).lower() else None
               for p, o in zip(persons, out)]
    if os.environ.get("FEED_CARDS") != "on" and not dry:
        return
    top = sorted((i for i, o in enumerate(out) if o["imp"] >= 2), key=lambda i: -out[i]["imp"])[:FEED_CARDS]
    for n, j in enumerate(top):
        o, theme = out[j], themes[j]
        card = {"theme": pick_theme(theme, o["block"], o["title"], FEED_THEME.get(o["block"], "wallst")),
                "tag": FEED_TAG.get(o["block"], "Рынки"), "sent": o["sent"], "title": o["title"][:90], "metrics": o["metrics"],
                "person": persons[j], "imp": o["imp"], "source": o.get("source")}
        card_id = f"f{now:%Y%m%d%H%M}{n}"
        path = os.path.join(tempfile.gettempdir(), f"{card_id}.jpg")
        try:
            cards.render(card, path, date_label(now))
            Image.open(path).resize((960, 540), Image.LANCZOS).save(path, "JPEG", quality=82, optimize=True)
            if dry:
                print(f"Лента: карточка {path} ({os.path.getsize(path) // 1024} КБ)", file=sys.stderr)
                continue
            _post("/api/card", {"id": card_id, "b64": base64.b64encode(open(path, "rb").read()).decode()})
            o["card"] = card_id
        except Exception as e:
            print(f"Лента: карточка не сделана — {str(e)[:120]}", file=sys.stderr)


def night_cards(heads, prefix, now):
    """Карточки к новостям утра, у которых своей ещё нет (ночные новости чаще без картинки) — для карусели нового формата."""
    if os.environ.get("RICH_CARDS", "on") != "on":
        return heads
    out = []
    for n, h in enumerate(heads[:3]):
        h = dict(h)
        if not h.get("card") and h.get("title"):
            blk = h.get("block") or ("ru" if is_ru("", h["title"]) else "us")
            card = {"theme": pick_theme(None, blk, h["title"], FEED_THEME.get(blk, "wallst")), "tag": FEED_TAG.get(blk, "Рынки"),
                    "sent": h.get("sent") or "neu", "title": h["title"][:90], "metrics": (h.get("metrics") or [])[:3],
                    "imp": h.get("imp"), "source": h.get("source")}
            card_id = f"{prefix}{n}"
            path = os.path.join(tempfile.gettempdir(), f"{card_id}.jpg")
            try:
                cards.render(card, path, date_label(now))
                Image.open(path).resize((960, 540), Image.LANCZOS).save(path, "JPEG", quality=82, optimize=True)
                if _post("/api/card", {"id": card_id, "b64": base64.b64encode(open(path, "rb").read()).decode()}) is not None:
                    h["card"] = card_id
            except Exception as e:
                print(f"Утро: карточка новости не сделана — {str(e)[:120]}", file=sys.stderr)
        out.append(h)
    return out


def safe_cut(html, n=4000):
    """Обрезка без поломки разметки: без половины тега или &amp;, открытые теги закрываем."""
    if len(html) <= n:
        return html
    cut = re.sub(r"&[a-zA-Z#0-9]*$", "", re.sub(r"<[^<>]*$", "", html[:n]))
    opened = []
    for close, tag in re.findall(r"<(/?)([a-z-]+)[^<>]*>", cut):
        if not close:
            opened.append(tag)
        elif tag in opened:
            opened.reverse(); opened.remove(tag); opened.reverse()
    return cut + "".join(f"</{t}>" for t in reversed(opened))


def news_html(n):
    url = str(n.get("url") or "").strip().replace('"', "%22").replace("<", "%3C").replace(">", "%3E").replace(" ", "%20")
    src = f' — <a href="{url}">{sources.src_name(n["source"])}</a>' if re.match(r"https?://", url, re.I) else ""  # FE-05
    return (f'{n.get("icon") or ""} <b>{n["title"]}</b>\n'
            f'<blockquote>{SENT_ICON.get(n.get("sent"), "⚪️")} {n.get("text", "")}{src}</blockquote>')


def date_label(now):
    l = now.astimezone(MSK)
    return f"{l.day} {MONTHS[l.month - 1][:3].upper()} · {l:%H:%M} МСК"


FOCUS_RU = """
ФОКУС ВЫПУСКА: читатель следит за РОССИЙСКИМ рынком (Мосбиржа, ЦБ и ставка, рубль, ОФЗ, ипотека, нефть и металлы для России).
Выбирай в первую очередь новости [ru]; сырьё [commodities] — только если оно важно для России. Тема обложки — kremlin, если новость про Россию."""


NUM = ["1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣"]


def morning_html(news, pick, qlines, today):
    """Утро — не повтор вчерашнего вечера: 3 заголовка ночи (без ссылок и пересказа), как изменились цены, что ждём днём."""
    night = "\n".join(f'{NUM[i]} {news[k].get("icon") or ""} <b>{news[k]["title"]}</b>' for i, k in enumerate(pick[:3]))
    out = "🌙 <b>Что было ночью</b>\n" + night
    if qlines:
        out += "\n\n📊 <b>Как это сказалось на ценах</b>\n<blockquote>" + "\n".join(qlines) + "</blockquote>"
    out += "\n\n📅 <b>Что ждём сегодня</b>\n" + ("\n".join("➣ " + t for t in today[:5]) if today else "➣ Крупных событий в календаре нет — рынок будет смотреть на новости")
    return out


def _rx(t):
    """Текст для rich-сообщения: оставляем только b/i/u, остальное экранируем."""
    import html as _h
    t = _h.unescape(re.sub(r"<(?!/?(?:b|i|u)>)[^>]*>", "", str(t or "")))
    t = t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return re.sub(r"&lt;(/?(?:b|i|u))&gt;", r"<\1>", t)


def _price_rows(qlines):
    rows = []
    for ln in qlines or []:
        parts = [p.strip() for p in re.split(r"\s{2,}", ln) if p.strip()]
        if len(parts) < 3:
            continue
        name, val, chg = _rx(re.sub("<[^>]+>", "", parts[0])), _rx(re.sub("<[^>]+>", "", parts[1])), _rx(parts[2])
        day = f" <sup>{_rx(re.sub('<[^>]+>', '', parts[3]))}</sup>" if len(parts) > 3 else ""
        rows.append(f'<tr><td>{name}{day}</td><td align="right"><b>{val}</b></td><td align="right">{chg}</td></tr>')
    return rows


def morning_rich(heads, qlines, today, cover_id, n_total=0):
    """Утро в формате rich-сообщения Telegram (Bot API 10.3): карусель картинок, раскрывающиеся новости, таблица цен,
    что ждём, подвал. heads: [{title, icon, text?, url?, source?, sent?, card?}]. {HEAD} заменяет сервер (время человека).
    Картинки — tg://photo?id=<id карточки>, сервер подставляет адрес /card/<id>.jpg."""
    ids = [cover_id] + [h["card"] for h in heads if re.fullmatch(r"[A-Za-z0-9_]{3,40}", str(h.get("card") or ""))]
    ids = list(dict.fromkeys(ids))[:6]
    out = ("<tg-slideshow>" + "".join(f'<img src="tg://photo?id={i}"/>' for i in ids) + "</tg-slideshow>") if len(ids) > 1 else f'<img src="tg://photo?id={cover_id}"/>'
    out += "<h3>{HEAD}</h3><h4>🌙 Что было ночью</h4>"
    for i, h in enumerate(heads[:3]):
        title = f'{NUM[i]} {_rx(h.get("icon"))} <b>{_rx(h["title"])}</b>'
        body = _rx(h.get("text"))
        url = str(h.get("url") or "")
        src = f' — <a href="{_rx(url)}">{_rx(sources.src_name(h.get("source") or "") or "источник")}</a>' if re.match(r"https?://\S+$", url) else ""
        if body:
            out += f'<details><summary>{title}</summary><p>{body}{src}</p></details>'
        else:
            out += f"<p>{title}{src}</p>"
    if any(h.get("text") for h in heads[:3]):
        out += "<p><i>Нажмите на новость — она раскроется</i></p>"
    rows = _price_rows(qlines)
    if rows:
        out += ('<h4>📊 Как это сказалось на ценах</h4><table bordered striped compact><tr><th>Актив</th>'
                '<th align="right">Цена</th><th align="right">Изм.</th></tr>' + "".join(rows) + "</table>")
    out += "<h4>📅 Что ждём сегодня</h4>"
    out += ("<ul>" + "".join(f"<li>{_rx(t)}</li>" for t in today[:5]) + "</ul>") if today else "<p>Крупных событий в календаре нет — рынок будет смотреть на новости</p>"
    more = f"Ещё {n_total - 3} новостей, влияние на цены и календарь — в приложении. " if n_total > 3 else "Подробности и календарь — в приложении. "
    return out + f"<footer>{more}{NOT_ADVICE}</footer>"


WEEKDAYS = ["Понедельник", "Вторник", "Среда", "Четверг", "Пятница", "Суббота", "Воскресенье"]
PRICE_ICON = {"S&P 500": "🇺🇸", "Nasdaq": "🇺🇸", "Dow Jones": "🇺🇸", "BTC": "₿", "Brent": "🛢", "Золото": "🥇", "Индекс МосБиржи": "🇷🇺",
              "Доллар (курс ЦБ)": "💵", "Гособлигации (RGBI)": "🇷🇺", "Сбербанк": "🏦", "Газпром": "🔵"}


PRICE_UNIT = {"Brent": "$", "Золото": "$", "BTC": "$", "Доллар (курс ЦБ)": "₽", "Сбербанк": "₽", "Газпром": "₽"}


CHIP_NAME = {"Индекс МосБиржи": "IMOEX", "Доллар (курс ЦБ)": "Доллар", "Гособлигации (RGBI)": "RGBI", "BTC": "Биткоин"}


def day_chips(qlines):
    """Три самых сильных движения дня для обложки вечера: (имя, «4,5», рост?). Только изменения в %."""
    out = []
    for ln in qlines or []:
        parts = [re.sub("<[^>]+>", "", x).strip() for x in re.split(r"\s{2,}", ln) if x.strip()]
        if len(parts) < 3:
            continue
        m = re.match(r"([▲▼])\s*[+−-]?([\d\s]+,?\d*)%", parts[2])
        if not m:
            continue
        v = float(m.group(2).replace(" ", "").replace(",", "."))
        out.append((abs(v), CHIP_NAME.get(parts[0], parts[0]), f"{v:.1f}".replace(".", ","), m.group(1) == "▲"))
    out.sort(key=lambda t: -t[0])
    return [t[1:] for t in out[:3]]


def day_cover(kind, local, head, ru="", chips=()):
    """Обложка-фото утра или вечера (утверждена владельцем 02.12): фото дня + «Доброе утро» / итог дня. Возвращает id карточки или None."""
    card_id = f"d{kind}{local:%Y%m%d%H%M}{ru}"
    path = os.path.join(tempfile.gettempdir(), f"{card_id}.jpg")
    try:
        if kind == "m":
            cards.render_daycover("m", path, local.timetuple().tm_yday, f"{WEEKDAYS[local.weekday()]}, {local.day} {MONTHS[local.month - 1]}", head, "Доброе утро")
        else:
            cards.render_daycover("e", path, local.timetuple().tm_yday, f"{WEEKDAYS[local.weekday()]} · {local.day} {MONTHS[local.month - 1]}", head, "Итоги дня", chips)
        if _post("/api/card", {"id": card_id, "b64": base64.b64encode(open(path, "rb").read()).decode()}) is not None:
            return card_id
    except Exception as e:
        print(f"Обложка дня не сделана — {str(e)[:120]}", file=sys.stderr)
    return None


def _today6(today):
    """«Что ждать сегодня» по образцу владельца: ➣ <b>12:00</b> — событие (без прогноза)."""
    out = []
    for t in today[:5]:
        plain = re.sub("<[^>]+>", "", str(t))
        m = re.match(r"(\d{1,2}:\d{2})(?: МСК)?\s+(.*)$", plain)
        if not m:
            out.append("➣ " + _rx(plain))
            continue
        what = re.sub(r"\s+—\s+прогноз.*$", "", m.group(2)).strip()
        out.append(f"➣ <b>{m.group(1)}</b> — {_rx(what)}")
    return out


def _sentence(t, n=200):
    t = re.sub(r"\s+", " ", re.sub("<[^>]+>", "", str(t or ""))).strip()
    return t if len(t) <= n else t[:n].rsplit(" ", 1)[0].rstrip(",;:") + "…"


def morning_rich6(heads, fact, today, cover_id, msk=True):
    """Утро в rich-формате по образцу bot-v6 (утверждён 02.12): фото дня, ночью 1-2-3 со значком рынка и пояснением,
    факт дня между чертами, «что ждать сегодня» стрелками. {HEAD} — заголовок по дате человека, кнопки ставит сервер."""
    out = (f'<img src="tg://photo?id={cover_id}"/>' if cover_id else "") + "<h3>{HEAD}</h3><p>Коротко: что было ночью и что ждём днём.</p>"
    out += "<h4>🌙 Что было ночью</h4><ol>"
    for h in heads[:3]:
        title = _rx(_sentence(h.get("title"), 120)).rstrip(".") + "."
        note = _rx(_sentence(h.get("note"), 200))
        out += f'<li>{_rx(h.get("icon") or "")} <b>{title}</b>{" " + note if note else ""}</li>'
    out += "</ol><hr/>"
    if fact:
        out += f"<aside>{_rx(_sentence(fact, 220))}<cite>💡 Факт дня</cite></aside><hr/>"
    t6 = _today6(today)
    out += "<h4>☀️ Что ждать сегодня</h4>" + ("<p>" + "<br/>".join(t6) + "</p>" if t6 else "<p>Крупных событий в календаре нет — рынок будет смотреть на новости.</p>")
    return out + ("<footer>Время московское</footer>" if msk else "<footer>Время — по вашему поясу</footer>")


def evening_rich(news, pick, short, intro, conclusion, qlines, cover_id, day):
    """Вечер в rich-формате по образцу bot-v5 (утверждён 02.12): фото с итогом дня, вступление, раскрывающиеся новости,
    таблица цен за день, вывод дня. {EVE:дата} — заголовок по времени человека, кнопки ставит сервер."""
    out = (f'<img src="tg://photo?id={cover_id}"/>' if cover_id else "") + f"<h3>{{EVE:{day}}}</h3>"
    if intro:
        out += f"<p>{_rx(_sentence(intro, 400))}</p>"
    out += "<h4>Что интересного было</h4>"
    for j, i in enumerate(pick):
        n = news[i]
        head = _sentence((short[j] if j < len(short) and short[j] else n["title"]), 90)
        out += f'<details><summary>{_rx(n.get("icon") or "")} {_rx(head)}</summary><p>{_rx(n.get("text", ""))}</p></details>'
    rows = []
    for ln in qlines or []:
        parts = [x.strip() for x in re.split(r"\s{2,}", ln) if x.strip()]
        if len(parts) < 3:
            continue
        name = re.sub("<[^>]+>", "", parts[0])
        val = re.sub("<[^>]+>", "", parts[1])
        chg = re.sub(r"([▲▼]) [+−]", r"\1 ", re.sub("<[^>]+>", "", parts[2]))
        ic = PRICE_ICON.get(name, "")
        u = PRICE_UNIT.get(name, "")
        val = f"${val}" if u == "$" else (f"{val} ₽" if u == "₽" else val)
        name = {"Brent": "Нефть Brent", "BTC": "Биткоин"}.get(name, name)
        rows.append(f"<tr><td>{_rx((ic + ' ' if ic else '') + name)}</td><td>{_rx(val)}</td><td>{_rx(chg)}</td></tr>")
    if rows:
        out += "<h4>Цены за день</h4><table bordered striped compact><tr><th>Что</th><th>Цена</th><th>За день</th></tr>" + "".join(rows) + "</table>"
    if conclusion:
        out += f"<aside>{_rx(_sentence(conclusion, 300))}<cite>Вывод дня</cite></aside>"
    return out


PICK_MORNING = """
Это УТРЕННИЙ выпуск. Добавь в тот же JSON:
 "notes": ["к каждой выбранной новости по порядку — 1 короткое предложение до 140 знаков: суть или почему важно рынку, не повторяя заголовок"],
 "fact": "факт дня: 1 предложение до 150 знаков с цифрой из входных данных, начни с 1 эмодзи (📉, 📈, 🛢, 💵…); нет яркой цифры — пустая строка",
 "day": "главное сегодня в 3–5 словах для обложки, напр. «занятость в США и запасы нефти»"
"""
PICK_EVENING = """
Это ВЕЧЕРНИЙ выпуск «итоги дня». Добавь в тот же JSON:
 "headline": "итог дня для обложки, 3–6 слов, напр. «Нефть взлетела, рынок РФ просел»",
 "intro": "2 предложения: чем запомнился день, с главными цифрами",
 "short": ["к каждой выбранной новости по порядку — короткий заголовок до 50 знаков"],
 "conclusion": "вывод дня: 1–2 предложения, что это значит для рынка, без советов «покупать/продавать»"
Цифры — только из входных данных.
"""


MORNING = """Ты — выпускающий редактор утреннего обзора рынков. Дан список новостей за ночь (последние ~12 часов) с номерами.
Пиши «криптовалюта» или «криптовалюты»; слово «крипта» не используй.
Выбери по 3 самые важные для рынков новости (разные темы) — для общего обзора ("all") и для читателей российского рынка ("ru": Россия, ЦБ, рубль, Мосбиржа, сырьё для России).
Заголовок — по-русски, коротко и по сути, до 90 знаков, без кликбейта. icon — значок рынка: 🇺🇸 США, 🇷🇺 Россия, 🛢 нефть, 🥇 золото, ₿ криптовалюта, 🇨🇳 Китай, 🇪🇺 Европа или 1 эмодзи темы.
note — не повторяй заголовок, без советов «покупать/продавать».
Только то, что двигает цены или экономику: ставки и решения ЦБ, макроданные, санкции и геополитика с влиянием на рынки, нефть и сырьё,
крупные компании (отчёты, дивиденды, сделки). НЕ брать: PR и статистику компаний без влияния на цены (пример 19.10 — «МегаФон: DDoS-атак
меньше на 65%»), транспорт и аэропорты, политику без связи с экономикой, культуру, спорт. Если важного мало — бери меньше, а не слабое.
Верни СТРОГО JSON без ```:
{"all": [{"pick": номер, "title": "...", "icon": "🇺🇸", "note": "1 короткое предложение до 140 знаков: суть или почему это важно рынку"}], "ru": [{"pick": номер, "title": "...", "icon": "🇷🇺", "note": "..."}],
 "fact": "факт дня: 1 предложение до 150 знаков с цифрой из новостей, начни с 1 эмодзи (📉, 📈, 🛢, 💵…); нет яркой цифры — пустая строка",
 "day": "главное сегодня в 3–5 словах для обложки, напр. «занятость в США и запасы нефти»",
 "cover": {"title": "заголовок обложки до 70 знаков по первой новости all", "tag": "1–2 слова", "theme": "один из: THEMES", "sent": "pos|neg|neu",
   "metrics": [{"value": "число из новостей", "label": "2–3 слова"}], "photo": ["2–3 англ. слова", "общий запрос", "1–2 слова"]}}
Цифры — только из входных данных.
""".replace("THEMES", THEMES)
MORNING += prompts.RU_ONLY


def build_morning(ask_ai, items, now, tzmin, qlines, qlines_ru, today, today_ru, publish_channel):
    """Утренний обзор для пояса tzmin: 3 заголовка ночи + цены + что ждём сегодня. Возвращает блоки для сервера."""
    if not items:
        return []
    lst = "\n".join(f'{i}. {it["source"]} | {it["title"]} — {it["desc"][:200]}' for i, it in enumerate(items[:120]))
    try:
        data = _ask_json(ask_ai, MORNING, lst)
    except Exception as e:
        print("Утро: разбор не удался:", e, file=sys.stderr)
        return []
    local = now.astimezone(timezone(timedelta(minutes=tzmin)))
    c = data.get("cover") or {}
    c["metrics"] = factcheck.check_news("", "", c.get("metrics"), lst, "утро")[2]
    for key in ("all", "ru"):  # заголовок с цифрой, которой нет во входных данных, не выходит
        data[key] = [h for h in (data.get(key) or []) if not factcheck.missing(h.get("title", ""), lst, "утро")]
    if factcheck.missing(c.get("title", ""), lst, "утро, обложка"):
        c["title"] = ""
    cover = {"title": c.get("title") or ((data.get("all") or [{}])[0].get("title", "")), "tag": c.get("tag", ""), "sent": c.get("sent", "neu"),
             "theme": pick_theme(c.get("theme"), "", c.get("title", "")), "metrics": (c.get("metrics") or [])[:3],
             "photo": photos.find(c.get("photo") or [], ru=is_ru("", c.get("title", "")))}
    if not cover["title"]:
        return []
    card_id = f"mo{local:%Y%m%d}{tzmin}"
    url, _ = upload_card(cover, card_id, f"{local.day} {MONTHS[local.month - 1][:3].upper()} · УТРО")
    fact = "" if factcheck.missing(data.get("fact", ""), lst, "утро, факт дня") else str(data.get("fact") or "")
    day = str(data.get("day") or "").strip().rstrip(".")
    cover6 = day_cover("m", local, ("Сегодня: " + day) if day else "Что было ночью и что ждём днём")
    out = []
    for key, ql, td, tag in (("all", qlines, today, ""), ("ru", qlines_ru, today_ru, " · 🇷🇺 Россия")):
        heads = [{"title": h.get("title", ""), "icon": h.get("icon", "")} for h in (data.get(key) or []) if h.get("title")][:3]
        if not heads:
            continue
        head = f"<b>☀️ Доброе утро! Что было ночью и что ждём днём{tag} · {local.day} {MONTHS[local.month - 1]}</b>"
        html = head + "\n\n" + morning_html(heads, [0, 1, 2][:len(heads)], ql, td) + f"\n\n<i>Подробности, влияние на цены и календарь — в приложении 👇 {NOT_ADVICE}</i>"
        rh = [{"title": h.get("title", ""), "icon": h.get("icon", ""),
               "note": "" if factcheck.missing(h.get("note", ""), lst, "утро, пояснение") else h.get("note", "")}
              for h in (data.get(key) or [])[:3] if h.get("title")]
        rich = morning_rich6(rh, fact, td, cover6, msk=tzmin == 180)
        out.append({"block": f"morning_{tzmin}" + ("_ru" if key == "ru" else ""), "html": [card_id, safe_cut(html), "#today", rich]})
        if key == "all":
            publish_channel(html, url)
    print(f"Утро UTC{tzmin / 60:+g}: собрано {len(out)} вариантов", file=sys.stderr)
    return out


def build_edition(ask_ai, news, quotes_text, now, total_news, focus="", qlines=None, today=None):
    """Утренний (до 14:00 МСК) или вечерний выпуск. Возвращает (card_id, html) или None.
    Утро: «что было ночью» (заголовки) + «цены к утру» (qlines) + «что ждём сегодня» (today). Вечер: 4 главные новости целиком.
    focus="ru" — выпуск для тех, кто выбрал российский рынок без США: только новости России (+ сырьё)."""
    if focus == "ru":
        ru = [n for n in news if n["block"] == "ru"]
        if len(ru) < 3:
            return None  # российских новостей мало — такие читатели получат общий выпуск
        news = ru + [n for n in news if n["block"] == "commodities"]
    if not news:
        return None
    lst = "\n".join(f'{i}. [{n["block"]}/{n.get("sent")}] {n["title"]} — {re.sub("<[^>]+>", "", n.get("text", ""))[:220]}'
                    for i, n in enumerate(news))
    data = {}
    try:
        n_pick = 3 if now.astimezone(MSK).hour < 14 else 4
        data = _ask_json(ask_ai, PICK.replace("Выбери 4", f"Выбери {n_pick}") + (PICK_MORNING if n_pick == 3 else PICK_EVENING) + (FOCUS_RU if focus == "ru" else ""),
                         "КОТИРОВКИ:\n" + quotes_text + "\n\nНОВОСТИ:\n" + lst)
        pick = [int(i) for i in data.get("pick", []) if 0 <= int(i) < len(news)][:n_pick]
        cover = data.get("cover") or {}
    except Exception as e:
        print("Выпуск: выбор новостей не удался:", e, file=sys.stderr)
        pick, cover = list(range(min(4, len(news)))), {}
    if not pick:
        return None
    first = news[pick[0]]
    cover["metrics"] = factcheck.check_news("", "", cover.get("metrics"), lst + " " + quotes_text, "выпуск")[2]
    if factcheck.missing(cover.get("title", ""), lst + " " + quotes_text, "выпуск, обложка"):
        cover["title"] = ""
    cover = {"title": cover.get("title") or first["title"], "tag": cover.get("tag", ""), "sent": cover.get("sent") or first.get("sent", "neu"),
             "theme": pick_theme(cover.get("theme"), "ru" if focus == "ru" else "", cover.get("title") or first["title"]),
             "metrics": (cover.get("metrics") or [])[:3],
             "photo": photos.find(cover.get("photo") or [], ru=is_ru("ru" if focus == "ru" else "", cover.get("title") or first["title"]))}
    local = now.astimezone(MSK)
    morning = local.hour < 14
    card_id = f"ed{local:%Y%m%d%H%M}" + ("ru" if focus == "ru" else "")
    url, _ = upload_card(cover, card_id, date_label(now))
    tag = " · 🇷🇺 Россия" if focus == "ru" else ""
    # сервер пересобирает заголовок по времени каждого человека
    head = (f"<b>☀️ Доброе утро! Что было ночью и что ждём днём{tag} · {local.day} {MONTHS[local.month - 1]}</b>" if morning
            else f"<b>🌙 Добрый вечер! Итоги дня{tag} · {local.day} {MONTHS[local.month - 1]}</b>")
    if morning:
        html = head + "\n\n" + morning_html(news, pick, qlines or [], today or []) + f"\n\n<i>Подробности, влияние на цены и календарь — в приложении 👇 {NOT_ADVICE}</i>"
        src = lst + " " + quotes_text
        notes = data.get("notes") or []
        heads = [{"title": news[i]["title"], "icon": news[i].get("icon") or "",
                  "note": notes[j] if j < len(notes) and not factcheck.missing(notes[j], src, "утро, пояснение") else ""} for j, i in enumerate(pick)]
        fact = "" if factcheck.missing(data.get("fact", ""), src, "утро, факт дня") else str(data.get("fact") or "")
        day = str(data.get("day") or "").strip().rstrip(".")
        cid = day_cover("m", local, ("Сегодня: " + day) if day else "Что было ночью и что ждём днём", "ru" if focus == "ru" else "")
        return card_id, safe_cut(html), url, morning_rich6(heads, fact, today or [], cid)
    body = "\n\n".join(news_html(news[i]) for i in pick)
    rest = max(0, total_news - len(pick))
    tail = (f"\n\n<i>Ещё {rest} новостей, влияние на цены и календарь — в приложении 👇 {NOT_ADVICE}</i>" if rest
            else f"\n\n<i>{NOT_ADVICE}</i>")
    html = head + "\n\n" + body + tail
    if len(html) > 4000:  # лимит Telegram — укорачиваем тексты
        body = "\n\n".join(news_html({**news[i], "text": re.sub("<[^>]+>", "", news[i].get("text", ""))[:300] + "…"}) for i in pick)
        html = head + "\n\n" + body + tail
    src = lst + " " + quotes_text
    ok = lambda k, who: "" if factcheck.missing(data.get(k, ""), src, who) else str(data.get(k) or "")
    headline = ok("headline", "вечер, обложка") or cover["title"]
    cid = day_cover("e", local, headline, "ru" if focus == "ru" else "", day_chips(qlines))
    short = [str(x) if not factcheck.missing(str(x), src, "вечер, заголовок") else "" for x in (data.get("short") or [])]
    rich = evening_rich(news, pick, short, ok("intro", "вечер, вступление"), ok("conclusion", "вечер, вывод"), qlines or [], cid, f"{local:%Y-%m-%d}")
    return card_id, html, url, rich


MAJOR_MEDIA = ("reuters", "bloomberg", "cnbc", "wsj", "financial times", "интерфакс", "тасс", "риа", "рбк", "коммерсант",
               "ведомости", "банк россии", "фрс", "минфин", "мосбиржа", "московская биржа", "marketwatch", "coindesk", "the block")


def source_rank(it):
    """Чем меньше, тем надёжнее: крупные СМИ и официальные > прочие сайты > Telegram-каналы > X."""
    src = it["source"]
    if src.startswith("X @"):
        return 3
    if src.startswith("TG @"):
        return 2
    return 0 if any(m in src.lower() for m in MAJOR_MEDIA) else 1


def _words(title):
    return set(re.findall(r"\d+(?:[.,]\d+)?|[^\W\d]{4,}", title.lower()))  # числа отличают обновление от повтора


def seen_before(title, recent):
    """Тот же сюжет уже в ленте за сутки: совпадает 70%+ значимых слов и чисел заголовка (ИИ это пропускает)."""
    w = _words(title)
    return bool(w) and any(len(w & _words(r)) / len(w | _words(r)) >= 0.7 for r in recent)


# Склейка перефраз одного сюжета за сутки (t-1793662296): seen_before (70% слов) пропускает «Urals превысила $100» ×2, «вклады 13,09%» ×2.
# Консервативно — лучше пропустить повтор, чем потерять новость: не склеиваем, если у заголовков разные числа, разные имена
# (компании, страны, люди) или противоположное действие (приостановила/возобновила, обвинила/отвергла, выросла/упала).
# Склеиваем: общее ключевое число (дробь, %, $) + 3 общих слова (75%+ слов длинного), или 4+ общих слова и это 60%+ слов длинного заголовка.
# Прогон на meta.news 01–03.11 (460 новостей): 59 пар, все — один сюжет (pulse-collector, ветка coll-crypto-dedup).
STORY_STOP = set("года году годом после может могут будет будут более менее также этом этой такой которые который которая всех свой своих "
                 "против через между перед около почти рамках время сегодня вчера завтра неделе неделю месяц месяце месяцев фоне заявил "
                 "заявила заявили сообщил сообщила россия россии рублей рубля млрд млн трлн тыс долларов доллара процента процентов "
                 "миллиардов миллионов".split())
STORY_SHORT = {"пдс", "ндс", "цб", "фрс", "опек", "офз", "кндр", "сша", "спг", "ввп", "нпз", "иис"}
STORY_NAME_SKIP = {"рсбу", "мсфо"}
# Общие слова в начале заголовка — не имя (по 5 буквам)
STORY_FIRST_SKIP = {w[:5] for w in ("акции акция нефть индекс курс цены цена ставка средняя максимальная минимальная прогноз урожай "
                                    "инфляция выручка прибыль рынок экспорт импорт добыча спрос доходность котировки торги биржа "
                                    "золото серебро газ пшеница доллар рубль евро юань биткоин эфириум крипта криптовалюта облигации "
                                    "кредит кредиты вклады ипотека бюджет дефицит профицит производство продажи объем запасы поставки "
                                    "компания банк банки власти правительство центробанк регулятор суд глава президент "
                                    "премьер аналитики инвесторы трейдеры эксперты новые новый новая крупнейший крупнейшая").split()}
STORY_OPP = [({"приос", "остан", "запре", "закры", "ввел", "ввела", "ввели", "введе", "вводи"}, {"возоб", "разре", "откры", "сняла", "снял", "отмен"}),
             ({"обвин"}, {"отвер", "опров"}),
             ({"повыс", "подня", "вырос", "рост", "увели", "подор"}, {"пониз", "сниз", "упала", "упал", "сокра", "подеш", "рухну", "паден"}),
             ({"одобр", "подде"}, {"откло", "отказ"})]


def _story_nums(title):
    """Ключевые числа (дробь, %, $) и прочие; годы не считаем — «прогноз на 2027 год» и «до $105» это один сюжет."""
    t = re.sub(r"(?<=\d)[ \u00a0](?=\d{3}\b)", "", title)
    strong, weak = set(), set()
    for m in re.finditer(r"(\$\s?)?(\d+(?:[.,]\d+)?)\s*(%|процент)?", t):
        n = m.group(2).replace(".", ",")
        if m.group(1) or m.group(3) or "," in n:
            strong.add(n)
        elif not re.fullmatch(r"(?:19|20)\d\d", n):
            weak.add(n)
    return strong, weak


def _story_stems(title):
    return {w[:5] for w in re.findall(r"[^\W\d_]{3,}", title.lower().replace("ё", "е"))
            if (len(w) >= 4 or w in STORY_SHORT) and w not in STORY_STOP}


STORY_END = re.compile(r"(?:ами|ями|ов|ев|ом|ем|ой|ей|ам|ям|ах|ях|а|я|у|ю|е|ы|и|о)$")


def _story_names(title):
    """Имена: слова с заглавной (компании, страны, люди); первое слово тоже, кроме общих («Акции», «Нефть», «Индекс») — QA 03.11.
    Имя — целое слово без окончания («Сбербанка» = «Сбербанк»), «Газпром нефть» — одно имя, не «Газпром»."""
    out = set()
    title = re.sub(r"(?i)газпром[ау]?\s+нефт\w*", "Газпромнефть", title)
    for i, w in enumerate(re.findall(r"[\w-]+", title)):
        k = w.lower().replace("ё", "е")
        if w[:1].isupper() and k[:5] not in STORY_NAME_SKIP and (i > 0 or w.isupper() or k[:5] not in STORY_FIRST_SKIP):
            out.add(STORY_END.sub("", k) if len(k) > 4 else k)
    return out


def _names_only(na, nb):
    """Имена из na, которых нет в nb (с точностью до окончания: «Яндекс»/«Яндексу»)."""
    return {x for x in na if not any(x == y or (x.startswith(y) or y.startswith(x)) and abs(len(x) - len(y)) <= 2 for y in nb)}


STORY_NEG = re.compile(r"(?i)(?<![\w])(?:не|отказал\w*|отказ\w*)(?![\w])")


def _same_story(a, b):
    sa, wa = _story_nums(a)
    sb, wb = _story_nums(b)
    if (sa | wa) and (sb | wb) and not (sa | wa) & (sb | wb):
        return False  # разные числа — обновление или другое событие
    na, nb = _story_names(a), _story_names(b)
    oa, ob = _names_only(na, nb), _names_only(nb, na)
    if oa and ob:
        return False  # у каждого есть своё имя — разные компании, страны, люди («Лукойл»/«Роснефть», «из Канады»/«из Мексики»)
    ta, tb = _story_stems(a), _story_stems(b)
    if (oa and tb - ta) or (ob and ta - tb):
        return False  # имя у одного вместо слова у другого («на нефть»/«на СПГ»)
    if bool(STORY_NEG.search(a)) != bool(STORY_NEG.search(b)):
        return False  # у одного отрицание или отказ («выплатит»/«отказалась выплатить»)
    for x, y in STORY_OPP:
        if (ta & x and tb & y and not ta & y) or (ta & y and tb & x and not tb & y):
            return False  # противоположное действие
    common = ta & tb
    if sa & sb and len(common) >= 3 and len(common) / max(len(ta), len(tb)) >= 0.75:
        return True  # общее ключевое число, 3+ общих слова и 75%+ слов длинного («на нефть»/«на СПГ» — разные)
    return len(common) >= 4 and len(common) / max(len(ta), len(tb)) >= 0.6


BARE_UNITS = {"тыс", "млн", "млрд", "трлн", "руб", "долл", "п", "б", "пп"}


def bare_title(title):
    """Заголовок из одного имени или числа («Дональд Трамп», «$4,4 млрд», «Whale Alert») — не новость: ни одного слова со строчной, кроме единиц."""
    return not [w for w in re.findall(r"[^\W\d_][\w-]*", title) if w[0].islower() and w not in BARE_UNITS]


def same_story(title, recent):
    """Тот же сюжет в перефразе уже в Ленте за сутки (дополняет seen_before)."""
    return any(_same_story(title, r) for r in recent)


def note_sources(state, names, now):
    """Когда источник последний раз попал в Ленту — для его доли."""
    last = state.setdefault("feed_src", {})
    for n in names:
        if n:
            last[n] = now.isoformat()


def quiet_items(items, state, now):
    """Доля источника (t-1793514944): у него есть свежая запись, а в Ленте его не было сутки. Не больше FEED_SHARE за проверку, давно молчавшие первыми.
    Идут в тот же запрос ИИ: лишних вызовов нет, ИИ всё равно отбрасывает рекламу и не про рынки."""
    last, day_ago, found = state.get("feed_src", {}), (now - timedelta(hours=SHARE_AFTER_H)).isoformat(), {}
    for it in items:  # от свежих к старым: берём самую свежую запись источника
        n = sources.src_name(it["source"])
        if n not in found and last.get(n, "") < day_ago and it["title"].strip():
            found[n] = it
    return sorted(found.values(), key=lambda it: last.get(sources.src_name(it["source"]), ""))[:FEED_SHARE]


def push_feed(feed, items, now, dry, state=None, cap=None):
    """Свежие новости — в ленту приложения (сервер склеит с прошлыми и хранит 7 дней)."""
    out = []
    for f in feed[:cap or FEED_PER_RUN]:
        try:
            src = items[int(f.get("pick", -1))]
        except Exception:
            continue
        if not f.get("title") or bare_title(f["title"]):
            continue
        group_text = [src] + [items[int(i)] for i in f.get("also") or [] if str(i).lstrip("-").isdigit() and -len(items) <= int(i) < len(items)]
        ok, f["text"], f["metrics"] = factcheck.check_news(f["title"], f.get("text", ""), f.get("metrics"), " ".join(factcheck.source_text(x) for x in group_text), "Лента",
                                                           " ".join(factcheck.source_text(x) for x in items[:80]))
        if not ok:
            continue
        recent = [r[1] for r in state.get("feed_recent", [])] + [o["title"] for o in out] if state is not None else []
        if state is not None and (seen_before(f["title"], recent) or same_story(f["title"], recent)):
            print(f"Лента: повтор, пропускаю — {f['title'][:70]}", file=sys.stderr)
            continue
        name = lambda it: sources.src_name(it["source"])
        group = [src]
        for i in f.get("also") or []:
            try:
                group.append(items[int(i)])
            except Exception:
                continue
        src = min(group, key=source_rank)  # главный — самый надёжный источник (ИИ это часто путает)
        also = []
        for it in group:
            if name(it) != name(src) and name(it) not in also:
                also.append(name(it))
        try:
            imp = min(3, max(1, int(f.get("imp") or 1)))
        except Exception:
            imp = 1
        out.append({"block": f.get("block") or "us", "icon": (f.get("icon") or "")[:8], "title": ru_numbers(f["title"])[:120],
                    "text": ru_numbers(f.get("text", "")),
                    "sent": f.get("sent") if f.get("sent") in ("pos", "neg", "neu") else "neu", "url": src["link"],
                    "source": name(src), "also": also[:10], "imp": imp, "ts": held_ts(src, now), "_theme": f.get("theme"), "_person": f.get("person"),
                    "metrics": [{"value": ru_numbers(str(x.get("value", ""))), "label": str(x.get("label", ""))[:24]}
                                for x in (f.get("metrics") or []) if isinstance(x, dict) and x.get("value")
                                and len(ru_numbers(str(x.get("value", "")))) <= 16][:3]})  # длиннее 16 знаков — без плашки: лучше без цифры, чем обрубок
    if not out:
        return
    if state is not None:  # что уже в ленте за сутки — ИИ не повторит это событие в следующих проверках
        day_ago = (now - timedelta(hours=24)).isoformat()
        state["feed_recent"] = [r for r in state.get("feed_recent", []) if r[0] > day_ago][-150:] + [[o["ts"], o["title"], o["url"]] for o in out]
        note_sources(state, [n for o in out for n in [o["source"]] + o["also"]], now)
    feed_cards(out, now, dry)
    print(f"Лента: +{len(out)} новостей, текст в среднем {sum(len(o['text']) for o in out) // len(out)} знаков", file=sys.stderr)
    if dry:
        for o in out:
            print(f"Лента (образец): [imp {o['imp']}] {o['title']} — {o['text'][:120]}… | {o['source']} + также {o['also']} | цифры {o['metrics']}", file=sys.stderr)
    if not dry:
        from bot import weekly  # журнал недели для «Разбора недели» (там же импорт edition)
        weekly.remember_news(out, now)
        try:
            _post("/api/ingest", {"edition": "feed", "blocks": [], "meta": {"news": out}})
        except Exception as e:
            print("Лента: сервер недоступен", e, file=sys.stderr)
    return out


# Весь ИИ лёг (29.10 Лента стояла 119 мин): заголовок и первая фраза крупных русских СМИ как есть — только про рынки и экономику,
# важность 1 (в чат не идёт), Telegram и X не берём: их без проверки ИИ в Ленту не пускаем.
# Правила — Публикатор 30.10 (a-1793344640), проверены на RSS за сутки: без Банки.ру и прочих мелких, без повторов компании за проверку.
FALLBACK_PER_RUN = 4
FALLBACK_PER_SOURCE = 2
FALLBACK_RE = re.compile(r"\b(?:brent|urals|индекс|рын(?:ок|к)|торг(?:и|ах|ов)\b|ставк|(?<!млн )(?<!млрд )(?<!трлн )(?<!тысяч )(?<!тыс\. )рубл|доллар|евро\b|юан|нефт|газ\b|газа\b|бирж|мосбирж|акци[йияею]|облигац|офз|инфляц|ц[её]н[ыаеу]\b|"
                         r"цб\b|фрс\b|s&p|nasdaq|банк|ввп|бюджет|налог|пошлин|санкц|золот(?:о|а|ом|е)\b|биткоин|криптовал|криптобирж|экспорт|импорт|дивиденд|прибыл[ьею]|прибыли\b(?!\s+(?:в|на)\b)|выручк|"
                         r"минфин|экономик|сбер|газпром|лукойл|роснефт|новатэк|яндекс|опек)", re.I)
FALLBACK_NO = re.compile(r"лжеброкер|мошенн|задержа|арест|приговор|уголовн|обвин|\bсуд[аеуы]?\b|хищени|взятк|\bдтп\b|пожар|убий|протест|\bв ставке\b|главные новости|обзор\b|дайджест|премии|лауреат", re.I)
FALLBACK_GAZA = re.compile(r"\bГаз[аеуы]\b")  # сектор Газа; газ-топливо в заголовке — со строчной
FALLBACK_ABBR = re.compile(r"(?:\b(?:руб|млн|млрд|трлн|тыс|долл|г|гг|п\.п|т\.е|им|ул|проц)|\b[А-ЯЁA-Z])\.$")
FALLBACK_NAME = re.compile(r"\b(?:[А-ЯЁA-Z]{2,}|(?<=[а-яё,] )[А-ЯЁ][а-яё]{3,})")  # компании и фамилии: заглавные слова не в начале фразы
FALLBACK_COMMON = {"ЦБ", "РФ", "США", "ЕС", "МСФО"}
FALLBACK_COMM = re.compile(r"brent|urals|нефт|газ\b|газа\b|золот|опек", re.I)
FALLBACK_CRYPTO = re.compile(r"биткоин|крипт|binance|coinbase", re.I)
FALLBACK_US = re.compile(r"фрс\b|s&p|nasdaq|уолл-стрит", re.I)


def _fallback_lead(desc):
    """Первая фраза: не обрывается на сокращении; точка перед кавычкой или заглавной без пробела — тоже конец (так у Интерфакса)."""
    for m in re.finditer(r'[.!?…](?=\s|$|["«А-ЯЁ])', desc):
        lead = desc[:m.end()]
        if len(lead) >= 40 and not FALLBACK_ABBR.search(lead):
            return lead if len(lead) <= 300 else None
    return None


def _fallback_block(title):
    return "commodities" if FALLBACK_COMM.search(title) else "crypto" if FALLBACK_CRYPTO.search(title) else "us" if FALLBACK_US.search(title) else "ru"


def held_ts(src, now):
    """Придержанная при сбое ИИ новость выходит со своим временем, а не временем возврата ИИ; свежая — как раньше, временем проверки."""
    t = src.get("time")
    return t.isoformat() if isinstance(t, datetime) and now - t > timedelta(minutes=HELD_MIN) else now.isoformat()


HELD_MIN = 90   # старше — значит, лежала в очереди сбоя ИИ (обычное окно проверки — 35–60 мин)
STALE_CHAT_MIN = 120  # в чат («Главное сейчас», «Срочно») — только свежее: придержанное старше 2 ч идёт лишь в Ленту


def fallback_feed(items, now, state, dry):
    recent = [r[1] for r in state.get("feed_recent", [])]
    feed, names, per = [], set(), {}
    for i in sorted(range(len(items)), key=lambda i: -items[i]["time"].timestamp()):
        it = items[i]
        title, desc = it["title"].strip(), re.sub(r"\s+", " ", re.sub("<[^>]+>", " ", it.get("desc") or "").replace("<", " ").replace(">", " ")).strip()
        if (source_rank(it) != 0 or not re.search("[а-яё]", title, re.I) or bare_title(title) or not FALLBACK_RE.search(title) or FALLBACK_NO.search(title)
                or FALLBACK_GAZA.search(title) or seen_before(title, recent) or same_story(title, recent) or per.get(it["source"], 0) >= FALLBACK_PER_SOURCE):
            continue
        lead = _fallback_lead(desc)
        if not lead:
            continue
        found = set(FALLBACK_NAME.findall(title + " " + lead)) - FALLBACK_COMMON
        if found & names:
            continue
        names |= found
        per[it["source"]] = per.get(it["source"], 0) + 1
        recent.append(title)
        block = _fallback_block(title)
        feed.append({"pick": i, "title": title[:120], "text": lead, "block": block, "imp": 1, "sent": "neu", "theme": FEED_THEME[block]})
        if len(feed) >= FALLBACK_PER_RUN:
            break
    print(f"Лента: запасной режим без ИИ — подходит {len(feed)} новостей", file=sys.stderr)
    return push_feed(feed, items, now, dry, state) or []


def ai_status(state, now, dry, err=None, added=()):
    """Служебный meta.ai_status (не в APP_META) — воркер скажет владельцу причину. err=None — ИИ снова работает."""
    st = {"at": now.isoformat(), "fail": False}
    if err is not None:
        e = str(err)
        why = ("битый ответ" if isinstance(err, ValueError) else "перегрузка" if re.search(r"\b50[0234]\b", e) else
               "лимит" if "429" in e else "время вышло" if "время" in e else "нет ответа")
        st.update(fail=True, why=why, added=len(added))
        state["ai_fail"] = now.isoformat()
    print(f"ИИ: состояние для владельца — {st}", file=sys.stderr)
    if not dry:
        try:
            _post("/api/ingest", {"edition": "feed", "blocks": [], "meta": {"ai_status": st}})
        except Exception as e:
            print("Состояние ИИ: сервер недоступен", e, file=sys.stderr)


def url_key(url):
    """Короткий ключ новости по адресу первоисточника — им приложение находит новость в Ленте (?n=u…). Та же функция в miniapp (urlKey)."""
    h = 5381
    for c in str(url or ""):
        h = (h * 33 + ord(c)) & 0xFFFFFFFF
    n, out = h, ""
    while True:
        n, r = divmod(n, 36)
        out = "0123456789abcdefghijklmnopqrstuvwxyz"[r] + out
        if not n:
            return "u" + out


def news_rich(n, card_id, urgent=False):
    """Новость днём в rich-формате по образцу bot-v5 (утверждён 02.12): картинка, заголовок, 1–2 предложения, «💡 Что это значит».
    Кнопку «📰 Посмотреть новость» ставит сервер."""
    out = f'<img src="tg://photo?id={card_id}"/><p>{"⚡ <b>Срочно</b> · " if urgent else ""}{_rx(n.get("icon") or "")} <b>{_rx(n["title"])}</b></p>'
    out += f'<p>{_rx(n.get("text", ""))}</p>'
    if n.get("meaning"):
        out += f'<aside>{_rx(_sentence(n["meaning"], 260))}<cite>💡 Что это значит</cite></aside>'
    return out


def run_news_now(ask_ai, items, state, now, publish_channel, force=False):
    """Раз в 30 минут (08–22 МСК): есть ли важная новость, чтобы прислать её отдельным сообщением.
    Обычная — «🌤 Главное сейчас» (до DAY_NEWS_PER_DAY за сутки, не чаще раза в час), исключительная — «⚡ Срочно» (1 в сутки).
    force=True — для образцов: взять самую важную, даже если она не дотягивает. Возвращает {kind, card, html} или None."""
    local = now.astimezone(MSK)
    day = f"{local:%Y-%m-%d}"
    b = state.setdefault("news_now", {})
    if b.get("day") != day:
        b.clear(); b.update(day=day, day_count=0, urgent_count=0, last="", titles=[])
    if not items or (not force and not 7 <= local.hour < 24):
        return None
    gap_ok = not b["last"] or now - datetime.fromisoformat(b["last"]) >= timedelta(minutes=DAY_NEWS_GAP_MIN)
    can_send = force or (8 <= local.hour < 22 and (b["urgent_count"] < URGENT_PER_DAY or (b["day_count"] < DAY_NEWS_PER_DAY and gap_ok)))
    share = quiet_items(items, state, now) if (os.environ.get("FEED_SHARE") or "on").lower() != "off" else []
    if share:  # в начало: за пределами 80 пунктов ИИ их не увидит
        items = share + [it for it in items if not any(it is s for s in share)]
        print("Доля источников:", [sources.src_name(it["source"]) for it in share], file=sys.stderr)
    tag = lambda it: "[ДОЛЯ] " if any(it is s for s in share) else ""
    lst = "\n".join(f'{i}. {tag(it)}{it["source"]} | {it["title"]} — {it["desc"][:600]} | {it["link"]}' for i, it in enumerate(items[:80]))
    try:
        data = _ask_json(ask_ai, NEWS_NOW + SHARE_RULE + ("\nДЛЯ ОБРАЗЦА: обязательно выбери самую важную новость, send=true." if force else ""),
                         lst + "\n\nУже отправленные сегодня (не повторять): " + "; ".join(b["titles"])
                         + "\n\nУЖЕ В ЛЕНТЕ за сутки: " + "; ".join(r[1] for r in state.get("feed_recent", [])))
    except Exception as e:
        print("Новости дня: разбор не удался — новости придержаны до возврата ИИ (без ИИ не публикуем, владелец 03.11):", e, file=sys.stderr)
        ai_status(state, now, force, e)
        return None
    if state.pop("ai_fail", None):
        ai_status(state, now, force)
    feed = data.get("feed") or []
    fed = push_feed(feed, items, now, force, state, FEED_PER_RUN + len(share)) or []
    if not can_send:
        return None
    urgent = bool(data.get("urgent")) and b["urgent_count"] < URGENT_PER_DAY
    if not force and not (data.get("send") or urgent):
        print("Важных новостей сейчас нет", file=sys.stderr)
        return None
    if not force and not urgent and (b["day_count"] >= DAY_NEWS_PER_DAY or not gap_ok):
        print("Новости дня: лимит или рано после прошлой", file=sys.stderr)
        return None
    try:
        src = items[int(data.get("pick", 0))]
    except Exception:
        src = items[0]
    if not force and isinstance(src.get("time"), datetime) and now - src["time"] > timedelta(minutes=STALE_CHAT_MIN):
        print("Новости дня: новость придержана сбоем ИИ и устарела для чата — только в Ленте:", data.get("title"), file=sys.stderr)
        return None
    ok, data["text"], data["metrics"] = factcheck.check_news(data.get("title", src["title"]), data.get("text", ""), data.get("metrics"), factcheck.source_text(src), "чат",
                                                             " ".join(factcheck.source_text(x) for x in items[:80]))
    if not ok and not force:  # в чат людям — только то, что сошлось
        print("Новость дня снята проверкой цифр:", data.get("title"), file=sys.stderr)
        return None
    card = {"title": data.get("title", src["title"]), "tag": data.get("tag", ""), "sent": data.get("sent", "neu"),
            "theme": pick_theme(data.get("theme"), data.get("block", ""), data.get("title", src["title"])), "metrics": (data.get("metrics") or [])[:3],
            "person": data.get("person"), "imp": 3, "source": sources.src_name(src["source"]),
            "photo": photos.find(data.get("photo") or [], ru=is_ru(data.get("block", ""), data.get("title", src["title"])))}
    card_id = f"{'br' if urgent else 'dn'}{local:%Y%m%d%H%M}"
    url, _ = upload_card(card, card_id, date_label(now))
    meaning = str(data.get("meaning") or "")
    if meaning and factcheck.missing(meaning, factcheck.source_text(src), "новость дня, что это значит"):
        meaning = ""
    n = {"title": card["title"], "text": data.get("text", ""), "sent": card["sent"], "url": src["link"], "source": sources.src_name(src["source"]),
         "icon": (data.get("icon") or "")[:8], "meaning": meaning}
    head = f"⚡ <b>Срочно · {card['tag']}</b>" if urgent else f"🌤 <b>Главное сейчас · {card['tag']}</b>"
    html = head + "\n\n" + news_html(n) + (f"\n\n💡 <b>Что это значит:</b> {_sentence(meaning, 260)}" if meaning else "") + f"\n\n<i>{NOT_ADVICE}</i>"
    # кнопка «Посмотреть новость» ведёт на эту новость в Ленте (владелец 02.12: «прям 100%»): ищем её в Ленте по адресу
    # или по сюжету; нет — кладём в Ленту сами, с картинкой этой новости
    feed_url = next((o["url"] for o in fed if o.get("url") == src["link"]), None)
    if not feed_url:
        for r in state.get("feed_recent", []):
            if len(r) > 2 and r[2] and (r[2] == src["link"] or _same_story(card["title"], r[1])):
                feed_url = r[2]
                break
    if not feed_url and not force:
        try:
            item = {"block": data.get("block") or "us", "icon": n["icon"], "title": card["title"][:120], "text": n["text"], "sent": card["sent"],
                    "url": src["link"], "source": n["source"], "also": [], "imp": 3, "ts": now.isoformat(), "metrics": card["metrics"], "card": card_id}
            _post("/api/ingest", {"edition": "feed", "blocks": [], "meta": {"news": [item]}})
            state["feed_recent"] = state.get("feed_recent", []) + [[item["ts"], item["title"], item["url"]]]
        except Exception as e:
            print("Новость дня: в Ленту не положена —", e, file=sys.stderr)
    out = {"kind": "urgent" if urgent else "day", "card": card_id, "html": html, "block": data.get("block") or "", "hash": "#feed", "names": [n["source"]],
           "rich": news_rich(n, card_id, urgent), "nid": url_key(feed_url or src["link"])}
    if force:
        return out
    _post("/api/breaking", out)
    publish_channel(html, url)
    out["title"] = card["title"]  # после отправки на сервер: полю там не место, а каналу PRO нужно
    b["urgent_count" if urgent else "day_count"] += 1
    b["last"] = now.isoformat()
    b["titles"].append(card["title"])
    print(("Срочная" if urgent else "Новость дня") + " отправлена:", card["title"], file=sys.stderr)
    return out
