"""Скачивает радары карт и их калибровку в assets/radars/.

Калибровка: pos_x, pos_y — мировой угол карты, scale — мировых единиц на пиксель.
Пересчёт мир -> пиксель: px = (x - pos_x) / scale, py = (pos_y - y) / scale
(ось Y картинки смотрит вниз, мировая Y — вверх).
"""

import json
from pathlib import Path
from urllib.request import urlopen

BASE = "https://raw.githubusercontent.com/MurkyYT/cs2-map-icons/main"
OUT = Path(__file__).resolve().parent.parent / "assets" / "radars"

MAPS = [
    "de_mirage",
    "de_inferno",
    "de_dust2",
    "de_ancient",
    "de_anubis",
    "de_nuke",
    "de_vertigo",
    "de_train",
    "de_overpass",
]


def fetch(url: str) -> bytes:
    with urlopen(url, timeout=60) as r:
        return r.read()


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    available = json.loads(fetch(f"{BASE}/data/available.json"))
    maps = available["maps"]

    out_info = {}
    for name in MAPS:
        info = maps.get(name)
        if not info:
            print(f"нет данных: {name}")
            continue
        radar_info = info.get("radar_info", {})
        paths = info.get("radar_paths", [])
        if not paths:
            print(f"нет радара: {name}")
            continue

        saved = []
        for url in paths:
            fname = url.rsplit("/", 1)[-1]
            dst = OUT / fname
            if not dst.exists():
                dst.write_bytes(fetch(url))
            saved.append(fname)
            print(f"{name}: {fname} ({dst.stat().st_size // 1024} КБ)")

        out_info[name] = {
            "display_name": info.get("display_name", name),
            "pos_x": radar_info.get("pos_x"),
            "pos_y": radar_info.get("pos_y"),
            "scale": radar_info.get("scale"),
            "verticalsections": radar_info.get("verticalsections"),
            "images": saved,
        }

    (OUT.parent / "maps.json").write_text(
        json.dumps(out_info, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(f"готово: {len(out_info)} карт")


if __name__ == "__main__":
    main()
