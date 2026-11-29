// Demo data access and plain-text helpers. No browser-only imports at load time.
export const DEMO = "demo/";

export const CLASS_TEXT = {
  matched: "Matched to an AIS vessel",
  dark: "Dark: no AIS vessel for this radar return",
  suspect: "Dark, and a vessel whose AIS went silent could be this target",
  spoofed: "Dark, and the size of a vessel whose AIS puts it elsewhere: likely that vessel's real position",
  fixed: "Fixed structure (platform or recurring return), not a vessel",
  unchecked: "Not cross-referenced (no AIS for this pass)",
};

export async function getJSON(path) {
  const r = await fetch(DEMO + path);
  if (!r.ok) throw new Error(path + " " + r.status);
  return r.json();
}
export const listPasses = () => getJSON("passes.json");
export const getLayers = (scene) => getJSON("passes/" + scene + "/layers.json");
export const getGround = () => getJSON("ground/ground.json");

// "within the 38.6 km the vessel could have covered" -> 38.6
export function reachKm(why) {
  if (typeof why !== "string") return null;
  const m = why.match(/([\d.]+)\s*km the vessel could have covered/);
  return m ? parseFloat(m[1]) : null;
}

export function targetText(t) {
  const lines = [String(t.id), "Length: " + t.length_m + " m", CLASS_TEXT[t.class] || String(t.class)];
  if (t.class === "suspect") {
    lines.push("Vessel: " + (t.name || t.mmsi), "Silent for " + t.silent_min + " min before the pass");
  } else if (t.class === "spoofed" && t.pb) {
    lines.push("Likely real position of " + t.pb.name + " (declared " + t.pb.declared_length_m + " m)");
  } else if (t.class === "fixed" && t.why) {
    lines.push(String(t.why));
  } else if (t.class === "matched" && t.name) {
    lines.push("Vessel: " + t.name);
  }
  return lines;
}

export function aisText(a) {
  const lines = [(a.name || a.mmsi) + " (MMSI " + a.mmsi + ")"];
  lines.push(a.status === "no_return" ? "AIS position, no radar return"
    : a.status === "matched" ? "matched to a radar target" : "no matching target");
  return lines;
}
