// #СОБЫТИЯ v8 (владелец 02.12: «немного текста, гармонично, читабельный размер, но все важные вещи»).
// Слайд события: фото сверху, заголовок, одна крупная цифра + полоски факт/прогноз/было, три коротких пункта
// (подпись + одна строка, ключевое — жирным), «Дальше» внизу. Шкала шрифтов: 136 / 60 / 38 / 28, ничего мельче 28
// (кроме строки авторских прав). Сетка 8 px, поля 72 px.
//   NODE_PATH=~/.local/pw/node_modules node render-evc3.js --data data/evc_ДДММ.json --out out/ev  → ev1.jpg … evN.jpg (1620×1620)
// Данные — как у render-evc2.js + items[].pts = [[подпись, текст с <b>], ×3].
const { chromium } = require('playwright'); const path = require('path'); const fs = require('fs');
const a = process.argv.slice(2), opt = k => { const i = a.indexOf(k); return i >= 0 ? a[i + 1] : null; };
const raw = JSON.parse(fs.readFileSync(opt('--data'), 'utf8')), d = raw.evc || raw, out = path.resolve(opt('--out') || 'out/ev3');
const esc = s => String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
const rich = s => esc(s).replace(/&lt;(\/?(?:b|u))&gt;/g, '<$1>');
const img = f => 'file://' + path.join(__dirname, f);
const num = v => Math.abs(parseFloat(String(v).replace(',', '.').replace(/[^\d.\-]/g, '')) || 0);
const N = d.items.length + 2;
const top = `<div class="bar"><img src="${img('img/logo192.png')}"><span>ПУЛЬС РЫНКА</span><b>СОБЫТИЯ</b></div>`;
const foot = (i, l) => `<div class="ft"><span>${l || ''}</span><span class="pg">${i} / ${N}</span></div>`;
const cr = ph => `<div class="cr">© Пульс рынка. Только для подписчиков.${ph ? ' ' + esc(ph) : ''}</div>`;
const cover = Array.isArray(d.cover) ? d.cover[0] : d.cover;
const slides = [];
slides.push(`<div class="cd" id="ev1"><div class="bg" style="background-image:url('${img(cover)}')"></div><div class="sh"></div>${top}
  <div class="cv"><div class="k">${esc(d.k || 'Итоги дня · время МСК')}</div><h1>${esc(d.day)}</h1>
  <div class="list${d.items.length>5?' many':''}">${d.items.map(it => `<div class="row"><span class="tm">${esc(it.tm)}</span><span class="nm">${esc(it.fl || '')} ${esc(it.short || it.t)}</span></div>`).join('')}</div></div>
  ${foot(1, 'Листайте →')}${cr(d.cover_ph)}</div>`);
d.items.forEach((it, j) => {
  const nums = (it.nums || []).slice(0, 3), mx = Math.max(...nums.map(([, v]) => num(v)), 1);
  const bars = nums.map(([k, v], i) => `<div class="br${i === 0 ? ' on' : ''}"><span class="bk">${esc(k)}</span><span class="bl"><i style="width:${Math.max(5, num(v) / mx * 100)}%"></i></span><b>${esc(v)}</b></div>`).join('');
  const pts = (it.pts || []).slice(0, 3).map(([k, t]) => `<div class="pt"><div class="pk">${esc(k)}</div><div class="pv">${rich(t)}</div></div>`).join('');
  slides.push(`<div class="cd" id="ev${j + 2}"><div class="ph" style="background-image:url('${img(it.img)}')"></div><div class="sh"></div>${top}
    <div class="ev"><div class="k">${esc(it.tm)}${/^\d/.test(it.tm) ? ' МСК' : ''} · ${esc(it.fl || '')} ${esc(it.who)}</div><h2 class="fit">${esc(it.t)}</h2>
    <div class="nb"><div class="nl"><span class="big ${it.c || ''}">${esc(it.big)}</span><span class="vt">${esc(it.vt)}</span></div>${bars ? `<div class="bars">${bars}</div>` : ''}</div>
    <div class="pts">${pts}</div></div>
    ${foot(j + 2, it.nx ? '<b>Дальше:</b> ' + esc(it.nx.replace(/\.$/, '')) : '')}${cr('Источник: ' + it.who + '. ' + (it.ph || ''))}</div>`);
});
slides.push(`<div class="cd fin" id="ev${N}"><div class="sh2"></div>${top}<div class="sm"><div class="k">Итог дня · ${esc(d.day)}</div><h2>Что важно</h2>
  ${(d.sum || []).map(([f, t]) => `<div class="li"><span class="fl">${esc(f)}</span><span>${rich(t)}</span></div>`).join('')}
  ${d.next ? `<div class="nx"><div class="k2">${esc(d.next.k || 'Главное впереди')}</div><div class="t2">${esc(d.next.t)}</div><div class="s2">${esc(d.next.s)}</div></div>` : ''}
  </div>${foot(N, esc(d.src_short || ''))}${cr('')}</div>`);

const css = `@import url('${img('fonts/fonts.css')}');
*{box-sizing:border-box;margin:0}body{background:#000}
.cd{width:1080px;height:1080px;position:relative;overflow:hidden;background:#0a1222;color:#fff;font-family:Onest,Inter,system-ui,sans-serif}
.bg{position:absolute;inset:0;background-size:cover;background-position:center;filter:brightness(.5) saturate(.85)}
.sh{position:absolute;inset:0;background:linear-gradient(180deg,rgba(6,11,22,.72) 0%,rgba(6,11,22,.45) 26%,rgba(6,11,22,.82) 52%,rgba(6,11,22,.96) 72%,#060b16 100%)}
.sh2{position:absolute;inset:0;background:radial-gradient(120% 80% at 80% 0%,#1d3a6b 0%,#0a1222 60%)}
.bar{position:absolute;left:72px;right:72px;top:56px;display:flex;align-items:center;gap:16px;font-weight:800;font-size:28px;letter-spacing:.06em}
.bar img{width:56px;height:56px;border-radius:14px}.bar b{margin-left:auto;background:#6f9be0;color:#08121f;font-size:24px;padding:10px 24px;border-radius:30px;letter-spacing:.08em}
.k{font-size:32px;font-weight:700;color:#a9c8ff}
.cv,.ev,.sm{position:absolute;left:72px;right:72px;top:160px;bottom:136px;display:flex;flex-direction:column}
.cv h1{font-size:96px;line-height:1.02;font-weight:800;margin:16px 0 40px}
.list{display:flex;flex-direction:column;gap:16px}
.row{display:flex;gap:24px;align-items:center;background:rgba(10,18,34,.66);border:1px solid rgba(255,255,255,.14);border-radius:24px;padding:28px 32px}
.list.many{gap:12px}.list.many .row{padding:14px 32px}
.row .tm{font-size:40px;font-weight:800;color:#a9c8ff;min-width:150px}.row .nm{font-size:40px;font-weight:700;line-height:1.15}
.ph{position:absolute;left:0;right:0;top:0;height:520px;background-size:cover;background-position:center;filter:brightness(.45) saturate(.8)}
.ph+.sh{background:linear-gradient(180deg,rgba(6,11,22,.5) 0%,rgba(6,11,22,.4) 24%,rgba(10,18,34,.94) 44%,#0a1222 52%,#0a1222 100%)}
.ev h2{font-size:60px;line-height:1.08;font-weight:800;margin-top:8px;text-shadow:0 2px 18px rgba(0,0,0,.5)}
.nb{display:flex;gap:40px;align-items:center;margin-top:32px}
.nl{display:flex;flex-direction:column;min-width:300px}
.big{font-size:136px;font-weight:800;line-height:.95;color:#8cc4ff;letter-spacing:-.02em}.big.up{color:#4fe08a}.big.dn{color:#ff6b6b}
.vt{font-size:28px;font-weight:600;color:#b9c9e6;line-height:1.2;margin-top:8px;max-width:320px}
.bars{flex:1;display:flex;flex-direction:column;gap:16px}
.br{display:flex;align-items:center;gap:16px;font-size:28px;color:#b9c9e6}.bk{width:150px;font-weight:600}
.bl{flex:1;height:12px;background:rgba(255,255,255,.12);border-radius:6px;overflow:hidden}.bl i{display:block;height:100%;background:#4a6a9e;border-radius:6px}
.br b{min-width:88px;text-align:right;font-size:32px;color:#fff}.br.on .bl i{background:#8cc4ff}.br.on .bk{color:#fff}
.pts{margin-top:auto;display:flex;flex-direction:column;border-top:1px solid rgba(255,255,255,.14)}
.pt{display:flex;align-items:baseline;gap:24px;padding:24px 0;border-bottom:1px solid rgba(255,255,255,.14)}
.pk{width:160px;flex:none;font-size:24px;font-weight:800;letter-spacing:.08em;text-transform:uppercase;color:#8fb4f0}
.pv{font-size:38px;line-height:1.25;font-weight:500;color:#e8eefa}.pv b{color:#fff;font-weight:800}
.ft{position:absolute;left:72px;right:72px;bottom:64px;display:flex;justify-content:space-between;align-items:center;font-size:28px;font-weight:600;color:#b9c9e6}
.ft b{color:#fff}.ft .pg{font-size:28px;font-weight:800;color:#fff}
.sm h2{font-size:84px;font-weight:800;margin:8px 0 24px}
.li{display:flex;gap:24px;align-items:center;background:rgba(255,255,255,.07);border-radius:24px;padding:24px 32px;font-size:36px;line-height:1.2;margin-bottom:16px}.li .fl{font-size:44px}
.nx{margin-top:auto;background:#6f9be0;color:#08121f;border-radius:28px;padding:24px 32px}.k2{font-size:24px;font-weight:800;letter-spacing:.08em;text-transform:uppercase}
.t2{font-size:56px;font-weight:800;margin:4px 0}.s2{font-size:34px;font-weight:600}
.cr{position:absolute;left:0;right:0;bottom:20px;text-align:center;font-size:18px;color:rgba(255,255,255,.5)}`;
const html = `<!doctype html><meta charset="utf-8"><style>${css}</style>${slides.join('')}
<script>document.fonts.ready.then(()=>{for(const h of document.querySelectorAll('.fit')){let f=60;while(h.getBoundingClientRect().height>2.2*f*1.08&&f>48){f-=2;h.style.fontSize=f+'px'}}
const bad=[];for(const c of document.querySelectorAll('.cd')){for(const e of c.querySelectorAll('.ev,.cv,.sm')){if(e.scrollHeight>e.clientHeight+2)bad.push(c.id)}
for(const p of c.querySelectorAll('.pv')){if(p.getBoundingClientRect().height>38*1.25*1.6)bad.push(c.id+':2 строки')}}window.BAD=bad;window.DONE=1})</script>`;
(async () => {
  fs.mkdirSync(out, { recursive: true });
  const tmp = path.join(__dirname, '_evc3.html'); fs.writeFileSync(tmp, html);
  const b = await chromium.launch();
  try {
    const p = await b.newPage({ viewport: { width: 1080, height: 1080 }, deviceScaleFactor: 1.5 });
    await p.goto('file://' + tmp); await p.waitForFunction(() => window.DONE, null, { timeout: 30000 }); await p.waitForTimeout(500);
    const bad = await p.evaluate(() => window.BAD);
    if (bad.length) console.error('ВНИМАНИЕ:', [...new Set(bad)].join(', '));
    for (let i = 1; i <= N; i++) { const f = path.join(out, `ev${i}.jpg`); await (await p.$('#ev' + i)).screenshot({ path: f, type: 'jpeg', quality: 88 }); console.log(f); }
  } finally { await b.close(); fs.unlinkSync(tmp); }
})();
