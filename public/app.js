/* ShadowAudit front end: static page, data from demo/*.json. */
(function () {
  "use strict";
  var DEMO = "demo/";
  var COLORS = { matched: "#2fbf62", dark: "#e5484d", suspect: "#f08a24", fixed: "#8a5cd6", unchecked: "#8aa0b8" };
  var CLASS_TEXT = {
    matched: "Matched to an AIS vessel",
    dark: "Dark: no AIS vessel for this radar return",
    suspect: "Dark, and a vessel whose AIS went silent could be this target",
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
        b.addEventListener("click", function () { pillState[p[0]] = !pillState[p[0]]; applyLayers(); });
        pillButtons[p[0]] = b;
        box.appendChild(b);
      });
      box.appendChild(el("div", "legend-note",
        "green = matched to AIS · red = dark · orange = dark + suspect vessel · cyan dot = AIS · magenta square = AIS, no radar return"));
      return box;
    }
  });
  new Pills().addTo(map);

  function applyLayers() {
    Object.keys(pillButtons).forEach(function (k) { pillButtons[k].classList.toggle("off", !pillState[k]); });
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
  function setBadge(p) {
    var b = document.getElementById("mode-badge");
    b.textContent = p.mode_label;
    b.className = "badge " + (p.ais_source === "synthetic" ? "sim" : p.ais_source === "recorded" ? "real" : "none");
    var c = p.counts || {};
    document.getElementById("pass-info").textContent =
      fmtTime(p.acquired) + " · " + (p.orbit || "") + " · " + (c.targets || 0) + " radar targets, " +
      (c.dark || 0) + " dark, " + (c.suspect || 0) + " suspect";
  }

  function targetPopup(t) {
    var h = "<b>" + esc(t.id) + "</b><br>Length: " + esc(t.length_m) + " m<br>" + esc(CLASS_TEXT[t.class] || t.class);
    if (t.class === "suspect") {
      h += "<br>Vessel: <b>" + esc(t.name || t.mmsi) + "</b><br>Silent for " + esc(t.silent_min) + " min before the pass";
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
    return getJSON("passes/" + p.scene + "/layers.json").then(function (ly) {
      if (current !== p) return;
      drawLayers(ly);
      drawZones(ly.zones);
      renderAlerts(ly.alerts || []);
      applyLayers();
    }).catch(function (e) {
      document.getElementById("tab-alerts").textContent = "Could not load pass data: " + e.message;
    });
  }

  function drawLayers(ly) {
    (ly.targets || []).forEach(function (t) {
      var col = COLORS[t.class] || COLORS.unchecked;
      var m = L.circleMarker([t.lat, t.lon], {
        radius: t.class === "matched" ? 7 : 9, color: col, weight: 3, fillColor: col, fillOpacity: 0.12
      });
      m.bindPopup(targetPopup(t));
      m.bindTooltip(t.id);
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
      var head = el("div", "card-head");
      head.appendChild(el("div", "card-name", a.name || (a.subject ? String(a.subject).replace(/^target:[^:]*:/, "Unidentified target ") : "Unknown")));
      head.appendChild(el("div", "level", level));
      head.appendChild(el("div", "score", a.score));
      card.appendChild(head);
      if (a.injected) card.appendChild(el("span", "tag", a.data_mode === "SYNTHETIC_AIS" ? "SYNTHETIC" : "INJECTED"));
      var ul = el("ul");
      var lines = Array.isArray(a.explanation) ? a.explanation
        : String(a.explanation || "").split(/(?<=\.)\s+(?=[A-Z])/).filter(Boolean);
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
      li.appendChild(el("span", null, v.name || "Unnamed"));
      var sc = pick(v, ["risk_score", "score"]);
      var right = (sc != null ? "score " + sc + " · " : "") + "IMO " + (v.imo || "?");
      li.appendChild(el("small", null, right));
      li.addEventListener("click", function () { selectVessel(v, li); });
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
        box.appendChild(el("div", "cov interference", "GNSS interference: position anomalies of this vessel fell inside a jamming zone, " +
          gc.false_positive_penalties_waived + " false-positive penalt" + (gc.false_positive_penalties_waived === 1 ? "y" : "ies") + " waived."));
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
  Array.prototype.forEach.call(document.querySelectorAll(".tab"), function (b) {
    b.addEventListener("click", function () {
      Array.prototype.forEach.call(document.querySelectorAll(".tab"), function (x) { x.classList.toggle("active", x === b); });
      Array.prototype.forEach.call(document.querySelectorAll(".tab-body"), function (x) { x.classList.toggle("active", x.id === "tab-" + b.dataset.tab); });
    });
  });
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
  getJSON("vessels.json").then(function (v) { vessels = v; renderVesselList(""); }).catch(function () { renderVesselList(""); });
  loadInfra();
})();
