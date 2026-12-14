"""Проверка: распаковываем демку CS2 и достаём из неё то, что нужно отчёту.

Запуск:  .venv\\Scripts\\python.exe spike_parse.py <путь к .dem или .dem.zst>
"""

import sys
import time
from pathlib import Path

DEMO_ZST = Path(
    r"C:\Program Files (x86)\Steam\steamapps\common\Counter-Strike Global Offensive"
    r"\game\csgo\1-7d60ecc6-5362-45ae-bfb6-16a38d6dd6ab-1-1.dem.zst"
)
OUT_DIR = Path(__file__).resolve().parent.parent / "spike_out"


def decompress(src: Path) -> Path:
    if src.suffix.lower() != ".zst":
        return src
    import zstandard as zstd

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    dst = OUT_DIR / (src.name[: -len(".zst")])
    if dst.exists() and dst.stat().st_size > 0:
        print(f"[decompress] уже распаковано: {dst} ({dst.stat().st_size / 1e6:.0f} МБ)")
        return dst
    print(f"[decompress] {src.name} -> {dst.name}")
    t0 = time.time()
    with open(src, "rb") as fin, open(dst, "wb") as fout:
        dctx = zstd.ZstdDecompressor()
        dctx.copy_stream(fin, fout)
    print(f"[decompress] готово за {time.time() - t0:.1f} с, {dst.stat().st_size / 1e6:.0f} МБ")
    return dst


def main() -> int:
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else DEMO_ZST
    demo = decompress(src)

    from demoparser2 import DemoParser

    t0 = time.time()
    parser = DemoParser(str(demo))
    print(f"[parse] открыт за {time.time() - t0:.1f} с")

    header = parser.parse_header()
    print("[header]", header)

    players = parser.parse_player_info()
    print(f"[players] {len(players)} строк, колонки: {list(players.columns)[:12]}")
    print(players.head(3).to_string())

    deaths = parser.parse_event(
        "player_death",
        player=["X", "Y", "Z", "team_name"],
        other=["total_rounds_played"],
    )
    print(f"[deaths] строк: {len(deaths)}, колонки: {list(deaths.columns)}")
    print(deaths.head(5).to_string())

    rounds = parser.parse_event("round_end")
    print(f"[rounds] строк: {len(rounds)}, колонки: {list(rounds.columns)}")

    print(f"[done] всего {time.time() - t0:.1f} с")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
