// 스윙 레이더
const $ = id => document.getElementById(id);
const esc = t => String(t ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const BASE = location.protocol === 'file:' ? 'https://gohjunwon.github.io/swing/' : '';
const get = f => fetch(BASE + 'data/' + f + '?t=' + Date.now(), { cache: 'no-store' }).then(r => { if (!r.ok) throw f; return r.json() }).catch(() => null);
const fmt = (v, d = 1) => v == null ? '-' : (v > 0 ? '+' : '') + v.toFixed(d) + '%';
const cls = v => v > 0 ? 'pos' : v < 0 ? 'neg' : '';
const D = {}; let TAB = 'new';
const bucket = st => String(Math.min(3, st));
let ALL = false;  // false = 급등 점수 K점 이상만 (기본)
let HIDEW = false;  // true = 경고 붙은 신호 숨기기
// 손절 줄이기 검증에서 채택된 경고 (risk.json warn) — 진입가가 반응일 종가보다 문턱% 넘게 높으면 '추격 매수'
const CHASE_T = () => (D.risk && D.risk.warn && D.risk.warn.chase) ?? null;
function chaseOf(e) { if (e.wait) { const q = D.live[e.s]; const p = q ? q[0] : e.px; return p && e.entry ? (p / e.entry - 1) * 100 : null } return e.chase ?? null }
function warnsOf(e) { const t = CHASE_T(), c = chaseOf(e); return t != null && c != null && c > t ? [{ k: 'chase', txt: `⚠ 추격 매수: ${e.wait ? '지금 가격이' : '진입가가'} 반응일 종가보다 ${fmt(c)} 높음` }] : [] }
function warnBadges(e) { const w = warnsOf(e); if (!w.length) return ''; const f = D.risk && D.risk.filters.find(x => x.fam === 'chase'); const fl = f && f.all_test_flag; return `<div class="badges">${w.map(x => `<span class="b warn" title="과거 검증: 이런 신호는 손절이 더 잦았습니다">${esc(x.txt)}</span>`).join('')}${fl && fl.n ? `<span class="b">과거 이런 신호(검증 ${fl.n}건): 손절 ${fl.stop}%, 평균 ${fmt(fl.avg)}</span>` : ''}</div>` }
const K = () => (D.stats && D.stats.pick && D.stats.pick.k) || 3;
const minScore = () => ALL ? 0 : K();
// 급등 점수 특징 (학습 기간만으로 정한 문턱, stats.json score.feat)
const FEATS = () => (D.stats && D.stats.score && D.stats.score.feat) || [];
const FLABEL = { vol60: t => `평소 변동성 연 ${t}%↑`, r0: t => `반응일 +${t}%↑`, rev: t => `매출 성장 +${t}%↑`, sur: t => `EPS 서프라이즈 +${t}%↑`, vr: t => `거래량 ${t}배↑`, mo6: t => `최근 6개월 +${t}%↑`, gap: t => `반응일 시가 갭 +${t}%↑`, clv: t => `고가 근처 마감(${t}↑)`, hi52: t => `52주 고가 대비 ${t}%↑`, ma50: t => `50일 평균 대비 ${t}%↑`, pre20: t => `발표 전 20일 ${t}%↑` };
const FVAL = { vol60: e => `변동성 연 ${e.vol60 ?? '-'}%`, r0: e => `반응일 ${fmt(e.r0)}`, rev: e => `매출 ${fmt(e.rev)}`, sur: e => `서프라이즈 ${fmt(e.sur)}`, vr: e => `거래량 ${e.vr}배`, mo6: e => `6개월 ${fmt(e.mo6)}`, gap: e => `갭 ${fmt(e.gap)}`, clv: e => `마감 위치 ${e.clv}`, hi52: e => `52주 고가 ${fmt(e.hi52)}`, ma50: e => `50일선 ${fmt(e.ma50)}`, pre20: e => `발표 전 20일 ${fmt(e.pre20)}` };
const NUM = '①②③④⑤⑥';

async function init() {
  const [sig, up, live, stats, upd, reb, risk] = await Promise.all(['signals.json', 'upcoming.json', 'live.json', 'stats.json', 'updated.json', 'rebound.json', 'risk.json'].map(get));
  Object.assign(D, { sig: sig ? sig.sig : [], asof: sig && sig.asof, up: up || [], live: live ? live.q : {}, stats, updT: upd && upd.t, reb, risk });
  $('upd').textContent = upd ? '갱신 ' + new Date(upd.t).toLocaleString('ko-KR', { month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' }) : '데이터 준비 중';
  renderRule(); renderYears(); renderRisk(); render();
  if ($('allSc')) $('allSc').onchange = () => { ALL = $('allSc').checked; render() };
  if ($('hideW')) $('hideW').onchange = () => { HIDEW = $('hideW').checked; render() };
}

const RULE_OF = s => s.used || (s.adopted === 'old' ? s.old : s.new);
function row(lbl, v, x = '') { return v && v.n ? `<tr><td>${lbl}</td><td>${v.n}</td><td class="${cls(v.avg)}">${fmt(v.avg)}</td><td class="${cls(v.med)}">${fmt(v.med)}</td><td>${v.win}%</td><td class="${cls(v.ex)}">${fmt(v.ex, 2)}</td><td>${v.stop}%</td><td class="neg">${fmt(v.dd_worst)}</td>${x}</tr>` : '' }
const HEAD = '<tr><th></th><th>신호</th><th>평균</th><th>중앙값</th><th>승률</th><th>S&P 대비</th><th>손절</th><th>최대 낙폭</th></tr>';

function renderRule() {
  const s = D.stats; if (!s || !s.cmp) { $('rule').innerHTML = '<div class="note">규칙 성과 자료 준비 중</div>'; return }
  const R = RULE_OF(s), c = s.cmp[s.adopted], o = s.cmp.old, n = s.cmp.new;
  const ex = Object.entries(R.excl || {});
  const P = s.pick, k = K(), F = FEATS();
  const nAll = D.sig.length, nPick = D.sig.filter(e => (e.st ?? 0) >= k).length;
  const pt = P ? P.test : c.test, pr = P ? P.train : c.train;
  $('rule').innerHTML = `<div style="font-weight:700">신호 규칙 (실적 발표 ${s.events_pit.toLocaleString()}건, ${s.range[0].slice(0, 4)}~${s.range[1].slice(0, 4)}년)</div>
  <div style="font-size:13.5px;margin-top:6px;line-height:1.7">① 실적 발표 다음 반응일에 <b>+3% 이상 상승 마감</b> ② <b>EPS 예상치 상회</b> ③ 거래량 <b>평소의 2배 이상</b> ④ 그날 <b>고가 쪽에서 마감</b>(하루 범위의 위쪽 절반) ⑤ 발표 분기 <b>매출 1년 전보다 +10% 이상</b>${ex.length ? '<br>❌ 제외: 실적 발표 전 하락 추세(50일 평균 -10%·20일 -10%·52주 고가 -20%)' : ''}<br>
  ➕ 그중 <b>급등 점수 ${k}점 이상</b>만 보여 줍니다 (${F.length}가지 중 맞춘 개수: ${F.map((z, i) => `${NUM[i]} ${(FLABEL[z.f] || (t => z.f + ' ' + t))(z.t)}`).join(' ')})</div>
  <label class="note" style="display:block;margin-top:8px"><input type="checkbox" id="allSc"${ALL ? ' checked' : ''}> 전체 보기 (${k}점 미만 신호도 표시 · 지금 ${nPick}개 / 전체 ${nAll}개)</label>
  ${CHASE_T() != null ? `<label class="note" style="display:block;margin-top:4px"><input type="checkbox" id="hideW"${HIDEW ? ' checked' : ''}> ⚠ 경고 붙은 신호 숨기기 (추격 매수: 진입가가 반응일 종가보다 +${CHASE_T()}% 넘게 높음 — 과거에 손절이 더 잦았음)</label>` : ''}
  <div class="plan">📈 반응일(매출 공시가 더 늦으면 공시 다음 거래일) 종가 매수 → <b>${R.hold}거래일(약 4주, 휴장일 제외) 보유 후 매도</b>${R.stop ? ` · 비상 손절 <b>-${R.stop}%</b>(깬 다음 날 시가에 매도)` : ' · 손절 없음'}<br>
  <b>급등 점수 ${k}점 이상 · 검증 기간(${s.split.slice(0, 4)}년~, 점수·규칙 고를 때 안 본 기간)</b>: ${pt.n}건, 평균 <b>${fmt(pt.avg)}</b>, 중앙값 ${fmt(pt.med)}, 승률 <b>${pt.win}%</b>, 같은 기간 S&P 500보다 <b>${fmt(pt.ex, 2)}</b><br>
  학습 기간(~${+s.split.slice(0, 4) - 1}년): ${pr.n}건, 평균 ${fmt(pr.avg)}, 승률 ${pr.win}%, S&P 대비 ${fmt(pr.ex, 2)}<br>
  <span class="note">참고: 점수와 상관없이 모든 신호는 검증 기간 ${c.test.n}건, 평균 ${fmt(c.test.avg)}, 승률 ${c.test.win}%, S&P 대비 ${fmt(c.test.ex, 2)}</span><br>
  <span class="note">${pt.ex <= 0 ? `⚠️ 학습 기간만으로 정한 급등 점수 ${k}점 이상도 검증 기간에는 S&P 500을 이기지 못했습니다(${fmt(pt.ex, 2)}). 이 결과를 감추지 않고 그대로 보여 드립니다. 참고용으로만 보세요.` : pt.ex < 0.5 ? `⚠️ 검증 기간에는 S&P 500보다 거의 낫지 않았습니다(초과 ${fmt(pt.ex, 2)}). 소액·분산으로만 참고하세요.` : `검증 기간에도 S&P 500보다 평균 ${fmt(pt.ex, 2)} 나았습니다. 다만 검증 표본이 ${pt.n}건으로 적고 손절이 ${pt.stop}%나 나와, 소액·분산으로 참고하세요.`}</span></div>
  ${P && P.orig_test ? `<details style="margin-top:8px"><summary>급등 점수를 학습 기간만으로 다시 정한 이유</summary><p class="note" style="margin:6px 2px 0">처음 급등 점수(① 변동성 35%↑ ② 반응일 +10%↑ ③ 매출 30%↑ ④ 서프라이즈 20%↑ ⑤ 거래량 5배↑ ⑥ 6개월 +50%↑)는 <b>검증 기간까지 포함한 전체 기간</b>을 보고 만든 것이라, 검증 성과가 실제보다 좋게 나왔을 수 있습니다. 그래서 <b>${s.split.slice(0, 4)}년 이전(학습 기간) 신호만</b> 보고 특징과 문턱을 다시 정했습니다(후보 ${11}가지 × 문턱 3가지 중 S&P 대비 성과를 가장 많이 올린 것, 올리는 폭 +0.3%p 이상만, 각 1점).</p>
  <table><tr><th>${k}점 이상</th><th>신호</th><th>평균</th><th>승률</th><th>S&P 대비</th></tr>
  <tr><td>학습 기간만으로 정한 점수 · 학습</td><td>${P.train.n}</td><td class="${cls(P.train.avg)}">${fmt(P.train.avg)}</td><td>${P.train.win}%</td><td class="${cls(P.train.ex)}">${fmt(P.train.ex, 2)}</td></tr>
  <tr><td><b>학습 기간만으로 정한 점수 · 검증 (사용 중)</b></td><td>${P.test.n}</td><td class="${cls(P.test.avg)}">${fmt(P.test.avg)}</td><td>${P.test.win}%</td><td class="${cls(P.test.ex)}">${fmt(P.test.ex, 2)}</td></tr>
  <tr><td>처음 점수(전체 기간 보고 만듦) · 학습</td><td>${P.orig_train.n}</td><td class="${cls(P.orig_train.avg)}">${fmt(P.orig_train.avg)}</td><td>${P.orig_train.win}%</td><td class="${cls(P.orig_train.ex)}">${fmt(P.orig_train.ex, 2)}</td></tr>
  <tr><td>처음 점수 · 검증 (부풀려졌을 수 있음)</td><td>${P.orig_test.n}</td><td class="${cls(P.orig_test.avg)}">${fmt(P.orig_test.avg)}</td><td>${P.orig_test.win}%</td><td class="${cls(P.orig_test.ex)}">${fmt(P.orig_test.ex, 2)}</td></tr></table></details>` : ''}
  <details style="margin-top:8px"><summary>고치기 전 vs 후 (같은 사건, 같은 계산)</summary>
  <table>${HEAD}${row('전 규칙 · 학습', o.train)}${row('새 규칙 · 학습', n.train)}${row('전 규칙 · 검증', o.test)}${row('새 규칙 · 검증', n.test)}${row('아무 실적 종목 · 검증', s.base.test)}</table>${s.cmp_naive && s.realistic ? `<div class="note" style="margin-top:8px"><b>현실 보정 전 계산</b>(반응일 종가 진입·손절가 그대로 체결) — 실제보다 좋게 나왔던 값</div><table>${HEAD}${row('전 규칙 · 검증', s.cmp_naive.old.test)}${row('새 규칙 · 검증', s.cmp_naive.new.test)}</table><p class="note" style="margin:4px 2px 0">현실 보정: ① 매출은 SEC 분기 보고서가 나온 다음 거래일부터 알 수 있다고 보고 그날 종가 진입${s.lag ? `(반응일 당일 진입 가능 ${s.lag.same_day}%, 늦어지는 경우 중앙값 ${s.lag.med}거래일)` : ''} ② 손절은 손절선을 깬 다음 날 시가(갭 하락 반영) ③ 보유일은 NYSE 거래일 기준.</p>` : ''}
  <p class="note" style="margin:6px 2px 0">전 규칙: 하락 추세 제외 3가지 + 손절 -15%. 새 규칙: ${Object.keys(n && s.new.excl || {}).length ? '제외 3가지' : '제외 없음'} + ${s.new.stop ? '손절 -' + s.new.stop + '%' : '손절 없음'} (학습 기간 후보 6개 중 S&P 대비 성과로 고름, 검증에서 나쁘면 전 규칙 유지 → 이번엔 ${s.adopted === 'new' ? '새 규칙 채택' : '전 규칙 유지'}). 최대 낙폭은 보유 중 가장 깊이 빠진 정도(손절 전 장중 저가 기준).<br>
  <b>생존편향 보정</b>: 실적 발표 날짜에 실제로 S&P 500에 있던 종목만 셌습니다(${s.dropped_not_member.toLocaleString()}건 제외). 다만 그동안 지수에서 빠진 종목 ${s.gone_tickers}개의 과거 사건은 자료가 없어 빠져 있어, 실제 성과는 이보다 조금 나쁠 수 있습니다. 보정 전 검증 성과는 평균 ${fmt(c.nopit_test.avg)}·S&P 대비 ${fmt(c.nopit_test.ex, 2)}로 부풀려져 있었습니다.</p></details>`;
}
function renderRisk() {
  const R = D.risk, el = $('riskv'); if (!R || !el) { if ($('risk')) $('risk').style.display = 'none'; return }
  const B = R.baseline, k = K();
  const c = (v, b, lowGood) => v == null ? '-' : `<span class="${(lowGood ? v < b : v > b) ? 'pos' : (lowGood ? v > b : v < b) ? 'neg' : ''}">${v}</span>`;
  const cells = (x, b) => x && x.n ? `<td>${x.n}</td><td>${c(x.stop, b.stop, true)}%</td><td>${c(x.avg, b.avg)}%</td><td>${c(x.ex, b.ex)}%p</td>` : '<td colspan="4">-</td>';
  const head = `<tr><th rowspan="2">방법</th><th colspan="4">급등 점수 ${k}점↑ · 검증</th><th colspan="4">전체 신호 · 검증</th><th rowspan="2">채택</th></tr><tr><th>건수</th><th>손절</th><th>평균</th><th>S&P 대비</th><th>건수</th><th>손절</th><th>평균</th><th>S&P 대비</th></tr>`;
  const base = `<tr style="background:#f3f7f6"><td><b>지금 규칙(기준)</b></td>${cells(B.pick_test, B.pick_test)}${cells(B.all_test, B.all_test)}<td></td></tr>`;
  const FAM = { market: '① 시장 하락 추세', chase: '② 추격 매수', macro: '③ 거시 일정', mega: '④ 같은 업종 초대형주 실적', vol: '⑥ 변동성 큼' };
  const frows = R.filters.map(f => `<tr><td>${FAM[f.fam]}: '${esc(f.label)}' 신호 빼기<br><small class="note">검증 신호의 ${f.share_test}%에 해당${f.train_ok ? '' : ' · 학습 기간에서도 조건 못 맞춤'}</small></td>${cells(f.pick_test, B.pick_test)}${cells(f.all_test, B.all_test)}<td>${f.adopt ? '<b class="pos">채택(경고)</b>' : '✗'}</td></tr>`).join('');
  const erows = R.exits.filter(e => !e.label.includes('지금')).map(e => `<tr><td>⑦ ${esc(e.label)}</td>${cells(e.pick_test, B.pick_test)}${cells(e.all_test, B.all_test)}<td>${e.adopt ? '<b class="pos">채택</b>' : '✗'}</td></tr>`).join('');
  const H = R.half, hp = H.pick_test, ha = H.all_test;
  el.innerHTML = `<p class="note" style="margin:4px 2px 8px">손절을 줄일 방법 후보를 시험했습니다. <b>문턱은 학습 기간(~2022년)만 보고 고르고</b>, 고를 때 안 본 <b>검증 기간(2023년~)</b>에서 <b>손절 비율이 줄고 평균·S&P 대비 수익이 줄지 않을 때만</b>(급등 점수 ${k}점↑와 전체 신호 둘 다) 채택했습니다. 손절 = 20거래일 보유 중 실제로 -15% 손절 매도한 비율. 초록 = 기준보다 좋음, 빨강 = 나쁨.</p>
  <div style="overflow-x:auto"><table style="font-size:12px">${head}${base}${frows}${erows}</table></div>
  <p class="note" style="margin:8px 2px 0"><b>⑤ 실적 발표 뒤 애널리스트 전망(가이던스) 변화</b>: ${esc(R.guidance)}.<br>
  <b>⑥ 변동성 큰 종목 절반만 사기</b>: 검증 기간 ${k}점↑ 중 변동성 큰 종목 ${hp.nvol}/${hp.n}건의 손절 비율 ${hp.vol_stop}%(전체 신호에선 ${ha.vol_stop}%). 절반만 사면 손절로 잃은 돈은 ${hp.eq_stoploss} → ${hp.half_stoploss}로 줄지만, 전체 손익도 ${hp.eq_sum} → ${hp.half_sum}(투자금 1당 평균 ${fmt(hp.eq_per, 2)} → ${fmt(hp.half_per, 2)})로 줄었습니다. 변동성 큰 종목이 손절도 잦지만 더 많이 올라서, 비중을 줄이면 손해였습니다(단위: 종목당 투자금 1을 100으로 본 % 합계).<br>
  <b>⑦ 청산 방법</b>: 학습 기간에서는 지금 방식(장중 -15% 손절)이 S&P 대비 수익이 가장 좋아 바꾸지 않았습니다. '손절 -20%'나 '종가 기준 -15%'는 검증 기간엔 조금 나았지만 학습 기간에선 조금 나빠(차이 0.1%p 안팎) 채택 근거가 약합니다. 손절 선을 넓히면 손절 횟수는 당연히 줄지만, 한 번 잃을 때 더 크게 잃습니다.<br>
  <b>채택: ② 추격 매수 경고</b> — 매출 공시를 기다리는 동안 이미 반응일 종가보다 +${R.warn && R.warn.chase}% 넘게 오른 뒤 진입하는 신호. 신호를 지우지 않고 카드에 '⚠' 표시만 하며, 위 '경고 붙은 신호 숨기기'로 가릴 수 있습니다. 검증 표본이 적어(${k}점↑ ${B.pick_test.n}건) 앞으로 달라질 수 있습니다.</p>`;
}
function renderYears() {
  const s = D.stats; if (!s || !s.cmp) return;
  const o = s.cmp.old.years, n = s.cmp[s.adopted].years, sp = s.split.slice(0, 4), py = (s.pick && s.pick.years) || {}, k = K();
  $('years').innerHTML = `<table><tr><th>연도</th><th>${k}점↑ 평균</th><th>승률</th><th>건수</th><th>전체 신호</th><th>건수</th><th>전 규칙</th></tr>` +
    Object.keys(n).map(y => { const p = py[y]; return `<tr${y >= sp ? ' style="background:#f3f7f6"' : ''}><td>${y}${y >= sp ? ' 검증' : ''}</td><td class="${cls(p && p.avg)}">${p && p.n ? fmt(p.avg) : '-'}</td><td>${p && p.n ? p.win + '%' : '-'}</td><td>${p ? p.n : 0}</td><td class="${cls(n[y].avg)}">${fmt(n[y].avg)}</td><td>${n[y].n}</td><td class="${cls(o[y] && o[y].avg)}">${o[y] ? fmt(o[y].avg) : '-'}</td></tr>` }).join('') + `</table>
    <p class="note" style="margin:4px 2px 0">${k}점↑ = 사이트에 기본으로 보이는 신호(학습 기간만으로 정한 급등 점수). 한 해 건수가 적어 해마다 크게 흔들립니다.</p>
    <div style="font-weight:600;margin-top:12px;font-size:14px">급등 점수별 (점수 이상)</div>
    <table><tr><th>점수</th><th>학습 평균</th><th>학습 S&P 대비</th><th>검증 평균</th><th>검증 S&P 대비</th><th>검증 건수</th></tr>` +
    Object.entries(s.strength).filter(([, v]) => v.test && v.test.n).map(([k, v]) => `<tr${+k === K() ? ' style="font-weight:700"' : ''}><td>${k}점↑</td><td class="${cls(v.train.avg)}">${fmt(v.train.avg)}</td><td class="${cls(v.train.ex)}">${fmt(v.train.ex, 2)}</td><td class="${cls(v.test.avg)}">${fmt(v.test.avg)}</td><td class="${cls(v.test.ex)}">${fmt(v.test.ex, 2)}</td><td>${v.test.n}</td></tr>`).join('') + '</table>' + peakTable();
}
// 예상 고점 시기: 과거 같은 신호(같은 급등 점수대)에서 진입 → 20거래일 안 최고가까지 걸린 거래일
function addBD(d, n) { const H = new Set((D.stats && D.stats.holidays) || []); const x = new Date(d + 'T12:00:00'); const iso = () => `${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, '0')}-${String(x.getDate()).padStart(2, '0')}`; while (n > 0) { x.setDate(x.getDate() + 1); if (x.getDay() % 6 && !H.has(iso())) n-- } return `${x.getMonth() + 1}/${x.getDate()}` }  // NYSE 휴장일 반영
function peakOf(st) { const P = D.stats && D.stats.peak; return P ? ((st >= K() && P.pick) || P[bucket(st)] || P.all) : null }
function peakTxt(p) { return p.exact ? `중앙값 ${p.q50[0]}거래일째, 25~75%는 ${p.q25[0]}~${p.q75[1]}일` : `중앙값이 든 구간 ${p.q50[0]}~${p.q50[1]}거래일째(${p.share[p.q50[0] + '~' + p.q50[1]]}%), 25~75%는 ${p.q25[0]}~${p.q75[1]}일` }
function peakTable() {
  const P = D.stats.peak; if (!P || !P.all) return '';
  const names = { pick: `<b>${K()}점 이상 (기본 목록)</b>`, 0: '0점', 1: '1점', 2: '2점', 3: '3점 이상', all: '전체 신호' };
  return `<div style="font-weight:600;margin-top:12px;font-size:14px">최고가까지 걸린 기간 (진입 후 20거래일 안)</div>
  <table><tr><th>점수</th><th>표본</th><th>1~5일</th><th>6~10일</th><th>11~20일</th><th>오른 적 없음</th></tr>` +
    ['pick', 'all', '0', '1', '2', '3'].filter(k => P[k] && !(k === '3' && P.pick && K() === 3)).map(k => { const p = P[k]; return `<tr><td>${names[k]}</td><td>${p.n}</td>${p.share ? ['1~5', '6~10', '11~20'].map(b => `<td>${p.share[b]}%</td>`).join('') : `<td colspan="3">${peakTxt(p)}</td>`}<td>${p.nohigh}%</td></tr>` }).join('') +
    `</table><p class="note" style="margin:5px 2px 0">${P.all.exact ? '과거 신호에서 진입 후 최고가가 나온 거래일의 분포입니다(NYSE 거래일 기준). 카드의 예상 고점 시기는 그 종목 점수대의 값을 씁니다. 추정치일 뿐 보장이 아닙니다.' : '추정치입니다. 지금 자료로는 1~5·6~10·11~20일 구간만 알 수 있어 날짜 범위가 넓습니다(매달 연구 갱신 후 정확한 날로 바뀜).'}</p>`;
}

function priceOf(e) { const q = D.live[e.s]; return q ? { p: q[0], t: `${q[2]} ${q[1]}` } : { p: e.px, t: `${D.asof ? D.asof.slice(5) : ''} 종가` } }
function card(e) {
  if (e.wait) return waitCard(e);
  const D0 = e.din || e.d0;
  const pr = priceOf(e); const ret = (pr.p / e.entry - 1) * 100;
  const sb = D.stats && D.stats.strength && D.stats.strength[bucket(e.st)] && D.stats.strength[bucket(e.st)].test;
  const SL = D.stats && D.stats.cmp ? RULE_OF(D.stats).stop : 20;
  const stop = e.entry * (1 - SL / 100);
  const pk = peakOf(e.st ?? 0);
  const left = Math.max(0, 20 - e.held);
  const news = (e.news || []).map(n => `<a href="${esc(n.u)}" target="_blank" rel="noopener">${esc(n.k || n.t)}${n.k && n.k !== n.t ? `<br><small style="color:var(--mute)">${esc(n.t)}</small>` : ''} <small style="color:var(--mute)">· ${esc(n.s)} ${esc(n.d)}</small></a>`).join('');
  return `<div class="card"><div class="top"><div><span class="tk"><a href="https://finance.yahoo.com/quote/${e.s.replace('.', '-')}" target="_blank">${e.s}</a></span><span class="nm"> ${esc(e.n)}</span></div>
  <div class="big ${cls(ret)}">${fmt(ret)}</div></div>
  <div class="px">${esc(e.sec)} · ${esc(e.i)} · 실적 발표 ${e.rep_d.slice(5).replace('-', '/')} → 반응일 ${e.d0.slice(5).replace('-', '/')}${e.din && e.din !== e.d0 ? ` → 매출 공시 뒤 진입 ${e.din.slice(5).replace('-', '/')}` : ''} (진입 ${e.held}거래일 전)</div>
  <div class="badges"><span class="b st">급등 점수 ${e.st}/${FEATS().length || 6}</span>${sb && sb.n ? `<span class="b">검증 기간 ${bucket(e.st)}점 이상 ${sb.n}건: 평균 ${fmt(sb.avg)}, 승률 ${sb.win}%, S&P 대비 ${fmt(sb.ex, 2)}</span>` : ''}</div>
  <div class="badges">${FEATS().map((z, i) => { const ok = e[z.f] != null && e[z.f] >= z.t; return `<span class="b ${ok ? 'ok' : ''}" title="${esc((FLABEL[z.f] || (t => z.f + ' ' + t))(z.t))}">${ok ? '✓' : '·'} ${NUM[i]} ${(FVAL[z.f] || (x => z.f + ' ' + x[z.f]))(e)}</span>` }).join('')}</div>
  ${warnBadges(e)}
  <div class="badges">
    <span class="b ok">반응일 ${fmt(e.r0)}${e.gap ? ` (갭 ${fmt(e.gap)})` : ''}</span>
    <span class="b ok">EPS ${e.eps} vs 예상 ${e.est ?? '-'} (${fmt(e.sur)})</span>
    <span class="b ok">거래량 ${e.vr}배</span>
    <span class="b ok">매출 성장 ${fmt(e.rev)}</span>
    <span class="b ${e.hi52 > -3 ? 'ok' : ''}">52주 고가 대비 ${fmt(e.hi52)}</span>
  </div>
  <div class="plan">매수 기준가 <b>$${e.entry.toFixed(2)}</b> (${e.din && e.din !== e.d0 ? '매출 공시 다음 거래일' : '반응일'} 종가) · 현재 <b>$${pr.p.toFixed(2)}</b> <small>(${esc(pr.t)})</small><br>
  매도 예정 <b>${e.exit20.slice(5).replace('-', '/')}</b> (20거래일${left ? `, ${left}거래일 남음` : ' 경과'}) · 더 길게 보면 ${e.exit40.slice(5).replace('-', '/')} (40거래일)<br>
  비상 손절 <b>$${stop.toFixed(2)}</b> (-${SL}%)${pk ? `<br>예상 고점 시기 <b>${addBD(D0, pk.q50[0])}~${addBD(D0, pk.q50[1])}</b> 무렵${e.held >= pk.q50[1] ? ' <b style="color:var(--warn)">(이미 지남)</b>' : e.held >= pk.q50[0] ? ' <b style="color:var(--warn)">(지금 그 구간)</b>' : ''} (넓게 ${addBD(D0, pk.q25[0])}~${addBD(D0, pk.q75[1])}) <small>(과거 비슷한 신호 ${pk.n}건 기준 ${peakTxt(pk)} · 추정)</small>` : ''} · 같은 기간 S&P 500 ${fmt(e.spx)}${e.ret20 != null ? ` · <b>20일 결과 ${fmt(e.ret20)}</b>` : ''}</div>
  ${e.held <= 2 ? '' : e.held < 20 ? `<div class="note" style="margin-top:6px">이미 ${e.held}거래일 지났습니다. 과거 성과는 진입일 종가 매수 기준이라, 지금 사면 남은 기간 기대 수익이 더 작습니다.</div>` : ''}
  <details><summary>관련 뉴스 (한국어 번역)</summary>${news || '<div class="note">저장된 뉴스 없음</div>'}
  <a href="https://news.google.com/search?q=${encodeURIComponent(e.n + ' earnings')}&hl=ko&gl=KR&ceid=KR:ko" target="_blank" rel="noopener">구글 뉴스에서 더 보기 →</a></details></div>`;
}

function waitCard(e) {
  return `<div class="card"><div class="top"><div><span class="tk"><a href="https://finance.yahoo.com/quote/${e.s.replace('.', '-')}" target="_blank">${e.s}</a></span><span class="nm"> ${esc(e.n)}</span></div><div class="big"><span class="b warn">공시 대기</span></div></div>
  <div class="px">${esc(e.sec)} · 실적 발표 ${e.rep_d.slice(5).replace('-', '/')} → 반응일 ${e.d0.slice(5).replace('-', '/')} ${fmt(e.r0)}, 거래량 ${e.vr}배, EPS ${fmt(e.sur)}</div>
  ${warnBadges(e)}
  <div class="plan">⏳ 다른 조건은 모두 맞췄고, <b>분기 매출 성장(+10%↑)</b>은 SEC 분기 보고서(10-Q/10-K)가 나와야 확인됩니다.${e.rk ? ` 공시됨(${e.rk}) → 다음 거래일 종가에 진입.` : ' 공시되고 매출 성장이 +10% 이상이면, 공시 다음 거래일 종가에 신호가 됩니다.'}<br><span class="note">과거 성과도 같은 기준(매출을 실제로 알 수 있는 날 진입)으로 계산했습니다.</span></div></div>`;
}

function render() {
  document.querySelectorAll('#tabs button').forEach(b => b.classList.toggle('on', b.dataset.t === TAB));
  const v = $('view');
  $('rule').style.display = TAB === 'reb' ? 'none' : '';
  if (TAB === 'reb') { renderReb(v); return }
  if (TAB === 'up') {
    if (!D.up.length) { v.innerHTML = '<div class="empty">앞으로 2주 안의 실적 발표 일정이 없습니다.</div>'; return }
    const by = {}; D.up.forEach(u => (by[u.d] = by[u.d] || []).push(u));
    v.innerHTML = `<p class="note" style="margin:10px 4px">발표 후 반응일에 신호 조건을 맞추면 '새 신호'에 올라옵니다. 매출 성장이 10% 이상인 회사만 신호가 될 수 있습니다.</p>` +
      Object.entries(by).map(([d, list]) => `<div class="panel"><div style="font-weight:700">${d.slice(5).replace('-', '/')} (${'일월화수목금토'[new Date(d).getDay()]})</div>
      ${list.map(u => `<div style="font-size:13.5px;margin-top:5px"><b>${u.s}</b> ${esc(u.n)} <span class="note">· ${esc(u.sec)} · ${u.when}${u.est != null ? ` · EPS 예상 ${u.est}` : ''}</span></div>`).join('')}</div>`).join('');
    return;
  }
  const list = D.sig.filter(e => (e.st ?? 0) + (e.wait && e.rev == null && FEATS().some(z => z.f === 'rev') ? 1 : 0) >= minScore()).filter(e => !(HIDEW && warnsOf(e).length)).filter(e => TAB === 'new' ? (e.wait || e.held <= 2) : e.wait ? false : TAB === 'hold' ? e.held > 2 && e.held < 20 : e.held >= 20)
    .sort((a, b) => TAB === 'done' ? a.held - b.held : (b.st - a.st) || (a.held - b.held) || (b.r0 - a.r0));
  let head = '';
  const tag = ALL ? '전체 신호' : `급등 점수 ${K()}점 이상`;
  if (TAB === 'new') head = `<p class="note" style="margin:10px 4px">최근 2거래일 안에 생긴 신호입니다(${tag}). 급등 점수가 높은 순서입니다.</p>`;
  if (TAB === 'hold') head = `<p class="note" style="margin:10px 4px">신호 후 20거래일이 아직 안 지난 종목입니다(${tag}). 매도 예정일까지 보유하는 것이 규칙입니다.</p>`;
  if (TAB === 'done') {
    const r = list.filter(e => e.ret20 != null).map(e => e.ret20);
    const avg = r.length ? r.reduce((a, x) => a + x, 0) / r.length : null;
    head = `<div class="panel" style="font-size:14px">최근 종료된 신호(${tag}) ${r.length}개: 20일 평균 <b class="${cls(avg)}">${fmt(avg)}</b>, 수익 낸 비율 <b>${r.length ? Math.round(r.filter(x => x > 0).length / r.length * 100) : '-'}%</b> <span class="note">(이 사이트가 실제로 낸 최근 성과)</span></div>`;
  }
  v.innerHTML = head + (list.length ? list.map(card).join('') : `<div class="empty">${TAB === 'new' ? '최근 2거래일 안에 새 신호가 없습니다.<br>실적 시즌(1·4·7·10월 중순~다음 달 초)에 신호가 많이 나옵니다.' : '해당 종목이 없습니다.'}${ALL ? '' : `<br><span class="note">${K()}점 미만 신호는 숨겨져 있습니다. 위 '전체 보기'를 켜면 보입니다.</span>`}</div>`);
}

function renderReb(v) {
  const R = D.reb; const hist = R ? R.hist : [];
  const tradingDaysSince = d => { let n = 0; const x = new Date(d); const end = new Date(R.asof); while (x < end) { x.setDate(x.getDate() + 1); if (x.getDay() % 6) n++ } return n };
  const today = hist.filter(h => h.d === R.asof), open = hist.filter(h => h.d !== R.asof && h.ret5 == null), done = hist.filter(h => h.ret5 != null);
  const avg = a => a.length ? a.reduce((s, x) => s + x, 0) / a.length : null;
  const row = h => { const q = D.live[h.s]; const px = q ? q[0] : h.now; const r = (px / h.entry - 1) * 100;
    return `<div class="card"><div class="top"><div><span class="tk"><a href="https://finance.yahoo.com/quote/${h.s.replace('.', '-')}" target="_blank">${h.s}</a></span><span class="nm"> ${esc(h.n)}</span></div><div class="big ${cls(h.ret5 ?? r)}">${fmt(h.ret5 ?? r)}</div></div>
    <div class="px">${esc(h.sec)} · 신호일 ${h.d.slice(5).replace('-', '/')}${h.prov ? ' <b style="color:var(--warn)">(장중 예비 신호 — 종가에 확정)</b>' : ''}</div>
    <div class="badges"><span class="b ok">20일 ${fmt(h.r20)}</span><span class="b ok">5일 ${fmt(h.r5)}</span><span class="b ok">3일 연속 하락</span><span class="b ok">하루 변동 ${h.atr}%</span><span class="b">60일선 대비 ${fmt(h.ma60)}</span></div>
    <div class="plan">매수 기준 <b>$${h.entry.toFixed(2)}</b> (신호일 종가) · 현재 <b>$${px.toFixed(2)}</b>${q ? ` <small>(${esc(q[2])} ${esc(q[1])})</small>` : ''}<br>매도 <b>${h.exit.slice(5).replace('-', '/')} 종가</b> (5거래일 보유 · 휴장일이 끼면 그만큼 뒤로)${h.ret5 != null ? ` · <b>5일 결과 ${fmt(h.ret5)}</b>` : ''}</div>
    <details><summary>폭락 이유 확인하기</summary><a href="https://news.google.com/search?q=${encodeURIComponent(h.n + ' stock')}&hl=ko&gl=KR&ceid=KR:ko" target="_blank" rel="noopener">구글 뉴스에서 최근 기사 보기 →</a><div class="note" style="margin-top:4px">파산·회계 부정·소송 같은 회사 자체 문제라면 반등하지 않을 수 있으니 꼭 확인하세요.</div></details></div>` };
  const dr = done.map(h => h.ret5);
  v.innerHTML = `<div class="panel"><div style="font-weight:700">급락 반등 규칙 (1주 단기, 1주 +10% 상승 종목의 공통점 조합)</div>
  <div style="font-size:13.5px;margin-top:6px;line-height:1.7">① 최근 20일 <b>-30% 이상</b> 폭락 ② 최근 5일 <b>-10% 이상</b> 하락 ③ <b>3일 연속 하락</b> ④ 평소 하루 변동폭(ATR) <b>6% 이상</b></div>
  <div class="plan">📉→📈 신호일 <b>종가 무렵 매수</b> → <b>5거래일 뒤 종가에 매도</b> (익절·손절 없이)<br>
  2022~2026년 검증: 평균 <b>+5.3%</b>, 수익 낸 비율 <b>67%</b>, 중간값 +4.2% · 아무 종목이나 5일 보유하면 평균 +0.4%<br>
  다음날 시가에 사면 평균 +4.4%, 승률 64%로 조금 낮아집니다.<br>
  <span class="note">조건 1,800여 가지 × 매도 방법 36가지를 2016~2021년으로 고르고 2022~2026년으로 확인. 손절(-10%·-15%)과 익절(+10%·+15%)은 모두 평균 수익을 낮춰 쓰지 않습니다. 10번 중 1번은 -9% 이상 손실이 나고, 신호는 시장 급락기에 몰려 나옵니다(평균 주 1.5건, 10년 중 약 130주). 한 종목 비중을 작게 나눠 담는 것이 좋습니다.</span></div></div>
  <h2>오늘 신호 ${R ? `(${R.asof.slice(5).replace('-', '/')})` : ''}</h2>${today.length ? today.map(row).join('') : '<div class="empty">오늘은 조건을 맞춘 종목이 없습니다. 시장이 크게 흔들릴 때 신호가 나옵니다.</div>'}
  <h2>보유 중 (매도일 전)</h2>${open.length ? open.map(row).join('') : '<div class="empty">없음</div>'}
  <h2>최근 종료 ${dr.length ? `— 평균 <span class="${cls(avg(dr))}">${fmt(avg(dr))}</span>, 수익 ${Math.round(dr.filter(x => x > 0).length / dr.length * 100)}%` : ''}</h2>${done.length ? done.slice(0, 30).map(row).join('') : '<div class="empty">아직 없음</div>'}`;
}

document.querySelectorAll('#tabs button').forEach(b => b.onclick = () => { TAB = b.dataset.t; render() });
init();
setInterval(async () => { const u = await get('updated.json'); if (u && u.t !== D.updT) init() }, 600000);
