"""Портрет человека для правого нижнего угла карточки (владелец 02.12: «если в новости личность — всегда лицо»).

ИИ называет главного человека новости по-английски, как в Википедии («Jensen Huang»). Берём главное фото его статьи
в английской Википедии, только если файл лежит на Wikimedia Commons со свободной лицензией (PD, CC0, CC BY, CC BY-SA) —
подпись автора и лицензии рисуется мелко под портретом. Нашли — квадрат 600×600 в state/people/<slug>.jpg
и строка в state/people.json (там же помним «не нашли», чтобы не искать каждые полчаса). Свои проверенные портреты —
bot/people/<slug>.jpg + bot/people/people.json, они важнее найденных.
"""
import html
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent
OWN = ROOT / "people"                          # проверенные вручную (в git)
AUTO = ROOT.parent / "state" / "people"        # найденные сборщиком (коммитит workflow вместе с state/)
UA = "PulseMarketBot/1.0 (https://app.pulse-rynka.ru; news cards)"
FREE = re.compile(r"^(public domain|pd\b|pd-|cc0|cc[- ]by(-sa)?[- ]\d|cc[- ]by(-sa)?$|attribution$)", re.I)
MISS_TTL = 7 * 86400                           # «не нашли» — повторить через неделю


def slug(name):
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:60]


def _get(url, timeout=20):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=timeout) as r:
        return r.read()


def _api(base, **q):
    q.update(format="json", formatversion=2)
    return json.loads(_get(base + "?" + urllib.parse.urlencode(q)))


def _db(folder):
    try:
        return json.loads((folder / "people.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


def _strip(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", s or ""))).strip()


def _square(img):
    """Квадрат под круг: у вертикального портрета лицо в верхней части — режем сверху с небольшим отступом."""
    w, h = img.size
    if h > w:
        top = int((h - w) * 0.12)
        return img.crop((0, top, w, top + w))
    x = (w - h) // 2
    return img.crop((x, 0, x + h, h))


def _fetch(name):
    """→ (jpg_bytes, credit) или None."""
    q = _api("https://en.wikipedia.org/w/api.php", action="query", titles=name, redirects=1,
             prop="pageimages|pageprops", piprop="name", ppprop="disambiguation|wikibase_item")
    pages = q.get("query", {}).get("pages") or []
    if not pages or pages[0].get("missing") or "disambiguation" in (pages[0].get("pageprops") or {}):
        return None
    file = pages[0].get("pageimage")
    if not file:
        return None
    c = _api("https://commons.wikimedia.org/w/api.php", action="query", titles=f"File:{file}", prop="imageinfo",
             iiprop="url|extmetadata|size", iiurlwidth=800)
    p = (c.get("query", {}).get("pages") or [{}])[0]
    if p.get("missing") or not p.get("imageinfo"):
        return None                               # нет на Commons — значит, несвободное (fair use) — не берём
    ii = p["imageinfo"][0]
    meta = ii.get("extmetadata") or {}
    lic = _strip((meta.get("LicenseShortName") or {}).get("value"))
    if not FREE.search(lic) or min(ii.get("width", 0), ii.get("height", 0)) < 300:
        return None
    artist = _strip((meta.get("Artist") or {}).get("value"))[:40]
    pd = re.match(r"(public domain|pd|cc0)", lic, re.I)
    credit = "" if pd else f"Фото: {artist or 'Wikimedia Commons'}, {lic}"
    return _get(ii.get("thumburl") or ii["url"]), credit


def portrait(name):
    """→ (путь к квадратному jpg, подпись) или None. Ошибки сети — None (карточка возьмёт значок рынка)."""
    name = (name or "").strip()
    if not name or len(name) > 60:
        return None
    s = slug(name)
    for folder in (OWN, AUTO):
        rec = _db(folder).get(s)
        if rec and rec.get("file") and (folder / rec["file"]).exists():
            return folder / rec["file"], rec.get("credit", "")
    auto = _db(AUTO)
    if s in auto and not auto[s].get("file") and time.time() - auto[s].get("t", 0) < MISS_TTL:
        return None
    try:
        got = _fetch(name)
    except Exception as e:
        print(f"Портрет «{name}»: сеть — {str(e)[:80]}", file=sys.stderr)
        return None
    AUTO.mkdir(parents=True, exist_ok=True)
    if not got:
        auto[s] = {"t": int(time.time())}
        print(f"Портрет «{name}»: свободного фото нет — значок рынка", file=sys.stderr)
    else:
        raw, credit = got
        tmp = AUTO / f"{s}.tmp"
        tmp.write_bytes(raw)
        try:
            img = _square(Image.open(tmp).convert("RGB")).resize((600, 600), Image.LANCZOS)
            img.save(AUTO / f"{s}.jpg", "JPEG", quality=88, optimize=True)
            auto[s] = {"file": f"{s}.jpg", "credit": credit, "name": name, "t": int(time.time())}
            print(f"Портрет «{name}»: найден ({credit or 'общественное достояние'})", file=sys.stderr)
        except Exception as e:
            auto[s] = {"t": int(time.time())}
            print(f"Портрет «{name}»: не открылся — {str(e)[:80]}", file=sys.stderr)
        finally:
            tmp.unlink(missing_ok=True)
    (AUTO / "people.json").write_text(json.dumps(auto, ensure_ascii=False, indent=1), encoding="utf-8")
    rec = auto[s]
    return (AUTO / rec["file"], rec.get("credit", "")) if rec.get("file") else None
