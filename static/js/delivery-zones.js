// All points use [longitude, latitude]. Drawing and lookup use the same rings.
export function zoneBounds(zones) {
  const points = zones.flatMap(zone => zone.ring);
  const x = points.map(([lon]) => lon);
  const y = points.map(([, lat]) => lat);
  return [[Math.min(...x), Math.min(...y)], [Math.max(...x), Math.max(...y)]];
}

// The previous outline is a hole in the enclosing tariff. Reverse a copy so
// that the Yandex polygon and point lookup always use the same coordinates.
export function zoneRings(zones, index) {
  const rings = [zones[index].ring];
  if (index > 0) rings.push([...zones[index - 1].ring].reverse());
  return rings;
}

// Rings are closed. Count a point on an edge as inside, including the vertices.
function contains(ring, [x, y]) {
  let inside = false;
  for (let i = 1; i < ring.length; i++) {
    const [ax, ay] = ring[i - 1];
    const [bx, by] = ring[i];
    const cross = (x - ax) * (by - ay) - (y - ay) * (bx - ax);
    if (Math.abs(cross) < 1e-12 && x >= Math.min(ax, bx) && x <= Math.max(ax, bx)
        && y >= Math.min(ay, by) && y <= Math.max(ay, by)) return true;
    if ((ay > y) !== (by > y) && x < ax + (y - ay) * (bx - ax) / (by - ay)) inside = !inside;
  }
  return inside;
}

export function zoneAt(zones, coordinates) {
  // The innermost matching contour wins, including its boundary.
  return zones.find(zone => contains(zone.ring, coordinates)) ?? null;
}
