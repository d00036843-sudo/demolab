"""Проверки разбора. Тест на демке пропускается, если файла нет."""

import os
from pathlib import Path

import pytest

from app.parser import _rating, analyze

DEMO = os.environ.get(
    "DEMOLAB_DEMO",
    r"C:\Users\Dima\demolab\spike_out\1-7d60ecc6-5362-45ae-bfb6-16a38d6dd6ab-1-1.dem",
)


def test_rating_matches_hltv_shape():
    # 14/21, ADR 85, KAST 58: игрок ниже среднего
    weak = _rating(kast=58.3, kpr=14 / 24, dpr=21 / 24, impact=0.93, adr=85.2)
    # 26/17, ADR 133, KAST 79: игрок, который тащит
    strong = _rating(kast=79.2, kpr=26 / 24, dpr=17 / 24, impact=2.0, adr=133.0)
    assert 0.7 < weak < 0.95
    assert 1.5 < strong < 1.8
    assert strong > weak


def test_rating_is_one_for_average_player():
    # Средний игрок: 0.65 убийств и смертей за раунд, ADR 75, KAST 70
    value = _rating(kast=70, kpr=0.65, dpr=0.65, impact=1.0, adr=75)
    assert 0.95 < value < 1.1


@pytest.mark.skipif(not Path(DEMO).exists(), reason="нет демки для проверки")
def test_analyze_real_demo():
    report = analyze(DEMO)
    assert report["map"] == "de_mirage"
    assert report["rounds_total"] > 10
    assert len(report["players"]) == 10
    assert set(report["reports"]) == {p["steamid"] for p in report["players"]}

    for player in report["reports"].values():
        assert len(player["rounds"]) == report["rounds_total"]
        assert 0 <= player["hs_pct"] <= 100
        assert 0 <= player["kast"] <= 100
        for point in player["heat_deaths"]:
            assert point["x"] is not None


@pytest.mark.skipif(not Path(DEMO).exists(), reason="нет демки для проверки")
def test_score_is_match_score_not_side_score():
    report = analyze(DEMO)
    score = report["score"]
    # Команды меняются сторонами в перерыве, поэтому счёт — по командам,
    # а не по числу раундов, выигранных стороной CT.
    assert score["team1"] + score["team2"] == report["rounds_total"]
    assert max(score["team1"], score["team2"]) == 13
    assert [r["number"] for r in report["rounds"]] == list(
        range(1, report["rounds_total"] + 1)
    )


@pytest.mark.skipif(not Path(DEMO).exists(), reason="нет демки для проверки")
def test_knife_round_is_not_counted():
    report = analyze(DEMO)
    for player in report["reports"].values():
        assert len(player["rounds"]) == report["rounds_total"]
        for point in player["heat_deaths"]:
            assert 1 <= point["round"] <= report["rounds_total"]


@pytest.mark.skipif(not Path(DEMO).exists(), reason="нет демки для проверки")
def test_analysis_explains_every_round():
    report = analyze(DEMO)
    for player in report["reports"].values():
        assert player["findings"], "у игрока должен быть разбор"
        for finding in player["findings"]:
            assert finding["title"] and finding["detail"] and finding["advice"]
            assert finding["kind"] in {"bad", "good"}
        assert len(player["rounds"]) == report["rounds_total"]
        for rnd in player["rounds"]:
            assert rnd["note"]
            assert rnd["kind"] in {"bad", "ok", "good"}
            assert 0 <= rnd["traded"] if "traded" in rnd else True
        assert 0 <= player["traded_deaths"] <= player["deaths"]


@pytest.mark.skipif(not Path(DEMO).exists(), reason="нет демки для проверки")
def test_coordinates_land_on_radar():
    report = analyze(DEMO)
    info = {"pos_x": -3230, "pos_y": 1713, "scale": 5.0}
    for player in report["reports"].values():
        for point in player["heat_deaths"]:
            px = (point["x"] - info["pos_x"]) / info["scale"]
            py = (info["pos_y"] - point["y"]) / info["scale"]
            assert -64 <= px <= 1088, (px, py)
            assert -64 <= py <= 1088, (px, py)
