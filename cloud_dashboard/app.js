import { initializeApp } from "https://www.gstatic.com/firebasejs/11.10.0/firebase-app.js";
import {
  getDatabase,
  ref,
  onValue,
  set,
  push,
  query,
  limitToLast
} from "https://www.gstatic.com/firebasejs/11.10.0/firebase-database.js";

import {
  firebaseConfig,
  CLOUD_AI_URL,
  DEVICE_ID
} from "./firebase-config.js";

const app = initializeApp(firebaseConfig);
const db = getDatabase(app);
const base = `solar_panel`;

const $ = (id) => document.getElementById(id);

const history = [];
const sequence = [];

let powerChart, sensorChart;

/* ---------------- Cleaning History Pagination ---------------- */

let allCleaningEvents = [];
let eventsCurrentPage = 1;
const eventsPerPage = 5;

/* -------------------------------------------------------------- */

function setText(id, value) {
  $(id).textContent = value;
}

function fmt(n, digits = 2) {
  return Number.isFinite(Number(n))
    ? Number(n).toFixed(digits)
    : "—";
}

function normalizeTimestampMs(ts) {
  const n = Number(ts);

  if (!Number.isFinite(n)) {
    return null;
  }

  // Some devices store epoch seconds; Firebase/ESP32 may also store milliseconds.
  // If the value is a second-based timestamp (< 1e12), convert to milliseconds.
  return Math.abs(n) < 1e12 ? n * 1000 : n;
}

function timestampText(ts) {
  const ms = normalizeTimestampMs(ts);

  if (ms === null) return "—";

  const d = new Date(ms);

  return Number.isNaN(d.getTime())
    ? String(ts)
    : d.toLocaleString();
}

function setCloud(online) {
  $("cloudDot").className =
    `dot ${online ? "online" : "offline"}`;

  $("cloudStatus").textContent =
    online
      ? "Firebase connected"
      : "Cloud disconnected";
}

function initCharts() {
  const common = {
    responsive: true,
    maintainAspectRatio: false,

    scales: {
      x: {
        ticks: {
          color: "#8d9aaa",
          maxTicksLimit: 7
        },
        grid: {
          color: "#202a35"
        }
      },

      y: {
        ticks: {
          color: "#8d9aaa"
        },
        grid: {
          color: "#202a35"
        }
      }
    },

    plugins: {
      legend: {
        labels: {
          color: "#edf3f8"
        }
      }
    }
  };

  powerChart = new Chart($("powerChart"), {
    type: "line",

    data: {
      labels: [],

      datasets: [
        {
          label: "Power (W)",
          data: [],
          tension: .25,
          pointRadius: 2
        }
      ]
    },

    options: common
  });

  sensorChart = new Chart($("sensorChart"), {
    type: "line",

    data: {
      labels: [],

      datasets: [
        {
          label: "Temperature (°C)",
          data: [],
          tension: .25,
          pointRadius: 2
        },

        {
          label: "LDR",
          data: [],
          stepped: true,
          tension: 0,
          pointRadius: 2
        }
      ]
    },

    options: common
  });
}

function updateCharts() {
  const rows = history.slice(-60);

  const labels = rows.map(
    x => new Date(x.timestamp).toLocaleTimeString()
  );

  powerChart.data.labels = labels;

  powerChart.data.datasets[0].data =
    rows.map(x => x.power);

  powerChart.update("none");

  sensorChart.data.labels = labels;

  sensorChart.data.datasets[0].data =
    rows.map(x => x.temperature);

  sensorChart.data.datasets[1].data =
    rows.map(x => x.ldr);

  sensorChart.update("none");

  setText(
    "historyCount",
    `${rows.length} points`
  );
}

function setDashboardTimestamp() {
  const now = Date.now();
  setText("lastUpdate", timestampText(now));
}

function renderReading(row) {
  const r = row || {};

  const power =
    Number(
      r.power ??
      (
        Number(r.voltage_v) *
        Number(r.current_a)
      )
    );

  // Use the dashboard client's current time as the display timestamp.
  setDashboardTimestamp();

  setText(
    "temperature",
    fmt(r.temperature_c, 1)
  );

  setText(
    "humidity",
    fmt(r.humidity_pct, 1)
  );

  setText(
    "dust",
    r.ldr_raw ?? "—"
  );

  setText(
    "voltage",
    fmt(r.voltage_v, 2)
  );

  setText(
    "current",
    fmt(r.current_a, 2)
  );

  setText(
    "power",
    fmt(power, 2)
  );

  const active = Boolean(r.servo_active);

  setText(
    "cleaningStatus",
    active ? "RUNNING" : "IDLE"
  );

  setText(
    "cleaningMeta",
    active
      ? "Servo vibration active"
      : "Ready"
  );

  if (Number.isFinite(power)) {

    const item = {
      timestamp: r.timestamp || Date.now(),
      temperature: Number(r.temperature_c) || 0,
      ldr: Number(r.ldr_raw) || 0,
      power
    };

    history.push(item);

    while (history.length > 300) {
      history.shift();
    }

    sequence.push({
      temperature_c:
        Number(r.temperature_c) || 0,

      humidity_pct:
        Number(r.humidity_pct) || 0,

      ldr_raw:
        Number(r.ldr_raw) || 0,

      current_a:
        Number(r.current_a) || 0,

      voltage_v:
        Number(r.voltage_v) || 0
    });

    while (sequence.length > 5) {
      sequence.shift();
    }

    updateCharts();

    maybePredict();
  }
}

async function maybePredict() {

  if (
    sequence.length < 5 ||
    !CLOUD_AI_URL
  ) {
    return;
  }

  try {

    $("aiStatus").textContent =
      "Predicting";

    const res = await fetch(
      `${CLOUD_AI_URL.replace(/\/$/, "")}/predict`,
      {
        method: "POST",

        headers: {
          "Content-Type":
            "application/json"
        },

        body: JSON.stringify({
          sequence
        })
      }
    );

    if (!res.ok) {
      throw new Error(
        `AI HTTP ${res.status}`
      );
    }

    const out = await res.json();

    const prob =
      Number(out.probability);

    const pct =
      Math.max(
        0,
        Math.min(100, prob * 100)
      );

    setText(
      "aiProb",
      pct.toFixed(1)
    );

    setText(
      "aiBigProb",
      `${pct.toFixed(1)}%`
    );

    $("aiProgress").style.width =
      `${pct}%`;

    const problem =
      prob >= 0.5;

    setText(
      "aiDecision",
      problem
        ? "CLEANING RECOMMENDED"
        : "MONITORING"
    );

    setText(
      "aiDetail",
      `Cloud LSTM probability: ${pct.toFixed(1)}%. The ESP32 threshold/safety layer remains the final hardware fallback.`
    );

    setText(
      "aiStatus",
      problem
        ? "Problem"
        : "OK"
    );

    setText(
      "systemStatus",
      problem
        ? "CLEANING RECOMMENDED"
        : "NORMAL MONITORING"
    );

    $("statusBanner").style.borderColor =
      problem
        ? "#6b3340"
        : "#2b4b3a";

    const predRef =
      push(
        ref(
          db,
          `${base}/ai_predictions`
        )
      );

    await set(
      predRef,
      {
        timestamp: Date.now(),
        probability: prob,
        status:
          problem
            ? "CLEANING_REQUIRED"
            : "MONITORING"
      }
    );

  } catch (err) {

    $("aiStatus").textContent =
      "AI offline";

    $("aiDetail").textContent =
      `Cloud AI unavailable: ${err.message}`;
  }
}

function listenLatest() {

  onValue(
    ref(db, `${base}/sensor_readings`),

    snap => {

      setCloud(true);

      const val =
        snap.val() || {};

      const rows =
        Object.values(val)
          .sort(
            (a, b) =>
              (a.timestamp || 0) -
              (b.timestamp || 0)
          )
          .slice(-300);

      if (!rows.length) {
        return;
      }

      history.length = 0;
      sequence.length = 0;

      rows.forEach(r => {

        const power =
          Number(
            r.power_w ??
            (
              Number(r.voltage_v) *
              Number(r.current_a)
            )
          );

        if (!Number.isFinite(power)) {
          return;
        }

        history.push({
          timestamp:
            r.timestamp || Date.now(),

          temperature:
            Number(r.temperature_c) || 0,

          ldr:
            Number(r.ldr_raw) || 0,

          power
        });
      });

      const seqRows =
        rows.slice(-5);

      seqRows.forEach(r => {

        sequence.push({
          temperature_c:
            Number(r.temperature_c) || 0,

          humidity_pct:
            Number(r.humidity_pct) || 0,

          ldr_raw:
            Number(r.ldr_raw) || 0,

          current_a:
            Number(r.current_a) || 0,

          voltage_v:
            Number(r.voltage_v) || 0
        });
      });

      updateCharts();

      renderReading(
        rows[rows.length - 1]
      );
    },

    () => setCloud(false)
  );
}

/* ---------------- Cleaning History ---------------- */

function renderCleaningEvents() {

  const tbody =
    document.getElementById(
      "eventsBody"
    );

  const pageInfo =
    document.getElementById(
      "eventsPageInfo"
    );

  const prevBtn =
    document.getElementById(
      "eventsPrev"
    );

  const nextBtn =
    document.getElementById(
      "eventsNext"
    );

  if (!allCleaningEvents.length) {

    tbody.innerHTML = `
      <tr>
        <td colspan="8" class="empty">
          No cleaning events stored yet.
        </td>
      </tr>
    `;

    pageInfo.textContent =
      "Page 1 of 1";

    prevBtn.disabled = true;
    nextBtn.disabled = true;

    return;
  }

  const totalPages =
    Math.ceil(
      allCleaningEvents.length /
      eventsPerPage
    );

  if (
    eventsCurrentPage >
    totalPages
  ) {
    eventsCurrentPage =
      totalPages;
  }

  const start =
    (eventsCurrentPage - 1) *
    eventsPerPage;

  const end =
    start + eventsPerPage;

  const pageEvents =
    allCleaningEvents.slice(
      start,
      end
    );

  tbody.innerHTML =
    pageEvents.map(e => {

      const before =
        Number(e.before_power);

      const after =
        Number(e.after_power);

      const improvement =
        Number.isFinite(before) &&
        before !== 0 &&
        Number.isFinite(after)
          ? (
              (after - before) /
              before
            ) * 100
          : null;

      return `
        <tr>
          <td>
            ${timestampText(e.timestamp)}
          </td>

          <td>
            ${e.trigger || "—"}
          </td>

          <td>
            ${fmt(before)} W
          </td>

          <td>
            ${fmt(after)} W
          </td>

          <td>
            ${e.before_ldr ?? "—"}
          </td>

          <td>
            ${e.after_ldr ?? "—"}
          </td>

          <td>
            ${
              improvement === null
                ? "—"
                : improvement.toFixed(1) + "%"
            }
          </td>

          <td>
            ${e.status || "—"}
          </td>
        </tr>
      `;

    }).join("");

  pageInfo.textContent =
    `Page ${eventsCurrentPage} of ${totalPages}`;

  prevBtn.disabled =
    eventsCurrentPage === 1;

  nextBtn.disabled =
    eventsCurrentPage === totalPages;
}

function listenEvents() {

  
  onValue(
    query(
      ref(
        db,
        `${base}/cleaning_events`
      ),
      limitToLast(30)
    ),

    snap => {

      const val =
        snap.val() || {};

      allCleaningEvents =
        Object.values(val)
          .sort(
            (a, b) =>
              (b.timestamp || 0) -
              (a.timestamp || 0)
          );

      eventsCurrentPage = 1;

      renderCleaningEvents();
    }
  );
}

/* ---------------- Pagination Buttons ---------------- */

document
  .getElementById("eventsPrev")
  .addEventListener(
    "click",
    () => {

      if (eventsCurrentPage > 1) {

        eventsCurrentPage--;

        renderCleaningEvents();
      }
    }
  );

document
  .getElementById("eventsNext")
  .addEventListener(
    "click",
    () => {

      const totalPages =
        Math.ceil(
          allCleaningEvents.length /
          eventsPerPage
        );

      if (
        eventsCurrentPage <
        totalPages
      ) {

        eventsCurrentPage++;

        renderCleaningEvents();
      }
    }
  );

/* ----------------------------------------------------- */

async function requestCleaning() {

  if (
    !confirm(
      "Send a cloud cleaning command to the ESP32?"
    )
  ) {
    return;
  }

  try {

    await set(
      ref(
        db,
        `${base}/commands/clean`
      ),
      {
        requested: true,
        timestamp: Date.now()
      }
    );

    setText(
      "systemStatus",
      "CLEANING COMMAND SENT"
    );

  } catch (e) {

    alert(
      `Could not write cloud command: ${e.message}`
    );
  }
}

$("cleanBtn")
  .addEventListener(
    "click",
    requestCleaning
  );

$("refreshBtn")
  .addEventListener(
    "click",
    () => location.reload()
  );

initCharts();

setText(
  "deviceId",
  DEVICE_ID
);

listenLatest();

listenEvents();