// #СОБЫТИЯ v7 (владелец 02.12: «текст нечитабелен, фото затемнять, заголовок больше, мелкий шрифт не читается»).
// Один слайд — одно событие: фото во весь слайд с сильным затемнением, крупный заголовок, одна большая цифра,
// «прогноз / было» крупными плашками и одна строка смысла. Без таблиц и мелких пояснений.
//   NODE_PATH=~/.local/pw/node_modules node render-evc2.js --data data/evc_ДДММ.json --out out/ev  → ev1.jpg … evN.jpg (1620×1620)
// Данные — те же, что у evc (items[].tm/fl/who/t/big/vt/nums/s/img, day, sum, next, src) + новые поля:
//   cover — фото обложки (одно), items[].short — короткое название для обложки, items[].ph / cover_ph — подпись автора фото,
//   items[].c — цвет цифры: up (зелёный) | dn (красный) | пусто (голубой).
const { chromium } = require('playwright'); const path = require('path'); const fs = require('fs');
const a = process.argv.slice(2), opt = k => { const i = a.indexOf(k); return i >= 0 ? a[i + 1] : null; };
const raw = JSON.parse(fs.readFileSync(opt('--data'), 'utf8')), d = raw.evc || raw, out = path.resolve(opt('--out') || 'out/ev2');
const esc = s => String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
const rich = s => esc(s).replace(/&lt;(\/?(?:b|u))&gt;/g, '<$1>');
const img = f => 'file://' + path.join(__dirname, f);
const N = d.items.length + 2;
const top = `<div class="bar"><img src="${img('img/logo192.png')}"><span>ПУЛЬС РЫНКА</span><b>СОБЫТИЯ</b></div>`;
const foot = (i, src, ph) => `<div class="ft"><span>${esc(src)}</span><span class="pg">${i} / ${N}${i < N ? ' →' : ''}</span></div>` +
  `<div class="cr">© Пульс рынка. Только для подписчиков.${ph ? ' ' + esc(ph) : ''}</div>`;
const cover = Array.isArray(d.cover) ? d.cover[0] : d.cover;
const slides = [];
slides.push(`<div class="cd" id="ev1"><div class="bg" style="background-image:url('${img(cover)}')"></div><div class="sh"></div>${top}
  <div class="cv"><div class="k">${esc(d.k || 'Итоги дня · время МСК')}</div><h1>${esc(d.day)}</h1>${d.sub ? `<div class="sub">${esc(d.sub)}</div>` : ''}
  <div class="list">${d.items.map(it => `<div class="row"><span class="tm">${esc(it.tm)}</span><span class="nm">${esc(it.fl || '')} ${esc(it.short || it.t)}</span></div>`).join('')}</div>
  <div class="go">Листайте →</div></div>${foot(1, d.src_short || '', d.cover_ph)}</div>`);
const MK = { up: ['▲', 'mu'], dn: ['▼', 'md'], eq: ['=', 'me'] };
d.items.forEach((it, j) => {
  const nums = (it.nums || []).slice(0, 3), mx = Math.max(...nums.map(([, v]) => Math.abs(parseFloat(String(v).replace(',', '.').replace(/[^\d.\-]/g, '')) || 0)), 1);
  const bars = nums.map(([k, v]) => { const x = Math.abs(parseFloat(String(v).replace(',', '.').replace(/[^\d.\-]/g, '')) || 0);
    return `<div class="br"><span class="bk">${esc(k)}</span><span class="bl"><i style="width:${Math.max(6, x / mx * 100)}%"></i></span><b>${esc(v)}</b></div>`; }).join('');
  const sec = (k, t) => t ? `<div class="sc"><div class="sk">${k}</div><div class="st">${rich(t)}</div></div>` : '';
  slides.push(`<div class="cd" id="ev${j + 2}"><div class="ph" style="background-image:url('${img(it.img)}')"></div><div class="sh"></div>${top}
    <div class="ev"><div class="k">${esc(it.tm)}${/^\d/.test(it.tm) ? ' МСК' : ''} · ${esc(it.fl || '')} ${esc(it.who)}</div><h2 class="fit">${esc(it.t)}</h2>
    <div class="nb"><div class="nl"><span class="big ${it.c || ''}">${esc(it.big)}</span><span class="vt">${esc(it.vt)}</span></div>${bars ? `<div class="bars">${bars}</div>` : ''}</div>
    ${it.hint ? `<div class="hint">${rich(it.hint)}</div>` : ''}
    ${sec('Почему так', it.why)}${sec('Что следует', it.fol || it.s)}
    ${(it.mk || []).length ? `<div class="sk">Для рынка</div><div class="mk">${it.mk.map(([c, n, v, t]) => `<div class="mr"><span class="mi ${(MK[c] || MK.eq)[1]}">${(MK[c] || MK.eq)[0]}</span><span class="mn">${esc(n)}<small>${esc(v)}</small></span><span class="mt">${esc(t)}</span></div>`).join('')}</div>` : ''}
    </div>${foot(j + 2, it.nx ? 'Дальше: ' + it.nx : 'Источник: ' + it.who, 'Источник: ' + it.who + '. ' + (it.ph || ''))}</div>`);
});
slides.push(`<div class="cd fin" id="ev${N}"><div class="sh2"></div>${top}<div class="sm"><div class="k">Итог дня · ${esc(d.day)}</div><h2>Что важно</h2>
  ${(d.sum || []).map(([f, t]) => `<div class="li"><span class="fl">${esc(f)}</span><span>${rich(t)}</span></div>`).join('')}
  ${d.next ? `<div class="nx"><div class="k2">${esc(d.next.k || 'Главное впереди')}</div><div class="t2">${esc(d.next.t)}</div><div class="s2">${esc(d.next.s)}</div></div>` : ''}
  </div>${foot(N, d.src_short || '', '')}</div>`);

const css = `@import url('${img('fonts/fonts.css')}');
*{box-sizing:border-box;margin:0}body{background:#000}
.cd{width:1080px;height:1080px;position:relative;overflow:hidden;background:#0a1222;color:#fff;font-family:Onest,Inter,system-ui,sans-serif}
.bg{position:absolute;inset:0;background-size:cover;background-position:center;filter:brightness(.5) saturate(.85)}
.sh{position:absolute;inset:0;background:linear-gradient(180deg,rgba(6,11,22,.72) 0%,rgba(6,11,22,.45) 26%,rgba(6,11,22,.82) 52%,rgba(6,11,22,.96) 72%,#060b16 100%)}
.sh2{position:absolute;inset:0;background:radial-gradient(120% 80% at 80% 0%,#1d3a6b 0%,#0a1222 60%)}
.bar{position:absolute;left:64px;right:64px;top:56px;display:flex;align-items:center;gap:16px;font-weight:800;font-size:26px;letter-spacing:.06em}
.bar img{width:52px;height:52px;border-radius:12px}.bar b{margin-left:auto;background:#6f9be0;color:#08121f;font-size:24px;padding:10px 22px;border-radius:30px;letter-spacing:.08em}
.k{font-size:34px;font-weight:700;color:#a9c8ff;letter-spacing:.01em}
.ev{position:absolute;left:64px;right:64px;top:170px;bottom:150px;display:flex;flex-direction:column}
.ev h2{font-size:80px;line-height:1.06;font-weight:800;margin-top:18px;text-shadow:0 2px 18px rgba(0,0,0,.5)}
.low{margin-top:auto}
.num{display:flex;align-items:baseline;gap:26px;flex-wrap:wrap}
.big{font-size:180px;font-weight:800;line-height:.95;color:#8cc4ff;letter-spacing:-.02em}.big.up{color:#4fe08a}.big.dn{color:#ff6b6b}
.vt{font-size:38px;font-weight:600;color:#e6eefc;max-width:520px;line-height:1.15}
.chips{display:flex;gap:16px;margin-top:26px}.chips span{background:rgba(255,255,255,.12);border:1px solid rgba(255,255,255,.18);border-radius:18px;padding:14px 26px;font-size:40px;font-weight:800}
.chips i{font-style:normal;font-weight:600;color:#b9c9e6;font-size:32px;margin-right:6px}
.s{font-size:40px;line-height:1.25;font-weight:600;color:#fff;margin-top:28px}.s u{text-decoration-color:#6f9be0;text-underline-offset:6px}
.cv{position:absolute;left:64px;right:64px;top:170px;bottom:150px;display:flex;flex-direction:column}
.cv h1{font-size:104px;line-height:1;font-weight:800;margin:14px 0 34px}
.list{display:flex;flex-direction:column;gap:16px}
.row{display:flex;gap:26px;align-items:center;background:rgba(10,18,34,.62);border:1px solid rgba(255,255,255,.14);border-radius:22px;padding:22px 28px}
.row .tm{font-size:40px;font-weight:800;color:#a9c8ff;min-width:150px}.row .nm{font-size:38px;font-weight:700;line-height:1.15}
.go{margin-top:auto;font-size:36px;font-weight:700;color:#a9c8ff}
.sm{position:absolute;left:64px;right:64px;top:170px;bottom:130px;display:flex;flex-direction:column;gap:14px;overflow:hidden}
.sm h2{font-size:84px;font-weight:800;margin:0 0 6px}
.li{display:flex;gap:22px;align-items:center;background:rgba(255,255,255,.07);border-radius:22px;padding:20px 26px;font-size:38px;line-height:1.2}.li .fl{font-size:44px}
.nx{margin-top:auto;background:#6f9be0;color:#08121f;border-radius:26px;padding:22px 32px}.k2{font-size:26px;font-weight:800;letter-spacing:.08em;text-transform:uppercase}
.t2{font-size:56px;font-weight:800;margin:4px 0}.s2{font-size:36px;font-weight:600}
.ft{position:absolute;left:64px;right:64px;bottom:56px;display:flex;justify-content:space-between;font-size:26px;font-weight:600;color:#b9c9e6}.ft .pg{font-size:30px;font-weight:800;color:#fff}
.ph{position:absolute;left:0;right:0;top:0;height:560px;background-size:cover;background-position:center;filter:brightness(.42) saturate(.8)}
.ph+.sh{background:linear-gradient(180deg,rgba(6,11,22,.55) 0%,rgba(6,11,22,.35) 30%,rgba(10,18,34,.92) 48%,#0a1222 56%,#0a1222 100%)}
.ev{top:140px;bottom:112px}
.ev h2{font-size:60px;line-height:1.06;margin-top:6px}
.nb{display:flex;gap:28px;align-items:center;margin-top:16px;background:rgba(14,26,48,.78);border:1px solid rgba(255,255,255,.14);border-radius:24px;padding:12px 24px}
.nl{display:flex;flex-direction:column;min-width:300px}.nl .big{font-size:100px}.nl .vt{font-size:26px;color:#b9c9e6;max-width:340px;margin-top:4px}
.bars{flex:1;display:flex;flex-direction:column;gap:6px}.br{display:flex;align-items:center;gap:14px;font-size:27px}.bk{width:150px;color:#b9c9e6;font-weight:600}
.bl{flex:1;height:10px;background:rgba(255,255,255,.12);border-radius:6px;overflow:hidden}.bl i{display:block;height:100%;background:#6f9be0;border-radius:6px}.br b{min-width:90px;text-align:right;font-size:30px}
.hint{font-size:26px;line-height:1.25;color:#d6e2f5;margin-top:12px}
.sc{margin-top:8px}.sk{font-size:21px;font-weight:800;letter-spacing:.1em;text-transform:uppercase;color:#8fb4f0;margin-top:10px}
.st{font-size:28px;line-height:1.24;font-weight:500;margin-top:2px}.st u,.hint u{text-decoration-color:#6f9be0;text-underline-offset:5px}
.mk{display:flex;flex-direction:column;margin-top:6px}.mr{display:flex;align-items:center;gap:16px;padding:6px 0;border-bottom:1px solid rgba(255,255,255,.1);font-size:26px}
.mi{width:36px;height:36px;border-radius:50%;display:grid;place-items:center;font-size:18px;font-weight:800;flex:none}.mu{background:#1f6b45;color:#7ff0a8}.md{background:#7a2530;color:#ff9a9a}.me{background:#2a3b5c;color:#b9c9e6}
.mn{width:330px;font-weight:800;line-height:1.15}.mn small{display:block;font-size:21px;font-weight:600;color:#8fb4f0}.mt{flex:1;color:#d6e2f5}
.nx1{margin-top:auto;padding-top:12px;font-size:26px;color:#d6e2f5;border-left:4px solid #6f9be0;padding-left:16px}.nx1 b{font-size:21px;letter-spacing:.1em;text-transform:uppercase;color:#8fb4f0;margin-right:10px}
.cv .sub{font-size:32px;color:#d6e2f5;margin:-18px 0 26px}
.cr{position:absolute;left:0;right:0;bottom:18px;text-align:center;font-size:17px;color:rgba(255,255,255,.55)}`;
const html = `<!doctype html><meta charset="utf-8"><style>${css}</style>${slides.join('')}
<script>document.fonts.ready.then(()=>{const bad=[];for(const h of document.querySelectorAll('.fit')){let f=62;while(h.scrollHeight>h.clientHeight+2&&f>50||h.getBoundingClientRect().height>2.3*f*1.08&&f>50){f-=2;h.style.fontSize=f+'px'}}
for(const e of document.querySelectorAll('.ev')){let z=1;while(e.scrollHeight>e.clientHeight+2&&z>0.8){z-=0.02;e.style.zoom=z}}
for(const c of document.querySelectorAll('.cd')){const r=c.getBoundingClientRect();for(const e of c.querySelectorAll('.ev,.cv,.sm')){if(e.scrollHeight>e.clientHeight+2)bad.push(c.id)}}window.BAD=bad;window.DONE=1})</script>`;
(async () => {
  fs.mkdirSync(out, { recursive: true });
  const tmp = path.join(__dirname, '_evc2.html'); fs.writeFileSync(tmp, html);
  const b = await chromium.launch();
  try {
    const p = await b.newPage({ viewport: { width: 1080, height: 1080 }, deviceScaleFactor: 1.5 });
    await p.goto('file://' + tmp); await p.waitForFunction(() => window.DONE, null, { timeout: 30000 }); await p.waitForTimeout(500);
    const bad = await p.evaluate(() => window.BAD);
    if (bad.length) console.error('ВЫЛЕЗАЕТ:', [...new Set(bad)].join(', '));
    for (let i = 1; i <= N; i++) { const f = path.join(out, `ev${i}.jpg`); await (await p.$('#ev' + i)).screenshot({ path: f, type: 'jpeg', quality: 88 }); console.log(f); }
  } finally { await b.close(); fs.unlinkSync(tmp); }
})();
