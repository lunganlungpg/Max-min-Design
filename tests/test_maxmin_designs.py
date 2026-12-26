"""The Python module against SciPy, against the paper and against a plain search."""

import subprocess
import sys
from pathlib import Path

import pytest
from scipy import stats

import maxmin_designs as mm

SEEDS = [0.413, 0.510, 0.617, 0.561, 0.604]  # emergence, Singh & Davidov (2026), Table 2


@pytest.mark.parametrize("df", [1, 2, 4, 19, 99])
@pytest.mark.parametrize("alpha", [0.10, 0.05, 0.001])
def test_chi_square_functions_agree_with_scipy(df, alpha):
    limit = stats.chi2.ppf(1 - alpha, df)
    assert mm.chi2_inv(1 - alpha, df) == pytest.approx(limit, abs=1e-6)
    for phi in (0.5, 5, 59, 61, 400, 3000):
        assert mm.calc_power(phi, df, alpha) == pytest.approx(
            stats.ncx2.sf(limit, df, phi), abs=1e-7)


def test_non_centrality_does_not_depend_on_the_reference_group():
    n, theta = [92, 100, 94, 98, 96], SEEDS
    turned = mm.calc_ncp(n[2:] + n[:2], theta[2:] + theta[:2])
    assert mm.calc_ncp(n, theta) == pytest.approx(turned)


def test_values_of_the_paper():
    assert mm.calc_power(mm.calc_ncp([92, 100, 94, 98, 96], SEEDS), 4) == pytest.approx(0.747, abs=1e-3)
    assert mm.find_sample_size([3 / 8, 1 / 8, 2 / 8, 1 / 8, 1 / 8], SEEDS) == 479


def test_rounding_keeps_the_total_and_stays_within_one_unit():
    xi = [0.31, 0.27, 0.22, 0.2]
    for total in range(4, 200):
        n = mm.round_largest_remainder(total, xi)
        assert sum(n) == total
        assert all(abs(a - total * x) < 1 for a, x in zip(n, xi))


@pytest.mark.parametrize("theta", [SEEDS, [0.3, 0.7, 0.7, 0.7, 0.7], [0.05, 0.1, 0.05, 0.05, 0.2]])
@pytest.mark.parametrize("xi", [[0.2] * 5, [0.5] + [0.125] * 4, [0.02, 0.08, 0.3, 0.3, 0.3]])
@pytest.mark.parametrize("power", [0.5, 0.9])
def test_quick_search_finds_the_same_size_as_trying_every_size(theta, xi, power):
    slow = next(n for n in range(5, 5000)
                if mm.calc_power(mm.calc_ncp(mm.round_largest_remainder(n, xi), theta), 4) >= power)
    assert mm.find_sample_size(xi, theta, power) == slow


def test_small_differences_need_many_units():
    """Above 2000 units the search used to give up, and the command line stopped."""
    xi = [0.5] + [0.125] * 4
    n = mm.find_sample_size(xi, [0.49] + [0.51] * 4)
    assert n > 20000
    at = lambda size: mm.calc_power(mm.calc_ncp(mm.round_largest_remainder(size, xi), [0.49] + [0.51] * 4), 4)
    assert at(n) >= 0.9 > at(n - 1)
    assert mm.find_sample_size([0.2] * 5, [0.4] * 5) is None


def run(*args):
    return subprocess.run([sys.executable, Path(mm.__file__), *args], capture_output=True,
                          text=True, encoding="utf-8")


@pytest.mark.parametrize("graph", ["tree", "path", "complete"])
@pytest.mark.parametrize("delta", ["0.02", "0.1", "0.9"])
def test_command_line(graph, delta):
    out = run("--graph", graph, "--k", "5", "--delta", delta)
    assert out.returncode == 0, out.stderr
    assert "Sample Size Reduction" in out.stdout


@pytest.mark.parametrize("args", [["--k", "1"], ["--delta", "1"], ["--delta", "0"], ["--n", "3"]])
def test_command_line_explains_wrong_input(args):
    out = run("--graph", "tree", *args)
    assert out.returncode == 2
    assert "must" in out.stderr and "Traceback" not in out.stderr


def test_wrong_input_is_refused():
    with pytest.raises(ValueError, match="between 0 and 1"):
        mm.calc_ncp([10, 10], [0.0, 0.5])
    with pytest.raises(ValueError, match="same length"):
        mm.calc_ncp([10, 10], [0.2, 0.5, 0.5])
    with pytest.raises(ValueError, match="add up to 1"):
        mm.find_sample_size([0.5, 0.4], [0.2, 0.5])
