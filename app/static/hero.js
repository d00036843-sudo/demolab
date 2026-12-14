// Первый экран: настоящие точки смертей с демки, наложенные на радар Mirage.
const canvas = document.getElementById("hero-map");

if (canvas) {
  Promise.all([
    fetch("/assets/sample.json").then((r) => r.json()),
    fetch("/api/maps").then((r) => r.json()),
  ])
    .then(([sample, maps]) => draw(sample, maps[sample.map]))
    .catch(() => {});
}

// Радарные PNG приходят с большими прозрачными полями — режем по содержимому.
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

function draw(sample, info) {
  if (!info) return;

  const file = (info.images || []).find((name) => !/_(lower|upper)_radar/.test(name));
  const img = new Image();

  img.onload = () => {
    const box = contentBox(img);
    canvas.width = box.w;
    canvas.height = box.h;

    const ctx = canvas.getContext("2d");
    ctx.drawImage(img, box.x, box.y, box.w, box.h, 0, 0, box.w, box.h);

    const k = img.naturalWidth / 1024;
    const project = (p) => [
      ((p.x - info.pos_x) / info.scale) * k - box.x,
      ((info.pos_y - p.y) / info.scale) * k - box.y,
    ];

    for (const p of sample.points) {
      if (p.kind !== "team" || p.x === null || p.y === null) continue;
      const [x, y] = project(p);
      ctx.globalAlpha = 0.45;
      ctx.fillStyle = "#7f8b99";
      ctx.beginPath();
      ctx.arc(x, y, 4.5 * k, 0, Math.PI * 2);
      ctx.fill();
    }

    ctx.globalAlpha = 0.9;
    ctx.strokeStyle = "rgba(8, 10, 12, .55)";
    ctx.lineWidth = 1.2 * k;
    for (const p of sample.points) {
      if (p.kind === "team" || p.x === null || p.y === null) continue;
      const [x, y] = project(p);
      ctx.fillStyle = p.kind === "death" ? "#ce7b68" : "#e0a458";
      ctx.beginPath();
      ctx.arc(x, y, 6.5 * k, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
    }
    ctx.globalAlpha = 1;
  };

  img.src = `/assets/radars/${file}`;
}
