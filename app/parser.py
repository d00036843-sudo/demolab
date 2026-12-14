"""Разбор демки CS2 в отчёт.

На вход — путь к .dem. На выход — словарь, который целиком уходит в базу как JSON:
сводка матча + срез по каждому из десяти игроков.
"""

from __future__ import annotations

import math
from pathlib import Path

import pandas as pd
from demoparser2 import DemoParser


class DemoError(Exception):
    """Демку нельзя разобрать: битая, не тот формат, пустая."""


def _norm_id(value) -> str | None:
    if value is None:
        return None
    if isinstance(value, float) and math.isnan(value):
        return None
    if isinstance(value, (int, float)):
        return str(int(value))
    text = str(value).strip()
    return text or None


def _text(value) -> str | None:
    if value is None:
        return None
    if isinstance(value, float) and math.isnan(value):
        return None
    text = str(value).strip()
    return text or None


def _num(value) -> float | None:
    if value is None:
        return None
    if isinstance(value, float) and math.isnan(value):
        return None
    return float(value)


def _round(value) -> int | None:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    return int(value) + 1


def analyze(demo_path: str | Path) -> dict:
    demo_path = str(demo_path)
    try:
        parser = DemoParser(demo_path)
        header = parser.parse_header()
    except Exception as exc:  # парсер падает на битых и POV-демках
        raise DemoError(f"не удалось открыть демку: {exc}") from exc

    map_name = header.get("map_name")
    if not map_name:
        raise DemoError("в демке нет названия карты — это точно демка CS2?")

    try:
        players_df = parser.parse_player_info()
        deaths = parser.parse_event(
            "player_death", player=["X", "Y", "Z", "team_name"], other=["total_rounds_played"]
        )
        hurts = parser.parse_event("player_hurt", other=["total_rounds_played"])
        rounds_df = parser.parse_event("round_end")
    except Exception as exc:
        raise DemoError(f"не удалось прочитать события: {exc}") from exc

    round_rows = [
        {
            "number": int(row["round"]) + 1,
            "winner": _text(row["winner"]),
            "reason": _text(row["reason"]),
        }
        for _, row in rounds_df.iterrows()
        if _text(row["winner"]) in ("CT", "T")
    ]
    if not round_rows:
        raise DemoError("в демке нет завершённых раундов")

    first_round = round_rows[0]["number"]
    duration_rounds = len(round_rows)

    players = []
    for _, row in players_df.iterrows():
        sid = _norm_id(row.get("steamid"))
        if not sid:
            continue
        players.append(
            {
                "steamid": sid,
                "name": _text(row.get("name")) or f"игрок {len(players) + 1}",
                "team_number": int(row["team_number"]) if not pd.isna(row.get("team_number")) else None,
            }
        )

    deaths = deaths.copy()
    deaths["attacker_steamid"] = deaths["attacker_steamid"].map(_norm_id)
    deaths["user_steamid"] = deaths["user_steamid"].map(_norm_id)
    deaths["assister_steamid"] = deaths["assister_steamid"].map(_norm_id)
    deaths["round_no"] = deaths["total_rounds_played"].map(_round)
    deaths["user_team"] = deaths["user_team_name"].map(_text)
    deaths["attacker_team"] = deaths["attacker_team_name"].map(_text)
    deaths = deaths[deaths["round_no"].notna()]

    # Кто на какой стороне в каждом раунде. Стороны меняются в перерыве,
    # поэтому берём сторону из событий, а не из конца матча.
    round_side: dict[int, dict[str, str]] = {}
    for _, row in deaths.iterrows():
        rn = int(row["round_no"])
        side = row["user_team"]
        sid = row["user_steamid"]
        if side and sid:
            round_side.setdefault(rn, {})[sid] = side

    hurts = hurts.copy()
    hurts["attacker_steamid"] = hurts["attacker_steamid"].map(_norm_id)
    hurts["dmg"] = hurts["dmg_health"].fillna(0) + hurts["health"].where(
        hurts["health"] < 0, 0
    ).fillna(0)

    damage_by_player = (
        hurts[hurts["attacker_steamid"].notna()]
        .groupby("attacker_steamid")["dmg"]
        .sum()
        .to_dict()
    )

    match = {
        "map": map_name,
        "server": _text(header.get("server_name")),
        "rounds_total": duration_rounds,
        "score": {
            "ct": sum(1 for r in round_rows if r["winner"] == "CT"),
            "t": sum(1 for r in round_rows if r["winner"] == "T"),
        },
        "rounds": round_rows,
        "players": players,
        "first_round": first_round,
    }

    reports: dict[str, dict] = {}
    for player in players:
        reports[player["steamid"]] = _player_report(
            player, players, deaths, round_rows, round_side, damage_by_player, duration_rounds
        )

    match["reports"] = reports
    return match


def _player_report(
    player: dict,
    players: list[dict],
    deaths: pd.DataFrame,
    round_rows: list[dict],
    round_side: dict[int, dict[str, str]],
    damage_by_player: dict[str, float],
    duration_rounds: int,
) -> dict:
    sid = player["steamid"]
    name_of = {p["steamid"]: p["name"] for p in players}

    killed = deaths[deaths["attacker_steamid"] == sid]
    killed = killed[killed["user_steamid"] != sid]
    died = deaths[deaths["user_steamid"] == sid]

    kills = len(killed)
    deaths_n = len(died)
    assists = int((deaths["assister_steamid"] == sid).sum())
    headshots = int(killed["headshot"].fillna(False).astype(bool).sum())
    damage = float(damage_by_player.get(sid, 0.0))

    rounds_played = max(duration_rounds, 1)
    kpr = kills / rounds_played
    dpr = deaths_n / rounds_played
    apr = assists / rounds_played
    adr = damage / rounds_played

    # Приближение HLTV 2.0: без точного impact по мультикиллам,
    # поэтому в интерфейсе подписано как оценка.
    impact = max(0.0, 2.13 * kpr + 0.42 * apr - 0.41)
    kast = _kast(deaths, sid, round_rows)
    rating = _rating(kast, kpr, dpr, impact, adr)

    my_rounds = []
    first_death_rounds = 0
    lost_after_first = 0
    for rnd in round_rows:
        rn = rnd["number"]
        my_side = _side_for(sid, rn, round_side)
        round_deaths = deaths[deaths["round_no"] == rn].sort_values("tick")
        my_kills = int((round_deaths["attacker_steamid"] == sid).sum())
        my_death = round_deaths[round_deaths["user_steamid"] == sid]
        first = round_deaths.head(1)
        is_first = bool(len(first) and first.iloc[0]["user_steamid"] == sid)
        won = my_side is not None and rnd["winner"] == my_side
        if is_first:
            first_death_rounds += 1
            if not won:
                lost_after_first += 1
        my_rounds.append(
            {
                "round": rn,
                "won": bool(won) if my_side else None,
                "kills": my_kills,
                "died": bool(len(my_death)),
                "opening_death": is_first,
            }
        )

    my_deaths = []
    for _, row in died.iterrows():
        my_deaths.append(
            {
                "x": _num(row.get("user_X")),
                "y": _num(row.get("user_Y")),
                "z": _num(row.get("user_Z")),
                "round": int(row["round_no"]),
                "weapon": _text(row.get("weapon")),
                "attacker": name_of.get(_norm_id(row.get("attacker_steamid")), "мир"),
                "headshot": bool(row.get("headshot")) if not pd.isna(row.get("headshot")) else False,
            }
        )

    my_kills = []
    for _, row in killed.iterrows():
        my_kills.append(
            {
                "x": _num(row.get("X")),
                "y": _num(row.get("Y")),
                "z": _num(row.get("Z")),
                "round": int(row["round_no"]),
                "weapon": _text(row.get("weapon")),
            }
        )

    killers: dict[str, dict] = {}
    for _, row in died.iterrows():
        ksid = _norm_id(row.get("attacker_steamid"))
        if not ksid or ksid == sid:
            continue
        entry = killers.setdefault(
            ksid, {"name": name_of.get(ksid, "неизвестный"), "steamid": ksid, "count": 0, "weapons": {}}
        )
        entry["count"] += 1
        weapon = _text(row.get("weapon")) or "неизвестно"
        entry["weapons"][weapon] = entry["weapons"].get(weapon, 0) + 1

    top_killers = sorted(killers.values(), key=lambda k: -k["count"])[:5]

    # Смерти команды: те раунды, где мы знаем сторону игрока.
    team_side_by_round = {rn: _side_for(sid, rn, round_side) for rn in round_side}
    teammates = {
        p["steamid"]
        for p in players
        if p["steamid"] != sid and _side_for(p["steamid"], round_rows[0]["number"], round_side) == _side_for(sid, round_rows[0]["number"], round_side)
    }
    team_deaths = []
    for _, row in deaths.iterrows():
        if row["user_steamid"] in teammates and row["round_no"] in team_side_by_round:
            team_deaths.append(
                {
                    "x": _num(row.get("user_X")),
                    "y": _num(row.get("user_Y")),
                    "z": _num(row.get("user_Z")),
                    "round": int(row["round_no"]),
                }
            )

    return {
        "steamid": sid,
        "name": player["name"],
        "kills": kills,
        "deaths": deaths_n,
        "assists": assists,
        "kd": round(kills / deaths_n, 2) if deaths_n else float(kills),
        "adr": round(adr, 1),
        "hs_pct": round(100 * headshots / kills, 1) if kills else 0.0,
        "rating": round(rating, 2),
        "kast": round(kast, 1),
        "opening_deaths": first_death_rounds,
        "lost_after_opening": lost_after_first,
        "rounds": my_rounds,
        "heat_deaths": my_deaths,
        "heat_kills": my_kills,
        "heat_team_deaths": team_deaths,
        "top_killers": top_killers,
    }


def _rating(kast: float, kpr: float, dpr: float, impact: float, adr: float) -> float:
    """HLTV 2.0 без точного impact: коэффициент ADR — на единицу, а не на 100."""
    return (
        0.0073 * kast
        + 0.3591 * kpr
        - 0.5329 * dpr
        + 0.2372 * impact
        + 0.0032 * adr
        + 0.1587
    )


def _side_for(sid: str, round_no: int, round_side: dict[int, dict[str, str]]) -> str | None:
    side = round_side.get(round_no, {}).get(sid)
    if side:
        return side
    known = [rn for rn in sorted(round_side) if sid in round_side[rn]]
    if not known:
        return None
    nearest = min(known, key=lambda rn: abs(rn - round_no))
    return round_side[nearest][sid]


def _kast(deaths: pd.DataFrame, sid: str, round_rows: list[dict]) -> float:
    """Доля раундов, где игрок убил, помог или выжил. Приближение KAST."""
    if not round_rows:
        return 0.0
    good = 0
    for rnd in round_rows:
        rn = rnd["number"]
        in_round = deaths[deaths["round_no"] == rn]
        contributed = (
            (in_round["attacker_steamid"] == sid).any()
            or (in_round["assister_steamid"] == sid).any()
            or not (in_round["user_steamid"] == sid).any()
        )
        if contributed:
            good += 1
    return 100.0 * good / len(round_rows)
