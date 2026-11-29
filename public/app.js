/* ShadowAudit front end: static page, data from demo/*.json plus the PocketBase "vessels" collection
   (public read). If PocketBase cannot be reached the page shows the demo data only. */
(function () {
  "use strict";
  var DEMO = "demo/";
  var COLORS = { matched: "#2fbf62", dark: "#e5484d", suspect: "#f08a24", spoofed: "#f08a24", fixed: "#8a5cd6", unchecked: "#8aa0b8" };
  var CLASS_TEXT = {
    matched: "Matched to an AIS vessel",
    dark: "Dark: no AIS vessel for this radar return",
    suspect: "Dark, and a vessel whose AIS went silent could be this target",
    spoofed: "Dark, and the size of a vessel whose AIS puts it elsewhere: likely that vessel's real position",
    fixed: "Fixed structure (platform or recurring return), not a vessel",
    unchecked: "Not cross-referenced (no AIS for this pass)"
  };

  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function getJSON(path) {
    return fetch(DEMO + path).then(function (r) {
      if (!r.ok) throw new Error(path + " " + r.status);
      return r.json();
    });
  }
  /* ---------- PocketBase vessels (cases such as position spoofing) ---------- */
  var PB = "https://cassini-db.andreidobrin.com";
  var PB_FIELDS = "id,imo,mmsi,name,vessel_type,declared_length_m,synthetic,data_mode,risk_score,risk_tier,finding," +
    "scene,acquired,ais_position,radar_position,explanation,signals,sar_evidence";
  var PB_TIMEOUT_MS = 3000;           // a slow or hung database must not hold the map back
  var pbReady = Promise.race([
    fetch(PB + "/api/collections/vessels/records?perPage=200&sort=-risk_score&fields=" + PB_FIELDS)
      .then(function (r) { if (!r.ok) throw new Error("pb " + r.status); return r.json(); })
      .then(function (d) { return (d.items || []).map(function (v) { v.source = "pb"; return v; }); }),
    new Promise(function (resolve) { setTimeout(function () { resolve([]); }, PB_TIMEOUT_MS); })
  ]).catch(function () { return []; });
  function pbCasesFor(scene) {
    return pbReady.then(function (list) { return list.filter(function (v) { return v.scene === scene; }); });
  }
  function pbAlert(v) {
    return {
      subject: "mmsi:" + v.mmsi, name: v.name, mmsi: v.mmsi, imo: v.imo, score: v.risk_score, level: v.risk_tier,
      injected: !!v.synthetic, data_mode: v.data_mode,
      lon: v.ais_position && v.ais_position.lon, lat: v.ais_position && v.ais_position.lat,
      explanation: (v.signals || []).map(function (s) { return s.explanation + " (+" + s.weight + ")."; })
    };
  }

  function fmtTime(iso) {
    if (!iso) return "";
    var d = new Date(iso);
    return isNaN(d) ? String(iso) : d.toISOString().slice(0, 16).replace("T", " ") + " UTC";
  }

  var map = L.map("map", { zoomControl: true }).setView([43.2, 28.4], 9);
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 18,
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
  }).addTo(map);

  window.shadowauditMap = map;  // handy for debugging in the console
  var groups = {
    radar: null,
    targets: L.layerGroup(),
    ais: L.layerGroup(),
    links: L.layerGroup(),
    infra: L.layerGroup(),
    alerts: L.layerGroup(),
    zones: L.layerGroup()
  };
  var pillState = { radar: true, targets: true, ais: true, links: true, infra: true, zones: true };
  var pillButtons = {};
  var passes = [], current = null, infraLoaded = false, infraData = null;

  /* ---------- layer pills ---------- */
  var Pills = L.Control.extend({
    options: { position: "topright" },
    onAdd: function () {
      var box = el("div", "layer-pills");
      L.DomEvent.disableClickPropagation(box);
      [["radar", "Radar image", "#6b7c90"], ["targets", "Radar targets", COLORS.matched],
       ["ais", "AIS positions", "#3cc8e8"], ["links", "Suspect links", COLORS.suspect],
       ["infra", "Infrastructure", "#8a5cd6"], ["zones", "GNSS interference", "#7b3fc4"]].forEach(function (p) {
        var b = el("button", "pill");
        b.type = "button";
        var dot = el("i");
        dot.style.background = p[2];
        b.appendChild(dot);
        b.appendChild(document.createTextNode(p[1]));
        b.setAttribute("aria-pressed", "true");
        b.addEventListener("click", function () { pillState[p[0]] = !pillState[p[0]]; applyLayers(); });
        pillButtons[p[0]] = b;
        box.appendChild(b);
      });
      box.appendChild(el("div", "legend-note",
        "green = matched to AIS · red = dark · orange = dark + suspect vessel · cyan dot = AIS · magenta square = AIS, no radar return · " +
        "orange hollow square = AIS position the radar contradicts (spoofing)"));
      return box;
    }
  });
  new Pills().addTo(map);

  function applyLayers() {
    Object.keys(pillButtons).forEach(function (k) { pillButtons[k].classList.toggle("off", !pillState[k]); pillButtons[k].setAttribute("aria-pressed", pillState[k] ? "true" : "false"); });
    function set(layer, on) {
      if (!layer) return;
      if (on && !map.hasLayer(layer)) map.addLayer(layer);
      if (!on && map.hasLayer(layer)) map.removeLayer(layer);
    }
    set(groups.radar, pillState.radar);
    set(groups.targets, pillState.targets);
    set(groups.ais, pillState.ais);
    set(groups.links, pillState.links);
    set(groups.infra, pillState.infra);
    set(groups.zones, pillState.zones);
    set(groups.alerts, true);
    pillButtons.infra.disabled = !infraData;
  }

  /* ---------- passes ---------- */
  function setBadge(p, nSpoof) {
    var b = document.getElementById("mode-badge");
    b.textContent = p.mode_label;
    b.className = "badge " + (p.ais_source === "synthetic" ? "sim" : p.ais_source === "recorded" ? "real" : "none");
    var c = p.counts || {};
    document.getElementById("pass-info").textContent =
      fmtTime(p.acquired) + " · " + (p.orbit || "") + " · " + (c.targets || 0) + " radar targets, " +
      Math.max(0, (c.dark || 0) - (nSpoof || 0)) + " dark, " + (c.suspect || 0) + " suspect" +
      (nSpoof ? ", " + nSpoof + " spoofed position" : "");
  }

  function targetPopup(t) {
    var h = "<b>" + esc(t.id) + "</b><br>Length: " + esc(t.length_m) + " m<br>" + esc(CLASS_TEXT[t.class] || t.class);
    if (t.class === "suspect") {
      h += "<br>Vessel: <b>" + esc(t.name || t.mmsi) + "</b><br>Silent for " + esc(t.silent_min) + " min before the pass";
    } else if (t.class === "spoofed" && t.pb) {
      h += "<br>Likely real position of <b>" + esc(t.pb.name) + "</b> (declared " + esc(t.pb.declared_length_m) + " m)";
    } else if (t.class === "fixed" && t.why) {
      h += "<br>" + esc(t.why);
    } else if (t.class === "matched" && t.name) {
      h += "<br>Vessel: " + esc(t.name);
    }
    return h;
  }

  function loadPass(p) {
    current = p;
    setBadge(p);
    ["radar", "targets", "ais", "links", "alerts", "zones"].forEach(function (k) {
      var l = groups[k];
      if (l && map.hasLayer(l)) map.removeLayer(l);
    });
    groups.targets.clearLayers(); groups.ais.clearLayers(); groups.links.clearLayers(); groups.alerts.clearLayers(); groups.zones.clearLayers();
    groups.radar = L.imageOverlay(DEMO + p.overlay, p.bounds, { opacity: 0.85 });
    var fit = function () { map.invalidateSize(); map.fitBounds(p.bounds, { padding: [10, 10] }); };
    fit();
    setTimeout(fit, 250);   // again once the layout has settled (first load sizes the map late)
    applyLayers();
    return Promise.all([getJSON("passes/" + p.scene + "/layers.json"), pbCasesFor(p.scene)]).then(function (res) {
      var ly = res[0], cases = res[1], nSpoof = 0;
      if (current !== p) return;
      var alerts = (ly.alerts || []).slice();
      cases.forEach(function (v) {
        var tid = v.sar_evidence && v.sar_evidence.contradicted_by && v.sar_evidence.contradicted_by.target;
        if (tid) {                      // the radar target is explained by this vessel: no separate card
          alerts = alerts.filter(function (a) { return a.subject !== "target:" + p.scene + ":" + tid; });
          (ly.targets || []).forEach(function (t) { if (t.id === tid) { t.class = "spoofed"; t.pb = v; nSpoof++; } });
        }
        alerts.push(pbAlert(v));
      });
      setBadge(p, nSpoof);
      drawLayers(ly);
      drawSpoofs(cases);
      drawZones(ly.zones);
      renderAlerts(alerts);
      applyLayers();
    }).catch(function (e) {
      document.getElementById("tab-alerts").textContent = "Could not load pass data: " + e.message;
    });
  }

  function drawLayers(ly) {
    (ly.targets || []).forEach(function (t) {
      var col = COLORS[t.class] || COLORS.unchecked;
      var m = L.circleMarker([t.lat, t.lon], {
        radius: t.class === "matched" ? 7 : t.class === "spoofed" ? 11 : 9, color: col, weight: 3, fillColor: col, fillOpacity: 0.12
      });
      m.bindPopup(targetPopup(t));
      m.bindTooltip(esc(t.id));
      groups.targets.addLayer(m);
    });
    (ly.ais || []).forEach(function (a) {
      var tip = esc(a.name || a.mmsi) + " (MMSI " + esc(a.mmsi) + ")";
      var m;
      if (a.status === "no_return") {
        m = L.marker([a.lat, a.lon], { icon: L.divIcon({ className: "", html: '<div class="sq"></div>', iconSize: [10, 10], iconAnchor: [5, 5] }) });
        tip += "<br>AIS position, no radar return";
      } else {
        m = L.circleMarker([a.lat, a.lon], { radius: 3, color: "#0b6f87", weight: 1, fillColor: "#3cc8e8", fillOpacity: 1 });
        tip += a.status === "matched" ? "<br>matched to a radar target" : "<br>no matching target";
      }
      m.bindPopup(tip);
      groups.ais.addLayer(m);
    });
    (ly.links || []).forEach(function (k) {
      var line = L.polyline([[k.from[1], k.from[0]], [k.to[1], k.to[0]]], { color: COLORS.suspect, weight: 2, dashArray: "6 6" });
      line.bindPopup("<b>" + esc(k.name || k.mmsi) + "</b><br>last AIS fix, " + esc(k.silent_min) + " min before the pass, to target " + esc(k.target));
      groups.links.addLayer(line);
      groups.links.addLayer(L.circleMarker([k.from[1], k.from[0]], { radius: 4, color: COLORS.suspect, weight: 2, fillColor: "#fff", fillOpacity: 1 }));
    });
  }

  function drawSpoofs(cases) {
    cases.forEach(function (v) {
      var a = v.ais_position, r = v.radar_position;
      if (!a) return;
      var c = (v.sar_evidence && v.sar_evidence.contradicted_by) || {};
      var claim = L.marker([a.lat, a.lon], { icon: L.divIcon({ className: "", html: '<div class="sq spoof"></div>', iconSize: [14, 14], iconAnchor: [7, 7] }) });
      claim.bindTooltip(esc(v.name) + ": AIS claims it is here", { direction: "top" });
      claim.bindPopup("<b>" + esc(v.name) + "</b> (MMSI " + esc(v.mmsi) + ")<br>AIS position at the pass. The radar sees no ship here." +
        "<br>Score " + esc(v.risk_score) + " (" + esc(v.risk_tier) + ")");
      groups.links.addLayer(claim);
      if (r) {
        var line = L.polyline([[a.lat, a.lon], [r.lat, r.lon]], { color: COLORS.spoofed, weight: 2, dashArray: "2 6" });
        line.bindPopup("<b>" + esc(v.name) + "</b><br>AIS position to radar target " + esc(c.target) + ", " + esc(c.distance_km) +
          " km: a " + esc(c.radar_length_m) + " m ship without AIS, consistent with the declared " + esc(v.declared_length_m) + " m");
        groups.links.addLayer(line);
      }
    });
  }

  function hhmm(iso) { return new Date(iso).toISOString().slice(11, 16); }

  function drawZones(zones) {
    (zones || []).forEach(function (z) {
      var c = L.circle([z.centre[1], z.centre[0]], {
        radius: z.radius_km * 1000, color: "#7b3fc4", weight: 2, dashArray: "8 6", fillColor: "#7b3fc4", fillOpacity: 0.06
      });
      c.bindPopup("<b>GNSS interference zone</b>: " + esc(z.vessels.length) + " vessels, " + hhmm(z.start) + "-" +
        hhmm(z.end) + " UTC, penalties waived");
      groups.zones.addLayer(c);
    });
  }

  function loadInfra() {
    fetch(DEMO + "infrastructure.geojson").then(function (r) {
      if (!r.ok) throw new Error("none");
      return r.json();
    }).then(function (gj) {
      infraData = gj;
      groups.infra = L.geoJSON(gj, {
        style: { color: "#8a5cd6", weight: 2, fillOpacity: 0.15 },
        pointToLayer: function (f, ll) { return L.circleMarker(ll, { radius: 5, color: "#8a5cd6", weight: 2, fillColor: "#d9c8f5", fillOpacity: 0.9 }); },
        onEachFeature: function (f, layer) {
          var p = f.properties || {};
          var name = p.name || p.NAME || p.type || p.kind || "Infrastructure";
          layer.bindPopup("<b>" + esc(name) + "</b>" + (p.type && p.name ? "<br>" + esc(p.type) : ""));
        }
      });
      applyLayers();
    }).catch(function () { infraData = null; applyLayers(); });
  }

  /* ---------- alerts ---------- */
  function renderAlerts(alerts) {
    var body = document.getElementById("tab-alerts");
    body.textContent = "";
    var ac = document.getElementById("alert-count"); ac.textContent = alerts.length || ""; ac.style.display = alerts.length ? "" : "none";
    if (!alerts.length) {
      body.appendChild(el("div", "empty", "No alerts for this pass. Alerts appear once the scoring step has run for it."));
      return;
    }
    alerts.slice().sort(function (a, b) { return (b.score || 0) - (a.score || 0); }).forEach(function (a) {
      var level = a.level || "low";
      var card = el("div", "card " + level);
      var head = el("button", "card-head");
      head.type = "button";
      head.appendChild(el("span", "card-name", a.name || (a.subject ? String(a.subject).replace(/^target:[^:]*:/, "Unidentified target ") : "Unknown")));
      head.appendChild(el("span", "level", level));
      head.appendChild(el("span", "score", a.score));
      card.appendChild(head);
      if (a.injected) card.appendChild(el("span", "tag", a.data_mode === "SYNTHETIC_AIS" ? "SYNTHETIC" : "INJECTED"));
      var ul = el("ul");
      var lines = Array.isArray(a.explanation) ? a.explanation
        : String(a.explanation || "").replace(/\.\s+(?=[A-Z])/g, ".\u0001").split("\u0001").filter(Boolean);
      lines.forEach(function (s) { ul.appendChild(el("li", null, s)); });
      card.appendChild(ul);
      card.addEventListener("click", function () {
        if (a.lon != null && a.lat != null) {
          map.flyTo([a.lat, a.lon], 12, { duration: 1 });
          L.popup().setLatLng([a.lat, a.lon]).setContent("<b>" + esc(a.name || a.subject) + "</b><br>score " + esc(a.score) + " (" + esc(level) + ")").openOn(map);
        }
      });
      body.appendChild(card);
    });
  }

  function showPbVessel(v, box) {
    box.textContent = "";
    var head = el("div", "vessel-head");
    head.appendChild(el("h3", null, v.name || vesselLabel(v)));
    if (v.risk_tier) head.appendChild(el("div", "tier", v.risk_tier));
    if (v.risk_score != null) head.appendChild(el("div", "big-score", v.risk_score));
    box.appendChild(head);
    box.appendChild(el("div", "empty", "IMO " + v.imo + " · MMSI " + v.mmsi + " · " + (v.vessel_type || "vessel") + ", declared " +
      v.declared_length_m + " m" + (v.data_mode ? " · " + String(v.data_mode).replace(/_/g, " ") : "")));
    if (v.finding === "ais_position_contradicted") {
      box.appendChild(el("div", "cov interference", "Position spoofing suspected: the AIS track looks clean, but the radar contradicts the position it broadcasts."));
    }
    if ((v.signals || []).length) {
      box.appendChild(el("div", "level", "Signal timeline"));
      var ul = el("ul", "timeline");
      v.signals.forEach(function (s) {
        var li = el("li");
        if (s.timestamp_utc) li.appendChild(el("time", null, fmtTime(s.timestamp_utc)));
        li.appendChild(document.createTextNode(s.explanation + " (+" + s.weight + ")"));
        ul.appendChild(li);
      });
      box.appendChild(ul);
    }
    var i = passes.findIndex(function (p) { return p.scene === v.scene; });
    if (i >= 0) {
      var b = el("button", "report-link", "Show on the " + fmtTime(passes[i].acquired) + " pass");
      b.addEventListener("click", function () {
        document.getElementById("pass-select").value = i;
        loadPass(passes[i]).then(function () {
          var a = v.ais_position, r = v.radar_position;
          // after the pass's own delayed fit (250 ms), or it would undo this zoom
          if (a && r) setTimeout(function () {
            map.flyToBounds([[a.lat, a.lon], [r.lat, r.lon]], { padding: [80, 80], maxZoom: 12, duration: 1 });
          }, 400);
        });
      });
      box.appendChild(b);
    }
  }

  /* ---------- vessel lookup ---------- */
  var vessels = [];
  function vesselLabel(v) { return (v.name || "Unnamed") + " · IMO " + (v.imo || "?"); }

  function renderVesselList(q) {
    var ul = document.getElementById("vessel-list");
    ul.textContent = "";
    q = (q || "").trim().toLowerCase();
    var rows = vessels.filter(function (v) {
      return !q || String(v.imo || "").toLowerCase().indexOf(q) >= 0 || String(v.name || "").toLowerCase().indexOf(q) >= 0;
    });
    if (!vessels.length) { ul.appendChild(el("li", null, "No vessel reports exported yet.")); return; }
    if (!rows.length) { ul.appendChild(el("li", null, "No match.")); return; }
    rows.forEach(function (v) {
      var li = el("li");
      var btn = el("button", "vessel-btn");
      btn.type = "button";
      btn.appendChild(el("span", null, v.name || "Unnamed"));
      var sc = pick(v, ["risk_score", "score"]);
      var right = (sc != null ? "score " + sc + " · " : "") + "IMO " + (v.imo || "?");
      btn.appendChild(el("small", null, right));
      li.appendChild(btn);
      btn.addEventListener("click", function () { selectVessel(v, li); });
      ul.appendChild(li);
    });
  }

  function pick(o, keys) {
    for (var i = 0; i < keys.length; i++) {
      if (o && o[keys[i]] != null) return o[keys[i]];
    }
    return null;
  }

  function selectVessel(v, li) {
    Array.prototype.forEach.call(document.querySelectorAll("#vessel-list li"), function (n) { n.classList.remove("sel"); });
    if (li) li.classList.add("sel");
    var box = document.getElementById("vessel-detail");
    box.textContent = "Loading…";
    if (v.source === "pb") { showPbVessel(v, box); return; }
    getJSON("vessels/" + v.imo + ".json").then(function (r) {
      box.textContent = "";
      var head = el("div", "vessel-head");
      head.appendChild(el("h3", null, pick(r, ["name", "vessel_name"]) || v.name || vesselLabel(v)));
      var tier = pick(r, ["risk_tier", "tier", "level"]) || pick(v, ["risk_tier", "tier"]);
      var score = pick(r, ["risk_score", "score"]);
      if (score == null) score = pick(v, ["risk_score", "score"]);
      if (tier) head.appendChild(el("div", "tier", tier));
      if (score != null) head.appendChild(el("div", "big-score", score));
      box.appendChild(head);
      box.appendChild(el("div", "empty", "IMO " + (r.imo || v.imo) + (r.audit_window_days ? " · last " + r.audit_window_days + " days" : "") + (r.data_mode ? " · " + String(r.data_mode).replace(/_/g, " ") : "")));

      var cv = r.coverage;
      if (cv && typeof cv === "object") {
        var line = "Coverage confidence " + (cv.coverage_confidence || "n/a") + ": " + (cv.sentinel1_passes_over_track || 0) +
          " processed Sentinel-1 pass(es) with the vessel present, seen on radar " + (cv.seen_on_radar || 0) + ", AIS silent at pass " + (cv.ais_silent_at_pass || 0) + ".";
        box.appendChild(el("div", "cov", line));
      } else if (cv) {
        box.appendChild(el("div", "cov", "Coverage confidence: " + cv));
      }

      var gc = r.gnss_interference_context;
      if (gc && gc.transited_jamming_zone) {
        var np = gc.false_positive_penalties_waived || 0;
        var ns = (pick(r, ["timeline", "signals", "events"]) || []).filter(function (s) { return s && s.waived; }).length;
        box.appendChild(el("div", "cov interference", "GNSS interference: position anomalies of this vessel fell inside a jamming zone, " +
          np + " penalt" + (np === 1 ? "y" : "ies") + " waived" +
          (ns ? ", covering " + ns + " signal" + (ns === 1 ? "" : "s") + " struck through below" : "") + "."));
      }

      var tl = pick(r, ["timeline", "signals", "events"]) || [];
      if (tl.length) {
        box.appendChild(el("div", "level", "Signal timeline"));
        var ul = el("ul", "timeline");
        tl.forEach(function (s) {
          var li = el("li");
          var t = pick(s, ["timestamp_utc", "time", "when", "date", "first_time"]);
          if (t) li.appendChild(el("time", null, fmtTime(t)));
          var text = pick(s, ["explanation", "text", "label", "description", "why", "title", "type"]);
          li.appendChild(document.createTextNode(String(text || "")));
          var pts = pick(s, ["weight", "points"]);
          if (pts != null) li.appendChild(document.createTextNode(" (+" + pts + ")"));
          if (s.waived) li.classList.add("waived");
          ul.appendChild(li);
        });
        box.appendChild(ul);
      }
      var a = el("a", "report-link", "Open printable report");
      a.href = DEMO + "vessels/" + v.imo + ".html";
      a.target = "_blank";
      a.rel = "noopener";
      box.appendChild(a);
    }).catch(function () { box.textContent = "Report for this vessel could not be loaded."; });
  }

  /* ---------- wiring ---------- */
  var tabBtns = Array.prototype.slice.call(document.querySelectorAll(".tab"));
  function activateTab(b, focus) {
    tabBtns.forEach(function (x) {
      x.classList.toggle("active", x === b);
      x.setAttribute("aria-selected", x === b ? "true" : "false");
      x.tabIndex = x === b ? 0 : -1;
    });
    Array.prototype.forEach.call(document.querySelectorAll(".tab-body"), function (x) { x.classList.toggle("active", x.id === "tab-" + b.dataset.tab); });
    if (focus) b.focus();
  }
  tabBtns.forEach(function (b, i) {
    b.addEventListener("click", function () { activateTab(b, false); });
    b.addEventListener("keydown", function (e) {
      var n = e.key === "ArrowRight" ? i + 1 : e.key === "ArrowLeft" ? i - 1 : e.key === "Home" ? 0 : e.key === "End" ? tabBtns.length - 1 : null;
      if (n == null) return;
      e.preventDefault();
      activateTab(tabBtns[(n + tabBtns.length) % tabBtns.length], true);
    });
  });
  if (window.ResizeObserver) new ResizeObserver(function () { map.invalidateSize(); }).observe(document.getElementById("map"));
  document.getElementById("imo-search").addEventListener("input", function (e) { renderVesselList(e.target.value); });

  getJSON("passes.json").then(function (list) {
    passes = list;
    var sel = document.getElementById("pass-select");
    list.forEach(function (p, i) {
      var o = el("option", null, fmtTime(p.acquired) + " · " + p.mode_label);
      o.value = i;
      sel.appendChild(o);
    });
    sel.addEventListener("change", function () { loadPass(passes[+sel.value]); });
    if (list.length) loadPass(list[0]);
    else document.getElementById("mode-badge").textContent = "NO PASSES";
  }).catch(function (e) {
    document.getElementById("mode-badge").textContent = "DATA MISSING";
    document.getElementById("tab-alerts").textContent = "Could not load demo/passes.json: " + e.message;
  });
  Promise.all([getJSON("vessels.json").catch(function () { return []; }), pbReady]).then(function (r) {
    var known = {};
    r[1].forEach(function (v) { known[v.imo] = true; });
    vessels = r[1].concat(r[0].filter(function (v) { return !known[v.imo]; }));
    renderVesselList("");
  });
  loadInfra();
})();
