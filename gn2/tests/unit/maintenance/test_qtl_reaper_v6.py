"""Tests for the QTLReaper maintenance script."""

import importlib.util
from decimal import Decimal
from pathlib import Path

import pytest

# pylint: disable=protected-access


SCRIPT = Path(__file__).parents[4] / "scripts/maintenance/QTL_Reaper_v6.py"
SPEC = importlib.util.spec_from_file_location("qtl_reaper_v6", SCRIPT)
qtl_reaper = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(qtl_reaper)


def test_read_genotype_strains_without_mb(tmp_path):
    """Read the strain names from a genotype header without Mb."""
    genotype = tmp_path / "test.geno"
    genotype.write_text(
        "# metadata\n"
        "@type:riset\n"
        "Chr\tLocus\tcM\tS1\tS2\n"
        "1\tm1\t0.0\tA\tT\n",
        encoding="utf-8")
    assert qtl_reaper.read_genotype_strains(genotype) == ("S1", "S2")


def test_read_genotype_strains_with_mb(tmp_path):
    """Read the strain names from a genotype header with Mb."""
    genotype = tmp_path / "test.geno"
    genotype.write_text(
        "Chr\tLocus\tcM\tMb\tS1\tS2\n"
        "1\tm1\t0.0\t1.0\tA\tT\n",
        encoding="utf-8")
    assert qtl_reaper.read_genotype_strains(genotype) == ("S1", "S2")


def test_group_probe_values_groups_and_filters_strains():
    """Group probe values by ProbeSetId and drop strains absent from the file."""
    rows = (
        (1, "S1", 1.0),
        (1, "S2", 2.0),
        (1, "other", 9.0),
        (2, "S1", 3.0),
    )
    assert list(qtl_reaper.group_probe_values(rows, ("S1", "S2"))) == [
        (1, {"S1": 1.0, "S2": 2.0}),
        (2, {"S1": 3.0}),
    ]


def test_write_traits_file_uses_na_for_missing_values(tmp_path):
    """Write the traits header and use NaN for missing values."""
    traits = tmp_path / "traits.tsv"
    written = qtl_reaper.write_traits_file(
        ((10, {"S1": 1.5, "S2": None}),
         (11, {"S1": 2.0})),
        ("S1", "S2"),
        traits,
        min_strains=2)
    assert written == 1
    assert traits.read_text(encoding="utf-8").splitlines() == [
        "Trait\tS1\tS2",
        "10\t1.5\tNaN",
    ]


def test_parse_highest_lrs_picks_the_maximum_per_trait(tmp_path):
    """Parse the CSV output and keep the highest-LRS row per trait."""
    output = tmp_path / "output.tsv"
    output.write_text(
        "ID\tLocus\tChr\tcM\tMb\tLRS\tAdditive\tpValue\n"
        "T1\tm1\t1\t0.0\t1.0\t5.0\t0.5\t0.10\n"
        "T1\tm2\t1\t2.0\t3.0\t9.0\t0.7\t0.01\n"
        "T2\tm3\t2\t1.0\t4.0\t3.0\t0.2\t0.50\n",
        encoding="utf-8")
    assert qtl_reaper.parse_highest_lrs(output) == {
        "T1": (9.0, "m2", 0.7),
        "T2": (3.0, "m3", 0.2),
    }


def test_build_updates_clamps_infinite_lrs():
    """Clamp infinite LRS values and build ProbeSetXRef update tuples."""
    assert qtl_reaper.build_updates(
        7, {"1": (float("inf"), "m1", 0.5)}) == [
            ("m1", 10000.0, 0.5, 1, 7)]


def test_run_qtlreaper_builds_the_expected_command():
    """Invoke rust-qtlreaper with no permutations and explicit outputs."""
    with pytest.MonkeyPatch.context() as monkeypatch:
        calls = []

        def fake_run(command, **kwargs):
            calls.append((command, kwargs))

        monkeypatch.setattr(qtl_reaper.subprocess, "run", fake_run)
        qtl_reaper.run_qtlreaper(
            "qtlreaper", "geno.geno", "traits.tsv", "output.tsv",
            permu_output_path="permu.txt")

    command, kwargs = calls[0]
    assert command == [
        "qtlreaper",
        "--geno", "geno.geno",
        "--traits", "traits.tsv",
        "-n", "0",
        "-o", "output.tsv",
        "--permu_output", "permu.txt",
    ]
    assert kwargs["check"] is True


def test_write_traits_file_reports_progress(tmp_path):
    """Report progress while reading probe rows."""
    calls = []
    qtl_reaper.write_traits_file(
        ((index, {"S1": 1.0}) for index in range(3)),
        ("S1",),
        tmp_path / "traits.tsv",
        min_strains=1,
        progress=calls.append,
        progress_every=2)
    assert calls == [2]


def test_dbconnection_does_not_mask_rollback_errors(monkeypatch):
    """A failed rollback must not hide the original exception."""
    class BrokenConnection:
        """Connection whose rollback also fails, as after a 2006 error."""

        def rollback(self):
            """Simulate a rollback on a closed connection."""
            raise qtl_reaper.MySQLdb.OperationalError(2006, "server gone")

        def commit(self):
            """No-op commit."""

        def close(self):
            """Simulate closing an already-closed connection."""
            raise qtl_reaper.MySQLdb.OperationalError(2006, "server gone")

    monkeypatch.setattr(
        qtl_reaper.MySQLdb, "Connect",
        lambda **kwargs: BrokenConnection())
    with pytest.raises(ValueError, match="original failure"):
        with qtl_reaper.dbconnection(
                db="db", user="user", passwd="pass",
                host="host", port=3306):
            raise ValueError("original failure")


def test_format_trait_value_normalises_numeric_types():
    """Write valid numeric text even when MySQLdb returns non-str values."""
    assert qtl_reaper.format_trait_value(None) == "NaN"
    assert qtl_reaper.format_trait_value(b"1.5") == "1.5"
    assert qtl_reaper.format_trait_value(Decimal("2.5")) == "2.5"
    assert qtl_reaper.format_trait_value("not-a-number") == "NaN"
    assert qtl_reaper.format_trait_value(float("nan")) == "NaN"


def test_work_directory_keeps_a_user_supplied_directory(tmp_path):
    """Keep and expose the work directory when the caller supplies one."""
    with qtl_reaper._work_directory(tmp_path, 7) as directory:
        (directory / "traits.tsv").write_text("Trait\n", encoding="utf-8")
        assert directory.parent == tmp_path
    assert directory.exists()
    assert (directory / "traits.tsv").read_text(encoding="utf-8") == "Trait\n"


def test_work_directory_cleans_the_default_directory():
    """Remove the default temporary directory on exit."""
    with qtl_reaper._work_directory(None, 7) as directory:
        path = directory
        assert directory.exists()
    assert not path.exists()
