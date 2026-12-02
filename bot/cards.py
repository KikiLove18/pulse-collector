"""Карточки-слайды для новостей: фон по теме + заголовок + ключевые цифры.

Фоны — фото в общественном достоянии (Wikimedia Commons) в bot/bg; для крипты фон рисуется.
"""
import math
import random
import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent
FONT = ROOT / "Inter.ttf"
W, H = 1280, 720          # разметка карточки — в этих единицах
S = 2                     # рисуем в 2 раза крупнее (2560×1440): чётче текст и фото на телефонах
THEMES = ["fed", "wallst", "oil", "gold", "capitol", "whitehouse", "port", "dollar", "tech", "tanker", "crypto", "kremlin"]
SENT = {"pos": ((46, 190, 130), "ПОЗИТИВ"), "neg": ((235, 87, 105), "НЕГАТИВ"), "neu": ((150, 165, 185), "НЕЙТРАЛЬНО")}


def font(size, weight=700):
    f = ImageFont.truetype(str(FONT), size)
    try:
        f.set_variation_by_axes([32, weight])
    except Exception:
        pass
    return f


def _cover(img, w=W, h=H):
    r = max(w / img.width, h / img.height)
    img = img.resize((int(img.width * r) + 1, int(img.height * r) + 1), Image.LANCZOS)
    x, y = (img.width - w) // 2, (img.height - h) // 2
    return img.crop((x, y, x + w, y + h))


def _crypto_bg(seed=7):
    """Рисованный фон для крипты: тёмная сетка и свечи."""
    rnd = random.Random(seed)
    img = Image.new("RGB", (W, H), (10, 18, 32))
    d = ImageDraw.Draw(img, "RGBA")
    for x in range(0, W, 64):
        d.line([(x, 0), (x, H)], fill=(80, 120, 180, 22))
    for y in range(0, H, 64):
        d.line([(0, y), (W, y)], fill=(80, 120, 180, 22))
    price, x = 420, 560
    while x < W + 20:
        o = price
        c = price + rnd.uniform(-38, 42)
        hi, lo = max(o, c) + rnd.uniform(5, 25), min(o, c) - rnd.uniform(5, 25)
        col = (46, 190, 130, 170) if c < o else (235, 87, 105, 150)
        d.line([(x + 9, hi), (x + 9, lo)], fill=col, width=2)
        d.rectangle([x, min(o, c), x + 18, max(o, c)], fill=col)
        price, x = c, x + 30
    glow = Image.new("RGBA", (W, H))
    ImageDraw.Draw(glow).ellipse((W - 520, 60, W - 80, 500), fill=(247, 147, 26, 70))
    img.paste(glow.filter(ImageFilter.GaussianBlur(90)), (0, 0), glow.filter(ImageFilter.GaussianBlur(90)))
    return img


BG_USED = ROOT.parent / "state" / "bg_used.txt"  # какие фоны уже ставили (строка = bg/<файл>), сохраняется между запусками
BG_KEEP = 800


def _bg_pick(opts):
    """Из вариантов — тот, что не ставили дольше всех (никогда — лучше всего); среди равных — случайный.
    Память — state/bg_used.txt, поэтому фоны чередуются между запусками, а не только внутри одного (владелец 02.12: «однообразно»)."""
    try:
        used = [l for l in BG_USED.read_text(encoding="utf-8").splitlines() if l.strip()]
    except Exception:
        used = []
    last = {k: i for i, k in enumerate(used)}
    key = lambda o: "drawn" if o == "drawn" else f"bg/{Path(o).name}"
    best = min(last.get(key(o), -1) for o in opts)
    pick = random.SystemRandom().choice([o for o in opts if last.get(key(o), -1) == best])
    try:
        BG_USED.parent.mkdir(exist_ok=True)
        BG_USED.write_text("\n".join([u for u in used if u != key(pick)][-BG_KEEP:] + [key(pick)]) + "\n", encoding="utf-8")
    except Exception:
        pass
    return pick


def background(theme, w=W, h=H):
    """Запасной фон темы, если фото под новость не нашлось: bg/<тема>_gNN.jpg — яркие сгенерированные (владелец 02.12: «чёткие,
    как под презентацию», 10–14 на тему), каждый раз — давно не использованный. Старые bg/<тема>N.jpg — только для channel/post.js."""
    paths = sorted((ROOT / "bg").glob(f"{theme}_g*.jpg")) or sorted((ROOT / "bg").glob(f"{theme}*.jpg"))
    opts = paths or ["drawn"]
    pick = _bg_pick(opts)
    if pick == "drawn":
        return _crypto_bg(random.SystemRandom().randint(1, 999)).resize((w, h), Image.LANCZOS)
    return _cover(Image.open(pick).convert("RGB"), w, h)


def _wrap(d, text, f, width, max_lines):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if d.textlength(t, font=f) <= width:
            cur = t
        else:
            lines.append(cur)
            cur = w
    lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1].rstrip(",.;:") + "…"
    return lines


def _save(img, out_path):
    """JPEG почти без потерь: 4:4:4 (чёткий текст), качество 95; база хранит до 2 МБ — при необходимости чуть сжимаем."""
    for q in (95, 92, 88):
        img.save(out_path, "JPEG", quality=q, subsampling=0, optimize=True)
        if Path(out_path).stat().st_size < 1_700_000:
            break


def render(card, out_path, date_label=""):
    """card: {theme, tag, sent, title, metrics: [{value, label}], kicker?}"""
    from bot.edition import ru_numbers  # 19.10: цифры на карточках — по-русски (ИИ пишет «+3.1%»)
    card = {**card, "title": ru_numbers(card.get("title", "")),
            "metrics": [{**m, "value": ru_numbers(str(m.get("value", "")))} for m in card.get("metrics") or []]}
    W2, H2 = W * S, H * S
    k = lambda v: int(round(v * S))      # единицы разметки → пиксели
    fnt = lambda size, weight=700: font(int(size * S), weight)
    img = None
    if card.get("photo"):  # фото под конкретную новость (bot/photos.py)
        try:
            img = _cover(Image.open(card["photo"]).convert("RGB"), W2, H2)
        except Exception:
            img = None
    img = img or background(card.get("theme", "wallst"), W2, H2)
    # затемнение: слева плотнее (для текста), справа видно фото
    # затемнение всегда СЛЕВА (под текстом): плотное до ~45% ширины, к правому краю — прозрачное
    col = Image.new("L", (W2, 1))
    for x in range(W2):
        t = x / W2
        a = 238 if t < 0.5 else int(238 * max(0.0, 1 - (t - 0.5) / 0.4) ** 1.5)
        col.putpixel((x, 0), a)
    alpha = col.resize((W2, H2))
    bottom = Image.linear_gradient("L").resize((W2, H2)).point(lambda v: int(150 * max(0, (v / 255 - 0.6) / 0.4)))
    from PIL import ImageChops
    alpha = ImageChops.lighter(alpha, bottom)
    shade = Image.new("RGBA", (W2, H2), (12, 22, 38, 0)); shade.putalpha(alpha)
    img = Image.alpha_composite(img.convert("RGBA"), shade)
    ov = Image.new("RGBA", (W2, H2), (0, 0, 0, 0))  # полупрозрачные плашки — на отдельном слое
    od = ImageDraw.Draw(ov)
    d = ImageDraw.Draw(img, "RGBA")
    pad = 64
    # шапка: логотип + бренд + дата
    logo_p = ROOT.parent / "miniapp" / "img" / "logo192.png"
    if logo_p.exists():
        lg = Image.open(logo_p).convert("RGBA").resize((k(68), k(68)), Image.LANCZOS)
        img.paste(lg, (k(pad), k(44)), lg)
    d.text((k(pad + 86), k(58)), "ПУЛЬС РЫНКА", font=fnt(34, 800), fill=(255, 255, 255, 245))
    if date_label:  # дата и время — справа сверху, на плашке
        fdl = fnt(30, 700)
        wdl = d.textlength(date_label, font=fdl) / S + 40
        od.rounded_rectangle((k(W - pad - wdl), k(46), k(W - pad), k(106)), radius=k(30), fill=(12, 22, 38, 200))
        od.text((k(W - pad - wdl + 20), k(59)), date_label, font=fdl, fill=(255, 255, 255, 240))
    # плашки: тема + настроение
    x, y = pad, 150
    tag = (card.get("tag") or "").upper()
    col, sl = SENT.get(card.get("sent", "neu"), SENT["neu"])
    for text, fill, fg in ((tag, (255, 255, 255, 40), (255, 255, 255)), (sl, col + (235,), (255, 255, 255))):
        if not text:
            continue
        f = fnt(30, 800)
        w = d.textlength(text, font=f) / S + 44
        od.rounded_rectangle((k(x), k(y), k(x + w), k(y + 56)), radius=k(28), fill=fill)
        od.text((k(x + 22), k(y + 10)), text, font=f, fill=fg)
        x += w + 12
    # заголовок
    title = card.get("title", "")
    size = 64 if len(title) < 60 else 56 if len(title) < 90 else 50
    f = fnt(size, 800)
    lines = _wrap(d, title, f, W2 * 0.72, 3)
    y = 232
    for ln in lines:
        d.text((k(pad), k(y)), ln, font=f, fill=(255, 255, 255))
        y += int(size * 1.18)
    if card.get("kicker"):
        for ln in _wrap(d, card["kicker"], fnt(24, 500), W2 * 0.6, 2):
            d.text((k(pad), k(y + 8)), ln, font=fnt(24, 500), fill=(255, 255, 255, 200))
            y += 32
    # цифры
    ms = (card.get("metrics") or [])[:3] or fallback_metrics(card)
    x, by = pad, H - 196
    for m in ms:
        fv, fl = fnt(58, 800), fnt(24, 600)
        w = max(d.textlength(m.get("value", ""), font=fv), d.textlength(m.get("label", ""), font=fl)) / S + 52
        if x + w > W - pad - 170 - 28:   # справа — круг с лицом или значком
            break
        od.rounded_rectangle((k(x), k(by), k(x + w), k(by + 140)), radius=k(26), fill=(12, 22, 38, 200), outline=(255, 255, 255, 70), width=k(2))
        od.text((k(x + 26), k(by + 16)), m.get("value", ""), font=fv, fill=(255, 255, 255, 255))
        od.text((k(x + 26), k(by + 92)), m.get("label", ""), font=fl, fill=(255, 255, 255, 215))
        x += w + 16
    img = Image.alpha_composite(img, ov)
    if card.get("badge") != "none":
        img = _badge(img, card, k, fnt)
    _save(img.convert("RGB"), out_path)
    return out_path


IMP = {3: "Сильное", 2: "Заметное", 1: "Фоновое"}


def fallback_metrics(card):
    """Плашки есть всегда (владелец 02.12: «в прямоугольниках либо цифры, либо факт»): ИИ не дал ни цифр, ни фактов —
    показываем наши же факты о новости: сила влияния и источник."""
    out = []
    if card.get("imp") in IMP:
        out.append({"value": IMP[card["imp"]], "label": "влияние на рынок"})
    if card.get("source"):
        out.append({"value": str(card["source"])[:16], "label": "источник"})
    return out


# ── правый нижний угол: лицо человека из новости или значок рынка (владелец 02.12: «отличительная черта») ──
BADGE_KEYS = ("us", "ru", "cn", "eu", "btc", "eth", "oil", "gold", "usd")


def badge_key(card):
    """Какой значок: явный card['badge'], иначе по заголовку, теме фона и рынку."""
    if card.get("badge") in BADGE_KEYS:
        return card["badge"]
    t = (card.get("title") or "").lower()
    theme, tag = card.get("theme") or "", (card.get("tag") or "").lower()
    if re.search(r"биткоин|bitcoin|\bbtc\b", t):
        return "btc"
    if re.search(r"эфир|ethereum|\beth\b", t):
        return "eth"
    if theme == "crypto" or "крипт" in tag or "крипт" in t:
        return "btc"
    if theme in ("oil", "tanker") or re.search(r"нефт|brent|wti|опек|газ\b", t):
        return "oil"
    if theme == "gold" or re.search(r"золот|серебр", t):
        return "gold"
    if re.search(r"китай|кнр|пекин|юан", t):
        return "cn"
    if re.search(r"\bецб\b|еврозон|евросоюз|\bес\b|европ", t):
        return "eu"
    if theme == "kremlin" or "росси" in tag or re.search(r"росси|рубл|банк россии|цб рф|мосбирж|\bрф\b", t):
        return "ru"
    if theme == "dollar" and "сша" not in tag:
        return "usd"
    return "us"


def _star(d, cx, cy, r, fill, rot=-90):
    pts = []
    for i in range(10):
        a = math.radians(rot + i * 36)
        rr = r if i % 2 == 0 else r * 0.4
        pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    d.polygon(pts, fill=fill)


def draw_icon(key, n):
    """Квадрат n×n со значком (потом режется в круг)."""
    im = Image.new("RGB", (n, n), (16, 26, 44))
    d = ImageDraw.Draw(im)
    if key == "us":
        sh = n / 13
        for i in range(13):
            d.rectangle((0, i * sh, n, (i + 1) * sh), fill=(178, 34, 52) if i % 2 == 0 else (255, 255, 255))
        cw, chh = n * 0.5, sh * 7
        d.rectangle((0, 0, cw, chh), fill=(60, 59, 110))
        for r_ in range(5):
            for c_ in range(6):
                cx, cy = cw * (c_ + 0.5) / 6, chh * (r_ + 0.5) / 5
                _star(d, cx, cy, n * 0.022, (255, 255, 255))
    elif key == "ru":
        for i, c in enumerate(((255, 255, 255), (0, 57, 166), (213, 43, 30))):
            d.rectangle((0, n * i / 3, n, n * (i + 1) / 3), fill=c)
    elif key == "cn":
        d.rectangle((0, 0, n, n), fill=(222, 41, 16))
        _star(d, n * 0.36, n * 0.4, n * 0.17, (255, 222, 0))
        for cx, cy in ((0.6, 0.2), (0.7, 0.32), (0.7, 0.48), (0.6, 0.6)):
            _star(d, n * cx, n * cy, n * 0.055, (255, 222, 0))
    elif key == "eu":
        d.rectangle((0, 0, n, n), fill=(0, 51, 153))
        for i in range(12):
            a = math.radians(i * 30)
            _star(d, n / 2 + n * 0.3 * math.cos(a), n / 2 + n * 0.3 * math.sin(a), n * 0.055, (255, 204, 0))
    elif key == "btc":
        d.rectangle((0, 0, n, n), fill=(247, 147, 26))
        f = font(int(n * 0.62), 800)
        d.text((n / 2, n / 2), "₿", font=f, fill=(255, 255, 255), anchor="mm")
    elif key == "eth":
        d.rectangle((0, 0, n, n), fill=(98, 126, 234))
        cx = n / 2
        d.polygon([(cx, n * 0.16), (cx + n * 0.2, n * 0.52), (cx, n * 0.63), (cx - n * 0.2, n * 0.52)], fill=(255, 255, 255))
        d.polygon([(cx, n * 0.68), (cx + n * 0.2, n * 0.57), (cx, n * 0.86), (cx - n * 0.2, n * 0.57)], fill=(225, 230, 255))
    elif key == "oil":
        d.rectangle((0, 0, n, n), fill=(24, 30, 40))
        cx, cy, r = n / 2, n * 0.6, n * 0.22
        d.polygon([(cx, n * 0.14), (cx + r * 0.96, cy - r * 0.3), (cx - r * 0.96, cy - r * 0.3)], fill=(240, 180, 40))
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(240, 180, 40))
        d.ellipse((cx - r * 0.55, cy - r * 0.2, cx - r * 0.2, cy + r * 0.35), fill=(255, 225, 140))
    elif key == "gold":
        d.rectangle((0, 0, n, n), fill=(30, 26, 18))
        def bar(x, y, w, h):
            d.polygon([(x + w * 0.16, y), (x + w * 0.84, y), (x + w, y + h), (x, y + h)], fill=(232, 182, 60), outline=(255, 226, 140), width=max(2, n // 90))
        bw, bh = n * 0.34, n * 0.16
        bar(n * 0.13, n * 0.56, bw, bh); bar(n * 0.53, n * 0.56, bw, bh); bar(n * 0.33, n * 0.38, bw, bh)
    else:  # usd
        d.rectangle((0, 0, n, n), fill=(34, 139, 84))
        d.text((n / 2, n / 2), "$", font=font(int(n * 0.6), 800), fill=(255, 255, 255), anchor="mm")
    return im


def _badge(img, card, k, fnt):
    """Круг Ø170 в правом нижнем углу (единицы разметки), белый ободок; у лица — имя на плашке и подпись лицензии."""
    D, pad = 170, 64
    cx0, cy0 = W - pad - D, H - pad - D - 26
    person = card.get("person") or {}
    if isinstance(person, str):
        person = {"en": person}
    pic, credit, name_ru = None, "", ""
    if isinstance(person, dict) and person.get("en"):
        try:
            from bot import people
            got = people.portrait(person["en"])
        except Exception:
            got = None
        if got:
            pic, credit = Image.open(got[0]).convert("RGB"), got[1]
            name_ru = (person.get("ru") or "").strip()[:28]
    if pic is None:
        pic = draw_icon(badge_key(card), k(D))
    n = k(D)
    pic = pic.resize((n, n), Image.LANCZOS)
    mask = Image.new("L", (n * 4, n * 4), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, n * 4 - 1, n * 4 - 1), fill=255)
    mask = mask.resize((n, n), Image.LANCZOS)
    sh = Image.new("RGBA", img.size, (0, 0, 0, 0))   # мягкая тень под кругом
    ImageDraw.Draw(sh).ellipse((k(cx0 - 4), k(cy0 + 4), k(cx0 + D + 4), k(cy0 + D + 12)), fill=(0, 0, 0, 150))
    img = Image.alpha_composite(img, sh.filter(ImageFilter.GaussianBlur(k(10))))
    ring = k(5)
    d = ImageDraw.Draw(img, "RGBA")
    d.ellipse((k(cx0) - ring, k(cy0) - ring, k(cx0) + n + ring, k(cy0) + n + ring), fill=(255, 255, 255, 240))
    img.paste(pic, (k(cx0), k(cy0)), mask)
    if name_ru:
        f = fnt(24, 800)
        tw = d.textlength(name_ru, font=f) / k(1) + 32
        x1 = min(W - pad, cx0 + D / 2 + tw / 2)
        x0 = x1 - tw
        y0 = cy0 + D - 18
        d.rounded_rectangle((k(x0), k(y0), k(x1), k(y0 + 42)), radius=k(21), fill=(12, 22, 38, 235))
        d.text((k(x0 + 16), k(y0 + 8)), name_ru, font=f, fill=(255, 255, 255))
    if credit:
        f = fnt(13, 500)
        cr = credit[:70]
        d.text((k(W - 18), k(H - 12)), cr, font=f, fill=(255, 255, 255, 170), anchor="rd")
    return img


def render_promo(title, subtitle, out_path, badge="", mascot="heart", chips=()):
    """Карточка для сообщений бота (приветствие, подписка…): фирменный фон + персонаж (стикер) справа.
    Рисуется в 2 раза крупнее (2560×1440), разметка — в единицах 1280×720."""
    W2, H2 = W * S, H * S
    k = lambda v: int(round(v * S))
    fnt = lambda size, weight=700: font(int(size * S), weight)
    # фон: плавный градиент (через маленькую картинку и растяжение — быстро и без полос)
    small = Image.new("RGB", (128, 72))
    px = small.load()
    for y in range(72):
        for x in range(128):
            t = min(1, x / 128 * 0.6 + y / 72 * 0.4)
            px[x, y] = tuple(int(a + (b - a) * t) for a, b in zip((16, 30, 50), (58, 110, 168)))
    img = small.resize((W2, H2), Image.BICUBIC).convert("RGBA")
    ov = Image.new("RGBA", (W2, H2), (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    od.ellipse((k(W - 600), k(-200), k(W + 140), k(540)), fill=(255, 255, 255, 20))
    od.ellipse((k(W - 440), k(340), k(W + 60), k(840)), fill=(255, 255, 255, 12))
    img = Image.alpha_composite(img, ov)
    cx = W - 250
    if mascot:
        mp = ROOT.parent / "miniapp" / "img" / "stickers" / f"{mascot}.png"
        if mp.exists():
            m = Image.open(mp).convert("RGBA")
            m = m.crop(m.getbbox())
            bottom = m.getchannel("A").crop((0, m.height - 2, m.width, m.height)).point(lambda v: 255 if v > 128 else 0)
            flat = mascot in ("callme", "heart", "laptop") or sum(bottom.getdata()) / 255 / 2 > m.width * 0.35
            if flat:
                r = min(k(560) / m.height, k(470) / m.width)
                m = m.resize((int(m.width * r), int(m.height * r)), Image.LANCZOS)
                img.paste(m, (k(cx) - m.width // 2, H2 - m.height), m)
            else:
                r = min(k(470) / m.width, k(520) / m.height)
                m = m.resize((int(m.width * r), int(m.height * r)), Image.LANCZOS)
                img.paste(m, (k(cx) - m.width // 2, k(H // 2 + 10) - m.height // 2), m)
    ov = Image.new("RGBA", (W2, H2), (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    d = ImageDraw.Draw(img, "RGBA")
    pad = 64
    lp = ROOT.parent / "miniapp" / "img" / "logo192.png"
    if lp.exists():
        lg = Image.open(lp).convert("RGBA").resize((k(68), k(68)), Image.LANCZOS)
        img.paste(lg, (k(pad), k(44)), lg)
    d.text((k(pad + 86), k(58)), "ПУЛЬС РЫНКА", font=fnt(34, 800), fill=(255, 255, 255, 245))
    y = 146
    if badge:
        f = fnt(30, 800)
        w = d.textlength(badge, font=f) / S + 44
        od.rounded_rectangle((k(pad), k(y), k(pad + w), k(y + 56)), radius=k(28), fill=(255, 255, 255, 50))
        od.text((k(pad + 22), k(y + 10)), badge, font=f, fill=(255, 255, 255, 255))
        y += 84
    f = fnt(64, 800)
    for ln in _wrap(d, title, f, k(650), 3):
        d.text((k(pad), k(y)), ln, font=f, fill=(255, 255, 255))
        y += 74
    fs = fnt(34, 500)
    for ln in _wrap(d, subtitle, fs, k(640), 3):
        d.text((k(pad), k(y + 10)), ln, font=fs, fill=(255, 255, 255, 225))
        y += 44
    x, cyb = pad, H - 120
    for c in chips:
        f = fnt(32, 800)
        w = d.textlength(c, font=f) / S + 48
        od.rounded_rectangle((k(x), k(cyb), k(x + w), k(cyb + 68)), radius=k(34), fill=(255, 255, 255, 235))
        od.text((k(x + 24), k(cyb + 14)), c, font=f, fill=(22, 40, 66, 255))
        x += w + 14
    img = Image.alpha_composite(img, ov)
    if card.get("badge") != "none":
        img = _badge(img, card, k, fnt)
    _save(img.convert("RGB"), out_path)
    return out_path


IMP = {3: "Сильное", 2: "Заметное", 1: "Фоновое"}


def fallback_metrics(card):
    """Плашки есть всегда (владелец 02.12: «в прямоугольниках либо цифры, либо факт»): ИИ не дал ни цифр, ни фактов —
    показываем наши же факты о новости: сила влияния и источник."""
    out = []
    if card.get("imp") in IMP:
        out.append({"value": IMP[card["imp"]], "label": "влияние на рынок"})
    if card.get("source"):
        out.append({"value": str(card["source"])[:16], "label": "источник"})
    return out


def render_table(title, rows, out_path, date_label="", note=""):
    """Таблица-картинка для канала PRO («Неделя в цифрах», «Месяц в цифрах»): rows — [(название, цена, изменение %)],
    до 12 строк в две колонки; полоска — сила движения (зелёная — рост, красная — падение). 1280×720 ×S."""
    from bot.edition import ru_numbers
    W2, H2 = W * S, H * S
    k = lambda v: int(round(v * S))
    fnt = lambda size, weight=700: font(int(size * S), weight)
    img = Image.new("RGB", (W2, H2), (12, 22, 38))
    glow = Image.new("RGBA", (W2, H2))
    ImageDraw.Draw(glow).ellipse((k(W - 520), k(-260), k(W + 260), k(420)), fill=(60, 110, 200, 90))
    img.paste(glow.filter(ImageFilter.GaussianBlur(k(120))), (0, 0), glow.filter(ImageFilter.GaussianBlur(k(120))))
    d = ImageDraw.Draw(img, "RGBA")
    pad = 64
    logo_p = ROOT.parent / "miniapp" / "img" / "logo192.png"
    if logo_p.exists():
        lg = Image.open(logo_p).convert("RGBA").resize((k(60), k(60)), Image.LANCZOS)
        img.paste(lg, (k(pad), k(40)), lg)
    d.text((k(pad + 78), k(52)), "ПУЛЬС РЫНКА PRO", font=fnt(30, 800), fill=(255, 255, 255, 245))
    if date_label:
        f = fnt(28, 700)
        w = d.textlength(date_label, font=f) / S
        d.text((k(W - pad - w), k(56)), date_label, font=f, fill=(255, 255, 255, 200))
    d.text((k(pad), k(124)), title, font=fnt(52, 800), fill=(255, 255, 255))
    rows = rows[:12]
    top = max((abs(r[2]) for r in rows), default=1) or 1
    half = (len(rows) + 1) // 2
    colw, rowh, y0 = (W - 2 * pad - 40) / 2, 72, 214
    for i, (name, price, chg) in enumerate(rows):
        cx = pad + (0 if i < half else colw + 40)
        cy = y0 + (i % half) * rowh
        d.rounded_rectangle((k(cx), k(cy), k(cx + colw), k(cy + rowh - 10)), radius=k(16), fill=(255, 255, 255, 14))
        up = chg >= 0
        c = (46, 190, 130) if up else (235, 87, 105)
        bw = max(6, (colw - 24) * 0.42 * abs(chg) / top)
        d.rounded_rectangle((k(cx + 12), k(cy + rowh - 22), k(cx + 12 + bw), k(cy + rowh - 16)), radius=k(3), fill=c + (230,))
        d.text((k(cx + 18), k(cy + 10)), name, font=fnt(27, 700), fill=(255, 255, 255, 235))
        pct = ru_numbers(f"{chg:+.1f}%").replace("-", "−")
        fp = fnt(30, 800)
        wp = d.textlength(pct, font=fp) / S
        d.text((k(cx + colw - 18 - wp), k(cy + 8)), pct, font=fp, fill=c + (255,))
        fpr = fnt(22, 600)
        wpr = d.textlength(price, font=fpr) / S
        d.text((k(cx + colw - 36 - wp - wpr - 14), k(cy + 14)), price, font=fpr, fill=(255, 255, 255, 150))
    if note:
        d.text((k(pad), k(H - 52)), note, font=fnt(22, 500), fill=(255, 255, 255, 150))
    _save(img, out_path)
    return out_path


def render_pressure(title, rows, out_path, date_label="", note=""):
    """«Карта давления» для канала PRO: rows — [(актив, up|down|flat, что давит/поддерживает — до 60 знаков)], до 10 строк."""
    W2, H2 = W * S, H * S
    k = lambda v: int(round(v * S))
    fnt = lambda size, weight=700: font(int(size * S), weight)
    img = Image.new("RGB", (W2, H2), (12, 22, 38))
    glow = Image.new("RGBA", (W2, H2))
    ImageDraw.Draw(glow).ellipse((k(-260), k(-300), k(520), k(380)), fill=(60, 110, 200, 80))
    img.paste(glow.filter(ImageFilter.GaussianBlur(k(120))), (0, 0), glow.filter(ImageFilter.GaussianBlur(k(120))))
    d = ImageDraw.Draw(img, "RGBA")
    pad = 64
    logo_p = ROOT.parent / "miniapp" / "img" / "logo192.png"
    if logo_p.exists():
        lg = Image.open(logo_p).convert("RGBA").resize((k(60), k(60)), Image.LANCZOS)
        img.paste(lg, (k(pad), k(40)), lg)
    d.text((k(pad + 78), k(52)), "ПУЛЬС РЫНКА PRO", font=fnt(30, 800), fill=(255, 255, 255, 245))
    if date_label:
        f = fnt(28, 700)
        d.text((k(W - pad - d.textlength(date_label, font=f) / S), k(56)), date_label, font=f, fill=(255, 255, 255, 200))
    d.text((k(pad), k(118)), title, font=fnt(50, 800), fill=(255, 255, 255))
    look = {"up": ((46, 190, 130), "▲ поддержка"), "down": ((235, 87, 105), "▼ давление"), "flat": ((150, 165, 185), "● без перевеса")}
    rows = rows[:10]
    rowh = min(58, (H - 230 - 50) / max(1, len(rows)))
    for i, (name, way, why) in enumerate(rows):
        y = 200 + i * rowh
        c, lbl = look.get(way, look["flat"])
        d.rounded_rectangle((k(pad), k(y), k(W - pad), k(y + rowh - 8)), radius=k(14), fill=(255, 255, 255, 14))
        d.rounded_rectangle((k(pad), k(y), k(pad + 8), k(y + rowh - 8)), radius=k(4), fill=c + (255,))
        d.text((k(pad + 24), k(y + 10)), name, font=fnt(26, 800), fill=(255, 255, 255))
        d.text((k(pad + 290), k(y + 12)), lbl, font=fnt(22, 800), fill=c + (255,))
        d.text((k(pad + 470), k(y + 12)), _wrap(d, why, fnt(22, 500), k(W - 2 * pad - 490), 1)[0], font=fnt(22, 500), fill=(255, 255, 255, 210))
    if note:
        d.text((k(pad), k(H - 46)), note, font=fnt(20, 500), fill=(255, 255, 255, 140))
    _save(img, out_path)
    return out_path


DAYBG = ROOT / "daybg"
DAY_PHOTOS = {"m": ["m1", "m2", "m3", "m4", "m5", "m7"], "e": ["e1", "e2", "e3", "e4", "e5", "e6", "e7"]}  # CC0, daybg/SOURCES.json


def render_daycover(kind, out_path, day_n, line, head, big="", chips=()):
    """Обложка утра и вечера (утверждена владельцем 02.12, образцы bot-v5/v6): фото дня (каждый день другое),
    затемнение слева, логотип. Утро: крупно big («Доброе утро»), под ним дата золотом и head мельче.
    Вечер: дата золотом и крупно head (итог дня). kind — "m" или "e"; day_n — номер дня в году."""
    names = DAY_PHOTOS[kind]
    img = Image.open(DAYBG / f"{names[day_n % len(names)]}.jpg").convert("RGB")
    img = _cover(img, W, H)
    shade = Image.new("RGBA", (W, H))
    sd = ImageDraw.Draw(shade)
    for x in range(W):  # 0% → .88, 48% → .66, 80% → 0
        p = x / W
        a = .88 - (.22 * p / .48) if p < .48 else (.66 * (1 - (p - .48) / .32) if p < .8 else 0)
        sd.line([(x, 0), (x, H)], fill=(8, 16, 36, int(255 * a)))
    img = Image.alpha_composite(img.convert("RGBA"), shade)
    d = ImageDraw.Draw(img)
    try:
        logo = Image.open(DAYBG / "logo.png").convert("RGBA").resize((44, 44), Image.LANCZOS)
        mask = Image.new("L", (44, 44), 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, 43, 43], 11, fill=255)
        img.paste(logo, (72, 56), mask)
    except Exception:
        pass
    fl = font(26, 800)
    x = 130
    for ch in "ПУЛЬС РЫНКА":  # с разрядкой, как в образце
        d.text((x, 64), ch, font=fl, fill="white")
        x += d.textlength(ch, font=fl) + 1.6
    gold = (243, 211, 138)
    if kind == "e" and big:
        _evening_layout(img, d, x, line, head, big, chips)
        img.convert("RGB").save(out_path, "JPEG", quality=88, optimize=True)
        return out_path
    blocks = []  # (строки, шрифт, цвет, межстрочный)
    if big:
        fb = font(112, 800)
        blocks.append(([big], fb, "white", 112))
        blocks.append(([line], font(30, 600), gold, 36))
        fh = font(44, 600)
        blocks.append((_wrap(d, head, fh, 700, 2), fh, "white", 51))
    else:
        blocks.append(([line], font(30, 600), gold, 36))
        fh = font(82, 800)
        blocks.append((_wrap(d, head, fh, 740, 3), fh, "white", 85))
    gap = 14
    total = sum(len(ls) * lh for ls, _, _, lh in blocks) + gap * (len(blocks) - 1)
    y = (H - total) // 2
    for ls, f, col, lh in blocks:
        for t in ls:
            d.text((72, y + lh // 2), t, font=f, fill=col, anchor="lm")
            y += lh
        y += gap
    img.convert("RGB").save(out_path, "JPEG", quality=88, optimize=True)
    return out_path


def _evening_layout(img, d, x, line, head, big, chips):
    """Вечер по образцу, который владелец утвердил 02.12 (скриншот «Итоги дня»): плашка «Конец дня» у логотипа,
    крупно «Итоги дня», дата, итог дня голубым и белые прямоугольники с ценами снизу (▲ зелёный, ▼ красный)."""
    # плашка «🌙 КОНЕЦ ДНЯ» — луна нарисована (эмодзи шрифт не знает)
    fp = font(20, 800)
    px = x + 18
    pw = 46 + d.textlength("КОНЕЦ ДНЯ", font=fp) + 18
    d.rounded_rectangle([px, 60, px + pw, 98], 19, fill=(108, 99, 255))
    d.ellipse([px + 14, 68, px + 36, 90], fill=(255, 214, 102))
    d.ellipse([px + 21, 64, px + 43, 86], fill=(108, 99, 255))
    d.text((px + 46, 79), "КОНЕЦ ДНЯ", font=fp, fill="white", anchor="lm")
    fb, fl, fh = font(120, 800), font(32, 700), font(50, 800)
    a, _, b = head.partition(", ")
    hl = [a + ",", b] if b and max(d.textlength(a + ",", font=fh), d.textlength(b, font=fh)) <= 760 else _wrap(d, head, fh, 760, 2)
    y = 150
    d.text((72, y + 60), big, font=fb, fill="white", anchor="lm"); y += 136
    d.text((72, y + 18), line, font=fl, fill=(225, 232, 245), anchor="lm"); y += 56
    for t in hl:
        d.text((72, y + 28), t, font=fh, fill=(176, 200, 255), anchor="lm"); y += 58
    # прямоугольники цен
    fn, fc = font(30, 700), font(30, 800)
    cx, cy, ch = 72, 590, 64
    for name, pct, up in list(chips)[:3]:
        col = (30, 160, 90) if up else (215, 50, 60)
        txt = f"{pct}%"
        w = 22 + d.textlength(name, font=fn) + 16 + 22 + 6 + d.textlength(txt, font=fc) + 22
        if cx + w > W - 40:
            break
        d.rounded_rectangle([cx, cy, cx + w, cy + ch], 12, fill="white")
        tx = cx + 22
        d.text((tx, cy + ch / 2), name, font=fn, fill=(28, 36, 52), anchor="lm"); tx += d.textlength(name, font=fn) + 16
        m = cy + ch / 2
        d.polygon([(tx, m + 9), (tx + 22, m + 9), (tx + 11, m - 10)] if up else [(tx, m - 9), (tx + 22, m - 9), (tx + 11, m + 10)], fill=col)
        tx += 28
        d.text((tx, m), txt, font=fc, fill=col, anchor="lm")
        cx += w + 16
