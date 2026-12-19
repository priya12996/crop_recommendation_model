"use strict";
const $ = (id) => document.getElementById(id);
// Fetch with a timeout so a slow provider never leaves the UI hanging.
async function fetchJson(url, options = {}, timeoutMs = 15000) {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), timeoutMs);
  try {
    const res = await fetch(url, { ...options, signal: ctrl.signal });
    return { ok: res.ok, data: await res.json() };
  } finally { clearTimeout(timer); }
}
let hindi = false;

$("langToggle").addEventListener("click", () => {
  hindi = !hindi;
  document.querySelectorAll("[data-en]").forEach((el) => {
    el.textContent = hindi ? el.dataset.hi : el.dataset.en;
  });
  $("langToggle").textContent = hindi ? "English" : "हिंदी";
  document.documentElement.lang = hindi ? "hi" : "en";
});

$("weatherBtn").addEventListener("click", async () => {
  const city = $("city").value.trim();
  const msg = $("weatherMsg");
  msg.className = "msg";
  if (!city) { msg.textContent = hindi ? "पहले शहर का नाम लिखें।" : "Enter a city name first."; return; }
  if (city.length > 80) { msg.className = "msg error"; msg.textContent = hindi ? "शहर का नाम बहुत लंबा है (अधिकतम 80 अक्षर)।" : "City name is too long (max 80 characters)."; return; }
  const btn = $("weatherBtn");
  btn.disabled = true;
  msg.textContent = hindi ? "मौसम ला रहे हैं…" : "Fetching weather…";
  try {
    const { ok, data } = await fetchJson("/api/weather?city=" + encodeURIComponent(city));
    if (!ok) throw new Error(data.detail || data.error || "Weather lookup failed.");
    if (data.temperature != null) $("temperature").value = data.temperature;
    if (data.humidity != null) $("humidity").value = data.humidity;
    if (data.rainfall != null) $("rainfall").value = data.rainfall;
    if (data.demo) {
      msg.className = "msg demo";
      msg.textContent = (hindi ? "⚠️ डेमो डेटा (लाइव मौसम सेवा उपलब्ध नहीं) — " : "⚠️ Demo data (live weather providers unreachable) — ")
        + data.city + ": " + data.temperature + "°C, " + data.humidity + "%, " + data.rainfall
        + "mm. " + (hindi ? "ये असली मौसम नहीं है; मान बदलकर देखें।" : "This is not live weather; edit the values as needed.");
    } else {
      msg.textContent = data.city + ": " + data.temperature + "°C, " + data.humidity + "%, "
        + (data.description || "") + ". " + (data.note || "");
    }
  } catch (err) {
    msg.className = "msg error";
    msg.textContent = err.message;
  } finally {
    btn.disabled = false;
  }
});

function esc(s) {
  return String(s == null ? "" : s).replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

$("predictForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const err = $("errorMsg");
  err.textContent = hindi ? "फ़सल सुझाव ला रहे हैं…" : "Recommending crops…";
  const submitBtn = e.target.querySelector('button[type="submit"]');
  if (submitBtn) submitBtn.disabled = true;
  const payload = {
    temperature: $("temperature").value,
    humidity: $("humidity").value,
    rainfall: $("rainfall").value,
  };
  try {
    // Client-side range check mirrors the API, for instant feedback.
    const ranges = { temperature: [-10, 60, "°C"], humidity: [0, 100, "%"], rainfall: [0, 1000, "mm"] };
    for (const [field, [low, high, unit]] of Object.entries(ranges)) {
      const value = Number(payload[field]);
      if (payload[field] === "" || !Number.isFinite(value) || value < low || value > high) {
        throw new Error((hindi ? "कृपया सही मान भरें: " : "Please enter a valid value: ")
          + `${field} (${low}–${high} ${unit})`);
      }
    }
    const { ok, data } = await fetchJson("/api/predict", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!ok) throw new Error(data.detail || data.error || "Prediction failed.");
    if (!Array.isArray(data.predictions) || data.predictions.length === 0) {
      err.textContent = hindi ? "कोई सुझाव नहीं मिला — मान बदलकर फिर कोशिश करें।" : "No recommendation returned — adjust the values and try again.";
      $("results").classList.add("hidden");
      return;
    }
    err.textContent = (data.warnings || []).map((w) => "⚠️ " + w).join(" ");
    render(data.predictions);
  } catch (ex) {
    err.textContent = ex.message;
  } finally {
    if (submitBtn) submitBtn.disabled = false;
  }
});

function render(predictions) {
  $("results").classList.remove("hidden");
  $("cropCards").innerHTML = predictions.map((p, i) => {
    const pct = Math.round(p.confidence * 1000) / 10;
    const fitLabels = hindi
      ? { temperature: "तापमान", humidity: "नमी", rainfall: "वर्षा",
          within: "सामान्य सीमा में", below: "सामान्य से कम", above: "सामान्य से ज़्यादा",
          typical: "इस फ़सल की सामान्य सीमा (डेटा)" }
      : { temperature: "Temperature", humidity: "Humidity", rainfall: "Rainfall",
          within: "within typical range", below: "below typical range",
          above: "above typical range",
          typical: "typical range for this crop in the training data" };
    const fitRows = p.fit ? Object.entries(p.fit).map(([feature, f]) => {
      const icon = f.status === "within" ? "✅" : "⚠️";
      return `<div class="fit-row">${icon} ${esc(fitLabels[feature] || feature)}: ` +
        `<strong>${esc(f.value)}${esc(f.unit)}</strong> — ${esc(fitLabels[f.status] || f.status)} ` +
        `(${esc(f.typical_low)}–${esc(f.typical_high)}${esc(f.unit)})</div>`;
    }).join("") : "";
    return `<article class="crop-card${i === 0 ? " top" : ""}">
      <div class="rank">#${i + 1}${i === 0 ? " · " + (hindi ? "सबसे उपयुक्त" : "best match") : ""}</div>
      <div class="name">${esc(p.crop)}</div>
      <div class="bar"><div style="width:${pct}%"></div></div>
      <div class="conf">${pct}% ${hindi ? "विश्वास" : "confidence"}</div>
      ${fitRows ? `<div class="fit" aria-label="${esc(fitLabels.typical)}">${fitRows}</div>` : ""}
    </article>`;
  }).join("");

  const top = predictions[0];
  const info = top.info || {};
  const cards = [
    ["🧪 " + (hindi ? "उर्वरक" : "Fertilizer"), info.fertilizer],
    ["🐛 " + (hindi ? "कीट प्रबंधन" : "Pest management"), info.pest],
    ["🔄 " + (hindi ? "फ़सल चक्र" : "Crop rotation"), info.rotation_next],
    ["🌱 " + (hindi ? "मिट्टी व मौसम" : "Soil & season"),
      [info.soil, info.season].filter(Boolean).join(" · ")],
  ].filter(([, v]) => v);
  $("infoCards").innerHTML = cards.map(([title, body]) =>
    `<article class="info-card"><h3>${esc(title)} — ${esc(top.crop)}</h3><p>${esc(body)}</p></article>`
  ).join("");
  $("results").scrollIntoView({ behavior: "smooth", block: "start" });
}
