const drop = document.getElementById("drop");
const pick = document.getElementById("pick");
const fileInput = document.getElementById("file");
const progress = document.getElementById("progress");
const bar = document.getElementById("bar");
const statusEl = document.getElementById("status");
const errorEl = document.getElementById("error");

function fail(message) {
  errorEl.textContent = message;
  errorEl.hidden = false;
  progress.classList.remove("on");
}

function setStatus(text) {
  statusEl.textContent = text;
}

pick.addEventListener("click", () => fileInput.click());

["dragenter", "dragover"].forEach((evt) =>
  drop.addEventListener(evt, (e) => {
    e.preventDefault();
    drop.classList.add("over");
  })
);
["dragleave", "drop"].forEach((evt) =>
  drop.addEventListener(evt, (e) => {
    e.preventDefault();
    drop.classList.remove("over");
  })
);

drop.addEventListener("drop", (e) => {
  const file = e.dataTransfer.files[0];
  if (file) upload(file);
});

fileInput.addEventListener("change", () => {
  const file = fileInput.files[0];
  if (file) upload(file);
});

function upload(file) {
  errorEl.hidden = true;
  progress.classList.add("on");
  bar.style.width = "0%";
  setStatus(`загружаю ${file.name}…`);

  const form = new FormData();
  form.append("file", file);

  const xhr = new XMLHttpRequest();
  xhr.open("POST", "/api/upload");

  xhr.upload.onprogress = (e) => {
    if (!e.lengthComputable) return;
    const pct = Math.round((e.loaded / e.total) * 100);
    bar.style.width = pct + "%";
    setStatus(`загружаю ${pct}%`);
  };

  xhr.onload = () => {
    let data = {};
    try {
      data = JSON.parse(xhr.responseText);
    } catch (_) {}
    if (xhr.status >= 400) {
      fail(data.detail || "не получилось загрузить");
      return;
    }
    bar.style.width = "100%";
    poll(data.job);
  };

  xhr.onerror = () => fail("связь оборвалась на загрузке");
  xhr.send(form);
}

function poll(jobId) {
  setStatus("разбираю демку…");
  const timer = setInterval(async () => {
    try {
      const res = await fetch(`/api/jobs/${jobId}`);
      const data = await res.json();
      if (!res.ok) {
        clearInterval(timer);
        fail(data.detail || "разбор не найден");
        return;
      }
      if (data.status === "queued") setStatus("в очереди…");
      if (data.status === "parsing") setStatus("разбираю демку…");
      if (data.status === "error") {
        clearInterval(timer);
        fail(data.error || "не удалось разобрать демку");
      }
      if (data.status === "done") {
        clearInterval(timer);
        setStatus("готово, открываю…");
        location.href = `/m/${jobId}`;
      }
    } catch (_) {
      clearInterval(timer);
      fail("связь с сервером пропала");
    }
  }, 1000);
}
