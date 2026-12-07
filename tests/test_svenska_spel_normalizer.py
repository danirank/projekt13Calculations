from app.services.svenska_spel_normalizer import _margin_free_kvot, _margin_free_pct


def test_margin_free_pct_removes_bookmaker_margin():
    # Raw 100/odds gives 48/29/28 (sum 105); without margin it sums to ~100.
    assert _margin_free_pct([2.10, 3.40, 3.60]) == [45, 28, 27]


def test_margin_free_pct_sums_to_about_100():
    for odds in ([1.25, 6.0, 11.0], [2.5, 3.2, 2.9], [1.05, 15.0, 31.0]):
        assert abs(sum(_margin_free_pct(odds)) - 100) <= 1


def test_margin_free_pct_keeps_raw_values_when_odds_missing():
    assert _margin_free_pct([2.0, 0, 3.0]) == [50, 0, 33]
    assert _margin_free_pct([0, 0, 0]) == [0, 0, 0]


def test_margin_free_kvot_uses_fair_odds():
    # Raw kvot would be (100/50)/2.10 = 0.95; fair odds 2.10 * 1.048 = 2.20 gives 0.91.
    assert _margin_free_kvot([2.10, 3.40, 3.60], [50, 25, 25]) == [0.91, 1.12, 1.06]


def test_margin_free_kvot_is_one_when_folk_matches_fair_market():
    odds = [2.10, 3.40, 3.60]
    fair_pct = [100 * (1 / o) / sum(1 / v for v in odds) for o in odds]
    assert _margin_free_kvot(odds, fair_pct) == [1.0, 1.0, 1.0]


def test_margin_free_kvot_handles_missing_values():
    assert _margin_free_kvot([2.0, 0, 3.0], [50, 20, 30]) == [1.0, 0, 1.11]
    assert _margin_free_kvot([2.10, 3.40, 3.60], [50, 0, 50]) == [0.91, 0, 0.53]
