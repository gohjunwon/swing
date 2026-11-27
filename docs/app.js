// 스윙 레이더
const $ = id => document.getElementById(id);
const esc = t => String(t ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const BASE = location.protocol === 'file:' ? 'https://gohjunwon.github.io/swing/' : '';
const get = f => fetch(BASE + 'data/' + f + '?t=' + Date.now(), { cache: 'no-store' }).then(r => { if (!r.ok) throw f; return r.json() }).catch(() => null);
const fmt = (v, d = 1) => v == null ? '-' : (v > 0 ? '+' : '') + v.toFixed(d) + '%';
const cls = v => v > 0 ? 'pos' : v < 0 ? 'neg' : '';
const D = {}; let TAB = 'new';
const bucket = st => String(Math.min(3, st));
const minScore = () => +($('minSc') ? $('minSc').value : 2);

async function init() {
  const [sig, up, live, stats, upd] = await Promise.all(['signals.json', 'upcoming.json', 'live.json', 'stats.json', 'updated.json'].map(get));
  Object.assign(D, { sig: sig ? sig.sig : [], asof: sig && sig.asof, up: up || [], live: live ? live.q : {}, stats, updT: upd && upd.t });
  $('upd').textContent = upd ? '갱신 ' + new Date(upd.t).toLocaleString('ko-KR', { month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' }) : '데이터 준비 중';
  renderRule(); renderYears(); render();
  if ($('minSc')) $('minSc').onchange = render;
}

function renderRule() {
  const s = D.stats; if (!s) { $('rule').innerHTML = '<div class="note">규칙 성과 자료 준비 중</div>'; return }
  const a = s.all;
  $('rule').innerHTML = `<div style="font-weight:700">신호 규칙 (실적 발표 ${s.base.n.toLocaleString()}건, ${s.range[0].slice(0, 4)}~${s.range[1].slice(0, 4)}년 백테스트로 선정)</div>
  <div style="font-size:13.5px;margin-top:6px;line-height:1.7">① 실적 발표 다음 반응일에 <b>+3% 이상 상승 마감</b> ② <b>EPS 예상치 상회</b> ③ 거래량 <b>평소의 2배 이상</b> ④ 그날 <b>고가 쪽에서 마감</b>(하루 범위의 위쪽 절반) ⑤ 발표 분기 <b>매출 1년 전보다 +10% 이상</b><br>❌ 제외: 실적 발표 전 <b>하락 추세</b>였던 종목 (50일 평균보다 10% 넘게 아래 · 최근 20일 10% 넘게 하락 · 52주 고가보다 20% 넘게 아래) — 과거 -15% 손절 종목의 공통점</div>
  <div style="margin-top:10px"><label class="note" for="minSc"><b style="color:var(--ink)">급등 점수</b> 몇 점 이상만 볼까요? (4주 안에 +15% 넘게 오른 종목들의 공통점 6가지 중 맞춘 개수)</label>
  <select id="minSc" style="font:inherit;padding:7px 9px;border:1px solid var(--line);border-radius:9px;width:100%;margin-top:4px">${[0, 1, 2, 3].map(k => { const v = s.atleast && s.atleast[k]; return `<option value="${k}"${k === 2 ? ' selected' : ''}>${k}점 이상${v ? ` — 20일 평균 ${fmt(v.r20s)}, 승률 ${v.w20}%, 15%↑ 도달 ${v.big}%, 손절 ${v.stop}% (${v.n}건)` : ''}${k === 2 ? ' · 추천' : ''}</option>` }).join('')}</select>
  <p class="note" style="margin:5px 2px 0">① 평소 변동성 큼(연 35%↑) ② 반응일 +10%↑ ③ 매출 성장 30%↑ ④ EPS 서프라이즈 20%↑ ⑤ 거래량 5배↑ ⑥ 최근 6개월 +50%↑. 점수가 높을수록 크게 오를 확률과 평균 수익이 커지지만, 손절(-15%)까지 갈 확률도 함께 커집니다.</p></div>
  <div class="plan">📈 반응일 종가 무렵 매수 → <b>20거래일(약 4주) 보유 후 매도</b><br>과거 ${a.n.toLocaleString()}번 신호: 20일 평균 <b>${fmt(a.f20)}</b>, 수익 낸 비율 <b>${a.w20}%</b>, -15% 손절 도달 <b>${a.stop}%</b>${s.before ? ` <span class="note">(제외 전 ${s.before.stop}%)</span>` : ''}, 같은 기간 S&P 500보다 평균 ${fmt(a.ex20)} · 40일 보유 시 평균 ${fmt(a.f40)}<br><span class="note">전체 실적 발표 종목 평균(20일 ${fmt(s.base.f20)}, ${s.base.w20}%)보다 나았고, 2016~2026년 매년 평균 수익이 플러스였습니다. 중간에 -4% 안팎 흔들리는 것이 보통이라 촘촘한 손절은 성과를 오히려 낮췄습니다(비상 손절 -15%만 표시).</span></div>`;
}
function renderYears() {
  const s = D.stats; if (!s) return;
  const st = s.strength, names = { 0: '0', 1: '1', 2: '2', 3: '3 이상' };
  $('years').innerHTML = `<table><tr><th>연도</th><th>신호</th><th>20일 평균</th><th>승률</th><th>손절</th><th>40일 평균</th></tr>` +
    Object.entries(s.years).map(([y, v]) => `<tr><td>${y}</td><td>${v.n}</td><td class="${cls(v.f20)}">${fmt(v.f20)}</td><td>${v.w20}%</td><td>${v.stop}%</td><td class="${cls(v.f40)}">${fmt(v.f40)}</td></tr>`).join('') + `</table>
    <div style="font-weight:600;margin-top:12px;font-size:14px">급등 점수별</div>
    <table><tr><th>점수</th><th>신호</th><th>20일(손절 포함)</th><th>승률</th><th>15%↑ 도달</th><th>손절</th></tr>` +
    Object.entries(st).map(([k, v]) => `<tr><td>${names[k]}</td><td>${v.n}</td><td class="${cls(v.r20s)}">${fmt(v.r20s)}</td><td>${v.w20}%</td><td>${v.big}%</td><td>${v.stop}%</td></tr>`).join('') + '</table>';
}

function priceOf(e) { const q = D.live[e.s]; return q ? { p: q[0], t: `${q[2]} ${q[1]}` } : { p: e.px, t: `${D.asof ? D.asof.slice(5) : ''} 종가` } }
function card(e) {
  const pr = priceOf(e); const ret = (pr.p / e.entry - 1) * 100;
  const sb = D.stats && D.stats.strength[bucket(e.st)];
  const stop = e.entry * 0.85;
  const left = Math.max(0, 20 - e.held);
  const news = (e.news || []).map(n => `<a href="${esc(n.u)}" target="_blank" rel="noopener">${esc(n.k || n.t)}${n.k && n.k !== n.t ? `<br><small style="color:var(--mute)">${esc(n.t)}</small>` : ''} <small style="color:var(--mute)">· ${esc(n.s)} ${esc(n.d)}</small></a>`).join('');
  return `<div class="card"><div class="top"><div><span class="tk"><a href="https://finance.yahoo.com/quote/${e.s.replace('.', '-')}" target="_blank">${e.s}</a></span><span class="nm"> ${esc(e.n)}</span></div>
  <div class="big ${cls(ret)}">${fmt(ret)}</div></div>
  <div class="px">${esc(e.sec)} · ${esc(e.i)} · 실적 발표 ${e.rep_d.slice(5).replace('-', '/')} → 반응일 ${e.d0.slice(5).replace('-', '/')} (${e.held}거래일 전)</div>
  <div class="badges"><span class="b st">급등 점수 ${e.st}/6</span>${sb ? `<span class="b">과거 같은 점수 ${sb.n}건: 20일 평균 ${fmt(sb.r20s)}, 15%↑ 도달 ${sb.big}%, 손절 ${sb.stop}%</span>` : ''}</div>
  <div class="badges">${[[e.vol60 >= 35, `변동성 연 ${e.vol60 ?? '-'}%`], [e.r0 >= 10, `반응일 ${fmt(e.r0)}`], [e.rev >= 30, `매출 ${fmt(e.rev)}`], [e.sur >= 20, `서프라이즈 ${fmt(e.sur)}`], [e.vr >= 5, `거래량 ${e.vr}배`], [e.mo6 >= 50, `6개월 ${fmt(e.mo6)}`]].map(([ok, t], i) => `<span class="b ${ok ? 'ok' : ''}">${ok ? '✓' : '·'} ${'①②③④⑤⑥'[i]} ${t}</span>`).join('')}</div>
  <div class="badges">
    <span class="b ok">반응일 ${fmt(e.r0)}${e.gap ? ` (갭 ${fmt(e.gap)})` : ''}</span>
    <span class="b ok">EPS ${e.eps} vs 예상 ${e.est ?? '-'} (${fmt(e.sur)})</span>
    <span class="b ok">거래량 ${e.vr}배</span>
    <span class="b ok">매출 성장 ${fmt(e.rev)}</span>
    <span class="b ${e.hi52 > -3 ? 'ok' : ''}">52주 고가 대비 ${fmt(e.hi52)}</span>
  </div>
  <div class="plan">매수 기준가 <b>$${e.entry.toFixed(2)}</b> (반응일 종가) · 현재 <b>$${pr.p.toFixed(2)}</b> <small>(${esc(pr.t)})</small><br>
  매도 예정 <b>${e.exit20.slice(5).replace('-', '/')}</b> (20거래일${left ? `, ${left}거래일 남음` : ' 경과'}) · 더 길게 보면 ${e.exit40.slice(5).replace('-', '/')} (40거래일)<br>
  비상 손절 <b>$${stop.toFixed(2)}</b> (-15%) · 같은 기간 S&P 500 ${fmt(e.spx)}${e.ret20 != null ? ` · <b>20일 결과 ${fmt(e.ret20)}</b>` : ''}</div>
  ${e.held <= 2 ? '' : e.held < 20 ? `<div class="note" style="margin-top:6px">이미 ${e.held}거래일 지났습니다. 과거 성과는 반응일 종가 매수 기준이라, 지금 사면 남은 기간 기대 수익이 더 작습니다.</div>` : ''}
  <details><summary>관련 뉴스 (한국어 번역)</summary>${news || '<div class="note">저장된 뉴스 없음</div>'}
  <a href="https://news.google.com/search?q=${encodeURIComponent(e.n + ' earnings')}&hl=ko&gl=KR&ceid=KR:ko" target="_blank" rel="noopener">구글 뉴스에서 더 보기 →</a></details></div>`;
}

function render() {
  document.querySelectorAll('#tabs button').forEach(b => b.classList.toggle('on', b.dataset.t === TAB));
  const v = $('view');
  if (TAB === 'up') {
    if (!D.up.length) { v.innerHTML = '<div class="empty">앞으로 2주 안의 실적 발표 일정이 없습니다.</div>'; return }
    const by = {}; D.up.forEach(u => (by[u.d] = by[u.d] || []).push(u));
    v.innerHTML = `<p class="note" style="margin:10px 4px">발표 후 반응일에 신호 조건을 맞추면 '새 신호'에 올라옵니다. 매출 성장이 10% 이상인 회사만 신호가 될 수 있습니다.</p>` +
      Object.entries(by).map(([d, list]) => `<div class="panel"><div style="font-weight:700">${d.slice(5).replace('-', '/')} (${'일월화수목금토'[new Date(d).getDay()]})</div>
      ${list.map(u => `<div style="font-size:13.5px;margin-top:5px"><b>${u.s}</b> ${esc(u.n)} <span class="note">· ${esc(u.sec)} · ${u.when}${u.est != null ? ` · EPS 예상 ${u.est}` : ''}</span></div>`).join('')}</div>`).join('');
    return;
  }
  const list = D.sig.filter(e => (e.st ?? 0) >= minScore()).filter(e => TAB === 'new' ? e.held <= 2 : TAB === 'hold' ? e.held > 2 && e.held < 20 : e.held >= 20)
    .sort((a, b) => TAB === 'done' ? a.held - b.held : (b.st - a.st) || (a.held - b.held) || (b.r0 - a.r0));
  let head = '';
  if (TAB === 'new') head = `<p class="note" style="margin:10px 4px">최근 2거래일 안에 생긴 신호입니다. 급등 점수가 높은 순서입니다.</p>`;
  if (TAB === 'hold') head = `<p class="note" style="margin:10px 4px">신호 후 20거래일이 아직 안 지난 종목입니다. 매도 예정일까지 보유하는 것이 규칙입니다.</p>`;
  if (TAB === 'done') {
    const r = list.filter(e => e.ret20 != null).map(e => e.ret20);
    const avg = r.length ? r.reduce((a, x) => a + x, 0) / r.length : null;
    head = `<div class="panel" style="font-size:14px">최근 종료된 신호 ${r.length}개: 20일 평균 <b class="${cls(avg)}">${fmt(avg)}</b>, 수익 낸 비율 <b>${r.length ? Math.round(r.filter(x => x > 0).length / r.length * 100) : '-'}%</b> <span class="note">(이 사이트가 실제로 낸 최근 성과)</span></div>`;
  }
  v.innerHTML = head + (list.length ? list.map(card).join('') : `<div class="empty">${TAB === 'new' ? '최근 2거래일 안에 새 신호가 없습니다.<br>실적 시즌(1·4·7·10월 중순~다음 달 초)에 신호가 많이 나옵니다.' : '해당 종목이 없습니다.'}</div>`);
}

document.querySelectorAll('#tabs button').forEach(b => b.onclick = () => { TAB = b.dataset.t; render() });
init();
setInterval(async () => { const u = await get('updated.json'); if (u && u.t !== D.updT) init() }, 600000);
