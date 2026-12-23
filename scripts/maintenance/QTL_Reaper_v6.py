#!/usr/bin/env python3
"""Recompute QTLReaper LRS/additive values with rust-qtlreaper.

This script keeps the database access in Python and delegates the regression
computation to the ``qtlreaper`` binary from rust-qtlreaper.
"""
# pylint: disable=invalid-name

import argparse
import contextlib
import csv
import math
import os
import subprocess
import tempfile
from pathlib import Path

import MySQLdb


MIN_STRAINS = 8
INFINITE_LRS = 10000.0
MISSING_TRAIT_VALUE = "NaN"


def read_db_config(path):
    """Read the database connection details from ``path``."""
    with open(path, "r", encoding="utf-8") as infile:
        lines = tuple(line.strip() for line in infile.readlines())
        return {
            "user": lines[0],
            "passwd": lines[1],
            "host": lines[2],
            "port": int(lines[3] or "3306"),
            "db": lines[4],
        }


@contextlib.contextmanager
def dbconnection(db, user, passwd, host, port):
    """Connect to the database in a context manager."""
    conn = MySQLdb.Connect(
        db=db, user=user, passwd=passwd, host=host, port=port)
    try:
        yield conn
    except Exception:
        try:
            conn.rollback()
        except MySQLdb.Error:
            # Do not mask the original failure with a rollback failure on an
            # already-closed connection.
            pass
        raise
    else:
        conn.commit()
    finally:
        try:
            conn.close()
        except MySQLdb.Error:
            pass


def read_genotype_strains(genotype_path):
    """Return the strain names from a genotype file's header row."""
    with open(genotype_path, "r", encoding="utf-8", newline="") as infile:
        for line in infile:
            line = line.rstrip("\r\n")
            if line.startswith("Chr\tLocus\tcM"):
                fields = line.split("\t")
                if len(fields) > 3 and fields[3] == "Mb":
                    return tuple(fields[4:])
                return tuple(fields[3:])
    raise ValueError(f"Could not find a genotype header in {genotype_path}")


def format_trait_value(value):
    """Format a database value for the rust-qtlreaper traits file."""
    if value is None:
        return MISSING_TRAIT_VALUE
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return MISSING_TRAIT_VALUE
    return MISSING_TRAIT_VALUE if math.isnan(numeric) else str(numeric)


def group_probe_values(rows, genotype_strains):
    """Group ``(ProbeSetId, strain, value)`` rows by ProbeSetId.

    ``rows`` must be ordered by ProbeSetId. Only strains present in the
    genotype file are retained.
    """
    _strains = set(genotype_strains)
    current_id = None
    values = {}
    for probe_id, strain, value in rows:
        if probe_id != current_id:
            if current_id is not None:
                yield current_id, values
            current_id = probe_id
            values = {}
        if strain in _strains:
            values[strain] = value
    if current_id is not None:
        yield current_id, values


def write_traits_file(# pylint: disable=[too-many-arguments,too-many-positional-arguments]
        probe_values, genotype_strains, path, min_strains=MIN_STRAINS,
        progress=None, progress_every=1000):
    """Write a rust-qtlreaper traits file; return the number of traits."""
    written = 0
    seen = 0
    with open(path, "w", encoding="utf-8", newline="") as outfile:
        writer = csv.writer(outfile, delimiter="\t", lineterminator="\n")
        writer.writerow(("Trait", *genotype_strains))
        for probe_id, values in probe_values:
            seen += 1
            if progress is not None and seen % progress_every == 0:
                progress(seen)
            if len(values) < min_strains:
                continue
            writer.writerow((
                probe_id,
                *(format_trait_value(values.get(strain))
                  for strain in genotype_strains)))
            written += 1
    return written


def run_qtlreaper(
        qtlreaper, genotype_path, traits_path, output_path,
        permu_output_path=None):
    """Run rust-qtlreaper on one genotype/traits pair."""
    command = [
        qtlreaper,
        "--geno", str(genotype_path),
        "--traits", str(traits_path),
        "-n", "0",
        "-o", str(output_path),
    ]
    if permu_output_path is not None:
        command.extend(
            ["--permu_output", str(permu_output_path)])
    subprocess.run(command, check=True, capture_output=True, text=True)


def parse_highest_lrs(output_path):
    """Return the highest-LRS row for each trait from rust-qtlreaper CSV."""
    best = {}
    with open(output_path, "r", encoding="utf-8", newline="") as infile:
        reader = csv.reader(infile, delimiter="\t")
        try:
            header = next(reader)
        except StopIteration:
            return best
        indices = {name: index for index, name in enumerate(header)}
        for row in reader:
            if not row:
                continue
            trait = row[indices["ID"]]
            lrs = float(row[indices["LRS"]])
            locus = row[indices["Locus"]]
            additive = float(row[indices["Additive"]])
            if trait not in best or lrs > best[trait][0]:
                best[trait] = (lrs, locus, additive)
    return best


def build_updates(freeze_id, best):
    """Build ProbeSetXRef update tuples from parsed QTL results."""
    updates = []
    for trait, (lrs, locus, additive) in best.items():
        if math.isnan(lrs):
            continue
        if math.isinf(lrs):
            lrs = INFINITE_LRS
        updates.append((locus, lrs, additive, int(trait), freeze_id))
    return updates


def _fetch_freeze_ids(cursor):
    """Return the freeze ids to process."""
    cursor.execute(
        "select distinct(ProbeSetFreezeId) from ProbeSetXRef "
        "where pValue is NULL order by ProbeSetFreezeId desc")
    return [row[0] for row in cursor.fetchall()]


def _fetch_freeze_inbred_sets(cursor, freeze_ids):
    """Return a mapping of freeze id to InbredSet id."""
    placeholders = ", ".join(["%s"] * len(freeze_ids))
    cursor.execute(
        "select psf.Id, pf.InbredSetId "
        "from ProbeSetFreeze psf "
        "join ProbeFreeze pf on pf.Id = psf.ProbeFreezeId "
        f"where psf.Id in ({placeholders})",
        tuple(freeze_ids))
    return {int(freeze_id): int(inbred_id)
            for freeze_id, inbred_id in cursor.fetchall()}


def _fetch_inbred_sets(cursor, genotype_dir):
    """Return a mapping of InbredSet id to genotype file path."""
    cursor.execute("select Id, Name from InbredSet")
    return {
        int(inbred_id): Path(genotype_dir) / f"{name}.geno"
        for inbred_id, name in cursor.fetchall()
    }


def _fetch_probe_values(cursor, freeze_id):
    """Yield ``(ProbeSetId, strain, value)`` rows for a freeze."""
    cursor.execute(
        "select psx.ProbeSetId, s.Name, d.value "
        "from ProbeSetXRef psx "
        "join ProbeSetData d on d.Id = psx.DataId "
        "join Strain s on s.Id = d.StrainId "
        "where psx.ProbeSetFreezeId = %s "
        "order by psx.ProbeSetId, s.Name",
        (freeze_id,))
    yield from cursor


def _update_probe_xrefs(cursor, updates, batch_size):
    """Update ProbeSetXRef rows in batches."""
    for start in range(0, len(updates), batch_size):
        cursor.executemany(
            "update ProbeSetXRef "
            "set Locus=%s, LRS=%s, additive=%s "
            "where ProbeSetId=%s and ProbeSetFreezeId=%s",
            updates[start:start + batch_size])


@contextlib.contextmanager
def _work_directory(base_dir, freeze_id):
    """Yield a per-freeze work directory.

    Without ``base_dir`` this is a normal TemporaryDirectory that is removed on
    exit. When the caller supplies a directory, the per-freeze subdirectory is
    left behind for inspection.
    """
    prefix = f"qtlreaper-{freeze_id}-"
    if base_dir is None:
        with tempfile.TemporaryDirectory(prefix=prefix) as tmpdir:
            yield Path(tmpdir)
        return
    base = Path(base_dir)
    base.mkdir(parents=True, exist_ok=True)
    yield Path(tempfile.mkdtemp(prefix=prefix, dir=str(base)))


def run_qtl_reaper(# pylint: disable=[too-many-arguments,too-many-locals]
        db_config, genotype_dir, freeze_ids, *,
        qtlreaper, min_strains=MIN_STRAINS, batch_size=1000,
        temp_dir=None):
    """Recompute and persist QTL results for the requested freezes."""
    print("Fetching InbredSet and freeze metadata...", flush=True)
    with dbconnection(**db_config) as conn:
        with conn.cursor() as cursor:
            inbred_sets = _fetch_inbred_sets(cursor, genotype_dir)
            freeze_ids = ([int(freeze_id) for freeze_id in freeze_ids]
                          if freeze_ids else _fetch_freeze_ids(cursor))
            freeze_ids = [freeze_id for freeze_id in freeze_ids
                          if freeze_id != 215]
            if not freeze_ids:
                print("No freezes to process.", flush=True)
                return
            print(f"Processing {len(freeze_ids)} freeze(s).", flush=True)
            freeze_inbred_sets = _fetch_freeze_inbred_sets(cursor, freeze_ids)

    strain_cache = {}
    for freeze_id in freeze_ids:
        print(f"Freeze {freeze_id}: fetching probe data...", flush=True)
        inbred_id = freeze_inbred_sets.get(freeze_id)
        if inbred_id is None:
            print(f"Skipping freeze {freeze_id}: no InbredSet found")
            continue
        if inbred_id == 3:
            inbred_id = 1
        genotype_path = inbred_sets.get(inbred_id)
        if genotype_path is None or not genotype_path.is_file():
            print(f"Skipping freeze {freeze_id}: no genotype file for "
                  f"InbredSet {inbred_id}")
            continue
        genotype_strains = strain_cache.get(genotype_path)
        if genotype_strains is None:
            genotype_strains = read_genotype_strains(genotype_path)
            strain_cache[genotype_path] = genotype_strains

        with _work_directory(temp_dir, freeze_id) as tmpdir:
            if temp_dir is not None:
                print(f"Freeze {freeze_id}: temporary files in {tmpdir}",
                      flush=True)
            # The fetch connection is closed before the long qtlreaper run so
            # MySQL can never time it out while we are not using it.
            with dbconnection(**db_config) as conn:
                data_cursor = conn.cursor(MySQLdb.cursors.SSCursor)
                try:
                    count = write_traits_file(
                        group_probe_values(
                            _fetch_probe_values(data_cursor, freeze_id),
                            genotype_strains),
                        genotype_strains,
                        Path(tmpdir) / "traits.tsv",
                        min_strains=min_strains,
                        progress=lambda seen, _freeze_id=freeze_id: print(
                            f"Freeze {_freeze_id}: read {seen} probe rows...",
                            flush=True))
                finally:
                    data_cursor.close()

            if count == 0:
                print(f"Skipping freeze {freeze_id}: no usable traits",
                      flush=True)
                continue

            print(f"Freeze {freeze_id}: wrote {count} usable traits; "
                  f"running {qtlreaper}...", flush=True)
            output_path = Path(tmpdir) / "output.tsv"
            run_qtlreaper(
                qtlreaper,
                genotype_path,
                Path(tmpdir) / "traits.tsv",
                output_path,
                permu_output_path=Path(tmpdir) / "permutations.txt")
            print(f"Freeze {freeze_id}: qtlreaper finished; parsing...",
                  flush=True)
            best = parse_highest_lrs(output_path)
            updates = build_updates(freeze_id, best)
            if updates:
                # A fresh write connection is opened after qtlreaper; the
                # read connection has already been closed.
                with dbconnection(**db_config) as conn:
                    with conn.cursor() as update_cursor:
                        _update_probe_xrefs(
                            update_cursor, updates, batch_size)
            print(f"Freeze {freeze_id}: updated {len(updates)} probes",
                  flush=True)


def main():
    """Run the QTLReaper recomputation."""
    parser = argparse.ArgumentParser(
        prog="QTLReaper",
        description="Recompute QTLReaper LRS/additive values with "
                    "rust-qtlreaper.")
    parser.add_argument(
        "db_config_file",
        type=str,
        help="File with database connection configuration")
    parser.add_argument(
        "genotype_dir",
        type=str,
        help="Directory with the genotype CSV files.")
    parser.add_argument(
        "ProbeSetFreezeIds",
        nargs="*",
        help="The ProbeSetFreezeIds to act on.")
    parser.add_argument(
        "--qtlreaper",
        default=os.environ.get("REAPER_COMMAND", "qtlreaper"),
        help="Path to the rust-qtlreaper executable.")
    parser.add_argument(
        "--min-strains", type=int, default=MIN_STRAINS,
        help="Minimum number of usable strains per trait.")
    parser.add_argument(
        "--batch-size", type=int, default=1000,
        help="Batch size for ProbeSetXRef updates.")
    parser.add_argument(
        "--temp-dir", default=None,
        help="Directory to keep intermediate files in. The directory is "
             "created if missing and its per-freeze subdirectories are left "
             "for the user to clean up.")
    args = parser.parse_args()

    run_qtl_reaper(
        read_db_config(args.db_config_file),
        args.genotype_dir,
        args.ProbeSetFreezeIds,
        qtlreaper=args.qtlreaper,
        min_strains=args.min_strains,
        batch_size=args.batch_size,
        temp_dir=args.temp_dir)


if __name__ == "__main__":
    main()
