const DATA = JSON.parse(document.getElementById("report-data").textContent);
const COLORS = { deaths: "#c9705f", kills: "#d8a657", team: "#7f8b99" };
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

function drawSection(section, host) {
  const img = new Image();
  img.onload = () => {
    const canvas = document.createElement("canvas");
    canvas.width = img.naturalWidth;
    canvas.height = img.naturalHeight;
    canvas.style.width = "100%";
    canvas.style.height = "auto";

    const ctx = canvas.getContext("2d");
    ctx.drawImage(img, 0, 0);

    const k = img.naturalWidth / RADAR_SIZE;
    const info = maps[DATA.map];
    const points = pointsFor(section);

    ctx.fillStyle = COLORS[layer];
    ctx.globalAlpha = 0.72;
    for (const p of points) {
      if (p.x === null || p.y === null) continue;
      const px = ((p.x - info.pos_x) / info.scale) * k;
      const py = ((info.pos_y - p.y) / info.scale) * k;
      ctx.beginPath();
      ctx.arc(px, py, 5.5 * k, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.globalAlpha = 1;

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
      const label = document.createElement("p");
      label.className = "note";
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
