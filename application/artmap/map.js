const outline = "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_110m_land.geojson";
const labels = [
  [-109, 52, "NORTH AMERICA"], [-62, -18, "SOUTH AMERICA"], [19, 11, "AFRICA"],
  [93, 48, "ASIA"], [132, -25, "OCEANIA"], [-143, -3, "PACIFIC OCEAN"],
  [-42, 16, "ATLANTIC OCEAN"], [80, -29, "INDIAN OCEAN"],
];
const minZoom = 1;
const maxZoom = 12;
const limit = (value, min, max) => Math.max(min, Math.min(value, max));
const home = { lon: 0, lat: 15, zoom: 1 };

export function createMap(museums, selectMuseum) {
  const surface = document.querySelector(".map");
  const canvas = document.querySelector("#world");
  const context = canvas.getContext("2d");
  const pins = document.querySelector("#pins");
  const scaleLabel = document.querySelector("#map-scale");
  const pointerPositions = new Map();
  const view = { ...home };
  let width = 1;
  let height = 1;
  let frame;
  let flightEnd;
  let selected;
  let polygons = [];
  const markers = museums.map((museum, index) => {
    const marker = document.createElement("button");
    marker.type = "button";
    marker.className = "pin";
    marker.textContent = index + 1;
    marker.setAttribute("aria-label", museum.name);
    marker.title = museum.name;
    marker.setAttribute("aria-pressed", "false");
    marker.addEventListener("click", () => selectMuseum(museum));
    pins.append(marker);
    return marker;
  });

  const scale = () => Math.min(width / 374, height / 214) * view.zoom;
  const project = (lon, lat) => [width / 2 + (lon - view.lon) * scale(), height / 2 - (lat - view.lat) * scale()];
  const unproject = (x, y) => [view.lon + (x - width / 2) / scale(), view.lat - (y - height / 2) / scale()];

  function drawLand() {
    if (!polygons.length) return;
    context.beginPath();
    for (const polygon of polygons) {
      for (const ring of polygon) {
        ring.forEach(([lon, lat], i) => {
          const [x, y] = project(lon, lat);
          if (i === 0) context.moveTo(x, y);
          else context.lineTo(x, y);
        });
        context.closePath();
      }
    }
    context.fillStyle = "#d3ddcd";
    context.fill("evenodd");
    context.strokeStyle = "#a3b6a4";
    context.lineWidth = .8;
    context.stroke();
  }

  function drawGrid() {
    context.beginPath();
    for (let lon = -180; lon <= 180; lon += 30) {
      context.moveTo(...project(lon, -90));
      context.lineTo(...project(lon, 90));
    }
    for (let lat = -90; lat <= 90; lat += 30) {
      context.moveTo(...project(-180, lat));
      context.lineTo(...project(180, lat));
    }
    context.strokeStyle = "#a2b2a075";
    context.lineWidth = .75;
    context.setLineDash([2, 4]);
    context.stroke();
    context.setLineDash([]);
    context.font = '650 10px system-ui, sans-serif';
    context.textAlign = "center";
    context.fillStyle = "#4e6658";
    for (const [lon, lat, label] of labels) context.fillText(label, ...project(lon, lat));
  }

  function drawPins() {
    const occupied = [];
    const order = museums.map((_, index) => index);
    if (selected !== undefined) order.unshift(...order.splice(selected, 1));

    for (const index of order) {
      const [x, y] = project(museums[index].lon, museums[index].lat);
      const marker = markers[index];
      marker.hidden = x < -16 || x > width + 16 || y < -16 || y > height + 16;
      if (marker.hidden) continue;

      let pinX = limit(x, 18, width - 18);
      let pinY = limit(y, 18, height - 18);
      const fits = (cx, cy) => cx >= 18 && cx <= width - 18 && cy >= 18 && cy <= height - 18
        && !(cx > width - 60 && cy < 137)
        && !(cx < 144 && cy < 55)
        && occupied.every(([px, py]) => Math.hypot(cx - px, cy - py) >= 35);

      if (!fits(pinX, pinY)) {
        candidate: for (let radius = 36; radius <= 180; radius += 18) {
          for (let step = 0; step < 24; step++) {
            const angle = step * Math.PI / 12 - Math.PI / 2;
            const cx = x + Math.cos(angle) * radius;
            const cy = y + Math.sin(angle) * radius;
            if (fits(cx, cy)) {
              pinX = cx;
              pinY = cy;
              break candidate;
            }
          }
        }
      }
      occupied.push([pinX, pinY]);
      if (Math.hypot(pinX - x, pinY - y) > 7) {
        context.beginPath();
        context.moveTo(x, y);
        context.lineTo(pinX, pinY);
        context.strokeStyle = "#8d6855";
        context.lineWidth = 1;
        context.stroke();
        context.fillStyle = "#8d6855";
        context.fillRect(x - 1, y - 1, 2, 2);
      }
      marker.style.transform = `translate(${pinX}px, ${pinY}px)`;
    }
  }

  function draw() {
    context.clearRect(0, 0, width, height);
    drawLand();
    drawGrid();
    drawPins();
    scaleLabel.textContent = `${Number(view.zoom.toFixed(1))}×`;
  }

  new ResizeObserver(() => {
    const rect = surface.getBoundingClientRect();
    width = rect.width;
    height = rect.height;
    const ratio = window.devicePixelRatio || 1;
    canvas.width = Math.round(width * ratio);
    canvas.height = Math.round(height * ratio);
    context.setTransform(ratio, 0, 0, ratio, 0, 0);
    draw();
  }).observe(surface);

  function stopFlight() {
    cancelAnimationFrame(frame);
    flightEnd?.();
    flightEnd = undefined;
  }

  function fly(destination) {
    stopFlight();
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) {
      Object.assign(view, destination);
      draw();
      return Promise.resolve();
    }
    const start = { ...view };
    return new Promise(resolve => {
      flightEnd = resolve;
      const began = performance.now();
      function animate(now) {
        const progress = limit((now - began) / 520, 0, 1);
        const eased = progress * progress * (3 - 2 * progress);
        for (const property of Object.keys(start)) {
          view[property] = start[property] + (destination[property] - start[property]) * eased;
        }
        draw();
        if (progress < 1) frame = requestAnimationFrame(animate);
        else stopFlight();
      }
      frame = requestAnimationFrame(animate);
    });
  }

  function zoomAt(factor, x, y, anchor = unproject(x, y)) {
    view.zoom = limit(view.zoom * factor, minZoom, maxZoom);
    view.lon = limit(anchor[0] - (x - width / 2) / scale(), -180, 180);
    view.lat = limit(anchor[1] + (y - height / 2) / scale(), -90, 90);
    draw();
  }

  function localPoint(event) {
    const rect = surface.getBoundingClientRect();
    return { x: event.clientX - rect.left, y: event.clientY - rect.top };
  }
  const midpoint = (first, second) => [(first.x + second.x) / 2, (first.y + second.y) / 2];
  const distance = (first, second) => Math.hypot(first.x - second.x, first.y - second.y);

  surface.addEventListener("pointerdown", event => {
    if (event.target.closest("button") || event.button !== 0 || pointerPositions.size === 2) return;
    stopFlight();
    pointerPositions.set(event.pointerId, localPoint(event));
    surface.setPointerCapture(event.pointerId);
    surface.classList.add("dragging");
  });
  surface.addEventListener("pointermove", event => {
    if (!pointerPositions.has(event.pointerId)) return;
    const before = [...pointerPositions.values()];
    const origin = pointerPositions.get(event.pointerId);
    const position = localPoint(event);
    pointerPositions.set(event.pointerId, position);
    if (before.length === 2) {
      const after = [...pointerPositions.values()];
      const factor = distance(...after) / Math.max(1, distance(...before));
      zoomAt(factor, ...midpoint(...after), unproject(...midpoint(...before)));
    } else {
      zoomAt(1, position.x, position.y, unproject(origin.x, origin.y));
    }
  });
  for (const type of ["pointerup", "pointercancel", "lostpointercapture"]) {
    surface.addEventListener(type, event => {
      pointerPositions.delete(event.pointerId);
      if (!pointerPositions.size) surface.classList.remove("dragging");
    });
  }

  surface.addEventListener("wheel", event => {
    event.preventDefault();
    stopFlight();
    const { x, y } = localPoint(event);
    zoomAt(Math.exp(-event.deltaY * (event.deltaMode === 1 ? .035 : .002)), x, y);
  }, { passive: false });
  for (const [id, factor] of [["zoom-in", 1.55], ["zoom-out", 1 / 1.55]]) {
    document.getElementById(id).addEventListener("click", () => {
      stopFlight();
      zoomAt(factor, width / 2, height / 2);
    });
  }
  document.querySelector("#reset-map").addEventListener("click", () => fly(home));

  loadLand();

  async function loadLand() {
    try {
      const response = await fetch(outline, { signal: AbortSignal.timeout(10000) });
      if (!response.ok) throw new Error("Land outlines unavailable");
      const data = await response.json();
      polygons = data.features.flatMap(({ geometry }) => {
        if (geometry?.type === "Polygon") return [geometry.coordinates];
        if (geometry?.type === "MultiPolygon") return geometry.coordinates;
        return [];
      });
      if (!polygons.length) throw new Error("Land outlines unavailable");
      draw();
    } catch {
      document.querySelector("#outline-status").hidden = false;
    }
  }

  return {
    select(museum) {
      selected = museums.indexOf(museum);
      markers.forEach((marker, index) => marker.setAttribute("aria-pressed", String(index === selected)));
      draw();
    },
    flyTo(museum) {
      return fly({ lon: museum.lon, lat: museum.lat, zoom: 4.5 });
    },
  };
}
