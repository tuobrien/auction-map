/* Global Watch Database prototype - front end.
   Plain JavaScript, no framework and no build step. Each screen is a function that
   returns HTML; the address after the # decides which screen shows. */
"use strict";

const view = document.getElementById("view");
const tabs = document.getElementById("tabs");
let me = null;       // the signed-in user, or null
let config = {};     // brands, prices, whether Stripe is switched on

// ---------- small helpers ----------

/* Every piece of user-entered text goes through esc() before it is put on the page. */
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const money = (pence) => "£" + (pence / 100).toLocaleString("en-GB", { minimumFractionDigits: pence % 100 ? 2 : 0, maximumFractionDigits: 2 });
const pounds = (n) => "£" + Number(n).toLocaleString("en-GB");
const niceDate = (iso) => new Date(iso + "T12:00:00").toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" });

async function api(path, options = {}) {
  if (options.json) {
    options.body = JSON.stringify(options.json);
    options.headers = { "Content-Type": "application/json" };
    options.method = options.method || "POST";
  }
  const res = await fetch(path, options);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = Array.isArray(data.detail) ? "Please check the details you entered." : data.detail;
    throw Object.assign(new Error(detail || "Something went wrong. Please try again."), { status: res.status });
  }
  return data;
}

function toast(message) {
  const t = document.getElementById("toast");
  t.textContent = message;
  t.classList.remove("hidden");
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => t.classList.add("hidden"), 3500);
}

/* Run an async action from a button: disable it while working, show any error. */
async function busy(button, action) {
  const label = button.textContent;
  button.disabled = true;
  button.textContent = "One moment…";
  try { await action(); } catch (e) { toast(e.message); } finally { button.disabled = false; button.textContent = label; }
}

/* Shrink a phone photo before upload (12 MB camera shots become roughly 400 KB). */
async function shrinkPhoto(file, maxSide = 1600) {
  if (!file.type.startsWith("image/")) return file;
  try {
    const bitmap = await createImageBitmap(file);
    const scale = Math.min(1, maxSide / Math.max(bitmap.width, bitmap.height));
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(bitmap.width * scale);
    canvas.height = Math.round(bitmap.height * scale);
    canvas.getContext("2d").drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    const blob = await new Promise((done) => canvas.toBlob(done, "image/jpeg", 0.85));
    return new File([blob], "photo.jpg", { type: "image/jpeg" });
  } catch { return file; }
}

async function upload(watchId, kind, file) {
  const form = new FormData();
  form.append("kind", kind);
  form.append("file", await shrinkPhoto(file));
  return api(`/api/watches/${watchId}/photos`, { method: "POST", body: form });
}

/* Read text from a photo ON THE PHONE (Tesseract, an open-source reader, ~11 MB, fetched only when first used)
   and return anything that looks like a serial number, most likely first. */
let ocrLoading = null;
function loadOcr() {
  ocrLoading = ocrLoading || new Promise((done, fail) => {
    const tag = document.createElement("script");
    tag.src = "/static/ocr/tesseract.min.js";
    tag.onload = done; tag.onerror = fail;
    document.head.appendChild(tag);
  });
  return ocrLoading;
}
function serialCandidates(text) {
  // A serial: 5 to 20 letters/digits (dashes allowed) containing at least one digit. Longest first.
  const tokens = text.toUpperCase().match(/[A-Z0-9][A-Z0-9-]{3,18}[A-Z0-9]/g) || [];
  return [...new Set(tokens.filter((t) => /\d/.test(t)))].sort((a, b) => b.length - a.length).slice(0, 5);
}
async function readSerials(file) {
  await loadOcr();
  const worker = await Tesseract.createWorker("eng", 1, {
    workerPath: "/static/ocr/worker.min.js", corePath: "/static/ocr", langPath: "/static/ocr",
  });
  try {
    await worker.setParameters({ tessedit_char_whitelist: "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789- " });
    const { data } = await worker.recognize(await shrinkPhoto(file, 2000));
    return serialCandidates(data.text);
  } finally { await worker.terminate(); }
}

// ---------- shared pieces of screen ----------

const STATUS = {
  normal: { label: "Registered", cls: "bg-emerald-500/15 text-emerald-300", dot: "bg-emerald-400" },
  lost: { label: "Reported lost", cls: "bg-amber-500/15 text-amber-300", dot: "bg-amber-400" },
  stolen: { label: "Reported stolen", cls: "bg-red-500/15 text-red-300", dot: "bg-red-400" },
  draft: { label: "Not finished", cls: "bg-white/10 text-mist", dot: "bg-mist" },
};
const statusPill = (w) => {
  const s = STATUS[w.registration === "draft" ? "draft" : w.status];
  return `<span class="pill ${s.cls}"><span class="h-1.5 w-1.5 rounded-full ${s.dot}"></span>${s.label}</span>`;
};

const heading = (small, big, sub = "") => `
  <p class="text-xs font-semibold uppercase tracking-[0.2em] text-gold">${small}</p>
  <h1 class="mt-2 font-display text-3xl leading-tight">${big}</h1>
  ${sub ? `<p class="mt-2 text-sm leading-relaxed text-mist">${sub}</p>` : ""}`;

const steps = (current) => `
  <div class="mb-6 flex gap-1.5" aria-label="Step ${current} of 4">
    ${[1, 2, 3, 4].map((n) => `<div class="h-1 flex-1 rounded-full ${n <= current ? "bg-gold" : "bg-line"}"></div>`).join("")}
  </div>`;

/* A simple watch dial with the hands at a given time, e.g. "10:35". */
function dial(time, size = 168) {
  const [h, m] = time.split(":").map(Number);
  const hourAngle = ((h % 12) + m / 60) * 30, minuteAngle = m * 6;
  const ticks = Array.from({ length: 12 }, (_, i) =>
    `<line x1="50" y1="8" x2="50" y2="${i % 3 ? 12 : 15}" stroke="#c9a55c" stroke-width="${i % 3 ? 1 : 2}" transform="rotate(${i * 30} 50 50)"/>`).join("");
  return `<svg viewBox="0 0 100 100" width="${size}" height="${size}" role="img" aria-label="Watch dial showing ${time}">
    <circle cx="50" cy="50" r="47" fill="#0b0d12" stroke="#c9a55c" stroke-width="2"/>${ticks}
    <line x1="50" y1="50" x2="50" y2="26" stroke="#f4efe4" stroke-width="3.5" stroke-linecap="round" transform="rotate(${hourAngle} 50 50)"/>
    <line x1="50" y1="50" x2="50" y2="14" stroke="#f4efe4" stroke-width="2" stroke-linecap="round" transform="rotate(${minuteAngle} 50 50)"/>
    <circle cx="50" cy="50" r="3" fill="#c9a55c"/></svg>`;
}

const ICONS = {
  collection: '<path d="M4 6h16M4 12h16M4 18h16"/>',
  check: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
  account: '<circle cx="12" cy="8" r="4"/><path d="M4 21c0-4 4-6 8-6s8 2 8 6"/>',
};
function drawTabs(active) {
  tabs.classList.toggle("hidden", !me);
  const tab = (id, label) => `
    <a href="#/${id}" class="flex w-16 flex-col items-center gap-1 py-1 ${active === id ? "text-gold" : ""}" ${active === id ? 'aria-current="page"' : ""}>
      <svg viewBox="0 0 24 24" class="h-6 w-6" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round">${ICONS[id]}</svg>${label}</a>`;
  tabs.firstElementChild.innerHTML = tab("collection", "Collection") + tab("check", "Check") +
    `<a href="#/add" aria-label="Register a watch" class="-mt-6 flex h-14 w-14 items-center justify-center rounded-full bg-gold text-3xl font-light text-ink shadow-lg shadow-gold/20">+</a>` +
    tab("account", "Account");
}

// ---------- screens ----------

const screens = {
  welcome(arg, query) {
    let creating = false;      // false = sign in, true = create account
    const LOGOS = {
      apple: '<svg viewBox="0 0 24 24" class="h-5 w-5" fill="currentColor"><path d="M16.4 12.7c0-2.3 1.9-3.4 2-3.5-1.1-1.6-2.8-1.8-3.4-1.8-1.4-.1-2.8.9-3.5.9s-1.9-.8-3.1-.8c-1.6 0-3.1.9-3.9 2.4-1.7 2.9-.4 7.2 1.2 9.5.8 1.2 1.7 2.4 3 2.4 1.2-.1 1.6-.8 3.1-.8s1.8.8 3.1.8c1.3 0 2.1-1.2 2.9-2.3.9-1.3 1.3-2.6 1.3-2.7-.1 0-2.7-1-2.7-4.1zM14.2 5.7c.7-.8 1.1-1.9 1-3-1 0-2.1.6-2.8 1.4-.6.7-1.2 1.8-1 2.9 1.1.1 2.1-.5 2.8-1.3z"/></svg>',
      google: '<svg viewBox="0 0 24 24" class="h-5 w-5"><path fill="#4285F4" d="M23 12.3c0-.8-.1-1.6-.2-2.3H12v4.4h6.2a5.3 5.3 0 0 1-2.3 3.5v2.9h3.7c2.2-2 3.4-5 3.4-8.5z"/><path fill="#34A853" d="M12 23.5c3.1 0 5.7-1 7.6-2.8l-3.7-2.9c-1 .7-2.3 1.1-3.9 1.1-3 0-5.5-2-6.4-4.7H1.8v3C3.7 21 7.5 23.5 12 23.5z"/><path fill="#FBBC05" d="M5.6 14.2a6.9 6.9 0 0 1 0-4.4v-3H1.8a11.5 11.5 0 0 0 0 10.4l3.8-3z"/><path fill="#EA4335" d="M12 5.1c1.7 0 3.2.6 4.4 1.7l3.3-3.3C17.7 1.6 15.1.5 12 .5 7.5.5 3.7 3 1.8 6.8l3.8 3c.9-2.7 3.4-4.7 6.4-4.7z"/></svg>',
      facebook: '<svg viewBox="0 0 24 24" class="h-5 w-5" fill="#1877F2"><path d="M24 12a12 12 0 1 0-13.9 11.9v-8.4H7.1V12h3V9.4c0-3 1.8-4.7 4.5-4.7 1.3 0 2.7.2 2.7.2v3h-1.5c-1.5 0-2 .9-2 1.9V12h3.3l-.5 3.5h-2.8v8.4A12 12 0 0 0 24 12z"/></svg>',
    };
    const providers = Object.entries(config.sign_in).filter(([, mode]) => mode !== "off");
    const draw = () => {
      view.innerHTML = `
      <div class="pt-2 text-center">
        <div class="mx-auto mb-4 w-fit">${dial("10:10", 72)}</div>
        <p class="text-xs font-semibold uppercase tracking-[0.3em] text-gold">Global Watch Database</p>
        <h1 class="mt-3 font-display text-4xl leading-tight">Every watch deserves a record.</h1>
      </div>
      <div class="card mt-6">
        <div class="space-y-2.5">${providers.map(([id, mode]) => `
          <a href="/api/auth/${id}/start" class="btn-ghost relative gap-3 bg-cream !text-ink">${LOGOS[id]}Continue with ${id[0].toUpperCase() + id.slice(1)}
            ${mode === "demo" ? '<span class="absolute -top-2 right-3 rounded-full bg-amber-400 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-ink">demo</span>' : ""}</a>`).join("")}</div>
        <div class="my-5 flex items-center gap-3 text-xs uppercase tracking-widest text-mist"><div class="h-px flex-1 bg-line"></div>or with email<div class="h-px flex-1 bg-line"></div></div>
        <form id="signin" class="space-y-4">
          <div><label class="label" for="email">Email</label>
            <input class="field" id="email" type="email" autocomplete="email" inputmode="email" required placeholder="you@example.com"></div>
          ${creating ? `<div><label class="label" for="username">Username</label>
            <input class="field" id="username" autocomplete="username" required minlength="2" maxlength="40" placeholder="Shown instead of your name"></div>` : ""}
          <div><label class="label" for="password">Password</label>
            <input class="field" id="password" type="password" autocomplete="${creating ? "new-password" : "current-password"}" required minlength="${creating ? 8 : 1}" placeholder="${creating ? "At least 8 characters" : "Your password"}"></div>
          <button class="btn-gold">${creating ? "Create account" : "Sign in"}</button>
        </form>
        <button id="swap" class="mt-4 w-full text-center text-sm text-gold">${creating ? "I already have an account" : "New here? Create an account"}</button>
      </div>
      <p class="mt-3 text-center text-xs text-mist">No home address, ever. Your details are never shown to anyone checking a watch.</p>
      <a href="#/check" class="btn-ghost mt-4">Buying a watch? Check a serial number</a>`;
      document.getElementById("swap").onclick = () => { creating = !creating; draw(); };
      document.getElementById("signin").onsubmit = (e) => {
        e.preventDefault();
        const f = e.target.elements;
        busy(e.submitter, async () => {
          me = creating
            ? await api("/api/auth/signup", { json: { email: f.email.value, username: f.username.value, password: f.password.value } })
            : await api("/api/auth/login", { json: { email: f.email.value, password: f.password.value } });
          location.hash = "#/collection";
        });
      };
    };
    draw();
    if (query.get("error")) toast(query.get("error"));
  },

  async collection() {
    const watches = await api("/api/watches");
    const card = (w) => {
      const photo = w.photos.find((p) => p.kind !== "document");
      const next = w.registration === "draft" ? (w.photos.some((p) => p.kind === "timecheck") ? `#/protect/${w.id}` : `#/proof/${w.id}`) : `#/watch/${w.id}`;
      return `<a href="${next}" class="card flex items-center gap-4 !p-3">
        <div class="h-20 w-20 shrink-0 overflow-hidden rounded-xl bg-ink">${photo ? `<img src="/api/photos/${photo.id}" alt="" class="h-full w-full object-cover">` : `<div class="flex h-full items-center justify-center">${dial("10:10", 44)}</div>`}</div>
        <div class="min-w-0 flex-1">
          <p class="text-xs uppercase tracking-widest text-mist">${esc(w.brand)}</p>
          <p class="truncate font-display text-lg">${esc(w.model)}</p>
          <div class="mt-1.5 flex flex-wrap gap-1.5">${statusPill(w)}${w.policy ? '<span class="pill bg-gold/15 text-gold">Insured</span>' : ""}</div>
        </div><span class="pr-1 text-mist">›</span></a>`;
    };
    const valued = watches.filter((w) => w.registration === "registered" && w.valuation);
    const total = valued.length ? `<div class="card mt-6 flex items-end justify-between">
        <div><p class="text-xs font-semibold uppercase tracking-widest text-mist">Collection, indicative</p>
          <p class="mt-1 font-display text-2xl">${pounds(valued.reduce((t, w) => t + w.valuation.low_gbp, 0))} – ${pounds(valued.reduce((t, w) => t + w.valuation.high_gbp, 0))}</p>
          <p class="text-xs text-mist">${valued.length} of ${watches.length} ${watches.length === 1 ? "watch" : "watches"} priced</p></div>
        <span class="pill bg-amber-500/15 text-amber-300">Illustrative</span></div>` : "";
    view.innerHTML = heading("Your collection", `Hello, ${esc(me.username)}`) + total + (watches.length
      ? `<div class="mt-4 space-y-3">${watches.map(card).join("")}</div>`
      : `<div class="card mt-8 text-center"><div class="mx-auto mb-4 w-fit opacity-70">${dial("10:10", 72)}</div>
           <p class="font-display text-xl">No watches yet</p>
           <p class="mt-1 text-sm text-mist">Registering takes about two minutes. Have the watch with you.</p>
           <a href="#/add" class="btn-gold mt-5">Register a watch</a></div>`);
  },

  add() {
    view.innerHTML = steps(1) + heading("Step 1 of 4", "About your watch", "The serial number is usually engraved on the case back or between the lugs.") + `
      <form id="f" class="mt-6 space-y-4">
        <div><label class="label" for="brand">Brand</label>
          <select class="field" id="brand" required><option value="">Choose a brand</option>${config.brands.map((b) => `<option>${esc(b)}</option>`).join("")}</select></div>
        <div><label class="label" for="model">Model</label><input class="field" id="model" required maxlength="80" placeholder="For example, Submariner Date"></div>
        <div><label class="label" for="serial">Serial number</label><input class="field font-mono uppercase" id="serial" required minlength="3" maxlength="40" autocapitalize="characters" autocorrect="off" spellcheck="false"></div>
        <div class="grid grid-cols-2 gap-3">
          <div><label class="label" for="reference">Model number</label><input class="field" id="reference" maxlength="60" placeholder="Optional"></div>
          <div><label class="label" for="year">Year</label><input class="field" id="year" inputmode="numeric" pattern="[0-9]{4}" placeholder="Optional"></div>
        </div>
        <button class="btn-gold">Continue</button>
      </form>`;
    f.onsubmit = (e) => {
      e.preventDefault();
      busy(e.submitter, async () => {
        const w = await api("/api/watches", { json: { brand: brand.value, model: model.value, serial: serial.value, reference: reference.value || null, year: year.value ? Number(year.value) : null } });
        location.hash = `#/proof/${w.id}`;
      });
    };
  },

  async proof(id) {
    const w = await api(`/api/watches/${id}`);
    const proofPhoto = w.photos.filter((p) => p.kind === "timecheck").pop();   // newest, so a retake replaces the old one
    const extras = w.photos.filter((p) => p.kind === "photo");
    view.innerHTML = steps(2) + heading("Step 2 of 4", "Show us it is with you", `Set your ${esc(w.brand)} to the time below, then photograph the dial. This shows the watch was in your hands today.`) + `
      <div class="card mt-6 flex flex-col items-center gap-3">
        ${proofPhoto ? `<img src="/api/photos/${proofPhoto.id}" alt="Your proof photo" class="h-44 w-44 rounded-full border-2 border-gold object-cover">` : dial(w.challenge_time)}
        <p class="font-display text-4xl tabular-nums">${esc(w.challenge_time)}</p>
        <p class="text-xs uppercase tracking-widest text-mist">${proofPhoto ? "Proof photo added" : "Set the hands to this time"}</p>
        <label class="${proofPhoto ? "btn-ghost" : "btn-gold"} cursor-pointer">${proofPhoto ? "Retake photo" : "Take photo of the dial"}
          <input id="proofInput" type="file" accept="image/*" capture="environment" class="sr-only"></label>
      </div>
      <div class="card mt-4">
        <p class="font-medium">More photos <span class="text-mist">(optional)</span></p>
        <p class="mt-1 text-sm text-mist">Case back, clasp, box and papers. Good light helps.</p>
        <div class="mt-3 grid grid-cols-4 gap-2">
          ${extras.map((p) => `<img src="/api/photos/${p.id}" alt="" class="aspect-square rounded-lg object-cover">`).join("")}
          <label class="flex aspect-square cursor-pointer items-center justify-center rounded-lg border border-dashed border-line text-2xl text-mist">+
            <input id="extraInput" type="file" accept="image/*" multiple class="sr-only"></label>
        </div>
      </div>
      <a href="#/protect/${w.id}" class="btn-gold mt-6 ${proofPhoto ? "" : "pointer-events-none opacity-40"}" ${proofPhoto ? "" : 'aria-disabled="true"'}>Continue</a>`;
    const send = (kind) => async (e) => {
      try {
        toast("Uploading…");
        for (const file of e.target.files) await upload(w.id, kind, file);
        await screens.proof(id);
        document.getElementById("toast").classList.add("hidden");
      } catch (err) { toast(err.message); }
    };
    proofInput.onchange = send("timecheck");
    extraInput.onchange = send("photo");
  },

  async protect(id) {
    const w = await api(`/api/watches/${id}`);
    let excess = 250, quote = null;
    const already = w.registration === "registered";
    view.innerHTML = (already ? "" : steps(3)) + heading(already ? "Insurance" : "Step 3 of 4", "Insure it while you are here?", "Optional. We already have the watch details, so a quote needs just four answers.") + `
      <form id="qf" class="card mt-6 space-y-5">
        <div><label class="label" for="value">What would it cost to replace?</label>
          <div class="relative"><span class="absolute left-4 top-3 text-mist">£</span>
          <input class="field pl-8" id="value" inputmode="numeric" required pattern="[0-9,]+" value="${w.value_gbp || ""}" placeholder="8,500"></div>
          ${w.valuation ? `<p class="mt-1.5 text-xs text-mist">Our illustrative pre-owned range is ${valueRange(w.valuation)}. A new replacement can cost more. Enter your own figure.</p>` : ""}</div>
        <div><span class="label">Excess — what you pay towards a claim</span>
          <div id="excess" class="flex gap-1 rounded-xl border border-line bg-ink p-1">${[100, 250, 500].map((x) => `<button type="button" data-x="${x}" class="seg ${x === excess ? "seg-on" : ""}">£${x}</button>`).join("")}</div></div>
        <label class="flex items-center justify-between gap-4"><span class="text-sm">I live in the United Kingdom</span><input id="uk" type="checkbox" checked class="h-6 w-6 accent-[#c9a55c]"></label>
        <div><label class="label" for="claims">Insurance claims for watches or jewellery in the last 3 years</label>
          <select class="field" id="claims"><option value="0">None</option><option value="1">One</option><option value="2">Two or more</option></select></div>
        <button class="btn-gold">Show my price</button>
      </form>
      <div id="quote" class="mt-4"></div>
      <a href="#/pay/${w.id}" id="skip" class="btn-ghost mt-4">${already ? "Back" : "No thanks, register only"}</a>`;
    if (already) skip.href = `#/watch/${w.id}`;
    sessionStorage.removeItem("quote");
    document.getElementById("excess").onclick = (e) => {
      if (!e.target.dataset.x) return;
      excess = Number(e.target.dataset.x);
      for (const b of e.currentTarget.children) b.classList.toggle("seg-on", b === e.target);
    };
    qf.onsubmit = (e) => {
      e.preventDefault();
      busy(e.submitter, async () => {
        quote = await api("/api/quotes", { json: { watch_id: w.id, value_gbp: Number(value.value.replace(/,/g, "")), excess_gbp: excess, uk_resident: uk.checked, claims_last_3_years: Number(claims.value) } });
        const box = document.getElementById("quote");
        if (quote.status !== "quoted") {
          box.innerHTML = `<div class="card border-amber-500/40"><p class="font-medium">We cannot give a price online</p><p class="mt-1 text-sm text-mist">${esc(quote.message)}</p></div>`;
          return;
        }
        box.innerHTML = `<div class="card border-gold/60">
          <div class="flex items-baseline justify-between"><p class="text-xs uppercase tracking-widest text-mist">12 months of cover</p>${quote.simulated ? '<span class="pill bg-amber-500/15 text-amber-300">Simulated price</span>' : ""}</div>
          <p class="mt-2 font-display text-5xl">${money(quote.annual_pence)}</p>
          <p class="mt-1 text-sm text-mist">One payment today · £${quote.excess_gbp} excess · ${esc(quote.provider)}</p>
          <ul class="mt-4 space-y-1.5 text-sm">${quote.cover.map((c) => `<li class="flex gap-2"><span class="text-gold">✓</span>${esc(c)}</li>`).join("")}</ul>
          <details class="mt-3 text-sm text-mist"><summary class="cursor-pointer">What is not covered</summary><ul class="mt-2 list-disc space-y-1 pl-5">${quote.exclusions.map((c) => `<li>${esc(c)}</li>`).join("")}</ul></details>
          <button id="addCover" class="btn-gold mt-5">Add cover and continue</button></div>`;
        addCover.onclick = () => { sessionStorage.setItem("quote", JSON.stringify(quote)); location.hash = `#/pay/${w.id}`; };
        box.scrollIntoView({ behavior: "smooth", block: "start" });
      });
    };
  },

  async pay(id) {
    const w = await api(`/api/watches/${id}`);
    const quote = JSON.parse(sessionStorage.getItem("quote") || "null");
    const registration = w.registration === "registered" ? 0 : config.registration_pence;
    const insurance = quote ? quote.annual_pence : 0;
    const row = (label, sub, pence) => `<div class="flex items-start justify-between gap-4 py-3"><div><p class="font-medium">${label}</p><p class="text-sm text-mist">${sub}</p></div><p class="tabular-nums">${money(pence)}</p></div>`;
    view.innerHTML = (registration ? steps(4) : "") + heading(registration ? "Step 4 of 4" : "Payment", "Review and pay", "One payment covers everything below.") + `
      <div class="card mt-6 divide-y divide-line !py-2">
        ${registration ? row("Watch registration", `${esc(w.brand)} ${esc(w.model)} · ${esc(w.serial)}`, registration) : ""}
        ${quote ? row("Insurance, 12 months", `£${quote.excess_gbp} excess · ${esc(quote.provider)}`, insurance) : ""}
        <div class="flex items-center justify-between py-3"><p class="font-semibold">Total today</p><p class="font-display text-2xl tabular-nums">${money(registration + insurance)}</p></div>
      </div>
      ${quote ? "" : `<a href="#/protect/${w.id}" class="mt-3 block text-center text-sm text-gold">Add insurance to this order</a>`}
      <button id="payBtn" class="btn-gold mt-6">${config.stripe ? "Pay securely with Stripe" : "Pay (simulated)"}</button>
      <p class="mt-3 text-center text-xs text-mist">${config.stripe ? "You will be taken to Stripe's secure payment page." : "No Stripe key is set, so no money moves. This button stands in for the payment page."}</p>`;
    payBtn.onclick = (e) => busy(e.target, async () => {
      const order = await api("/api/checkout", { json: { watch_id: w.id, quote_id: quote ? quote.quote_id : null } });
      sessionStorage.removeItem("quote");
      if (order.url) { location.href = order.url; return; }
      await api(`/api/checkout/${order.order_id}/simulate`, { method: "POST" });
      location.hash = `#/done/${w.id}`;
    });
  },

  async done(id) {
    const w = await api(`/api/watches/${id}`);
    view.innerHTML = `<div class="pt-8 text-center">
        <div class="mx-auto flex h-20 w-20 items-center justify-center rounded-full bg-gold text-4xl text-ink">✓</div>
        <h1 class="mt-6 font-display text-3xl">Your ${esc(w.brand)} is registered</h1>
        <p class="mt-2 text-sm text-mist">Serial ${esc(w.serial)} is now on the database${w.policy ? " and insured" : ""}.</p></div>
      ${w.policy ? policyCard(w.policy) : ""}
      <a href="#/watch/${w.id}" class="btn-gold mt-6">View watch</a>
      <a href="#/collection" class="btn-ghost mt-3">Back to collection</a>`;
  },

  async watch(id) {
    const w = await api(`/api/watches/${id}`);
    const pictures = w.photos.filter((p) => p.kind !== "document");
    const flagged = w.status !== "normal";
    view.innerHTML = `
      <a href="#/collection" class="text-sm text-mist">‹ Collection</a>
      <div class="-mx-5 mt-3 flex snap-x gap-2 overflow-x-auto px-5">${pictures.map((p) => `<img src="/api/photos/${p.id}" alt="" class="h-56 w-56 shrink-0 snap-center rounded-2xl object-cover">`).join("") || `<div class="card flex h-40 w-full items-center justify-center">${dial("10:10", 80)}</div>`}</div>
      <div class="mt-5 flex items-start justify-between gap-3">
        <div><p class="text-xs uppercase tracking-widest text-mist">${esc(w.brand)}</p><h1 class="font-display text-3xl leading-tight">${esc(w.model)}</h1></div>${statusPill(w)}</div>
      <dl class="card mt-5 grid grid-cols-2 gap-y-4 text-sm">
        ${[["Serial number", w.serial], ["Model number", w.reference || "—"], ["Year", w.year || "—"], ["Replacement value", w.value_gbp ? pounds(w.value_gbp) : "—"]].map(([k, v]) => `<div><dt class="text-xs uppercase tracking-widest text-mist">${k}</dt><dd class="mt-0.5 font-medium">${esc(v)}</dd></div>`).join("")}
      </dl>
      ${valuationCard(w.valuation)}
      ${w.policy ? policyCard(w.policy) : `<a href="#/protect/${w.id}" class="card mt-4 flex items-center justify-between border-gold/40"><div><p class="font-medium">Not insured</p><p class="text-sm text-mist">Get a price in under a minute</p></div><span class="text-gold">Get a quote ›</span></a>`}
      <div class="card mt-4">
        <p class="font-medium">Service history</p>
        ${w.services.length ? `<ul class="mt-3 space-y-3 text-sm">${w.services.map((s) => `<li class="border-l-2 border-gold pl-3"><p class="text-mist">${niceDate(s.service_date)}</p><p>${esc(s.note)}</p></li>`).join("")}</ul>` : '<p class="mt-1 text-sm text-mist">Nothing recorded yet. A complete history helps when you sell.</p>'}
        <form id="sf" class="mt-4 space-y-2"><input class="field" id="sdate" type="date" required aria-label="Service date">
          <input class="field" id="snote" required maxlength="300" placeholder="What was done, and by whom" aria-label="Service note">
          <button class="btn-ghost">Add service record</button></form>
      </div>
      <div class="card mt-4 ${flagged ? "border-red-500/40" : ""}">
        <p class="font-medium">${flagged ? "This watch is flagged" : "Lost or stolen?"}</p>
        <p class="mt-1 text-sm text-mist">${flagged ? "Anyone checking this serial number sees the warning. Found it? Clear the flag." : "Flag it now and anyone checking the serial number is warned at once. Report a theft to the police too."}</p>
        <div class="mt-4 grid grid-cols-2 gap-2">${flagged
          ? '<button data-s="normal" class="btn-ghost col-span-2">I have it back — clear the flag</button>'
          : '<button data-s="lost" class="btn-ghost">Report lost</button><button data-s="stolen" class="btn border border-red-500/50 text-red-300">Report stolen</button>'}</div>
      </div>`;
    sf.onsubmit = (e) => { e.preventDefault(); busy(e.submitter, async () => { await api(`/api/watches/${id}/services`, { json: { service_date: sdate.value, note: snote.value } }); await screens.watch(id); }); };
    view.querySelectorAll("[data-s]").forEach((b) => (b.onclick = () => {
      const s = b.dataset.s;
      if (s !== "normal" && !confirm(`Report this watch as ${s}? Anyone checking the serial number will see the warning.`)) return;
      busy(b, async () => { await api(`/api/watches/${id}/status`, { json: { status: s } }); await screens.watch(id); toast(s === "normal" ? "Flag cleared." : `Reported ${s}.`); });
    }));
  },

  check() {
    view.innerHTML = heading("Before you buy", "Check a serial number", "See whether a watch has been reported lost or stolen. The owner's details are never shown.") + `
      <form id="cf" class="mt-6 flex gap-2"><input class="field font-mono uppercase" id="q" required minlength="3" autocapitalize="characters" autocorrect="off" spellcheck="false" placeholder="Serial number" aria-label="Serial number">
        <button class="btn-gold !w-auto shrink-0">Check</button></form>
      <label class="btn-ghost mt-3 cursor-pointer gap-2"><svg viewBox="0 0 24 24" class="h-5 w-5" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 8h3l2-3h6l2 3h3v11H4z"/><circle cx="12" cy="13" r="3.5"/></svg>
        <span id="scanLabel">Scan the number with your camera</span><input id="scanInput" type="file" accept="image/*" capture="environment" class="sr-only"></label>
      <div id="scanResult" class="mt-3"></div>
      <p class="mt-2 text-xs text-mist">Scanning reads the photo on your phone; the photo is not uploaded. It works best on printed numbers (warranty card, papers). Fine engraving can be misread, so always compare with the watch. Try DEMO-STOLEN-1 or DEMO-CLEAR-1.</p><div id="result" class="mt-6"></div>
      ${me ? "" : '<a href="#/welcome" class="btn-ghost mt-6">Register your own watch</a>'}`;
    scanInput.onchange = async (e) => {
      const file = e.target.files[0];
      if (!file) return;
      const label = document.getElementById("scanLabel"), box = document.getElementById("scanResult");
      label.textContent = "Reading the photo…";
      box.innerHTML = "";
      try {
        const found = await readSerials(file);
        box.innerHTML = found.length
          ? `<p class="text-xs uppercase tracking-widest text-mist">We read — tap the right one, then check it against the watch</p>
             <div class="mt-2 flex flex-wrap gap-2">${found.map((t) => `<button type="button" data-t="${esc(t)}" class="rounded-lg border border-gold/50 px-3 py-2 font-mono text-sm">${esc(t)}</button>`).join("")}</div>`
          : `<p class="text-sm text-amber-300">We could not read a number in that photo. Try closer, with more light, or type it in.</p>`;
        box.querySelectorAll("[data-t]").forEach((b) => (b.onclick = () => { q.value = b.dataset.t; q.focus(); }));
        if (found.length === 1) q.value = found[0];     // filled in, but never searched until the person presses Check
      } catch { box.innerHTML = `<p class="text-sm text-amber-300">Scanning is not available on this device. Please type the number.</p>`; }
      label.textContent = "Scan again";
      e.target.value = "";
    };
    cf.onsubmit = (e) => {
      e.preventDefault();
      busy(e.submitter, async () => {
        const r = await api("/api/search?serial=" + encodeURIComponent(q.value));
        const bad = r.matches.filter((m) => m.status !== "normal");
        const box = (cls, title, body) => `<div class="card ${cls}"><p class="font-display text-2xl">${title}</p><div class="mt-2 text-sm text-mist">${body}</div></div>`;
        const list = (ms) => ms.map((m) => `<p>${esc(m.brand)} ${esc(m.model)} — <strong class="text-cream">${STATUS[m.status].label}</strong></p>`).join("");
        result.innerHTML = bad.length ? box("border-red-500/60 bg-red-500/10", "Warning: reported " + (bad.some((m) => m.status === "stolen") ? "stolen" : "lost"), list(bad) + '<p class="mt-2">Do not buy this watch. Contact Global Watch Database or the police.</p>')
          : r.matches.length ? box("border-emerald-500/50", "Registered, no reports", list(r.matches) + '<p class="mt-2">A clear result does not prove the seller owns the watch or that it has never been stolen.</p>')
          : box("", "No record found", `<p>${esc(r.serial)} is not on this database. That is not a guarantee the watch is clear.</p>`);
      });
    };
  },

  account() {
    view.innerHTML = heading("Account", esc(me.username), esc(me.email)) + `
      <div class="card mt-6 space-y-3 text-sm text-mist">
        <p><strong class="text-cream">Add to your iPhone:</strong> in Safari tap Share, then “Add to Home Screen”. It opens full screen like an app.</p>
        <p><strong class="text-cream">Payments:</strong> ${config.stripe ? "Stripe test mode." : "simulated (no Stripe key set)."}</p>
        <p><strong class="text-cream">Insurance:</strong> ${esc(config.insurer)}.</p>
      </div>
      <button id="out" class="btn-ghost mt-6">Sign out</button>`;
    out.onclick = async () => { await api("/api/logout", { method: "POST" }); me = null; location.hash = "#/welcome"; };
  },
};

/* Indicative value. The figures are placeholders until a market-data feed is connected, and say so. */
const valueRange = (v) => `${pounds(v.low_gbp)} – ${pounds(v.high_gbp)}`;
function valuationCard(v) {
  if (!v) return `<div class="card mt-4"><p class="text-xs font-semibold uppercase tracking-widest text-mist">Indicative value</p>
    <p class="mt-2 text-sm text-mist">We do not have a price guide for this model yet. Adding the maker's model number helps us match it.</p></div>`;
  return `<div class="card mt-4">
    <div class="flex items-center justify-between"><p class="text-xs font-semibold uppercase tracking-widest text-mist">Indicative value</p><span class="pill bg-amber-500/15 text-amber-300">Illustrative</span></div>
    <p class="mt-2 font-display text-3xl">${valueRange(v)}</p>
    <p class="mt-1 text-sm text-mist">Typical pre-owned price range for ${esc(v.matched_to)}, matched on the ${v.matched_on}. Condition, box and papers move the price. Not a valuation for insurance or sale.</p></div>`;
}

function policyCard(p) {
  return `<div class="card mt-4 border-gold/60">
    <div class="flex items-center justify-between"><p class="text-xs font-semibold uppercase tracking-widest text-gold">Insured</p>${p.payload.simulated ? '<span class="pill bg-amber-500/15 text-amber-300">Simulated policy</span>' : ""}</div>
    <p class="mt-2 font-mono text-lg">${esc(p.policy_number)}</p>
    <p class="mt-1 text-sm text-mist">${money(p.annual_pence)} a year · £${p.excess_gbp} excess · until ${niceDate(p.end_date)}</p>
    <p class="mt-1 text-sm text-mist">${esc(p.provider)}</p></div>`;
}

// ---------- router ----------

const PUBLIC = ["welcome", "check"];
async function route() {
  const [path, queryText = ""] = location.hash.replace(/^#\//, "").split("?");
  const [name, arg] = path.split("/");
  let screen = screens[name] ? name : me ? "collection" : "welcome";
  if (!me && !PUBLIC.includes(screen)) screen = "welcome";
  if (me && screen === "welcome") screen = "collection";
  drawTabs(screen);
  document.getElementById("toast").classList.add("hidden");
  window.scrollTo(0, 0);
  try { await screens[screen](arg, new URLSearchParams(queryText)); }
  catch (e) {
    if (e.status === 401) { me = null; location.hash = "#/welcome"; return; }
    view.innerHTML = `<div class="card mt-10 text-center"><p class="font-display text-xl">Something went wrong</p><p class="mt-1 text-sm text-mist">${esc(e.message)}</p><a href="#/collection" class="btn-ghost mt-4">Back</a></div>`;
  }
}

(async function start() {
  config = await api("/api/config");
  me = await api("/api/me").catch(() => null);
  window.addEventListener("hashchange", route);
  route();
  if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
})();
