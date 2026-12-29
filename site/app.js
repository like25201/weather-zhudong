"use strict";
const $ = id => document.getElementById(id);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const NA = "無資料";
const HOME = [24.736, 121.090];
const state = {obs:null, fc:null, rain:null, ty:null, acc:null, nc:null, rmode:"past", frame:0, hour:"temp", el:"temp", range:"today", wind:"wind", hist:[], snap:null, loc:null, towns:[], qpfStart:null, qpfGroup:null};
try {                       // 儲存空間不可用就維持竹東
  const v = JSON.parse(localStorage.getItem("loc"));
  if (v && v.county && v.town && /^c\d\d\.json$/.test(v.file) && isFinite(v.lat) && isFinite(v.lon)) state.loc = v;
} catch {}
const here = () => state.loc ? [state.loc.lat, state.loc.lon] : HOME;
const hereName = () => state.loc ? state.loc.town : "竹東鎮";
const shortName = () => state.loc ? state.loc.county + state.loc.town : "竹東";
const fromHere = s => state.loc ? Math.round(distKm([s.lat,s.lon], here())*10)/10 : s.km;

/* ---------- 時間（一律台灣時間） ---------- */
const parts = iso => {
  const d = new Date(Date.parse(iso) + 8*3600e3);
  return {md:`${d.getUTCMonth()+1}/${d.getUTCDate()}`, hm:`${String(d.getUTCHours()).padStart(2,"0")}:${String(d.getUTCMinutes()).padStart(2,"0")}`,
          h:d.getUTCHours(), wd:"日一二三四五六"[d.getUTCDay()], day:d.toISOString().slice(0,10)};
};
const stamp = iso => iso ? `${parts(iso).md} ${parts(iso).hm}` : NA;
const ageMin = iso => (Date.now() - Date.parse(iso)) / 60000;

/* ---------- 數值顯示 ---------- */
const f1 = v => v == null ? NA : v === "T" ? "雨跡" : (+v).toFixed(1);
const unit = (v,u) => v == null ? NA : v === "T" ? "雨跡" : `${(+v).toFixed(1)}${u}`;
const compass = d => d == null ? "" : d === 990 ? "風向不定" : ["北","北北東","東北","東北東","東","東南東","東南","南南東","南","南南西","西南","西南西","西","西北西","西北","北北西"][Math.round(d/22.5)%16] + "風";

/* ---------- 載入 ---------- */
/* 其他鄉鎮的預報；讀不到就顯示無資料，不能拿竹東的頂替 */
async function townForecast(loc) {
  try {
    const r = await fetch(`data/towns/${loc.file}?t=${Date.now()}`, {cache:"no-store"});
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    const c = await r.json(), t = c.county === loc.county ? c.towns[loc.town] : null;
    if (!t) throw new Error("找不到這個鄉鎮");
    if (ageMin(c.fetched) > 12*60) throw new Error("鄉鎮預報超過 12 小時沒更新");
    return {hourly:{ok:true, fetched:c.fetched, data:t.hourly, id:c.ids[0]}, weekly:{ok:true, fetched:c.fetched, data:t.weekly, id:c.ids[1]}, built:c.fetched, town:true};
  } catch (e) {
    const bad = {ok:false, error:e.message, fetched:new Date().toISOString()};
    return {hourly:bad, weekly:bad, town:true};
  }
}
let loadSeq = 0;
async function load() {
  const seq = ++loadSeq, loc = state.loc;
  const problems = [];
  const get = async name => {
    try {
      const r = await fetch(`data/${name}?t=${Date.now()}`, {cache:"no-store"});
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      return await r.json();
    } catch (e) { problems.push(`讀不到 ${name}（${e.message}）`); return null; }
  };
  const [obs, fc, rain, ty, tw] = await Promise.all([get("obs.json"), loc ? townForecast(loc) : get("forecast.json"), get("rain.json"), get("typhoon.json"), loc ? get("rain_tw.json") : null]);
  if (seq !== loadSeq) return;           // 期間又換了地點
  [state.obs, state.fc, state.rain, state.ty, state.tw] = [obs, fc, rain, ty, tw];
  try {                       // 還沒有紀錄時不算錯誤
    const r = await fetch(`data/accuracy.json?t=${Date.now()}`, {cache:"no-store"});
    state.acc = r.ok ? await r.json() : null;
  } catch { state.acc = null; }
  try {                       // 剛啟用時還沒有快照
    const r = await fetch(`data/hist/index.json?t=${Date.now()}`, {cache:"no-store"});
    state.hist = r.ok ? await r.json() : [];
  } catch { state.hist = []; }
  try {                       // P2-1：極短時外推（nowcast.json 由 radar.py 產出）；沒有就隱藏文字卡
    const r = await fetch(`data/nowcast.json?t=${Date.now()}`, {cache:"no-store"});
    state.nc = r.ok ? await r.json() : null;
  } catch { state.nc = null; }
  if (seq !== loadSeq) return;
  const sections = [["觀測站", state.obs?.weather], ["雨量站", state.obs?.rain], ["逐時預報", state.fc?.hourly], ["一週預報", state.fc?.weekly], ["回波格點", state.rain?.radar], ["1 小時預報", state.rain?.qpf], ["回放圖", state.rain?.frames], ...(loc ? [["全台回波格點", state.tw?.radar], ["全台1小時預報", state.tw?.qpf]] : []), ["颱風", state.ty?.typhoon], ["降雨預報圖", state.ty?.maps]];
  for (const [n,s] of sections) if (s && !s.ok) problems.push(`${n}抓取失敗：${s.error}（${stamp(s.fetched)}）`);
  for (const [n,s] of sections) if (s && s.ok && s.stale) problems.push(`${n}本輪抓取失敗，顯示舊資料（${stamp(s.fetched)}）`);
  const last = state.rain?.frames?.ok ? state.rain.frames.data.frames.at(-1) : null;
  if (last && ageMin(last.time) > 40) problems.push(`雷達回放圖停在 ${stamp(last.time)}，氣象署來源可能停更。`);
  for (const [n, sec] of [["氣象站", state.obs?.weather], ["雨量站", state.obs?.rain]]) {
    const newest = sec?.ok ? Math.max(...sec.data.map(x => Date.parse(x.time) || 0)) : null;
    if (newest && (Date.now() - newest) / 60000 > 90)
      problems.push(`${n}觀測停在 ${stamp(new Date(newest).toISOString())}，氣象署開放資料可能停更。`);
  }
  const built = state.obs?.built || (state.fc?.town ? null : state.fc?.built);
  if (built && ageMin(built) > 45) problems.push(`資料已超過 ${Math.floor(ageMin(built))} 分鐘沒更新（最後更新 ${stamp(built)}），排程可能停了。`);
  $("diag").hidden = !problems.length;
  $("diag").textContent = problems.join("\n");
  render();
}

function render() {
  for (const f of [renderHeadline, renderAccuracy, renderTyphoon, renderMaps, renderRainLine, renderRadar, renderNowcast, renderNow, renderWear, renderHourly, renderWeek, renderObs, renderMorning]) {
    try { f(); } catch (e) { $("diag").hidden = false; $("diag").textContent += `\n畫面錯誤 ${f.name}：${e.message}`; console.error(e); }
  }
}

/* ---------- 目前天氣 ---------- */
const fresh = s => s.time && ageMin(s.time) <= 180;
const stations = () => (state.obs?.weather?.data || []).filter(fresh);
const rains = () => (state.obs?.rain?.data || []).filter(fresh);

function renderNow() {
  const near = stations().map(s => ({...s, km:fromHere(s)})).sort((a,b) => a.km - b.km);
  const county = state.loc?.county || "新竹縣";
  const s = near.find(x => x.town === hereName() && x.county === county && x.temp != null) || near.find(x => x.temp != null && x.km <= 20);
  const r = rains().map(s => ({...s, km:fromHere(s)})).sort((a,b) => a.km - b.km).find(x => x.h1 != null && x.km <= 20);
  if (!s) { $("now").innerHTML = `<div class="big">${NA}</div><div>${esc(shortName())}附近 20 公里內沒有 3 小時內的氣溫觀測</div>`; return; }
  $("now").innerHTML = `
    <div>${esc(s.name)}站・距${esc(hereName())} ${s.km} 公里・觀測 ${stamp(s.time)}</div>
    <div class="big">${s.temp.toFixed(1)}°</div>
    <div>${esc(s.wx || "")}</div>
    <div class="grid">
      <div><small>濕度</small><b>${s.rh == null ? NA : Math.round(s.rh)+"%"}</b></div>
      <div><small>風速 m/s</small><b>${f1(s.wind)}</b><small>${compass(s.wdir)}</small></div>
      <div><small>今日雨量 mm</small><b>${f1(s.today)}</b><small>${esc(s.name)}站</small></div>
      <div><small>1 小時雨量 mm</small><b>${f1(r?.h1)}</b><small>${r ? esc(r.name)+"站" : NA}</small></div>
      <div><small>氣壓 hPa</small><b>${f1(s.pres)}</b></div>
    </div>`;
}

/* ---------- 出門準備（門檻為本頁自訂，依未來 12 小時鄉鎮預報） ---------- */
function advice(at_, pops, winds, popFrom) {
  if (!at_.length) return null;
  const lo = Math.min(...at_), hi = Math.max(...at_);
  const tips = [`體感 ${lo}–${hi}°`];              // 只講事實（溫度、雨、風），不寫穿什麼、帶什麼（任務 20261230-01）
  const pop = pops.length ? Math.max(...pops) : null;
  if (pop == null) tips.push("降雨機率無資料");
  if (!winds.length) tips.push("風速無資料");
  // 只講降雨事實（機率＋時段），不寫帶傘／帶雨具（任務 20261229-01，瓜瓜 12/29 09:11 裁決）
  if (pop >= 30) tips.push(popFrom ? `${popFrom}起降雨機率 ${pop}%` : `降雨機率 ${pop}%`);
  if (winds.length && Math.max(...winds) >= 8) tips.push(`風速最高 ${Math.max(...winds)} m/s`);
  return {lo, hi, pop, tips};
}
function renderWear() {
  const sec = state.fc?.hourly, d = sec?.ok ? sec.data : null;
  if (d && !(ageMin(sec.fetched) <= 360)) {
    $("wear").hidden = false;
    $("wear").innerHTML = `<h2>出門準備</h2><p class="src">預報超過 6 小時沒更新（${stamp(sec.fetched)}），暫不顯示。</p>`;
    return;
  }
  const from = Date.now(), to = from + 12*3600e3;
  const vals = (el, key) => (d?.[el] || []).filter(r => Date.parse(r.end || r.t) > from && Date.parse(r.t) < to)
    .map(r => String(r[key] ?? "").replace(/^[<>]=?\s*/, "")).filter(v => v !== "" && !isNaN(+v)).map(Number);
  const pops = vals("3小時降雨機率","ProbabilityOfPrecipitation");
  // 最高降雨機率最早出現的時段起點（本地時間幾點），給「X 時起降雨機率 Y%」用
  const peak = pops.length ? Math.max(...pops) : null;
  const peakRow = peak == null ? null : (d?.["3小時降雨機率"] || []).find(r => Date.parse(r.end || r.t) > from && Date.parse(r.t) < to
    && Number(String(r.ProbabilityOfPrecipitation ?? "").replace(/^[<>]=?\s*/, "")) === peak);
  const popFrom = peakRow ? `${new Date(Math.max(Date.parse(peakRow.t), from)).getHours()} 時` : "";
  const a = advice(vals("體感溫度","ApparentTemperature"), pops, vals("風速","WindSpeed"), popFrom);
  $("wear").hidden = !a;
  if (a) $("wear").innerHTML = `<h2>出門準備</h2><div>${a.tips.map(esc).join("・")}</div>
    <p class="src">未來 12 小時${a.pop == null ? "" : `，降雨機率最高 ${a.pop}%`}。預報抓取 ${stamp(sec.fetched)}。</p>`;
}

/* ---------- 逐時 ---------- */
const HOURLY = {
  temp:{label:"溫度", el:"溫度", key:"Temperature", u:"°"},
  pop:{label:"降雨機率", el:"3小時降雨機率", key:"ProbabilityOfPrecipitation", u:"%"},
};
/* 取涵蓋時間 t 的那一筆；點資料要時間相同 */
function at(rows, t) {
  const ms = Date.parse(t);
  return (rows || []).find(r => r.end ? Date.parse(r.t) <= ms && ms < Date.parse(r.end) : Date.parse(r.t) === ms);
}
function chips(id, items, current, onPick) {
  $(id).innerHTML = Object.entries(items).map(([k,v]) => `<button data-k="${k}" class="${k===current?"on":""}">${v}</button>`).join("");
  $(id).onclick = e => { const k = e.target.dataset?.k; if (k) onPick(k); };
}
function renderHourly() {
  chips("hchips", Object.fromEntries(Object.entries(HOURLY).map(([k,v]) => [k,v.label])), state.hour, k => { state.hour = k; renderHourly(); });
  const sec = state.fc?.hourly, d = sec?.ok ? sec.data : null;
  const times = (d?.["溫度"] || []).map(r => r.t).filter(t => Date.parse(t) > Date.now() - 3600e3);
  if (!times.length) { $("hchart").innerHTML = ""; $("htable").innerHTML = NA; $("hsrc").textContent = ""; return; }
  const cfg = HOURLY[state.hour];
  const vals = times.map(t => { const v = at(d[cfg.el], t)?.[cfg.key]; return v == null || isNaN(+v) ? null : +v; });
  const have = vals.filter(v => v != null), W = 46, H = 138;
  if (have.length) {
    const lo = state.hour === "temp" ? Math.min(...have) - 2 : 0;
    const hi = state.hour === "pop" ? 100 : Math.max(...have) + 1;
    const y = v => H - 18 - (v - lo) / (hi - lo || 1) * (H - 52);       // 上方留位置給日期標示
    $("hchart").innerHTML = `<svg width="${times.length*W}" height="${H}" role="img" aria-label="${cfg.label}">` + vals.map((v,i) => {
      const x = i*W + W/2, p = parts(times[i]);
      const newDay = i === 0 || p.day !== parts(times[i-1]).day;            // 跨日：分隔線與日期
      const day = newDay ? (i ? `<line x1="${i*W}" y1="4" x2="${i*W}" y2="${H-4}" stroke="#1747A6" stroke-width="1" stroke-dasharray="3 3"/>` : "")
        + `<text x="${i*W+3}" y="11" font-size="10" font-weight="700" fill="#1747A6">${p.md}（${p.wd}）</text>` : "";
      const mark = v == null ? "" : (state.hour === "temp"
        ? `<circle cx="${x}" cy="${y(v)}" r="4" fill="#1747A6"/>`
        : `<rect x="${x-9}" y="${y(v)}" width="18" height="${H-18-y(v)}" rx="4" fill="#0891B2"/>`)
        + `<text x="${x}" y="${y(v)-7}" text-anchor="middle" font-size="11" fill="#142038">${v}${cfg.u}</text>`;
      return day + mark + `<text x="${x}" y="${H-3}" text-anchor="middle" font-size="11" fill="#55627D">${p.h}時</text>`;
    }).join("") + "</svg>";
  } else $("hchart").innerHTML = NA;

  const row = (label, fn) => `<tr><th>${label}</th>${times.map((t, i) => `<td${i && parts(t).day !== parts(times[i-1]).day ? ' class="newday"' : ""}>${esc(fn(t) ?? "–")}</td>`).join("")}</tr>`;
  const val = (el, key) => t => at(d[el], t)?.[key];
  $("htable").innerHTML = "<table>" +
    row("時間", t => `${parts(t).md} ${parts(t).hm}`) +
    row("天氣", val("天氣現象","Weather")) +
    row("氣溫°", val("溫度","Temperature")) +
    row("體感°", val("體感溫度","ApparentTemperature")) +
    row("降雨%", val("3小時降雨機率","ProbabilityOfPrecipitation")) +
    row("風向", val("風向","WindDirection")) + "</table>";
  $("hsrc").textContent = `${shortName()}鄉鎮預報${sec.id ? ` ${sec.id}` : ""}，抓取 ${stamp(sec.fetched)}。降雨機率為每 3 小時一段。`;
}

/* ---------- 一週 ----------
   12 小時低溫屬清晨那天：依結束時間歸日（結束在 00:00 用開始時間），與 insights.low_date 同口徑。 */
function renderWeek() {
  const sec = state.fc?.weekly, d = sec?.ok ? sec.data : null;
  const periods = (d?.["天氣現象"] || []).filter(r => Date.parse(r.end) > Date.now());
  if (!periods.length) { $("week").textContent = NA; $("wsrc").textContent = ""; return; }
  const days = new Map();
  for (const p of periods) { const k = parts(p.t).day; if (!days.has(k)) days.set(k, []); days.get(k).push(p); }
  const pick = (el, key, t) => { const v = at(d[el], t)?.[key]; return v == null || isNaN(+v) ? null : +v; };
  $("week").innerHTML = [...days.values()].map(ps => {
    const p0 = parts(ps[0].t);
    const hi = ps.map(p => pick("最高溫度","MaxTemperature",p.t)).filter(v => v != null);
    const lo = (d["最低溫度"] || []).filter(r => parts(r.end && parts(r.end).hm !== "00:00" ? r.end : r.t).day === p0.day)
      .map(r => r.MinTemperature).filter(v => v != null && v !== "" && !isNaN(+v)).map(Number);
    const lines = ps.map(p => {
      const h = parts(p.t).h, tag = h >= 6 && h < 18 ? "白天" : "晚上";
      return `<div>${tag} ${esc(p.Weather ?? NA)}</div>`;
    }).join("");
    const pops = ps.map(p => pick("12小時降雨機率","ProbabilityOfPrecipitation",p.t)).map(v => `<div>${v == null ? "–" : v+"%"}</div>`).join("");
    return `<div class="wk"><div><b>${p0.md}</b><br><small>週${p0.wd}</small></div><div>${lines}</div><div class="n">${pops}</div>
      <div class="t">${lo.length ? Math.min(...lo) : "–"}～${hi.length ? Math.max(...hi) : "–"}°</div></div>`;
  }).join("");
  $("wsrc").textContent = `${shortName()}鄉鎮預報${sec.id ? ` ${sec.id}` : ""}，抓取 ${stamp(sec.fetched)}。「–」表示氣象署該時段未提供。`;
}

/* ---------- 觀測地圖 ---------- */
/* 體感溫度：AT = 1.04T + 0.2e − 0.65V − 2.7（e 為水氣壓 hPa） */
const feels = s => s.temp == null || s.rh == null || s.wind == null ? null
  : 1.04*s.temp + 0.2*(s.rh/100*6.105*Math.exp(17.27*s.temp/(237.7+s.temp))) - 0.65*s.wind - 2.7;
const ELEMENTS = {temp:"溫度", feel:"體感", wx:"天氣", rain:"雨量", wind:"風", rh:"濕度", pres:"氣壓"};
const RANGES = {today:"今日", m10:"10分", h1:"1時", h3:"3時", h6:"6時", h12:"12時", h24:"24時"};
const SCALES = {
  temp:[[10,"#1747A6","<10°"],[18,"#0891B2","10–18"],[24,"#157347","18–24"],[30,"#E8A33D","24–30"],[Infinity,"#C62828","≥30"]],
  rain:[[0.01,"#B8C2D6","0"],[2,"#7CC4E8","<2"],[10,"#1747A6","2–10"],[40,"#E8A33D","10–40"],[Infinity,"#C62828","≥40 mm"]],
  wind:[[3.4,"#B8C2D6","<3.4"],[8,"#0891B2","3.4–8"],[13.9,"#1747A6","8–13.9"],[20.8,"#E8A33D","13.9–20.8"],[Infinity,"#C62828","≥20.8 m/s"]],
  rh:[[50,"#E8A33D","<50%"],[70,"#0891B2","50–70"],[85,"#1747A6","70–85"],[Infinity,"#142038","≥85"]],
  pres:[[Infinity,"#1747A6","hPa"]],
  wx:[[Infinity,"#1747A6","點圓點看天氣"]],
};
SCALES.feel = SCALES.temp;
let map, dots, labels;
/* 回看時：站名座標用目前清單，數值換成快照 */
function fromSnap(sec, kind) {
  const keys = state.snap[kind+"Keys"], rows = state.snap[kind];
  return (sec?.data || []).filter(s => rows[s.id]).map(s => ({...s, ...Object.fromEntries(keys.map((k,i) => [k, rows[s.id][i]]))}));
}
const obsStations = () => state.snap ? fromSnap(state.obs?.weather, "weather") : stations();
const obsRains = () => state.snap ? fromSnap(state.obs?.rain, "rain") : rains();
/* 回看清單不含目前這個小時（就是「目前」） */
const pastHours = () => state.hist.filter(h => h.t.slice(0,13) < (state.obs?.built ? `${parts(state.obs.built).day}T${String(parts(state.obs.built).h).padStart(2,"0")}` : "9"));
let want = null;
async function pickHour(file) {
  want = file;
  state.herr = "";
  if (!file) { state.snap = null; return renderObs(); }
  try {
    const r = await fetch(`data/hist/${file}`);
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    const snap = await r.json();
    if (want !== file) return;
    state.snap = {...snap, file};
  } catch (e) {
    if (want !== file) return;
    want = state.snap?.file || null;            // 畫面維持原本那份
    state.herr = `（${file.slice(8,10)} 時讀不到：${e.message}）`;
  }
  renderObs();
}
function stepHour(d) {
  const list = pastHours(), i = want ? list.findIndex(h => h.file === want) : list.length;
  const j = Math.max(0, i + d);
  if (list.length) pickHour(j >= list.length ? null : list[j].file);
}
$("tprev").onclick = () => stepHour(-1);
$("tnext").onclick = () => stepHour(1);
$("tnow").onclick = () => pickHour(null);
function points() {
  const el = state.el;
  if (el === "rain") return obsRains().filter(s => s[state.range] != null).map(s => ({s, v:s[state.range], text:f1(s[state.range])}));
  if (el === "feel") return obsStations().map(s => ({s, v:feels(s)})).filter(p => p.v != null).map(p => ({...p, text:p.v.toFixed(1)+"°"}));
  const key = el === "wind" ? state.wind : el;
  return obsStations().filter(s => s[key] != null).map(s => ({s, v:s[key],
    text: el === "wx" ? s.wx : el === "temp" ? s.temp.toFixed(1)+"°" : el === "rh" ? Math.round(s.rh)+"%" : (+s[key]).toFixed(1)}));
}
function color(v) {
  if (state.el === "wx" || state.el === "pres") return "#1747A6";
  const n = v === "T" ? 0.1 : v;
  return SCALES[state.el].find(x => n < x[0])[1];
}
function drawLabels() {
  labels.clearLayers();
  if (map.getZoom() < 11) return;
  const b = map.getBounds();
  for (const p of points()) if (b.contains([p.s.lat, p.s.lon]))
    L.marker([p.s.lat, p.s.lon], {interactive:false, icon:L.divIcon({className:"lbl", html:esc(p.text), iconSize:null, iconAnchor:[-6,6]})}).addTo(labels);
}
function renderObs() {
  chips("echips", ELEMENTS, state.el, k => { state.el = k; renderObs(); });
  const sub = state.el === "rain" ? [RANGES, "range"] : state.el === "wind" ? [{wind:"平均風", gust:"最大陣風"}, "wind"] : null;
  $("subchips").hidden = !sub;
  if (sub) chips("subchips", sub[0], state[sub[1]], k => { state[sub[1]] = k; renderObs(); });
  $("legend").innerHTML = SCALES[state.el].map(x => `<span><i style="background:${x[1]}"></i>${esc(x[2])}</span>`).join("");

  const list0 = pastHours();
  $("tline").hidden = !list0.length && !state.snap;
  $("ttime").textContent = (state.snap ? stamp(state.snap.t) : "目前") + (state.herr || "");
  const pts = points();
  const list = pts.map(p => ({...p, s:{...p.s, km:fromHere(p.s)}})).sort((a,b) => a.s.km - b.s.km).slice(0,8);
  $("nearh").textContent = `離${hereName()}最近的測站`;
  $("near").innerHTML = list.length ? list.map(p => `<div class="row"><span>${esc(p.s.name)} <small>${esc(p.s.town)}・${p.s.km} km・${parts(p.s.time).hm}</small></span><b>${esc(p.text)}</b></div>`).join("") : NA;
  const sec = state.el === "rain" ? state.obs?.rain : state.obs?.weather;
  const old = state.snap ? 0 : (sec?.data || []).filter(s => !fresh(s)).length;
  $("osrc").textContent = sec?.ok ? `共 ${pts.length} 站有值，${state.snap ? `回看 ${stamp(state.snap.t)} 的快照` : `抓取 ${stamp(sec.fetched)}`}。${old ? `另有 ${old} 站觀測超過 3 小時，未顯示。` : ""}${state.el === "feel" ? "體感為本頁用氣溫、濕度、風速換算，不含日照。" : ""}` : "";

  if (!map) return;
  dots.clearLayers();
  for (const p of pts)
    L.circleMarker([p.s.lat, p.s.lon], {radius:6, color:"#fff", weight:1, fillColor:color(p.v), fillOpacity:.95})
      .bindPopup(`<b>${esc(p.s.name)}</b>（${esc(p.s.county)}${esc(p.s.town)}）<br>${esc(ELEMENTS[state.el])}：${esc(p.text)}<br>觀測 ${stamp(p.s.time)}`)
      .addTo(dots);
  drawLabels();
}
function initMap() {
  map = L.map("map", {preferCanvas:true}).setView(here(), 11);
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {maxZoom:17, attribution:"© OpenStreetMap"}).addTo(map);
  dots = L.layerGroup().addTo(map);
  labels = L.layerGroup().addTo(map);
  L.circle(HOME, {radius:10000, color:"#1747A6", weight:1, dashArray:"4 6", fill:false, interactive:false}).addTo(map);
  map.on("moveend", drawLabels);
}

/* ---------- 1 小時內會不會下雨 ---------- */
const usable = (sec, max = 40) => sec?.ok && ageMin(sec.data.time) <= max ? sec.data : null;
/* 換地點後用全台粗格點（約 5 公里一格）：半徑內有效格點不到一半就當沒資料，不能當成沒下雨 */
function twStats(d, center, radius, show, needHalf = true) {
  if (!d) return null;
  let max = null, here = null, hereD = 1e9, total = 0, valid = 0;
  const cells = [];
  const R = Math.max(radius, show || 0), dLat = R/111 + d.res, dLon = R/(111*Math.cos(center[0]*Math.PI/180)) + d.res;
  const j1 = Math.max(0, Math.floor((center[0]-dLat-d.lat0)/d.res)), j2 = Math.min(d.ny-1, Math.ceil((center[0]+dLat-d.lat0)/d.res));
  const i1 = Math.max(0, Math.floor((center[1]-dLon-d.lon0)/d.res)), i2 = Math.min(d.nx-1, Math.ceil((center[1]+dLon-d.lon0)/d.res));
  for (let j = j1; j <= j2; j++) for (let i = i1; i <= i2; i++) {
    const lat = d.lat0 + j*d.res, lon = d.lon0 + i*d.res, dk = distKm([lat,lon], center);
    if (dk > Math.max(radius, show || 0)) continue;
    const v = d.v[j*d.nx+i];
    if (dk <= radius) { total++; if (v != null) { valid++; max = max == null ? v : Math.max(max, v); } }
    if (dk < hereD) { hereD = dk; here = v; }
    if (show && v != null && v >= 0.5 && dk <= show) cells.push([lat, lon, v]);
  }
  const covered = hereD <= d.res * 111 * 0.75;     // 最近格心在同一格內（res 是度、距離是公里）
  return {town: covered ? here : null, max: total && valid && (!needHalf || valid >= total/2) ? max : null, cells};
}
function qpfView() {
  if (!state.loc) return usable(state.rain?.qpf);
  const d = usable(state.tw?.qpf), st = d && twStats(d, here(), 10, 80);
  if (!st || st.town == null || st.max == null) return null;
  return {time:d.time, res:d.res, town_mm:Math.max(0, st.town), max_mm:Math.max(0, st.max), cells:st.cells};
}
function radarView() {
  if (!state.loc) return usable(state.rain?.radar);
  const d = usable(state.tw?.radar), st = d && twStats(d, here(), 10, 0, false);   // 雷達：缺值常代表沒有回波，同竹東不套用過半限制
  return st && st.max != null ? {time:d.time, max_dbz:st.max} : null;
}
function renderRainLine() {
  const q = qpfView(), r = radarView(), nm = shortName();
  let head = `無法判斷${nm} 1 小時內會不會下雨`;
  if (q) head = q.town_mm >= 0.5 ? `1 小時內${nm}可能下雨`
    : q.max_mm >= 0.5 || (r && r.max_dbz >= 30) ? `${nm}暫無雨，10 公里內有雨區`
    : r ? `1 小時內${nm}不太會下雨` : `${nm}預報無雨，但缺雷達資料`;
  const detail = [
    q ? `預報：${nm} ${q.town_mm} mm、10 公里內最大 ${q.max_mm} mm（${stamp(q.time)}）` : "1 小時預報：無資料",
    r ? `回波：10 公里內最大 ${Math.max(0, Math.round(r.max_dbz))} dBZ（${stamp(r.time)}）` : "雷達回波：無資料",
    ...(state.loc ? ["非竹東地點用全台約 5 公里一格的粗略資料，只供參考。"] : []),
  ];
  $("rainline").innerHTML = head + detail.map(d => `<small>${esc(d)}</small>`).join("");
}

/* ---------- 雷達 ---------- */
/* P2-1：0–1h／0–3h 雷達外推文字卡。後端 nowcast.py 的 build_card() 已算好 headline／detail，
   前端優先用它；舊資料沒有 card 欄位時才就地從 acc／wet_at 拼一句。沒有外推結果回 null，
   renderNowcast 會把整張卡隱藏。不是氣象署的極短時推估圖，不要那樣標示。 */
function nowcastCard(nc) {
  if (!nc || !nc.ok) return null;
  if (nc.card) return nc.card;
  const wet = nc.wet_at;
  const headline = wet == null ? "未來 3 小時竹東預計無明顯降雨"
    : wet === 0 ? "現在竹東已有降雨回波" : `約 ${wet} 分鐘後竹東可能開始有雨`;
  return {label:"雷達外推、非實測", time:nc.time, fetched:null, acc1h_mm:nc.acc1h, acc3h_mm:nc.acc3h,
    wet_at_min:wet, motion_kmh:nc.motion?.speed_kmh, motion_dir:null, motion_conf:nc.motion?.conf,
    headline, detail:`0–1 小時累積約 ${nc.acc1h} mm、0–3 小時約 ${nc.acc3h} mm。`,
    verify_csi20:nc.verify?.csi20, verify_csi30:nc.verify?.csi30};
}
function renderNowcast() {
  const c = nowcastCard(state.nc);
  $("nowcast").hidden = !c;
  if (!c) return;
  $("nowcast-body").innerHTML = `<div class="nowcast-big">${esc(c.headline)}</div><div>${esc(c.detail)}</div>`;
  $("nowcast-src").textContent = `${c.label}，僅供參考，準確度低於模式預報。外推起算 ${stamp(c.time)}`
    + (c.fetched ? `，抓取 ${stamp(c.fetched)}` : "") + "。"
    + (c.verify_csi20 != null ? `自我檢驗：1 小時外推 CSI ${c.verify_csi20}（20 dBZ）。` : "")
    + "來源：本站雷達回波外推（nowcast.py），非氣象署 QPESUMS 產品。";
}
let rmap, rring, rdot, echo, qpfLayer, timer;
const warped = new Map();
const mercY = lat => Math.log(Math.tan(Math.PI/4 + lat*Math.PI/360));
/* 圖檔是等經緯度，地圖是麥卡托：逐列重新取樣，避免位置偏差。只取台灣周邊。 */
function warp(url, bounds) {
  if (!warped.has(url)) warped.set(url, new Promise((ok, fail) => {
    const img = new Image();
    img.onload = () => {
      const [[s,w],[n,e]] = bounds, S = Math.max(s,21.5), N = Math.min(n,26), W = Math.max(w,119), E = Math.min(e,123);
      const sx = (W-w)/(e-w)*img.width, sw = (E-W)/(e-w)*img.width;
      const c = document.createElement("canvas"); c.width = 1200; c.height = 1450;
      const g = c.getContext("2d"); g.imageSmoothingEnabled = false;
      for (let y = 0; y < c.height; y++) {
        const my = mercY(N) - (y+.5)/c.height*(mercY(N)-mercY(S));
        const lat = (2*Math.atan(Math.exp(my)) - Math.PI/2)*180/Math.PI;
        g.drawImage(img, sx, Math.floor((n-lat)/(n-s)*img.height), sw, 1, 0, y, c.width, 1);
      }
      ok({url:c.toDataURL(), bounds:[[S,W],[N,E]]});
    };
    img.onerror = () => { warped.delete(url); fail(new Error("回放圖讀取失敗")); };
    img.src = url;
  }));
  return warped.get(url);
}
function initRadar() {
  rmap = L.map("rmap", {preferCanvas:true}).setView(here(), 9);
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {maxZoom:15, attribution:"© OpenStreetMap・雷達：中央氣象署"}).addTo(rmap);
  qpfLayer = L.layerGroup().addTo(rmap);
  rring = L.circle(here(), {radius:10000, color:"#1747A6", weight:1.5, dashArray:"4 6", fill:false, interactive:false}).addTo(rmap);
  rdot = L.circleMarker(here(), {radius:5, color:"#fff", weight:2, fillColor:"#1747A6", fillOpacity:1, interactive:false}).addTo(rmap);
}
function stopPlay() { clearInterval(timer); timer = null; $("play").textContent = "播放"; }
const frames = () => state.rain?.frames?.ok ? state.rain.frames.data.frames : [];
async function showFrame() {
  const list = frames(), f = list[state.frame];
  $("ftime").textContent = f ? stamp(f.time) : NA;
  if (!rmap || !f || state.rmode !== "past") return;
  try {
    const o = await warp("data/" + f.file, state.rain.frames.data.bounds);
    if (state.rmode !== "past" || frames()[state.frame] !== f) return;
    if (!echo) echo = L.imageOverlay(o.url, o.bounds, {opacity:.75}).addTo(rmap); else echo.setUrl(o.url);
  } catch (e) { $("rsrc").textContent = e.message; }
}
const QPF_COLORS = [[2,"#7CC4E8","0.5–2"],[10,"#1747A6","2–10"],[40,"#E8A33D","10–40"],[Infinity,"#C62828","≥40 mm"]];
function renderRadar() {
  chips("rchips", {past:"過去回波", next:"未來 1 小時雨量"}, state.rmode, k => { state.rmode = k; stopPlay(); renderRadar(); });
  const past = state.rmode === "past", list = frames();
  $("player").hidden = !past;
  $("slider").max = Math.max(0, list.length-1);
  state.frame = Math.min(state.frame, Math.max(0, list.length-1));
  if (!timer) state.frame = Math.max(0, list.length-1);
  $("slider").value = state.frame;
  const q = qpfView();
  $("rlegend").innerHTML = past ? "" : QPF_COLORS.map(x => `<span><i style="background:${x[1]}"></i>${x[2]}</span>`).join("");
  $("rsrc").textContent = past ? (list.length ? `共 ${list.length} 張，最新 ${stamp(list.at(-1).time)}` : "回放圖：無資料")
    : q ? `起算 ${stamp(q.time)} 的未來 1 小時累積雨量，只顯示${shortName()} 80 公里內、0.5 mm 以上${state.loc ? "（全台粗格點，約 5 公里一格）" : ""}。${q.cells.length ? "" : "目前沒有雨區。"}` : "1 小時預報：無資料";
  showFrame();
  if (!rmap) return;
  if (echo && (!past || !list.length)) { echo.remove(); echo = null; }
  qpfLayer.clearLayers();
  if (!past && q) for (const [lat,lon,mm] of q.cells) {
    const h = q.res/2;
    L.rectangle([[lat-h,lon-h],[lat+h,lon+h]], {stroke:false, fillOpacity:.65, fillColor:QPF_COLORS.find(x => mm < x[0])[1], interactive:false}).addTo(qpfLayer);
  }
}
$("slider").oninput = e => { stopPlay(); state.frame = +e.target.value; showFrame(); };
$("play").onclick = () => {
  if (timer) return stopPlay();
  if (!frames().length) return;
  $("play").textContent = "暫停";
  startTimer();
};
const SPEEDS = [["慢",1200],["中",600],["快",250]];
let speed = 1;
function startTimer() {
  clearInterval(timer);
  timer = setInterval(() => { state.frame = (state.frame+1) % frames().length; $("slider").value = state.frame; showFrame(); }, SPEEDS[speed][1]);
}
$("speed").onclick = () => {
  speed = (speed+1) % SPEEDS.length;
  $("speed").textContent = `速度 ${SPEEDS[speed][0]}`;
  if (timer) startTimer();
};

/* ---------- 通知準確度 ---------- */
function renderAccuracy() {
  const a = state.acc;
  if (!a || (!a.station && !a.alerts.length)) { $("acc").textContent = NA; $("asrc").textContent = ""; return; }
  const n = r => a.alerts.filter(x => x.result === r).length;
  const rows = [["通知後 1 小時內有下", n("hit")], ["通知了但沒下（誤報）", n("false")], ["沒提前通知就下了（漏報）", a.misses.length],
    ["通知前雨量站已有雨", n("raining")], ["缺資料無法判定", n("unknown")], ["等待結果", n(null)]];
  const judged = n("hit") + n("false");
  const plain = judged ? `<p class="plain">白話講：共通知 ${judged} 次，其中 ${n("hit")} 次真的在 1 小時內下雨` +
    `（約 ${Math.round(n("hit") / judged * 100)}%）；另外漏報 ${a.misses.length} 次。</p>` : "";
  $("acc").innerHTML = plain + rows.map(([k,v]) => `<div class="row"><span>${k}</span><span>${v} 次</span></div>`).join("");
  $("asrc").textContent = `自 ${stamp(a.since)} 起，最多保留 90 天。對照雨量站：${a.station || NA}，最後讀到 ${a.last_seen ? stamp(a.last_seen) : NA}。含 LINE 未送出時符合條件的紀錄。`;
}

/* ---------- 一句話結論（首頁置頂，規則式判讀） ---------- */
function renderHeadline() {
  const el = $("headline");
  if (!el) return;
  const ins = state.fc?.insights;
  const ok = ins?.ok && ins.data?.headline && ageMin(ins.fetched) <= 12*60;
  el.hidden = !ok;
  if (!ok) return;
  const warn = ins.data.warning ? `<p class="warnline">⚠ ${esc(ins.data.warning).replace(/\n/g, "<br>")}</p>` : "";
  el.innerHTML = `<h2>今日重點</h2><p class="headline">${esc(ins.data.headline)}</p>${warn}` +
    `<p class="src">溫度為竹東鄉鎮預報（早報圖為竹苗區內縣市最低到最高，口徑不同）；依中央氣象署預報自動判讀，抓取 ${stamp(ins.fetched)}；僅供參考。</p>`;
}

/* ---------- 颱風 ---------- */
let tmap, tyLayer;
function initTyphoon() {
  tmap = L.map("tmap", {preferCanvas:true}).setView(HOME, 5);
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {maxZoom:12, attribution:"© OpenStreetMap"}).addTo(tmap);
  L.circleMarker(HOME, {radius:5, color:"#fff", weight:2, fillColor:"#1747A6", fillOpacity:1}).bindPopup("竹東").addTo(tmap);
  tyLayer = L.layerGroup().addTo(tmap);
}
const distKm = (a, b) => L.latLng(a).distanceTo(L.latLng(b)) / 1000;
function renderTyphoon() {
  const sec = state.ty?.typhoon;
  if (tyLayer) tyLayer.clearLayers();
  if (!sec?.ok || ageMin(sec.fetched) > 180) { $("tyinfo").textContent = NA; $("tysrc").textContent = ""; return; }
  const all = sec.data.list;
  const list = all.filter(c => ageMin(c.past.at(-1).time) <= 24*60);   // 舊颱風的資料會一直留在來源
  $("tysrc").textContent = `熱帶氣旋路徑 W-C0034-005，抓取 ${stamp(sec.fetched)}`;
  if (!list.length) {
    const c = all.at(-1);
    $("tyinfo").textContent = "開放資料 24 小時內沒有熱帶氣旋定位" + (c ? `（最近一筆：${c.name} ${stamp(c.past.at(-1).time)}）` : "");
    return;
  }
  $("tyinfo").innerHTML = list.map(c => {
    const n = c.past.at(-1);
    return `<div class="row"><span><b>${esc(c.name)}</b><br><small>${stamp(n.time)}・距竹東 ${Math.round(distKm([n.lat,n.lon], HOME))} km</small></span>
      <span>風速 ${n.wind ?? "–"} m/s<br><small>氣壓 ${n.pres ?? "–"} hPa</small></span></div>`;
  }).join("");
  if (!tyLayer) return;
  for (const c of list) {
    const ll = p => [p.lat, p.lon], now = c.past.at(-1);
    L.polyline(c.past.map(ll), {color:"#142038", weight:2}).addTo(tyLayer);
    L.polyline([now, ...c.future].map(ll), {color:"#C62828", weight:2, dashArray:"6 6"}).addTo(tyLayer);
    if (now.r15) L.circle(ll(now), {radius:now.r15*1000, color:"#1747A6", weight:1, fillOpacity:.12}).addTo(tyLayer);
    for (const p of c.future) {
      if (p.r70) L.circle(ll(p), {radius:p.r70*1000, color:"#E8A33D", weight:1, fillOpacity:.05, interactive:false}).addTo(tyLayer);
      L.circleMarker(ll(p), {radius:4, color:"#C62828", fillOpacity:1}).bindPopup(`${esc(c.name)} 預報 ${stamp(p.time)}`).addTo(tyLayer);
    }
    L.circleMarker(ll(now), {radius:7, color:"#fff", weight:2, fillColor:"#C62828", fillOpacity:1}).bindPopup(`${esc(c.name)} ${stamp(now.time)}`).addTo(tyLayer);
  }
}

/* ---------- 降雨預報圖 ---------- */
/* 分組：逐 12 小時 4 張（已確認）、逐 6 小時 8 張（B：網站公開圖）與逐 3 小時 4 張
   （P2-2：僅颱風／大規模豪雨期間才有公開圖，平日沒有該組）。
   舊資料沒有 group 欄位時，用時段長度推斷：相差 12 小時 → 12h，6 小時 → 6h，3 小時 → 3h。 */
const qpfGroup = m => {
  if (m.group === "6h" || m.group === "12h" || m.group === "3h") return m.group;
  const n = String(m.label || "").match(/^(\d+)[–-](\d+)\s*小時/);
  if (!n) return "12h";
  const span = +n[2] - +n[1];
  return span === 3 ? "3h" : span === 6 ? "6h" : "12h";
};
const qpfExpected = { "12h": 4, "6h": 8, "3h": 4 };
/* 有效起點推算（與 scripts/composite.py forecast_base 同邏輯，改一邊要改另一邊）：
   6h 圖發布 05:30/11:30/17:30/23:30、有效起點發布+2.5h；12h 圖只有 05:30/17:30 兩報，
   中午抓到的仍是早上那報。圖資時間比圖內發布早約 0.5~1.2 小時，故先 +80 分鐘再取發布時刻。
   舊公式（圖資-2h、兩組共用）系統性早 6 小時，2026-12-11~14 實測證實，勿改回去。 */
const qpfBase = (list, group) => {
  const iso = list.find(m => qpfGroup(m) === group && m.issued)?.issued;
  if (!iso) return null;
  const period = (group === "12h" ? 12 : 6) * 3600e3;
  let t = Date.parse(iso) + 80*60e3 + 8*3600e3;               // 台灣時間「假 UTC」+80 分
  const d = new Date(t);
  let anchor = Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate(), 5, 30);
  while (anchor > t) anchor -= period;
  while (anchor + period <= t) anchor += period;
  return anchor + 2.5*3600e3 - 8*3600e3;                       // 有效起點（真時間戳）
};
const qpfSpan = (m, base) => {
  const n = String(m.label || "").match(/^(\d+)[–-](\d+)\s*小時/);
  if (!n || base == null || qpfGroup(m) === "3h") return esc(m.label);
  const tw = ms => new Date(ms + 8*3600e3), day = d => `${d.getUTCMonth()+1}/${d.getUTCDate()}`;
  const hm = d => String(d.getUTCHours()).padStart(2, "0") + ":00";
  const a = tw(base + n[1]*3600e3), b = tw(base + n[2]*3600e3);
  return day(a) === day(b) ? `${day(a)} ${hm(a)}–${hm(b)}` : `${day(a)} ${hm(a)}–${day(b)} ${hm(b)}`;
};
/* ---------- 降雨預報頁（融合版）：結論 → 時段按鈕（機率、溫度）→ 一張地圖 ---------- */
/* 氣象署原圖 → 有效時段清單。過期、時間推算不出來的不列。 */
function qpfSlots(list, group, now) {
  const base = qpfBase(list, group);
  if (base == null) return [];
  return list.filter(m => qpfGroup(m) === group).map(m => {
    const n = String(m.label || "").match(/^(\d+)[–-](\d+)\s*小時/);
    return n ? {m, start: base + n[1]*3600e3, end: base + n[2]*3600e3} : null;
  }).filter(s => s && s.end > now).sort((a, b) => a.start - b.start);
}
/* 時段內的降雨機率取重疊的 3 小時值最高者；溫度取時段內逐時最低–最高。缺值回 null。 */
function qpfSlotInfo(hourly, start, end) {
  const pops = (hourly?.["3小時降雨機率"] || [])
    .filter(r => Date.parse(r.t) < end && Date.parse(r.end) > start)
    .map(r => r.ProbabilityOfPrecipitation).filter(v => v != null && v !== "" && !isNaN(+v)).map(Number);
  const temps = (hourly?.["溫度"] || [])
    .filter(r => Date.parse(r.t) >= start && Date.parse(r.t) < end)
    .map(r => r.Temperature).filter(v => v != null && v !== "" && !isNaN(+v)).map(Number);
  return {pop: pops.length ? Math.max(...pops) : null,
          temp: !temps.length ? null : Math.min(...temps) === Math.max(...temps) ? `${temps[0]}°` : `${Math.min(...temps)}–${Math.max(...temps)}°`};
}
/* 地圖時段之後，第一個低溫 ≤15° 或降雨機率 ≥60% 的日子；沒有回 null。 */
function qpfNextChange(weekly, after) {
  const afterDay = parts(new Date(after - 1).toISOString()).day, days = new Map();
  for (const [el, key, name] of [["最低溫度","MinTemperature","lo"], ["12小時降雨機率","ProbabilityOfPrecipitation","pop"]])
    for (const r of weekly?.[el] || []) {
      const at_ = name === "lo" && r.end && parts(r.end).hm !== "00:00" ? r.end : r.t, day = parts(at_).day, v = r[key];
      if (day <= afterDay || v == null || v === "" || isNaN(+v)) continue;
      const d = days.get(day) || {day, md: parts(at_).md, lo: null, pop: null};
      d[name] = d[name] == null ? +v : Math[name === "lo" ? "min" : "max"](d[name], +v);
      days.set(day, d);
    }
  for (const d of [...days.values()].sort((a, b) => a.day.localeCompare(b.day))) {
    const why = [...(d.lo != null && d.lo <= 15 ? [`低溫 ${d.lo}°`] : []), ...(d.pop != null && d.pop >= 60 ? [`降雨機率 ${d.pop}%`] : [])];
    if (why.length) return `${d.md} ${why.join("、")}`;
  }
  return null;
}
/* 上一段／下一段：到頭就停，不循環。動不了回 null。 */
function qpfStep(cur, dir, n) {
  const next = cur + dir;
  return (next < 0 || next >= n) ? null : next;
}
let qpfList = [], qpfCur = 0, qpfSwipeX = 0, qpfSwipeY = 0, qpfSwallowUntil = 0;
function qpfApply(i) {
  if (!qpfList[i]) return;
  state.qpfStart = qpfList[i].start;
  renderMaps();
}
function qpfMove(dir) {
  const next = qpfStep(qpfCur, dir, qpfList.length);
  if (next != null) qpfApply(next);
}
function qpfWire() {
  const box = $("qbox");
  if (!box || box.dataset.swired) return;
  box.dataset.swired = "1";
  box.addEventListener("touchstart", e => {
    const t = e.changedTouches[0];
    qpfSwipeX = t.clientX; qpfSwipeY = t.clientY;
  }, {passive:true});
  box.addEventListener("touchend", e => {
    const t = e.changedTouches[0], dx = t.clientX - qpfSwipeX, dy = t.clientY - qpfSwipeY;
    if (Math.abs(dx) >= 50 && Math.abs(dx) > Math.abs(dy) * 1.2) {
      qpfSwallowUntil = Date.now() + 400;   // 滑動後的那次 click 不能觸發點圖放大
      qpfMove(dx < 0 ? 1 : -1);
    }
  }, {passive:true});
  box.addEventListener("click", e => {
    if (Date.now() < qpfSwallowUntil) { e.preventDefault(); e.stopPropagation(); }
  }, true);
  document.addEventListener("keydown", e => {
    if ($("rain") && !$("rain").hidden && (e.key === "ArrowLeft" || e.key === "ArrowRight"))
      qpfMove(e.key === "ArrowLeft" ? -1 : 1);
  });
}
/* 原圖裁成台灣本島並蓋掉圖內圖例、離島框（同 morning.RAIN_CROP）；比例不是原圖版式就整張照放。 */
const QPF_CROP = [0.295, 0.12, 0.90, 0.955];
const QPF_BLANK = [[0, 0.11, 0.41, 0.45], [0.835, 0.45, 1, 0.945], [0.74, 0.935, 1, 0.975]];
const QPF_LEGEND = [["#FF0000","70+"],["#FF9900","50"],["#FFCC00","40"],["#FFFF00","30"],["#33FF00","20"],["#339900","15"],["#0066FF","10"],["#0099FF","5"],["#00CCFF","2"],["#99FFFF","1"],["#C1C1C1","0.5"]];
function qpfDraw(src, label) {
  const a = document.createElement("a"), img = new Image();
  a.href = src; a.target = "_blank"; a.rel = "noopener";
  a.dataset.src = src;
  img.onload = () => {
    const w = img.naturalWidth, h = img.naturalHeight, c = document.createElement("canvas");
    const fit = Math.abs(w / h - 0.83) < 0.03;
    const [l, t, r, b] = fit ? QPF_CROP : [0, 0, 1, 1];
    c.width = Math.round(w*(r-l)); c.height = Math.round(h*(b-t));
    const g = c.getContext("2d");
    g.drawImage(img, w*l, h*t, w*(r-l), h*(b-t), 0, 0, c.width, c.height);
    if (fit) {
      const px = document.createElement("canvas").getContext("2d");
      px.drawImage(img, w*0.04, h*0.55, 1, 1, 0, 0, 1, 1);
      const [cr, cg, cb] = px.getImageData(0, 0, 1, 1).data;
      g.fillStyle = `rgb(${cr},${cg},${cb})`;
      for (const [x0, y0, x1, y1] of QPF_BLANK) g.fillRect(w*(x0-l), h*(y0-t), w*(x1-x0), h*(y1-y0));
    }
    c.className = "qpfimg"; c.setAttribute("role", "img"); c.setAttribute("aria-label", label);
    a.replaceChildren(c);
  };
  img.onerror = () => { a.textContent = "地圖讀不到"; };
  img.src = src;
  a.textContent = "地圖載入中";
  return a;
}
function renderMaps() {
  const sec = state.ty?.maps;
  // 抓取超過 3 小時，或圖資時間超過 24 小時，都不顯示
  const list = sec?.ok && ageMin(sec.fetched) <= 180 ? sec.data.filter(m => !(m.issued && ageMin(m.issued) > 24*60)) : [];
  const box = $("qbox"), cap = $("qsrc"), slotsEl = $("qslots");
  if (!box || !cap || !slotsEl) return;   // 舊快取頁面沒有新版元素時不報錯
  $("qtitle").textContent = `降雨預報・${shortName()}`;
  const now = Date.now(), by = {};
  for (const g of ["6h", "12h", "3h"]) by[g] = qpfSlots(list, g, now);
  const main = by["6h"].length ? "6h" : "12h";
  const groups = by["3h"].length ? {[main]: main === "6h" ? "逐 6 小時" : "逐 12 小時", "3h": "逐 3 小時"} : null;
  if (!groups || !(state.qpfGroup in groups)) state.qpfGroup = main;
  $("qgroups").hidden = !groups;
  if (groups) chips("qgroups", groups, state.qpfGroup, k => { state.qpfGroup = k; renderMaps(); });
  qpfList = by[state.qpfGroup];
  const fsec = state.fc?.hourly, hourly = fsec?.ok ? fsec.data : null;
  const wsec = state.fc?.weekly, weekly = wsec?.ok ? wsec.data : null;
  const info = qpfList.map(s => qpfSlotInfo(hourly, s.start, s.end));
  const tw = ms => parts(new Date(ms).toISOString());
  const span = s => `${tw(s.start).hm.slice(0,2)}–${tw(s.end).hm.slice(0,2)}`;
  const pops = info.map(x => x.pop).filter(v => v != null);
  $("qhint").hidden = !qpfList.length;
  $("qscale").hidden = !qpfList.length;
  $("qweek").hidden = !qpfList.length;
  if (!qpfList.length) {
    $("qhead").textContent = "降雨預報圖：無資料"; $("qtop").textContent = "";
    slotsEl.innerHTML = ""; box.textContent = NA; cap.textContent = ""; $("qmaptitle").textContent = "雨量分布";
    return;
  }
  const hours = Math.max(1, Math.round((qpfList.at(-1).end - now) / 3600e3));
  if (pops.length) {
    const lo = Math.min(...pops), hi = Math.max(...pops), i = info.findIndex(x => x.pop === hi);
    $("qhead").textContent = `接下來 ${hours} 小時，${shortName()}降雨機率 ${lo === hi ? `${hi}%` : `${lo}–${hi}%`}`;
    $("qtop").textContent = `最高：${tw(qpfList[i].start).md} ${span(qpfList[i])} 時 ${hi}%`;
  } else {
    $("qhead").textContent = `${shortName()}降雨機率：無資料`; $("qtop").textContent = "";
  }
  qpfCur = Math.max(0, qpfList.findIndex(s => s.start === state.qpfStart));
  slotsEl.innerHTML = qpfList.map((s, i) => `<button data-i="${i}" class="${i === qpfCur ? "on" : ""}">
    <span>${tw(s.start).md.split("/")[1]}日 ${span(s)}</span><b>雨${info[i].pop == null ? "–" : info[i].pop + "%"}</b><span>${info[i].temp ?? "–"}</span></button>`).join("");
  slotsEl.onclick = e => { const b = e.target.closest("button"); if (b) qpfApply(+b.dataset.i); };
  const s = qpfList[qpfCur], src = `data/${s.m.file}?t=${Date.parse(sec.fetched)}`;
  const label = qpfSpan(s.m, s.start - s.m.label.match(/^\d+/)[0]*3600e3);
  $("qmaptitle").textContent = `${label} 雨量分布`;
  $("qscale").innerHTML = "<small>mm</small>" + QPF_LEGEND.map(([c, v]) => `<span><i style="background:${c}"></i>${v}</span>`).join("");
  if (box.firstElementChild?.dataset.src !== src) box.replaceChildren(qpfDraw(src, `${label}定量降水預報圖`));
  const missing = qpfExpected[state.qpfGroup] - list.filter(m => qpfGroup(m) === state.qpfGroup).length;
  cap.textContent = `中央氣象署定量降水預報，抓取 ${stamp(sec.fetched)}。${s.m.issued ? `圖資時間 ${stamp(s.m.issued)}。` : "圖資時間不明。"}時段依發布時刻推算，以圖上標示為準。降雨機率取時段內最高的 3 小時值。點圖看原圖。${missing > 0 ? `另有 ${missing} 段無資料。` : ""}`;
  qpfWire();
  const next = qpfNextChange(weekly, qpfList.at(-1).end);
  $("qweek").innerHTML = `<span>之後</span><b>${next ? `${esc(next)}，` : ""}看一週預報 ›</b>`;
  $("qweek").onclick = () => { openTab("home"); $("c-week").classList.remove("closed"); $("c-week").scrollIntoView(); };
}

/* ---------- 早報附圖（只顯示今天的） ---------- */
async function renderMorning() {
  const get = async name => {
    try { const r = await fetch(`data/${name}?t=${Date.now()}`, {cache:"no-store"}); return r.ok ? await r.json() : null; } catch { return null; }
  };
  const [m, rd] = await Promise.all([get("morning.json"), get("raindays.json")]);
  const today = parts(new Date().toISOString()).day;
  const pic = (file, alt) => `<a href="data/${file}" target="_blank" rel="noopener"><img class="qpfimg" src="data/${file}" alt="${alt}"></a>`;
  let html = "";
  if (m && m.date === today && /^morning-[0-9-]+\.jpg$/.test(m.file))   // 早報主圖只走 LINE，網頁不放
    html = [["distribution", "溫度與天氣分布圖"], ["outlook", "未來七日展望圖"], ["warn-cold", "低溫特報表"]]
      .filter(([k]) => /^[a-z]+(-[a-z]+)?-[0-9]{8}\.jpg$/.test(m[k] || ""))
      .map(([k, alt]) => pic(m[k], alt)).join("");
  if (rd && rd.date === today && rd.file === "raindays.jpg")
    html += pic(`raindays.jpg?t=${Date.parse(rd.made)}`, "逐日雨區分布圖（模式預報、非氣象署定量圖）") +
      `<p class="src">雨區為模式預報、非氣象署定量圖。<a href="https://open-meteo.com/" target="_blank" rel="noopener">Weather data by Open-Meteo.com</a>（<a href="https://creativecommons.org/licenses/by/4.0/" target="_blank" rel="noopener">CC BY 4.0</a>），本站依格點內插上色。</p>`;
  $("morning").innerHTML = html && "<h2>天氣圖表</h2>" + html;
  $("morning").hidden = !html;
}

/* ---------- 分頁 ---------- */
function openTab(tab) {
  document.querySelectorAll("nav button").forEach(b => b.classList.toggle("on", b.dataset.tab === tab));
  for (const id of ["home","radar","obs","typhoon","rain"]) $(id).hidden = id !== tab;
  if (tab === "obs") { if (!map) initMap(); else map.invalidateSize(); renderObs(); }
  if (tab === "radar") { if (!rmap) initRadar(); else rmap.invalidateSize(); renderRadar(); }
  else stopPlay();
  if (tab === "typhoon") { if (!tmap) initTyphoon(); else tmap.invalidateSize(); renderTyphoon(); }
  if (tab === "rain") renderMaps();
  scrollTo(0,0);
}
document.querySelector("nav").onclick = ev => { const tab = ev.target.dataset.tab; if (tab) openTab(tab); };
if (location.hash === "#rain") openTab("rain");      // LINE 預警附的連結直接開降雨預報頁
/* ---------- 首頁卡片收合 ---------- */
/* 點標題列收合／展開，選擇記在這支手機；沒點過的只有通知準確度預設收起。 */
let closedCards = ["c-acc"];
try { const v = JSON.parse(localStorage.getItem("closed")); if (Array.isArray(v)) closedCards = v; } catch {}
for (const el of document.querySelectorAll("#home > section.card:not(.rainline)")) el.classList.toggle("closed", closedCards.includes(el.id));
$("home").addEventListener("click", e => {
  const h = e.target.closest("section.card > h2");
  if (!h) return;
  const card = h.parentElement;
  card.classList.toggle("closed");
  closedCards = [...document.querySelectorAll("#home > section.card.closed")].map(el => el.id);
  try { localStorage.setItem("closed", JSON.stringify(closedCards)); } catch {}
});

/* ---------- 換地點 ---------- */
const LOCNOTE = "換地點會改目前天氣、預報、出門準備和觀測。雷達與 1 小時降雨判斷也會跟著換（別處為約 5 公里一格的粗略資料）。快下雨通知、通知準確度、早報固定用竹東。";
function fillTowns(county) {
  const c = state.towns.find(x => x.county === county);
  $("selt").innerHTML = `<option value="">選鄉鎮</option>` + (c?.towns || []).map(t => `<option>${esc(t[0])}</option>`).join("");
}
function showTitle() { $("title").textContent = state.loc ? `${state.loc.town}天氣預測` : "天氣預測"; document.title = $("title").textContent; }
function setLoc(loc) {
  state.loc = loc && !(loc.county === "新竹縣" && loc.town === "竹東鎮") ? loc : null;
  try { localStorage.setItem("loc", JSON.stringify(state.loc)); } catch {}
  showTitle();
  $("locbox").hidden = true;
  if (map) map.setView(here(), 11);
  if (rmap) { rmap.setView(here(), 9); rring.setLatLng(here()); rdot.setLatLng(here()); }
  state.fc = null;               // 新地點讀到前不能沿用舊預報
  render();
  load();
}
function pickTown(county, town) {
  const c = state.towns.find(x => x.county === county), t = c?.towns.find(x => x[0] === town);
  if (!t) return;
  if (t[1] == null || t[2] == null) { $("locmsg").textContent = "這個鄉鎮缺座標，無法切換。"; return; }
  setLoc({county, town, lat:t[1], lon:t[2], file:c.file});
}
async function openPicker() {
  $("locbox").hidden = !$("locbox").hidden;
  if ($("locbox").hidden) return;
  $("locmsg").textContent = LOCNOTE;
  try {
    const r = await fetch(`data/towns/index.json?t=${Date.now()}`, {cache:"no-store"});
    state.towns = r.ok ? await r.json() : [];
  } catch { state.towns = []; }
  if (!state.towns.length) { $("locmsg").textContent = "鄉鎮清單還沒準備好，晚點再試。"; return; }
  $("selc").innerHTML = state.towns.map(c => `<option>${esc(c.county)}</option>`).join("");
  $("selc").value = state.loc?.county || "新竹縣";
  fillTowns($("selc").value);
}
$("locbtn").onclick = openPicker;
$("selc").onchange = e => fillTowns(e.target.value);
$("selt").onchange = e => pickTown($("selc").value, e.target.value);
$("home0").onclick = () => setLoc(null);
$("gps").onclick = () => {
  if (!navigator.geolocation) { $("locmsg").textContent = "這個瀏覽器不支援定位。"; return; }
  $("locmsg").textContent = "定位中…";
  navigator.geolocation.getCurrentPosition(p => {          // 座標只在瀏覽器裡比對，不外傳
    let best = null;
    for (const c of state.towns) for (const t of c.towns) {
      if (t[1] == null || t[2] == null) continue;
      const d = distKm([p.coords.latitude, p.coords.longitude], [t[1], t[2]]);
      if (!best || d < best.d) best = {d, county:c.county, town:t[0]};
    }
    if (!best || best.d > 30) { $("locmsg").textContent = "附近 30 公里內找不到鄉鎮。"; return; }
    pickTown(best.county, best.town);
  }, e => { $("locmsg").textContent = e.code === 1 ? "沒有定位權限。" : "定位失敗。"; }, {timeout:10000, maximumAge:600000});
};
showTitle();
$("reload").onclick = load;
document.addEventListener("visibilitychange", () => { if (!document.hidden) load(); });
load();
