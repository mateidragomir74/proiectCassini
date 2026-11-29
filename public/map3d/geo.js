// Pure geometry: Web Mercator projection onto the radar footprint plane (X east, Z south, Y up).
export const RADAR_BOUNDS = { south: 42.88777, west: 27.89196, north: 43.46224, east: 28.91714 };
export const PLANE_W = 1800 / 1383;

const rad = (d) => (d * Math.PI) / 180;
const my = (lat) => Math.log(Math.tan(Math.PI / 4 + rad(lat) / 2));

export function frac(lon, lat) {
  const b = RADAR_BOUNDS;
  return {
    fx: (lon - b.west) / (b.east - b.west),
    fy: (my(b.north) - my(lat)) / (my(b.north) - my(b.south)),
  };
}

export function project(lon, lat) {
  const { fx, fy } = frac(lon, lat);
  return { x: (fx - 0.5) * PLANE_W, z: fy - 0.5 };
}

export function haversineKm([lon1, lat1], [lon2, lat2]) {
  const dLat = rad(lat2 - lat1), dLon = rad(lon2 - lon1);
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(rad(lat1)) * Math.cos(rad(lat2)) * Math.sin(dLon / 2) ** 2;
  return 2 * 6371 * Math.asin(Math.sqrt(h));
}

export function unitsPerKm(lat) {
  const b = RADAR_BOUNDS;
  return PLANE_W / ((b.east - b.west) * 111.32 * Math.cos(rad(lat)));
}
