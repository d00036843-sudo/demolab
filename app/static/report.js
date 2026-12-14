const DATA = JSON.parse(document.getElementById("report-data").textContent);
const COLORS = { deaths: "#f2f2f2", kills: "#0a0a0b", team: "#5c5c62" };
const RADAR_SIZE = 1024;

let maps = null;
let layer = "deaths";

function sectionFromSpec(spec) {
  const max = /AltitudeMax=(-?[\d.]+)/.exec(spec);
  const min = /AltitudeMin=(-?[\d.]+)/.exec(spec);
  return {
    min: min ? parseFloat(min[1]) : -Infinity,
    max: max ? parseFloat(max[1]) : Infinity,
  };
}

function buildSections(info) {
  const images = info.images || [];
  const pick = (name) =>
    images.find((i) => i.includes(`_${name}_radar`)) ||
    images.find((i) => !/_(lower|upper)_radar/.test(i)) ||
    images[0];

  if (!info.verticalsections) {
    return [{ name: "default", file: pick("default"), min: -Infinity, max: Infinity }];
  }

  return Object.entries(info.verticalsections).map(([name, spec]) => {
    const range = sectionFromSpec(spec);
    return { name, file: pick(name), min: range.min, max: range.max };
  });
}

function pointsFor(section) {
  return (DATA[layer] || []).filter(
    (p) => p.z === null || (p.z > section.min && p.z <= section.max)
  );
}

// У радарных PNG большие прозрачные поля — обрезаем по содержимому,
// иначе карта занимает четверть панели.
function contentBox(img) {
  const c = document.createElement("canvas");
  c.width = img.naturalWidth;
  c.height = img.naturalHeight;
  const cx = c.getContext("2d");
  cx.drawImage(img, 0, 0);
  const data = cx.getImageData(0, 0, c.width, c.height).data;

  let minX = c.width;
  let minY = c.height;
  let maxX = 0;
  let maxY = 0;
  let found = false;

  for (let y = 0; y < c.height; y++) {
    for (let x = 0; x < c.width; x++) {
      if (data[(y * c.width + x) * 4 + 3] > 8) {
        found = true;
        if (x < minX) minX = x;
        if (x > maxX) maxX = x;
        if (y < minY) minY = y;
        if (y > maxY) maxY = y;
      }
    }
  }

  if (!found) return { x: 0, y: 0, w: c.width, h: c.height };
  return { x: minX, y: minY, w: maxX - minX + 1, h: maxY - minY + 1 };
}

function drawSection(section, host) {
  const img = new Image();
  img.onload = () => {
    const box = contentBox(img);
    const canvas = document.createElement("canvas");
    canvas.width = box.w;
    canvas.height = box.h;

    const ctx = canvas.getContext("2d");
    ctx.drawImage(img, box.x, box.y, box.w, box.h, 0, 0, box.w, box.h);

    const k = img.naturalWidth / RADAR_SIZE;
    const info = maps[DATA.map];
    const points = pointsFor(section);

    ctx.shadowColor = "rgba(0, 0, 0, .85)";
    ctx.shadowBlur = 3 * k;
    ctx.fillStyle = COLORS[layer];
    ctx.strokeStyle = layer === "kills" ? "#f2f2f2" : "rgba(8, 8, 9, .6)";
    ctx.lineWidth = (layer === "kills" ? 2 : 1.4) * k;
    ctx.globalAlpha = 0.95;
    for (const p of points) {
      if (p.x === null || p.y === null) continue;
      const px = ((p.x - info.pos_x) / info.scale) * k - box.x;
      const py = ((info.pos_y - p.y) / info.scale) * k - box.y;
      ctx.beginPath();
      ctx.arc(px, py, (layer === "kills" ? 5 : 6.5) * k, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
    }
    ctx.globalAlpha = 1;
    ctx.shadowBlur = 0;

    host.appendChild(canvas);
  };
  img.onerror = () => {
    host.textContent = "радар этой карты не найден";
  };
  img.src = `/assets/radars/${section.file}`;
}

function render() {
  const host = document.getElementById("radars");
  host.innerHTML = "";
  if (!maps || !maps[DATA.map]) {
    host.textContent = "радар этой карты не найден";
    return;
  }

  const sections = buildSections(maps[DATA.map]);
  for (const section of sections) {
    if (sections.length > 1) {
      const label = document.createElement("div");
      label.className = "level";
      label.textContent = section.name === "lower" ? "нижний уровень" : "верхний уровень";
      host.appendChild(label);
    }
    drawSection(section, host);
  }
}

document.getElementById("tabs").addEventListener("click", (e) => {
  const tab = e.target.closest(".tab");
  if (!tab) return;
  layer = tab.dataset.layer;
  document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("on", t === tab));
  render();
});

fetch("/api/maps")
  .then((r) => r.json())
  .then((data) => {
    maps = data;
    render();
  })
  .catch(() => {
    document.getElementById("radars").textContent = "не удалось загрузить карту";
  });
