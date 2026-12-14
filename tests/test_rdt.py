import numpy as np
import pytest

from kit.rdt import afr, fit_weibull, mtbf_lower_bound, simulate_rdt

def test_same_seed_same_result():
    a_hours, a_failed = simulate_rdt(seed=7)
    b_hours, b_failed = simulate_rdt(seed=7)
    assert np.array_equal(a_hours, b_hours)
    assert np.array_equal(a_failed, b_failed)

def test_scenario_a_bound():
    hours, failed = simulate_rdt()
    assert failed.sum() == 0
    assert mtbf_lower_bound(hours, failed, 0.6) == pytest.approx(2.18e6, rel=0.01)

def test_afr_of_2_5_million_hours():
    assert afr(2.5e6) == pytest.approx(0.0035, abs=0.0001)

def test_cencored_fit_finds_infant_mortality():
    hours, failed = simulate_rdt(beta=0.7, eta=2e5)
    beta, _eta = fit_weibull(hours, failed)
    assert 0.6 < beta < 0.9