/* Сова Соня — мініапка для дітей 1–4 класу і їхніх батьків */
(function () {
  "use strict";

  const tg = window.Telegram && window.Telegram.WebApp;
  const app = document.getElementById("app");
  const state = { children: [], avatars: [], user: null, child: null };

  // ---------- Довідники ----------
  const THEMES = {
    sky: ["☁️", "🎈", "⭐", "🌈"],
    blocks: ["🧱", "💎", "🌳", "⛏️"],
    space: ["🪐", "⭐", "🌙", "☄️"],
    fairy: ["✨", "🌸", "👑", "🦋"],
    animals: ["🐾", "🍀", "🦔", "🐞"],
    sport: ["⚽", "🏅", "🏀", "👟"],
  };
  const LIKES = [
    { id: "blocks", emoji: "🧱", label: "Ігри з кубиками й будуванням", theme: "blocks" },
    { id: "space", emoji: "🚀", label: "Космос", theme: "space" },
    { id: "fairy", emoji: "🦄", label: "Казки й чарівництво", theme: "fairy" },
    { id: "animals", emoji: "🐾", label: "Тварини", theme: "animals" },
    { id: "sport", emoji: "⚽", label: "Спорт", theme: "sport" },
    { id: "draw", emoji: "🎨", label: "Малювати", theme: "fairy" },
    { id: "cars", emoji: "🚗", label: "Машинки", theme: "sky" },
    { id: "music", emoji: "🎵", label: "Музика й танці", theme: "fairy" },
  ];
  const GAMES = ["Майнкрафт", "Роблокс", "Лего", "Покемони", "Футбол", "Принцеси"];
  const STYLES = [
    { emoji: "🖼️", label: "Коли показують малюнком" },
    { emoji: "📖", label: "Коли розповідають історію" },
    { emoji: "🪜", label: "Коли пояснюють крок за кроком" },
    { emoji: "🎲", label: "Коли це як гра" },
  ];

  // ---------- Дрібні помічники ----------
  const $ = (sel, root) => (root || document).querySelector(sel);
  const $$ = (sel, root) => Array.from((root || document).querySelectorAll(sel));
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const ico = (name, cls) => `<svg class="ico ${cls || ""}" aria-hidden="true"><use href="icons.svg#${name}"></use></svg>`;
  const owl = (cls) => `<img class="owl ${cls || ""}" src="owl.svg" alt="">`;
  const rand = (a, b) => a + Math.floor(Math.random() * (b - a + 1));
  const pick = (arr) => arr[Math.floor(Math.random() * arr.length)];
  const plural = (n, one, few, many) => {
    const m10 = n % 10, m100 = n % 100;
    if (m10 === 1 && m100 !== 11) return one;
    if (m10 >= 2 && m10 <= 4 && (m100 < 12 || m100 > 14)) return few;
    return many;
  };
  const md = (text) => String(text || "").split("```").map((part, i) => {
    if (i % 2) {
      const body = part.replace(/^[a-zA-Z]*\s*\n?/, "");
      if (/^\s*[\[{]/.test(body)) {
        const html = renderVisual(body);
        if (html) return html;
      }
      return `<div class="visual">${esc(body.replace(/^\n+|\n+$/g, ""))}</div>`;
    }
    return esc(part).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/\n/g, "<br>");
  }).join("");

  // ---------- Звуки: синтезуються на льоту, без файлів ----------
  const sound = {
    ctx: null,
    on: (() => { try { return localStorage.getItem("sova-sound") !== "off"; } catch (e) { return true; } })(),
    init() {
      if (this.ctx) { if (this.ctx.state === "suspended") this.ctx.resume(); return; }
      const AC = window.AudioContext || window.webkitAudioContext;
      if (AC) this.ctx = new AC();
    },
    // одна нота: частота, початок (с), тривалість (с), тип хвилі, гучність, ковзання частоти
    note(freq, at, dur, type, vol, slideTo) {
      if (!this.on || !this.ctx) return;
      const t0 = this.ctx.currentTime + (at || 0);
      const osc = this.ctx.createOscillator();
      const gain = this.ctx.createGain();
      osc.type = type || "sine";
      osc.frequency.setValueAtTime(freq, t0);
      if (slideTo) osc.frequency.exponentialRampToValueAtTime(slideTo, t0 + dur);
      gain.gain.setValueAtTime(0.0001, t0);
      gain.gain.exponentialRampToValueAtTime(vol || 0.08, t0 + 0.012);
      gain.gain.exponentialRampToValueAtTime(0.0001, t0 + dur);
      osc.connect(gain).connect(this.ctx.destination);
      osc.start(t0);
      osc.stop(t0 + dur + 0.02);
    },
    tap() { this.note(620, 0, 0.07, "sine", 0.05, 880); },
    key() { this.note(520, 0, 0.05, "triangle", 0.05); },
    ok() { this.note(784, 0, 0.12, "sine", 0.09); this.note(1175, 0.09, 0.22, "sine", 0.09); },
    bad() { this.note(220, 0, 0.18, "triangle", 0.08, 160); },
    send() { this.note(400, 0, 0.12, "sine", 0.05, 900); },
    pop() { this.note(880, 0, 0.09, "sine", 0.06, 660); this.note(1320, 0.06, 0.08, "sine", 0.04); },
    rec() { this.note(660, 0, 0.1, "sine", 0.06); this.note(990, 0.1, 0.1, "sine", 0.06); },
    win() { [523, 659, 784, 1047, 1319].forEach((f, i) => this.note(f, i * 0.09, 0.28, "triangle", 0.07)); },
    toggle() {
      this.on = !this.on;
      try { localStorage.setItem("sova-sound", this.on ? "on" : "off"); } catch (e) {}
      if (this.on) { this.init(); this.ok(); }
      return this.on;
    },
  };
  // Браузери дозволяють звук лише після першого дотику
  document.addEventListener("pointerdown", (e) => {
    sound.init();
    const b = e.target.closest("button");
    if (!b || b.disabled) return;
    if (b.closest(".keypad")) sound.key();
    else if (!b.matches("[data-send],[data-mic],[data-sound]")) sound.tap();
  }, { passive: true });

  // Малюнки Сови зменшуються, щоб завжди вміщатися в бульбашку цілими
  function fitVisuals(root) {
    $$(".visual", root).forEach((v) => {
      let size = 20;
      v.style.fontSize = size + "px";
      while (v.scrollWidth > v.clientWidth + 1 && size > 10) {
        size -= 1;
        v.style.fontSize = size + "px";
      }
    });
  }
  window.addEventListener("resize", () => fitVisuals(document));


  // =====================================================================
  // ІЛЮСТРОВАНІ СХЕМИ (Сова описує їх кодом ```visual {...}```, а тут малюємо)
  // =====================================================================
  const INK = "#2B2838";
  const ITEMS = {
    block: `<rect x="5" y="5" width="30" height="30" rx="5" fill="#7BC74D" stroke="${INK}" stroke-width="2.5"/><rect x="5" y="5" width="30" height="11" rx="5" fill="#5FA83A"/><rect x="11" y="21" width="6" height="6" rx="1.5" fill="#9AD873"/><rect x="23" y="25" width="5" height="5" rx="1.5" fill="#4E8F2E"/><rect x="5" y="5" width="30" height="30" rx="5" fill="none" stroke="${INK}" stroke-width="2.5"/>`,
    apple: `<path d="M20 12c-6-4-14-1-14 9 0 9 6 15 10 15 2 0 3-1 4-1s2 1 4 1c4 0 10-6 10-15 0-10-8-13-14-9z" fill="#FF6B6B" stroke="${INK}" stroke-width="2.5"/><path d="M20 12c0-4 2-7 5-8" stroke="${INK}" stroke-width="2.5" fill="none" stroke-linecap="round"/><path d="M22 8c3-3 7-2 8 0-3 2-6 2-8 0z" fill="#2EC4B6" stroke="${INK}" stroke-width="1.8"/><ellipse cx="13" cy="20" rx="2.5" ry="4" fill="#fff" opacity=".6"/>`,
    candy: `<path d="M6 13l5 7-5 7zM34 13l-5 7 5 7z" fill="#FFD23F" stroke="${INK}" stroke-width="2.2" stroke-linejoin="round"/><circle cx="20" cy="20" r="10" fill="#FF7AB8" stroke="${INK}" stroke-width="2.5"/><path d="M14 16q6 4 12 0M14 24q6-4 12 0" stroke="#fff" stroke-width="2" fill="none"/>`,
    star: `<path d="M20 4l4.7 10 10.8 1.3-8 7.4 2.2 10.8L20 28l-9.7 5.5 2.2-10.8-8-7.4 10.8-1.3z" fill="#FFD23F" stroke="${INK}" stroke-width="2.5" stroke-linejoin="round"/>`,
    coin: `<circle cx="20" cy="20" r="15" fill="#FFC93C" stroke="${INK}" stroke-width="2.5"/><circle cx="20" cy="20" r="10" fill="none" stroke="#E0A400" stroke-width="2"/><text x="20" y="25" font-size="13" font-weight="900" text-anchor="middle" fill="#B07800">₴</text>`,
    ball: `<circle cx="20" cy="20" r="15" fill="#fff" stroke="${INK}" stroke-width="2.5"/><path d="M20 12l6 4-2 7h-8l-2-7z" fill="${INK}"/><path d="M20 12V5M26 16l7-3M24 23l4 7M16 23l-4 7M14 16l-7-3" stroke="${INK}" stroke-width="2"/>`,
    flower: `<g stroke="${INK}" stroke-width="2"><circle cx="20" cy="10" r="6" fill="#FF9ECF"/><circle cx="30" cy="18" r="6" fill="#FF9ECF"/><circle cx="26" cy="30" r="6" fill="#FF9ECF"/><circle cx="14" cy="30" r="6" fill="#FF9ECF"/><circle cx="10" cy="18" r="6" fill="#FF9ECF"/><circle cx="20" cy="21" r="5.5" fill="#FFD23F"/></g>`,
    heart: `<path d="M20 34C8 26 4 19 6.5 13 9 7 16 7 20 13c4-6 11-6 13.5 0C36 19 32 26 20 34z" fill="#FF6B6B" stroke="${INK}" stroke-width="2.5" stroke-linejoin="round"/>`,
    fish: `<path d="M6 20c6-9 18-10 24 0-6 10-18 9-24 0z" fill="#4CC9F0" stroke="${INK}" stroke-width="2.5"/><path d="M30 20l7-7v14z" fill="#4CC9F0" stroke="${INK}" stroke-width="2.5" stroke-linejoin="round"/><circle cx="13" cy="18" r="2" fill="${INK}"/>`,
    carrot: `<path d="M12 12l18 4L14 34z" fill="#FF8A3D" stroke="${INK}" stroke-width="2.5" stroke-linejoin="round"/><path d="M12 12l-5-6M12 12l-1-8M12 12l-7-1" stroke="#2EC4B6" stroke-width="3" stroke-linecap="round"/>`,
  };
  const itemSvg = (name, crossed, i) => `<svg class="viz-item${crossed ? " is-crossed" : ""}" viewBox="0 0 40 40" style="animation-delay:${Math.min(i, 40) * 18}ms">${ITEMS[name] || ITEMS.block}${crossed ? `<path d="M8 8L32 32M32 8L8 32" stroke="#E5484D" stroke-width="4.5" stroke-linecap="round"/>` : ""}</svg>`;
  const q = (v) => (v === "?" || v === null || v === undefined || v === "") ? `<span class="viz-q">?</span>` : esc(v);
  const num = (v) => Number.isFinite(+v) ? +v : null;

  const VIZ = {
    objects(v) {
      const groups = (v.groups || []).map((n) => Math.max(0, Math.min(+n || 0, 40))).slice(0, 4);
      let crossed = Math.max(0, Math.min(+v.crossed || 0, 40));
      let k = 0;
      const ops = v.op ? [].concat(v.op) : [];
      const html = groups.map((n, gi) => {
        const items = [];
        for (let i = 0; i < n; i++) {
          const isCrossed = gi === groups.length - 1 && i >= n - crossed;
          items.push(itemSvg(v.item, isCrossed, k++));
        }
        const rows = [];
        for (let r = 0; r < items.length; r += 10) rows.push(`<span class="viz-ten">${items.slice(r, r + 10).join("")}</span>`);
        const op = gi < groups.length - 1 ? `<span class="viz-op">${esc(ops[gi] || "+")}</span>` : "";
        return `<span class="viz-group${n > 5 ? " viz-group--wide" : ""}">${rows.join("")}</span>${op}`;
      }).join("");
      return `<div class="viz-objects">${html}</div>`;
    },
    base10(v) {
      const n = Math.max(0, Math.min(+v.number || 0, 999));
      const h = Math.floor(n / 100), t = Math.floor((n % 100) / 10), o = n % 10;
      const ct = Math.min(+((v.crossed || {}).tens) || 0, t), co = Math.min(+((v.crossed || {}).ones) || 0, o);
      let i = 0;
      const rod = (x) => `<svg class="viz-rod${x ? " is-crossed" : ""}" viewBox="0 0 16 100" style="animation-delay:${i++ * 40}ms"><rect x="2" y="2" width="12" height="96" rx="3" fill="#2EC4B6" stroke="${INK}" stroke-width="2.5"/>${Array.from({ length: 9 }, (_, j) => `<path d="M2 ${11.6 + j * 9.6}H14" stroke="${INK}" stroke-width="1.2" opacity=".5"/>`).join("")}${x ? `<path d="M0 30L16 70M16 30L0 70" stroke="#E5484D" stroke-width="3.5" stroke-linecap="round"/>` : ""}</svg>`;
      const cube = (x) => `<svg class="viz-cube${x ? " is-crossed" : ""}" viewBox="0 0 16 16" style="animation-delay:${i++ * 40}ms"><rect x="1.5" y="1.5" width="13" height="13" rx="3" fill="#FFD23F" stroke="${INK}" stroke-width="2.2"/>${x ? `<path d="M2 2L14 14M14 2L2 14" stroke="#E5484D" stroke-width="2.6" stroke-linecap="round"/>` : ""}</svg>`;
      const flat = `<svg class="viz-flat" viewBox="0 0 60 60"><rect x="2" y="2" width="56" height="56" rx="4" fill="#7B61FF" stroke="${INK}" stroke-width="2.5"/>${Array.from({ length: 9 }, (_, j) => `<path d="M${7.6 + j * 5.6} 2V58M2 ${7.6 + j * 5.6}H58" stroke="#fff" stroke-width=".8" opacity=".5"/>`).join("")}</svg>`;
      return `<div class="viz-base10">
        ${h ? `<div class="viz-col"><div class="viz-pieces">${flat.repeat(h)}</div><div class="viz-cap">сотні</div></div>` : ""}
        <div class="viz-col"><div class="viz-pieces">${Array.from({ length: t }, (_, j) => rod(j >= t - ct)).join("")}</div><div class="viz-cap">десятки</div></div>
        <div class="viz-col"><div class="viz-pieces viz-pieces--ones">${Array.from({ length: o }, (_, j) => cube(j >= o - co)).join("")}</div><div class="viz-cap">одиниці</div></div>
      </div>`;
    },
    numberline(v) {
      let from = num(v.from) ?? 0, to = num(v.to) ?? 20;
      if (to <= from) to = from + 10;
      const span = to - from;
      const step = span <= 20 ? 1 : span <= 50 ? 5 : 10;
      const labelEvery = span <= 10 ? 1 : span <= 20 ? 2 : step;
      const W = 320, pad = 16, x = (n) => pad + ((n - from) / span) * (W - pad * 2);
      let pos = num(v.start) ?? from;
      const jumps = (v.jumps || []).slice(0, 4).map((j) => {
        const a = pos, b = pos + (+j || 0); pos = b;
        const mid = (x(a) + x(b)) / 2, hgt = Math.min(36, 14 + Math.abs(x(b) - x(a)) / 4);
        return `<path class="viz-jump" d="M${x(a)} 56 Q${mid} ${56 - hgt * 2} ${x(b)} 56" fill="none" stroke="#FF8A3D" stroke-width="3" stroke-linecap="round" marker-end="url(#arr)"/>
          <text x="${mid}" y="${52 - hgt}" text-anchor="middle" class="viz-jl">${j > 0 ? "+" : "−"}${Math.abs(j)}</text>`;
      }).join("");
      const ticks = [];
      for (let n = from; n <= to; n += step) {
        const showLabel = (n - from) % labelEvery === 0 || n === num(v.start);
        ticks.push(`<path d="M${x(n)} ${showLabel ? 48 : 51}V${showLabel ? 64 : 61}" stroke="${INK}" stroke-width="2"/>${showLabel ? `<text x="${x(n)}" y="81" text-anchor="middle" class="viz-tl">${n}</text>` : ""}`);
      }
      const end = num(v.start) !== null && (v.jumps || []).length ? `<circle cx="${x(pos)}" cy="56" r="9" fill="#FFD23F" stroke="${INK}" stroke-width="2.5"/><text x="${x(pos)}" y="61" text-anchor="middle" class="viz-tl" style="font-weight:900">?</text>` : "";
      const st = num(v.start) !== null ? `<circle cx="${x(num(v.start))}" cy="56" r="7" fill="#2EC4B6" stroke="${INK}" stroke-width="2.5"/>` : "";
      return `<svg class="viz-svg" viewBox="0 0 ${W} 86"><defs><marker id="arr" markerWidth="8" markerHeight="8" refX="5" refY="4" orient="auto"><path d="M0 0L8 4L0 8z" fill="#FF8A3D"/></marker></defs>
        <path d="M${pad - 8} 56H${W - pad + 8}" stroke="${INK}" stroke-width="3" stroke-linecap="round"/>${ticks.join("")}${jumps}${st}${end}</svg>`;
    },
    array(v) {
      const rows = Math.max(1, Math.min(+v.rows || 1, 10)), cols = Math.max(1, Math.min(+v.cols || 1, 10));
      let k = 0;
      return `<div class="viz-array" style="grid-template-columns:repeat(${cols},1fr)">${Array.from({ length: rows * cols }, () => itemSvg(v.item || "star", false, k++)).join("")}</div>
        <div class="viz-cap">${rows} ${plural(rows, "ряд", "ряди", "рядів")} по ${cols}</div>`;
    },
    bar(v) {
      const parts = (v.parts || []).slice(0, 5);
      const nums = parts.map(num);
      const total = nums.every((n) => n !== null) ? nums.reduce((a, b) => a + b, 0) : null;
      return `<div class="viz-bar">
        <div class="viz-bar__whole"><span>${q(v.whole)}</span></div>
        <div class="viz-bar__row">${parts.map((p, i) => `<div class="viz-bar__part ${p === "?" ? "is-q" : ""}" style="flex:${total && nums[i] ? nums[i] : 1}">${q(p)}</div>`).join("")}</div>
        ${v.label ? `<div class="viz-cap">${esc(v.label)}</div>` : ""}</div>`;
    },
    column(v) {
      const a = String(v.a || ""), b = String(v.b || ""), op = esc(v.op || "+");
      const na = +a, nb = +b;
      let resLen = Math.max(a.length, b.length);
      if (Number.isFinite(na) && Number.isFinite(nb)) {
        const r = op === "+" ? na + nb : op === "×" ? na * nb : Math.abs(na - nb);
        resLen = Math.max(resLen, String(Math.round(r)).length);
      }
      const w = Math.min(resLen, 6);
      const cls = (i, len) => ["viz-o", "viz-d", "viz-s", "viz-t"][len - 1 - i] || "";
      const row = (str) => {
        const padded = str.padStart(w, " ");
        return padded.split("").map((ch, i) => `<span class="viz-cell ${ch === " " ? "" : cls(i, w)}">${ch === " " ? "" : esc(ch)}</span>`).join("");
      };
      const heads = ["од", "дес", "сот", "тис"].slice(0, w).reverse().map((h) => `<span class="viz-cell viz-head">${h}</span>`).join("");
      return `<div class="viz-column" style="grid-template-columns:28px repeat(${w}, 34px)">
        <span></span>${heads}
        <span></span>${row(a)}
        <span class="viz-cell viz-sign">${op}</span>${row(b)}
        <span class="viz-line" style="grid-column:1 / span ${w + 1}"></span>
        <span></span>${Array.from({ length: w }, () => `<span class="viz-cell viz-blank">?</span>`).join("")}
      </div>`;
    },
    fraction(v) {
      const n = Math.max(1, Math.min(+v.parts || 2, 12)), k = Math.max(0, Math.min(+v.shaded || 0, n));
      if (v.shape === "bar") {
        return `<div class="viz-frbar">${Array.from({ length: n }, (_, i) => `<span class="${i < k ? "is-on" : ""}"></span>`).join("")}</div>`;
      }
      const r = 40, c = 46;
      const slices = Array.from({ length: n }, (_, i) => {
        const a0 = (i / n) * 2 * Math.PI - Math.PI / 2, a1 = ((i + 1) / n) * 2 * Math.PI - Math.PI / 2;
        const p = `M${c} ${c}L${c + r * Math.cos(a0)} ${c + r * Math.sin(a0)}A${r} ${r} 0 ${n === 1 ? 1 : 0} 1 ${c + r * Math.cos(a1)} ${c + r * Math.sin(a1)}Z`;
        return `<path d="${p}" fill="${i < k ? "#FF8A3D" : "#FFF6E0"}" stroke="${INK}" stroke-width="2.5" stroke-linejoin="round"/>`;
      }).join("");
      return `<svg class="viz-svg viz-pie" viewBox="0 0 92 92">${n === 1 ? `<circle cx="${c}" cy="${c}" r="${r}" fill="${k ? "#FF8A3D" : "#FFF6E0"}" stroke="${INK}" stroke-width="2.5"/>` : slices}</svg>`;
    },
    word(v) {
      const parts = (v.syllables || []).slice(0, 8);
      const stress = num(v.stress);
      return `<div class="viz-word">${parts.map((p, i) => `<span class="viz-syl viz-syl--${i % 3}">${i === stress ? '<i class="viz-stress">´</i>' : ""}${esc(p).replace(/_/g, '<b class="viz-gap"></b>')}</span>`).join('<span class="viz-dash">-</span>')}</div>`;
    },
  };

  function renderVisual(raw) {
    let spec;
    try { spec = JSON.parse(raw.trim()); } catch (e) { return null; }
    const list = Array.isArray(spec) ? spec : [spec];
    const out = list.slice(0, 3).map((v) => {
      const fn = v && VIZ[v.type];
      if (!fn) return "";
      try {
        return `<div class="viz">${v.title ? `<div class="viz-title">${esc(v.title)}</div>` : ""}${fn(v)}</div>`;
      } catch (e) { return ""; }
    }).join("");
    return out || null;
  }

  const haptic = {
    ok() { sound.ok(); try { tg.HapticFeedback.notificationOccurred("success"); } catch (e) {} },
    bad() { sound.bad(); try { tg.HapticFeedback.notificationOccurred("error"); } catch (e) {} },
    tap() { try { tg.HapticFeedback.impactOccurred("light"); } catch (e) {} },
  };

  let toastTimer;
  function toast(text) {
    const t = $("#toast");
    t.textContent = text;
    t.classList.add("is-on");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => t.classList.remove("is-on"), 2800);
  }

  function confirmAsk(text) {
    return new Promise((resolve) => {
      if (tg && tg.showConfirm) {
        try { tg.showConfirm(text, (ok) => resolve(!!ok)); return; } catch (e) {}
      }
      resolve(window.confirm(text));
    });
  }

  // ---------- API ----------
  async function api(path, opts) {
    opts = opts || {};
    const headers = { "X-Init-Data": (tg && tg.initData) || "" };
    let body = opts.body;
    if (body && !(body instanceof FormData)) {
      headers["Content-Type"] = "application/json";
      body = JSON.stringify(body);
    }
    let res;
    try {
      res = await fetch(path, { method: opts.method || (body ? "POST" : "GET"), headers, body });
    } catch (e) {
      throw new Error("Немає зв'язку з Совою. Перевір інтернет.");
    }
    let data = {};
    try { data = await res.json(); } catch (e) {}
    if (!res.ok) {
      const err = new Error(data.error || "Щось пішло не так. Спробуй ще раз.");
      err.status = res.status;
      throw err;
    }
    return data;
  }

  // ---------- Тема і прикраси ----------
  function setTheme(theme) {
    theme = THEMES[theme] ? theme : "sky";
    document.body.dataset.theme = theme;
    const decor = $("#decor");
    decor.innerHTML = THEMES[theme].map((e, i) =>
      `<span style="left:${[6, 80, 14, 72, 44][i % 5]}%;top:${[12, 22, 62, 74, 40][i % 5]}%;animation-delay:${i * 1.7}s">${e}</span>`
    ).join("");
    try { tg.setHeaderColor(getComputedStyle(document.body).getPropertyValue("--bg1").trim()); } catch (e) {}
    try { tg.setBackgroundColor(getComputedStyle(document.body).getPropertyValue("--bg2").trim()); } catch (e) {}
  }
  const themeOf = (child) => (child && child.profile && child.profile.theme) || "sky";

  // ---------- Навігація ----------
  const stack = [];
  function render(html, opts) {
    opts = opts || {};
    const sec = document.createElement("section");
    sec.className = "screen is-active" + (opts.chat ? " screen--chat" : "");
    sec.innerHTML = html;
    app.innerHTML = "";
    app.appendChild(sec);
    window.scrollTo(0, 0);
    return sec;
  }
  function go(fn, ...args) {
    stack.push({ fn, args });
    updateBack();
    return fn(...args);
  }
  function replace(fn, ...args) {
    stack.pop();
    return go(fn, ...args);
  }
  function back() {
    if (stack.length <= 1) return;
    stack.pop();
    const top = stack[stack.length - 1];
    updateBack();
    top.fn(...top.args);
  }
  function home() {
    stack.length = 0;
    return state.child ? go(childHome, state.child) : go(profiles);
  }
  function updateBack() {
    if (!tg || !tg.BackButton) return;
    try { stack.length > 1 ? tg.BackButton.show() : tg.BackButton.hide(); } catch (e) {}
  }
  const topbar = (title, right) => `
    <div class="topbar">
      <button class="icon-btn" data-act="back" aria-label="Назад">${ico("back")}</button>
      <div class="topbar__title">${title}</div>${right || ""}
    </div>`;
  app.addEventListener("click", (e) => {
    if (e.target.closest("[data-act=back]")) { haptic.tap(); back(); }
  });

  // =====================================================================
  // ПРОФІЛІ
  // =====================================================================
  async function loadState() {
    const data = await api("/api/state");
    state.children = data.children;
    state.avatars = data.avatars;
    state.user = data.user;
  }

  // ---------- Онбординг для батьків (один раз) ----------
  const INTRO = [
    {
      art: `<div class="intro-art">${owl("owl--big owl--hop")}</div>`,
      title: "Сова допомагає з домашкою, а не робить її",
      text: "Помічник для дітей 1–4 класу. Дитина розбирається сама — а ви вільні.",
    },
    {
      art: `<div class="intro-steps">
        <div class="intro-step" style="animation-delay:.05s">${ico("camera", "ico--l")}<span><b>Фото задачі</b>Дитина сфотографує, напише або скаже</span></div>
        <div class="intro-step" style="animation-delay:.15s">${ico("bulb", "ico--l")}<span><b>Крок за кроком</b>Сова ставить навідні питання й малює схеми — відповідь не підказує</span></div>
        <div class="intro-step" style="animation-delay:.25s">${ico("check", "ico--l")}<span><b>Пояснення своїми словами</b>Задача зарахована, коли дитина розуміє, як її розв'язала</span></div>
        <div class="intro-step" style="animation-delay:.35s">${ico("medal", "ico--l")}<span><b>Закріплення</b>Схожі задачі, щоб тема засіла в голові</span></div>
      </div>`,
      title: "Як це працює",
      text: "",
    },
    {
      art: `<div class="intro-steps">
        <div class="intro-step">${ico("chart", "ico--l")}<span><b>Звіт для батьків</b>Що робили, що вдається, де допомогти</span></div>
        <div class="intro-step">${ico("heart", "ico--l")}<span><b>Під кожну дитину</b>Пояснює через те, що дитина любить: ігри, тварин, космос</span></div>
        <div class="intro-step">${ico("question", "ico--l")}<span><b>Чесно</b>Сова — штучний інтелект і зрідка може помилитися. Важливе варто перевірити</span></div>
      </div>`,
      title: "А ви бачите прогрес",
      text: "",
    },
  ];

  function intro(step) {
    setTheme("sky");
    const s = INTRO[step];
    const last = step === INTRO.length - 1;
    const sec = render(`
      <div class="intro-top">
        <div class="dots" style="margin:0">${INTRO.map((_, i) => `<i class="${i <= step ? "is-on" : ""}"></i>`).join("")}</div>
        ${last ? "" : `<button class="btn btn--small" data-skip>Пропустити</button>`}
      </div>
      <div class="intro">
        ${s.art}
        <h1>${s.title}</h1>
        ${s.text ? `<p class="lead">${s.text}</p>` : ""}
      </div>
      <div class="btn-row">
        <button class="btn btn--primary btn--block" data-next>${last ? "Додати дитину" : "Далі"}</button>
      </div>`);
    const finish = async () => {
      state.user.onboarded = true;
      api("/api/onboarded", { body: {} }).catch(() => {});
      stack.length = 0;
      await go(profiles);
      if (!state.children.length) go(childForm, null);
    };
    $("[data-next]", sec).onclick = () => { haptic.tap(); last ? finish() : replace(intro, step + 1); };
    const skip = $("[data-skip]", sec);
    if (skip) skip.onclick = finish;
  }

  async function profiles() {
    state.child = null;
    setTheme("sky");
    await loadState().catch(showFatal);
    if (!state.avatars.length) return;
    if (!state.user.onboarded && !state.children.length) {
      stack.length = 0;
      return go(intro, 0);
    }
    if (!state.children.length) {
      const sec = render(`
        <div class="center-stack">
          ${owl("owl--big owl--hop")}
          <h1>Привіт! Я Сова Соня</h1>
          <p class="lead">Допомагаю дітям 1–4 класу з домашкою: пояснюю так, щоб дитина зрозуміла сама, а не списала.</p>
        </div>
        <div class="btn-row"><button class="btn btn--primary btn--block" data-add>Додати дитину</button></div>`);
      $("[data-add]", sec).onclick = () => go(childForm, null);
      return;
    }
    const sec = render(`
      <div class="hello">${owl("owl--float")}<div class="speech">Хто сьогодні вчиться?</div></div>
      <div class="grid">
        ${state.children.map((c, i) => `
          <button class="kid" data-kid="${c.id}" style="animation-delay:${i * 0.05}s">
            <span class="kid__avatar">${esc(c.avatar)}</span>
            <span><span class="kid__name">${esc(c.name)}</span>
              <div class="kid__meta">${c.grade} клас · ⭐ ${c.stars}${c.streak ? " · 🔥 " + c.streak : ""}</div></span>
            <span class="kid__go">›</span>
          </button>`).join("")}
        <button class="kid kid--add" data-add><span class="kid__avatar">${ico("plus", "ico--l")}</span><span class="kid__name">Додати дитину</span></button>
      </div>
      <button class="parent-banner" data-parents>${ico("home", "ico--l")}<span>Для батьків<div class="kid__meta">Прогрес, звіти, налаштування</div></span><span class="kid__go">›</span></button>`);
    $$("[data-kid]", sec).forEach((b) => b.onclick = () => {
      haptic.tap();
      const child = state.children.find((c) => c.id === +b.dataset.kid);
      state.child = child;
      child.profile ? go(childHome, child) : go(onboarding, child, 0, {});
    });
    $("[data-add]", sec).onclick = () => go(childForm, null);
    $("[data-parents]", sec).onclick = () => go(parents);
  }

  function childForm(child) {
    setTheme(themeOf(child));
    const f = { name: child ? child.name : "", grade: child ? child.grade : 0, avatar: child ? child.avatar : state.avatars[0] };
    const sec = render(`
      ${topbar(child ? "Змінити профіль" : "Нова дитина")}
      <div class="field"><label for="f-name">Як звати?</label>
        <input class="input" id="f-name" maxlength="30" placeholder="Ім'я" value="${esc(f.name)}" autocomplete="off"></div>
      <div class="field"><label>Клас</label>
        <div class="choices">${[1, 2, 3, 4].map((g) => `<button class="choice choice--grade ${f.grade === g ? "is-on" : ""}" data-grade="${g}">${g}</button>`).join("")}</div></div>
      <div class="field"><label>Хто ти сьогодні?</label>
        <div class="choices">${state.avatars.map((a) => `<button class="choice choice--avatar ${f.avatar === a ? "is-on" : ""}" data-avatar="${a}">${a}</button>`).join("")}</div></div>
      <div class="btn-row"><button class="btn btn--primary btn--block" data-save>${child ? "Зберегти" : "Далі"}</button></div>`);
    $$("[data-grade]", sec).forEach((b) => b.onclick = () => {
      f.grade = +b.dataset.grade; haptic.tap();
      $$("[data-grade]", sec).forEach((x) => x.classList.toggle("is-on", x === b));
    });
    $$("[data-avatar]", sec).forEach((b) => b.onclick = () => {
      f.avatar = b.dataset.avatar; haptic.tap();
      $$("[data-avatar]", sec).forEach((x) => x.classList.toggle("is-on", x === b));
    });
    $("[data-save]", sec).onclick = async (e) => {
      f.name = $("#f-name", sec).value.trim();
      if (!f.name) return toast("Напиши ім'я");
      if (!f.grade) return toast("Вибери клас");
      e.target.disabled = true;
      try {
        const saved = await api(child ? `/api/children/${child.id}` : "/api/children", { method: child ? "PUT" : "POST", body: f });
        state.child = saved;
        haptic.ok();
        if (child) { toast("Збережено"); back(); } else { stack.pop(); go(onboarding, saved, 0, {}); }
      } catch (err) { toast(err.message); e.target.disabled = false; }
    };
  }

  // ---------- Знайомство: 3 питання ----------
  function onboarding(child, step, answers) {
    setTheme(answers.theme || themeOf(child));
    const dots = `<div class="dots">${[0, 1, 2].map((i) => `<i class="${i <= step ? "is-on" : ""}"></i>`).join("")}</div>`;
    const name = esc(child.name);
    const next = (patch) => { Object.assign(answers, patch); haptic.tap(); replace(onboarding, child, step + 1, answers); };

    if (step === 0) {
      const chosen = new Set(answers.likes || []);
      const sec = render(`
        ${topbar("Знайомство")}${dots}
        <div class="hello">${owl("owl--float")}<div class="speech">Привіт, ${name}! Що ти любиш найбільше? Можна кілька.</div></div>
        <div class="choices">${LIKES.map((l) => `
          <button class="choice choice--big ${chosen.has(l.label) ? "is-on" : ""}" data-like="${l.id}">
            <span class="choice__emoji">${l.emoji}</span>${l.label}</button>`).join("")}</div>
        <div class="btn-row"><button class="btn btn--primary btn--block" data-next>Далі</button></div>`);
      $$("[data-like]", sec).forEach((b) => b.onclick = () => {
        const like = LIKES.find((l) => l.id === b.dataset.like);
        chosen.has(like.label) ? chosen.delete(like.label) : chosen.add(like.label);
        b.classList.toggle("is-on");
        haptic.tap();
        const first = LIKES.find((l) => chosen.has(l.label));
        setTheme(first ? first.theme : "sky");
      });
      $("[data-next]", sec).onclick = () => {
        if (!chosen.size) return toast("Вибери хоча б одне 🙂");
        const first = LIKES.find((l) => chosen.has(l.label));
        next({ likes: Array.from(chosen), theme: first.theme });
      };
    } else if (step === 1) {
      const sec = render(`
        ${topbar("Знайомство")}${dots}
        <div class="hello">${owl("owl--float")}<div class="speech">Яка твоя улюблена гра, мультик чи книжка?</div></div>
        <div class="choices" style="margin-bottom:14px">${GAMES.map((g) => `<button class="choice" data-game="${g}">${g}</button>`).join("")}</div>
        <input class="input" id="f-game" maxlength="60" placeholder="Або напиши свою" value="${esc(answers.favorite_game || "")}">
        <div class="btn-row"><button class="btn btn--primary btn--block" data-next>Далі</button>
          <button class="btn btn--ghost btn--block" data-skip>Пропустити</button></div>`);
      $$("[data-game]", sec).forEach((b) => b.onclick = () => {
        $("#f-game", sec).value = b.dataset.game;
        $$("[data-game]", sec).forEach((x) => x.classList.toggle("is-on", x === b));
        haptic.tap();
      });
      $("[data-next]", sec).onclick = () => next({ favorite_game: $("#f-game", sec).value.trim() });
      $("[data-skip]", sec).onclick = () => next({ favorite_game: "" });
    } else if (step === 2) {
      const sec = render(`
        ${topbar("Знайомство")}${dots}
        <div class="hello">${owl("owl--float")}<div class="speech">А як тобі легше зрозуміти щось нове?</div></div>
        <div class="choices">${STYLES.map((s, i) => `
          <button class="choice choice--big" data-style="${i}"><span class="choice__emoji">${s.emoji}</span>${s.label}</button>`).join("")}</div>`);
      $$("[data-style]", sec).forEach((b) => b.onclick = async () => {
        b.classList.add("is-on");
        haptic.ok();
        answers.learn_style = STYLES[+b.dataset.style].label;
        try {
          const saved = await api(`/api/children/${child.id}/profile`, { method: "PUT", body: answers });
          state.child = saved;
          stack.length = 0;
          go(childHome, saved, true);
        } catch (err) { toast(err.message); }
      });
    }
  }

  // =====================================================================
  // ДОМАШНІЙ ЕКРАН ДИТИНИ
  // =====================================================================
  async function childHome(child, firstTime) {
    setTheme(themeOf(child));
    let data;
    try { data = await api(`/api/children/${child.id}/home`); } catch (err) { return showFatal(err); }
    child = state.child = data.child;
    const deco = THEMES[themeOf(child)];
    const greet = firstTime ? `Тепер я знаю тебе краще, ${esc(child.name)}! Почнемо?`
      : pick([`Привіт, ${esc(child.name)}! Що робимо сьогодні?`, `${esc(child.name)}, я вже чекала! 🦉`, `Готові до пригод, ${esc(child.name)}?`]);
    const pending = child.practice_pending;
    const sec = render(`
      <div class="topbar">
        <button class="icon-btn" data-switch aria-label="Змінити дитину" style="font-size:24px">${esc(child.avatar)}</button>
        <div class="topbar__title">${esc(child.name)}</div>
        <button class="icon-btn" data-sound aria-label="Звук">${sound.on ? "🔊" : "🔇"}</button>
      </div>
      <div class="scene">
        <span class="scene__deco" style="right:16px;top:12px">${deco[0]}</span>
        <span class="scene__deco" style="right:64px;top:46px;font-size:20px">${deco[1]}</span>
        ${owl("owl--float")}<div class="speech">${greet}</div>
      </div>
      <div class="stats" style="margin-top:14px">
        <div class="stat">${ico("star", "ico--l")}<div><div class="stat__value">${child.stars}</div><div class="stat__label">${plural(child.stars, "зірка", "зірки", "зірок")}</div></div></div>
        <div class="stat">${ico("fire", "ico--l")}<div><div class="stat__value">${child.streak}</div><div class="stat__label">${plural(child.streak, "день", "дні", "днів")} поспіль</div></div></div>
      </div>
      ${data.open_session ? `<button class="parent-banner" data-continue="${data.open_session.id}">${ico("book", "ico--l")}<span>Продовжити домашку<div class="kid__meta">Ми ще не закінчили</div></span><span class="kid__go">›</span></button>` : ""}
      <div class="grid grid--2" style="margin-top:16px">
        <button class="action action--main" data-hw>${ico("camera", "ico--xl")}<span class="action__title">Допомога з домашкою</span><span class="action__sub">Сфотографуй завдання — розберемо разом</span></button>
        <button class="action action--b" data-practice style="animation-delay:.05s">${pending ? `<span class="badge">${pending}</span>` : ""}${ico("medal", "ico--xl")}<span class="action__title">Закріпити</span><span class="action__sub">${pending ? "Задачі від Сови" : "Після домашки"}</span></button>
        <button class="action action--c" data-drill style="animation-delay:.1s">${ico("target", "ico--xl")}<span class="action__title">Тренажер</span><span class="action__sub">Швидкий рахунок</span></button>
      </div>
      ${data.recent.length ? `<h2>Нещодавно</h2><div class="recent">${data.recent.slice(0, 3).map((r) => `
        <div class="recent__item">${r.kind === "homework" ? "📚" : "🎯"} ${esc(r.title)}
          <small>${r.kind === "drill" ? `${r.first_try}/${r.total}` : r.status === "done" ? "✅" : "…"}</small></div>`).join("")}</div>` : ""}`);
    $("[data-switch]", sec).onclick = () => { haptic.tap(); stack.length = 0; go(profiles); };
    $("[data-sound]", sec).onclick = (e) => {
      const on = sound.toggle();
      e.currentTarget.textContent = on ? "🔊" : "🔇";
      toast(on ? "Звук увімкнено" : "Звук вимкнено");
    };
    $("[data-hw]", sec).onclick = () => { haptic.tap(); go(hwCapture, child); };
    $("[data-practice]", sec).onclick = () => {
      haptic.tap();
      pending ? go(practice, child) : toast("Спочатку зроби домашку з Совою — і тут з'являться схожі задачі 🦉");
    };
    $("[data-drill]", sec).onclick = () => { haptic.tap(); go(drillMenu, child); };
    const cont = $("[data-continue]", sec);
    if (cont) cont.onclick = () => go(hwChat, child, +cont.dataset.continue, null);
  }

  // =====================================================================
  // ДОМАШКА З СОВОЮ
  // =====================================================================
  function readImage(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onerror = reject;
      reader.onload = () => {
        const img = new Image();
        img.onerror = reject;
        img.onload = () => {
          const max = 1024;
          const k = Math.min(1, max / Math.max(img.width, img.height));
          const c = document.createElement("canvas");
          c.width = Math.round(img.width * k);
          c.height = Math.round(img.height * k);
          c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
          resolve(c.toDataURL("image/jpeg", 0.75));
        };
        img.src = reader.result;
      };
      reader.readAsDataURL(file);
    });
  }

  function pickPhoto(camera) {
    return new Promise((resolve) => {
      const input = $(camera ? "#file-camera" : "#file-gallery");
      input.value = "";
      input.onchange = async () => {
        const file = input.files && input.files[0];
        if (!file) return resolve(null);
        try { resolve(await readImage(file)); } catch (e) { toast("Не вдалося відкрити фото"); resolve(null); }
      };
      input.click();
    });
  }

  // Запис голосу
  const voice = {
    rec: null,
    supported() { return !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia && window.MediaRecorder); },
    async toggle(btn, onText) {
      if (this.rec) { this.rec.stop(); return; }
      if (!this.supported()) return toast("Голос тут не працює — напиши, будь ласка 🙂");
      let stream;
      try { stream = await navigator.mediaDevices.getUserMedia({ audio: true }); }
      catch (e) { return toast("Дозволь доступ до мікрофона, щоб говорити з Совою"); }
      const mime = ["audio/webm", "audio/mp4", "audio/ogg"].find((m) => MediaRecorder.isTypeSupported && MediaRecorder.isTypeSupported(m)) || "";
      const rec = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined);
      const chunks = [];
      this.rec = rec;
      btn.classList.add("is-rec");
      haptic.tap();
      sound.rec();
      const stopTimer = setTimeout(() => rec.state !== "inactive" && rec.stop(), 60000);
      rec.ondataavailable = (e) => e.data.size && chunks.push(e.data);
      rec.onstop = async () => {
        clearTimeout(stopTimer);
        stream.getTracks().forEach((t) => t.stop());
        btn.classList.remove("is-rec");
        this.rec = null;
        const type = rec.mimeType || mime || "audio/webm";
        const blob = new Blob(chunks, { type });
        if (blob.size < 1500) return toast("Запис закороткий — натисни й говори");
        const fd = new FormData();
        fd.append("audio", blob, "voice." + (type.includes("mp4") ? "mp4" : type.includes("ogg") ? "ogg" : "webm"));
        btn.disabled = true;
        toast("Слухаю… 🦉");
        try { const r = await api("/api/voice", { body: fd }); onText(r.text); }
        catch (err) { toast(err.message); }
        btn.disabled = false;
      };
      rec.start();
    },
  };

  function hwCapture(child) {
    setTheme(themeOf(child));
    let photo = null;
    const sec = render(`
      ${topbar("Домашка")}
      <div class="hello">${owl("owl--float")}<div class="speech">Покажи мені завдання — сфотографуй його 📸</div></div>
      <div class="capture">
        <div id="photo-slot">
          <button class="capture__photo" data-camera>${ico("camera")}<span>Сфотографувати</span></button>
        </div>
        <button class="btn btn--ghost btn--small" data-gallery style="justify-self:center">${ico("picture", "ico--s")} Вибрати з галереї</button>
        <div class="or">або напиши чи скажи</div>
        <div class="input-row">
          <textarea class="textarea" id="hw-text" rows="2" placeholder="Наприклад: у Петрика 7 яблук…"></textarea>
          ${voice.supported() ? `<button class="mic" data-mic aria-label="Сказати голосом">${ico("mic")}</button>` : ""}
        </div>
      </div>
      <div class="btn-row"><button class="btn btn--primary btn--block" data-start>Почати з Совою</button></div>`);
    const slot = $("#photo-slot", sec);
    const showPhoto = (data) => {
      if (!data) return;
      photo = data;
      haptic.ok();
      slot.innerHTML = `<div class="preview"><img src="${data}" alt="Фото завдання"><button class="icon-btn" data-remove aria-label="Прибрати фото">✕</button></div>`;
      $("[data-remove]", slot).onclick = () => replace(hwCapture, child);
    };
    $("[data-camera]", sec).onclick = async () => showPhoto(await pickPhoto(true));
    $("[data-gallery]", sec).onclick = async () => showPhoto(await pickPhoto(false));
    const mic = $("[data-mic]", sec);
    if (mic) mic.onclick = () => voice.toggle(mic, (t) => { const ta = $("#hw-text", sec); ta.value = (ta.value ? ta.value + " " : "") + t; });
    $("[data-start]", sec).onclick = async (e) => {
      const text = $("#hw-text", sec).value.trim();
      if (!photo && !text) return toast("Сфотографуй або напиши завдання 🙂");
      e.target.disabled = true;
      e.target.textContent = "Сова читає…";
      try {
        const r = await api("/api/homework/start", { body: { child_id: child.id, text, image: photo } });
        sound.pop();
        const first = [{ role: "user", text: text || "Ось моє завдання на фото.", photo }, { role: "assistant", text: r.reply }];
        replace(hwChat, child, r.session_id, first);
      } catch (err) {
        toast(err.message);
        e.target.disabled = false;
        e.target.textContent = "Почати з Совою";
      }
    };
  }

  const QUICK = [
    { emoji: "🤔", text: "Не розумію", say: "Я не розумію. Поясни, будь ласка, інакше." },
    { emoji: "🖼️", text: "Покажи малюнком", say: "Покажи мені це малюнком, будь ласка." },
    { emoji: "💡", text: "Підкажи", say: "Дай мені маленьку підказку." },
    { emoji: "✅", text: "Перевір мене", say: "Перевір, будь ласка, чи я правильно роблю." },
    { emoji: "🔁", text: "Ще схожу", say: "Дай мені ще схожу задачу, щоб потренуватись." },
  ];

  async function hwChat(child, sid, initial) {
    setTheme(themeOf(child));
    let messages = initial;
    if (!messages) {
      try {
        const s = await api(`/api/homework/${sid}`);
        messages = s.messages.map((m) => ({ role: m.role, text: m.text, photo: null, hadPhoto: m.has_image }));
      } catch (err) { return showFatal(err); }
    }
    const sec = render(`
      ${topbar("Розбираємо разом", `<button class="btn btn--green btn--small" data-done>Готово!</button>`)}
      <div class="chat" id="chat"></div>
      <div class="chat-bottom">
        <div class="quick">${QUICK.map((q, i) => `<button data-quick="${i}">${q.emoji} ${q.text}</button>`).join("")}</div>
        <div class="input-row">
          <textarea class="textarea" id="say" rows="1" placeholder="Напиши Сові…"></textarea>
          ${voice.supported() ? `<button class="mic" data-mic aria-label="Сказати голосом">${ico("mic")}</button>` : ""}
          <button class="send" data-send aria-label="Надіслати">${ico("send")}</button>
        </div>
      </div>`, { chat: true });
    const chat = $("#chat", sec);
    const bubble = (m) => {
      if (m.role === "assistant") return `<div class="msg msg--sova"><img class="msg__owl" src="owl.svg" alt=""><div class="msg__bubble">${md(m.text)}</div></div>`;
      const img = m.photo ? `<img class="msg__img" src="${m.photo}" alt="">` : m.hadPhoto ? "📷 " : "";
      return `<div class="msg msg--kid"><div class="msg__bubble">${img}${esc(m.text)}</div></div>`;
    };
    chat.innerHTML = messages.map(bubble).join("");
    fitVisuals(chat);
    const scroll = () => { chat.scrollTop = chat.scrollHeight; };
    setTimeout(scroll, 30);

    const input = $("#say", sec);
    input.addEventListener("input", () => { input.style.height = "auto"; input.style.height = Math.min(input.scrollHeight, 140) + "px"; });
    let busy = false;
    const send = async (text) => {
      text = (text || "").trim();
      if (!text || busy) return;
      busy = true;
      haptic.tap();
      sound.send();
      chat.insertAdjacentHTML("beforeend", bubble({ role: "user", text }));
      chat.insertAdjacentHTML("beforeend", `<div class="msg msg--sova" id="typing"><img class="msg__owl" src="owl.svg" alt=""><div class="msg__bubble typing"><i></i><i></i><i></i></div></div>`);
      scroll();
      try {
        const r = await api(`/api/homework/${sid}/say`, { body: { text } });
        $("#typing", chat).remove();
        sound.pop();
        chat.insertAdjacentHTML("beforeend", bubble({ role: "assistant", text: r.reply }));
        fitVisuals(chat);
      } catch (err) {
        $("#typing", chat).remove();
        toast(err.message);
      }
      busy = false;
      scroll();
    };
    $("[data-send]", sec).onclick = () => { const t = input.value; input.value = ""; input.style.height = "auto"; send(t); };
    input.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); $("[data-send]", sec).click(); }
    });
    $$("[data-quick]", sec).forEach((b) => b.onclick = () => send(QUICK[+b.dataset.quick].say));
    const mic = $("[data-mic]", sec);
    if (mic) mic.onclick = () => voice.toggle(mic, (t) => send(t));
    $("[data-done]", sec).onclick = async (e) => {
      if (busy) return;
      e.target.disabled = true;
      e.target.textContent = "Хвилинку…";
      try {
        const r = await api(`/api/homework/${sid}/finish`, { body: {} });
        haptic.ok();
        replace(celebrate, child, r);
      } catch (err) {
        toast(err.message);
        e.target.disabled = false;
        e.target.textContent = "Готово!";
      }
    };
  }

  function confetti(sec) {
    sound.win();
    const box = document.createElement("div");
    box.className = "confetti";
    const colors = ["#FFD23F", "#FF6B6B", "#4CC9F0", "#2EC4B6", "#7B61FF", "#FF8A3D"];
    for (let i = 0; i < 40; i++) {
      const p = document.createElement("i");
      p.style.left = Math.random() * 100 + "%";
      p.style.background = pick(colors);
      p.style.animationDuration = 1.8 + Math.random() * 1.8 + "s";
      p.style.animationDelay = Math.random() * 0.6 + "s";
      box.appendChild(p);
    }
    sec.appendChild(box);
    setTimeout(() => box.remove(), 4500);
  }

  function celebrate(child, result) {
    const n = result.practice_added || 0;
    const sec = render(`
      <div class="center-stack celebrate">
        ${owl("owl--big owl--hop")}
        <h1>Ти молодець, ${esc(child.name)}!</h1>
        <div class="big-stars">${Array.from({ length: result.stars_added || 3 }, (_, i) => `<span style="animation-delay:${0.3 + i * 0.15}s">⭐</span>`).join("")}</div>
        <p class="lead">${esc(result.title || "Домашку")} розібрали разом. ${n ? `Я приготувала ${n} ${plural(n, "схожу задачу", "схожі задачі", "схожих задач")}, щоб закріпити!` : ""}</p>
      </div>
      <div class="btn-row">
        ${n ? `<button class="btn btn--primary btn--block" data-practice>Закріпити зараз</button>` : ""}
        <button class="btn btn--ghost btn--block" data-home>На головну</button>
      </div>`);
    confetti(sec);
    const pr = $("[data-practice]", sec);
    if (pr) pr.onclick = () => replace(practice, child);
    $("[data-home]", sec).onclick = home;
  }

  // =====================================================================
  // ЗАКРІПЛЕННЯ: задачі від Сови за темою домашки
  // =====================================================================
  async function practice(child) {
    setTheme(themeOf(child));
    let tasks;
    try { tasks = (await api(`/api/practice/${child.id}`)).tasks; } catch (err) { return showFatal(err); }
    if (!tasks.length) {
      const sec = render(`${topbar("Закріпити")}<div class="center-stack">${owl("owl--big")}<p class="lead">Усі задачі розв'язано! Зроби ще домашку з Совою — і з'являться нові.</p></div>
        <div class="btn-row"><button class="btn btn--primary btn--block" data-home>На головну</button></div>`);
      $("[data-home]", sec).onclick = home;
      return;
    }
    let i = 0, right = 0;
    const show = () => {
      const t = tasks[i];
      let attempt = 1;
      const sec = render(`
        <div class="topbar">
          <button class="icon-btn" data-act="back" aria-label="Вийти">${ico("back")}</button>
          <div class="progress"><div class="progress__bar" style="width:${(i / tasks.length) * 100}%"></div></div>
          <div style="font-weight:900">${i + 1}/${tasks.length}</div>
        </div>
        <div class="task-card">
          <div class="task-card__label">${esc(t.topic || "Задача від Сови")}</div>
          <div class="task-card__q">${md(t.question)}</div>
        </div>
        <div class="feedback" id="fb"></div>
        <div class="field"><input class="input" id="ans" placeholder="Твоя відповідь" autocomplete="off" inputmode="text"></div>
        <div class="btn-row"><button class="btn btn--green btn--block" data-check>Перевірити</button></div>`);
      const ans = $("#ans", sec), fb = $("#fb", sec), btn = $("[data-check]", sec);
      setTimeout(() => ans.focus(), 300);
      ans.addEventListener("keydown", (e) => { if (e.key === "Enter") btn.click(); });
      btn.onclick = async () => {
        if (!ans.value.trim() || btn.disabled) return;
        btn.disabled = true;
        try {
          const r = await api(`/api/practice/check/${t.id}`, { body: { answer: ans.value, attempt } });
          ans.classList.remove("is-right", "is-wrong");
          void ans.offsetWidth;
          if (r.correct) {
            ans.classList.add("is-right");
            haptic.ok();
            if (attempt === 1) right++;
            fb.className = "feedback";
            fb.textContent = pick(["Правильно! 🌟", "Супер! 🎉", "Так тримати! 💪"]);
            setTimeout(nextTask, 1100);
          } else if (r.answer) {
            ans.classList.add("is-wrong");
            haptic.bad();
            fb.className = "feedback is-hint";
            fb.innerHTML = `Правильна відповідь: <b>${esc(r.answer)}</b>. Нічого, наступну точно вийде!`;
            btn.disabled = false;
            btn.textContent = "Далі";
            btn.onclick = nextTask;
          } else {
            ans.classList.add("is-wrong");
            haptic.bad();
            attempt++;
            fb.className = r.hint ? "feedback is-hint" : "feedback";
            fb.innerHTML = r.hint ? "💡 " + md(r.hint) : "Майже! Спробуй ще раз 🙂";
            btn.disabled = false;
          }
        } catch (err) { toast(err.message); btn.disabled = false; }
      };
    };
    const nextTask = () => {
      i++;
      if (i < tasks.length) return show();
      const sec = render(`
        <div class="center-stack celebrate">${owl("owl--big owl--hop")}
          <h1>${right === tasks.length ? "Усе правильно!" : "Гарна робота!"}</h1>
          <p class="lead">З першої спроби: ${right} з ${tasks.length}</p></div>
        <div class="btn-row"><button class="btn btn--primary btn--block" data-home>На головну</button></div>`);
      if (right) confetti(sec);
      $("[data-home]", sec).onclick = home;
    };
    show();
  }

  // =====================================================================
  // ТРЕНАЖЕР
  // =====================================================================
  const MODES = [
    { id: "addsub", title: "Додавання і віднімання", icon: "±", color: "#2F9BFF", from: 1 },
    { id: "missing", title: "Знайди пропущене число", icon: "?", color: "#7B61FF", from: 1 },
    { id: "mult", title: "Таблиця множення", icon: "×", color: "#FF8A3D", from: 2 },
    { id: "div", title: "Ділення", icon: "÷", color: "#2EC4B6", from: 2 },
  ];

  function makeTask(mode, grade) {
    const maxTable = grade >= 3 ? 9 : 5;
    if (mode === "addsub") {
      const limit = [0, 10, 100, 1000, 1000][grade];
      const plus = Math.random() < 0.5;
      let a, b;
      if (grade === 1) { a = rand(1, 9); b = rand(1, 9); if (!plus && b > a) [a, b] = [b, a]; if (plus && a + b > 20) b = 20 - a; }
      else if (grade === 2) { a = rand(10, 90); b = rand(2, plus ? 100 - a : a); }
      else { a = rand(100, 900); b = rand(10, plus ? limit - a : a); }
      return plus ? { text: `${a} + ${b} = ?`, answer: a + b, hint: a + b > 10 && grade === 1 ? `Добери до 10: ${a} + ${10 - a} = 10, а потім ще ${b - (10 - a)}` : "Розклади число на десятки й одиниці" }
        : { text: `${a} − ${b} = ?`, answer: a - b, hint: `Перевір додаванням: ? + ${b} = ${a}` };
    }
    if (mode === "missing") {
      const top = grade === 1 ? 10 : grade === 2 ? 20 : 100;
      const c = rand(5, top), a = rand(1, c - 1);
      return { text: `${a} + ? = ${c}`, answer: c - a, hint: `Від ${c} відніми ${a}` };
    }
    if (mode === "mult") {
      const a = rand(2, maxTable), b = rand(1, 10);
      return { text: `${a} × ${b} = ?`, answer: a * b, hint: b <= 5 ? `Це ${b} ${plural(b, "раз", "рази", "разів")} по ${a}: ${Array(b).fill(a).join(" + ")}` : `Знаєш ${a} × ${b - 1}? Додай ще ${a}` };
    }
    const b = rand(2, maxTable), c = rand(1, 10);
    return { text: `${b * c} ÷ ${b} = ?`, answer: c, hint: `Яке число помножити на ${b}, щоб вийшло ${b * c}?` };
  }

  function drillMenu(child) {
    setTheme(themeOf(child));
    const sec = render(`
      ${topbar("Тренажер")}
      <div class="hello">${owl("owl--float")}<div class="speech">10 швидких прикладів. Готовий?</div></div>
      <div class="grid">${MODES.map((m, i) => {
        const locked = child.grade < m.from;
        return `<button class="mode ${locked ? "is-locked" : ""}" data-mode="${m.id}" style="animation-delay:${i * 0.05}s">
          <span class="mode__icon" style="background:${m.color}">${m.icon}</span>
          <span><div class="mode__title">${m.title}</div><div class="mode__sub">${locked ? `З ${m.from} класу` : `Для ${child.grade} класу`}</div></span></button>`;
      }).join("")}</div>`);
    $$("[data-mode]", sec).forEach((b) => b.onclick = () => {
      const m = MODES.find((x) => x.id === b.dataset.mode);
      if (child.grade < m.from) return toast(`Це буде з ${m.from} класу 🙂`);
      haptic.tap();
      go(drill, child, m);
    });
  }

  function drill(child, mode) {
    const TOTAL = 10;
    const queue = Array.from({ length: TOTAL }, () => makeTask(mode.id, child.grade));
    let idx = 0, done = 0, first = 0, attempt = 1, input = "";
    const mistakes = [];
    const sec = render(`
      <div class="topbar">
        <button class="icon-btn" data-act="back" aria-label="Вийти">${ico("back")}</button>
        <div class="progress"><div class="progress__bar" id="bar"></div></div>
        <div style="font-weight:900" id="cnt">1/${TOTAL}</div>
      </div>
      <div class="task-card"><div class="task-card__label">${mode.title}</div>
        <div class="task-expr" id="expr"></div><div class="answer-box" id="box"></div></div>
      <div class="feedback" id="fb"></div>
      <div class="keypad" id="pad">${[1, 2, 3, 4, 5, 6, 7, 8, 9].map((n) => `<button data-k="${n}">${n}</button>`).join("")}
        <button data-k="del" aria-label="Стерти">⌫</button><button data-k="0">0</button><button data-k="ok" class="key-ok" aria-label="Перевірити">✓</button></div>`);
    const expr = $("#expr", sec), box = $("#box", sec), fb = $("#fb", sec), pad = $("#pad", sec);
    const draw = () => {
      const t = queue[idx];
      expr.innerHTML = esc(t.text).replace("?", '<span class="gap">?</span>');
      box.textContent = input;
      box.className = "answer-box";
      $("#cnt", sec).textContent = `${Math.min(done + 1, TOTAL)}/${TOTAL}`;
      $("#bar", sec).style.width = (done / TOTAL) * 100 + "%";
    };
    const next = () => {
      idx++; attempt = 1; input = "";
      fb.className = "feedback"; fb.textContent = "";
      pad.classList.remove("is-locked");
      if (idx >= queue.length) return finish();
      draw();
    };
    const finish = async () => {
      const stars = first + (first === TOTAL ? 3 : 0);
      try { await api("/api/drills", { body: { child_id: child.id, mode: mode.id, total: TOTAL, first_try: first, mistakes: mistakes.slice(0, 10), stars } }); }
      catch (err) { toast(err.message); }
      const res = render(`
        <div class="center-stack celebrate">${owl("owl--big owl--hop")}
          <h1>${first >= 9 ? "Неймовірно!" : first >= 6 ? "Молодець!" : "Гарна спроба!"}</h1>
          <p class="lead">З першої спроби: ${first} з ${TOTAL}${stars ? ` · +${stars} ⭐` : ""}</p>
          ${mistakes.length ? `<div class="card" style="text-align:left"><b>Варто повторити:</b><div class="chips" style="margin-top:8px">${mistakes.slice(0, 6).map((m) => `<span>${esc(m)}</span>`).join("")}</div></div>` : ""}
        </div>
        <div class="btn-row"><button class="btn btn--primary btn--block" data-again>Ще раз</button>
          <button class="btn btn--ghost btn--block" data-home>На головну</button></div>`);
      if (first >= 6) confetti(res);
      $("[data-again]", res).onclick = () => replace(drill, child, mode);
      $("[data-home]", res).onclick = home;
    };
    const check = () => {
      if (!input) return;
      const t = queue[idx];
      if (+input === t.answer) {
        box.className = "answer-box is-right";
        haptic.ok();
        if (attempt === 1) first++;
        done++;
        fb.textContent = pick(["Так! 🌟", "Правильно! 🎉", "Супер! 💪", "Чудово! ⭐"]);
        pad.classList.add("is-locked");
        setTimeout(next, 750);
        return;
      }
      box.className = "answer-box is-wrong";
      haptic.bad();
      if (attempt === 1) mistakes.push(t.text.replace(" = ?", "").replace("?", "□"));
      if (attempt === 1) { fb.className = "feedback"; fb.textContent = "Майже! Спробуй ще раз 🙂"; }
      else if (attempt === 2) { fb.className = "feedback is-hint"; fb.innerHTML = "💡 " + esc(t.hint); }
      else {
        fb.className = "feedback is-hint";
        fb.innerHTML = `${esc(t.text.replace("?", t.answer))} — запам'ятай! Повернемось до нього пізніше.`;
        queue.push(t); done++;
        pad.classList.add("is-locked");
        setTimeout(next, 2200);
      }
      attempt++;
      input = "";
      setTimeout(() => { if (box.classList.contains("is-wrong")) box.textContent = ""; }, 500);
    };
    pad.onclick = (e) => {
      const k = e.target.closest("[data-k]");
      if (!k) return;
      haptic.tap();
      const key = k.dataset.k;
      if (key === "ok") return check();
      if (key === "del") input = input.slice(0, -1);
      else if (input.length < 4) input += key;
      box.textContent = input;
      box.className = "answer-box";
    };
    draw();
  }

  // =====================================================================
  // ДЛЯ БАТЬКІВ
  // =====================================================================
  async function parents() {
    setTheme("sky");
    await loadState().catch(showFatal);
    const sec = render(`
      ${topbar("Для батьків")}
      <p class="lead" style="margin:0 4px 14px">Тут видно, як діти займаються, і що варто підтягнути.</p>
      <div class="card setting">
        <div class="setting__row">
          <span class="setting__icon">🌙</span>
          <span class="setting__text"><b>Вечірній звіт у Telegram</b><span>Щодня о 20:00 — якщо діти сьогодні займались</span></span>
          <button class="switch ${state.user.report_enabled !== false ? "is-on" : ""}" data-report-toggle role="switch" aria-checked="${state.user.report_enabled !== false}" aria-label="Вечірній звіт"><i></i></button>
        </div>
        <button class="btn btn--ghost btn--small btn--block" data-report-now style="margin-top:12px">Надіслати звіт зараз</button>
      </div>
      <h2>Діти</h2>
      <div class="grid">${state.children.map((c) => `
        <button class="kid" data-report="${c.id}"><span class="kid__avatar">${esc(c.avatar)}</span>
          <span><span class="kid__name">${esc(c.name)}</span><div class="kid__meta">${c.grade} клас · ⭐ ${c.stars} · 🔥 ${c.streak}</div></span>
          <span class="kid__go">${ico("chart")}</span></button>`).join("")}
        <button class="kid kid--add" data-add><span class="kid__avatar">${ico("plus", "ico--l")}</span><span class="kid__name">Додати дитину</span></button>
      </div>`);
    $$("[data-report]", sec).forEach((b) => b.onclick = () => go(report, state.children.find((c) => c.id === +b.dataset.report)));
    $("[data-add]", sec).onclick = () => go(childForm, null);
    const sw = $("[data-report-toggle]", sec);
    sw.onclick = async () => {
      const on = !sw.classList.contains("is-on");
      sw.classList.toggle("is-on", on);
      sw.setAttribute("aria-checked", on);
      try {
        await api("/api/settings", { method: "PUT", body: { report_enabled: on } });
        state.user.report_enabled = on;
        toast(on ? "Звіт приходитиме щовечора о 20:00" : "Вечірній звіт вимкнено");
      } catch (err) { sw.classList.toggle("is-on", !on); toast(err.message); }
    };
    $("[data-report-now]", sec).onclick = async (e) => {
      e.target.disabled = true;
      try {
        await api("/api/report/send-now", { body: {} });
        haptic.ok();
        toast("Звіт надіслано в чат з ботом 📩");
      } catch (err) { toast(err.message); }
      e.target.disabled = false;
    };
  }

  async function report(child) {
    setTheme(themeOf(child));
    let r;
    try { r = await api(`/api/report/${child.id}`); } catch (err) { return showFatal(err); }
    child = r.child;
    const days = ["Нд", "Пн", "Вт", "Ср", "Чт", "Пт", "Сб"];
    const activeDays = r.week.filter((d) => d.active).length;
    const drills = Object.values(r.drills);
    const p = child.profile || {};
    const sec = render(`
      ${topbar(`${esc(child.avatar)} ${esc(child.name)}`)}
      <div class="card">
        <b>Цей тиждень: ${activeDays} ${plural(activeDays, "день", "дні", "днів")} із заняттями</b>
        <div class="week" style="margin-top:12px">${r.week.map((d) => `<div><i class="${d.active ? "is-on" : ""}"></i>${days[new Date(d.date).getDay()]}</div>`).join("")}</div>
      </div>
      <div class="stats" style="margin-top:12px">
        <div class="stat">${ico("book", "ico--l")}<div><div class="stat__value">${r.homework.length}</div><div class="stat__label">домашок</div></div></div>
        <div class="stat">${ico("medal", "ico--l")}<div><div class="stat__value">${r.practice.correct}/${r.practice.done}</div><div class="stat__label">закріплення</div></div></div>
      </div>
      <div class="card" style="margin-top:12px" id="advice-card">
        <b>🦉 Підсумок тижня від Сови</b>
        <p class="advice muted" id="advice" style="margin-top:6px">Сова прочитає, як минув тиждень, і дасть пораду.</p>
        <button class="btn btn--primary btn--small" data-advice style="margin-top:10px">Отримати підсумок</button>
      </div>
      ${drills.length ? `<h2>Тренажер</h2><div class="card">${drills.map((d) => `
        <div class="bar"><div class="bar__top"><span>${esc(d.name)}</span><span>${d.accuracy}%</span></div>
        <div class="bar__track"><div class="bar__fill" data-w="${d.accuracy}" style="background:${d.accuracy >= 80 ? "var(--green)" : d.accuracy >= 50 ? "#FFB12B" : "var(--red)"}"></div></div></div>`).join("")}
        ${r.hard_examples.length ? `<div style="margin-top:12px"><b>Частіше помиляється:</b><div class="chips" style="margin-top:8px">${r.hard_examples.map((h) => `<span>${esc(h)}</span>`).join("")}</div></div>` : ""}
      </div>` : ""}
      ${r.homework.length ? `<h2>Домашки</h2><div class="card">${r.homework.map((h) => `
        <div class="hw-item"><b>${esc(h.title)}</b><p>${esc(h.summary || (h.status === "open" ? "Ще не завершено" : ""))}</p></div>`).join("")}</div>` : ""}
      ${r.notes ? `<h2>Що допомагає в навчанні</h2><div class="card"><p class="advice">${esc(r.notes.replace(/^- /gm, "• "))}</p></div>` : ""}
      <h2>Профіль</h2>
      <div class="card">
        <p class="advice">${p.likes ? `Любить: ${esc(p.likes.join(", "))}` : "Інтереси ще не вказані"}${p.favorite_game ? `<br>Улюблене: ${esc(p.favorite_game)}` : ""}${p.learn_style ? `<br>Легше розуміє: ${esc(p.learn_style.toLowerCase())}` : ""}</p>
        <div class="grid grid--2" style="margin-top:12px">
          <button class="btn btn--ghost btn--small" data-interests>Інтереси</button>
          <button class="btn btn--ghost btn--small" data-edit>Ім'я і клас</button>
        </div>
        <button class="btn btn--small btn--block" data-delete style="margin-top:10px;color:var(--red)">Видалити профіль</button>
      </div>`);
    requestAnimationFrame(() => $$(".bar__fill", sec).forEach((b) => b.style.width = b.dataset.w + "%"));
    $("[data-advice]", sec).onclick = async (e) => {
      e.target.disabled = true;
      e.target.textContent = "Сова думає…";
      try {
        const a = await api(`/api/report/${child.id}/advice`, { body: {} });
        const el = $("#advice", sec);
        el.classList.remove("muted");
        el.innerHTML = md(a.text);
        e.target.remove();
      } catch (err) { toast(err.message); e.target.disabled = false; e.target.textContent = "Отримати підсумок"; }
    };
    $("[data-interests]", sec).onclick = () => go(onboarding, child, 0, Object.assign({}, child.profile || {}));
    $("[data-edit]", sec).onclick = () => go(childForm, child);
    $("[data-delete]", sec).onclick = async () => {
      if (!(await confirmAsk(`Видалити профіль ${child.name}? Прогрес теж зникне.`))) return;
      try { await api(`/api/children/${child.id}`, { method: "DELETE" }); toast("Профіль видалено"); stack.length = 0; go(profiles); }
      catch (err) { toast(err.message); }
    };
  }

  // =====================================================================
  // Помилки і старт
  // =====================================================================
  function showFatal(err) {
    const outside = err && err.status === 401;
    const sec = render(`
      <div class="center-stack">${owl("owl--big")}
        <h1>${outside ? "Відкрий мене в Telegram" : "Ой!"}</h1>
        <p class="lead">${outside ? "Сова працює всередині бота: натисни кнопку «Сова 🦉» у чаті з ботом." : esc(err.message)}</p>
      </div>
      ${outside ? "" : `<div class="btn-row"><button class="btn btn--primary btn--block" data-retry>Спробувати ще раз</button></div>`}`);
    const retry = $("[data-retry]", sec);
    if (retry) retry.onclick = () => { stack.length = 0; go(profiles); };
  }

  if (tg) {
    try { tg.ready(); tg.expand(); } catch (e) {}
    try { tg.disableVerticalSwipes(); } catch (e) {}
    try { tg.BackButton.onClick(() => { haptic.tap(); back(); }); } catch (e) {}
  }
  // Кнопка «Відкрити повний звіт» з вечірнього повідомлення веде одразу до батьківської зони
  Promise.resolve(go(profiles)).then(() => {
    if (location.hash.indexOf("parents") !== -1 && state.user && state.children.length) go(parents);
  });
})();
