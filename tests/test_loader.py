"""Loader tests: CSV rows arrive unchanged and completely in stg, a second run
does not change the counts, and errors are reported clearly.

Note: the DB tests reload the local stg tables (truncate and load) with
freshly generated data of the same seed.
"""

import csv
import json
import shutil

import pytest

from loader.load import TABLES, LoadError, load_all


@pytest.fixture(scope="module")
def csv_dir(generated_dir):
    return generated_dir


def csv_rows(path) -> int:
    with path.open(newline="", encoding="utf-8") as f:
        return sum(1 for _ in csv.reader(f)) - 1  # without header


def stg_counts(conn) -> dict[str, int]:
    cur = conn.cursor()
    return {t: cur.execute(f"SELECT COUNT(*) FROM stg.[{t}]").fetchone()[0] for t in TABLES}


@pytest.fixture(scope="module")
def loaded(db_connection, csv_dir):
    first = load_all(csv_dir)
    after_first = stg_counts(db_connection)
    second = load_all(csv_dir)
    after_second = stg_counts(db_connection)
    return {"first": first, "after_first": after_first, "second": second, "after_second": after_second}


def test_row_counts_match_csv(loaded, csv_dir):
    expected = {t: csv_rows(csv_dir / f"{t}.csv") for t in TABLES}
    assert loaded["after_first"] == expected
    assert {r.table: r.rows for r in loaded["first"]} == {f"stg.{t}": n for t, n in expected.items()}


def test_second_run_does_not_change_counts(loaded):
    assert loaded["after_second"] == loaded["after_first"]


def test_duplicates_and_outlier_arrive_unchanged(loaded, db_connection, csv_dir):
    errors = {e["check"]: e for e in json.loads((csv_dir / "injected_errors.json").read_text())["errors"]}
    cur = db_connection.cursor()
    dup_ids = errors["duplicates"]["order_ids"]
    rows = cur.execute(
        f"SELECT order_id, COUNT(*) AS n FROM stg.marketplace_orders WHERE order_id IN ({','.join('?' * len(dup_ids))}) "
        "GROUP BY order_id", *dup_ids).fetchall()
    assert {r.order_id: r.n for r in rows} == {order_id: 2 for order_id in dup_ids}

    outlier = cur.execute("SELECT item_price_gross FROM stg.marketplace_orders WHERE order_id = ?",
                          errors["price_outlier"]["order_id"]).fetchone()
    assert outlier.item_price_gross == "1999.00"  # text exactly as in the file


def test_values_are_passed_through_as_text(loaded, db_connection, csv_dir):
    with (csv_dir / "marketplace_orders.csv").open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        first_otto = next(row for row in reader if row["marketplace"] == "OTTO")
    row = db_connection.cursor().execute(
        "SELECT TOP 1 order_date, quantity, item_price_gross FROM stg.marketplace_orders WHERE order_id = ?",
        first_otto["order_id"]).fetchone()
    assert (row.order_date, row.quantity, row.item_price_gross) == (
        first_otto["order_date"], first_otto["quantity"], first_otto["item_price_gross"])


def test_load_metadata_is_set(loaded, db_connection):
    cur = db_connection.cursor()
    for table in TABLES:
        row = cur.execute(f"SELECT COUNT(*) AS n, COUNT(DISTINCT source_file) AS files, MIN(source_file) AS name, "
                          f"SUM(CASE WHEN loaded_at IS NULL THEN 1 ELSE 0 END) AS no_time FROM stg.[{table}]").fetchone()
        assert row.files == 1 and row.name == f"{table}.csv" and row.no_time == 0, table


def test_broken_file_reports_line_and_keeps_table(loaded, db_connection, csv_dir, tmp_path):
    broken = tmp_path / "broken"
    shutil.copytree(csv_dir, broken)
    with (broken / "products.csv").open("a", encoding="utf-8") as f:
        f.write("XX-1,Kaputt,Gruppe\n")
    before = stg_counts(db_connection)["products"]
    with pytest.raises(LoadError, match=r"products\.csv, Zeile 22: 3 statt 9 Felder"):
        load_all(broken)
    assert stg_counts(db_connection)["products"] == before  # nothing truncated


def test_missing_column_in_header_is_an_error(loaded, db_connection, csv_dir, tmp_path):
    broken = tmp_path / "missing_column"
    shutil.copytree(csv_dir, broken)
    path = broken / "products.csv"
    lines = path.read_text(encoding="utf-8").splitlines()
    path.write_text("\n".join(",".join(line.split(",")[:-1]) for line in lines) + "\n", encoding="utf-8")
    with pytest.raises(LoadError, match=r"products\.csv, Zeile 1: .*fehlen: \['parcel_class'\]"):
        load_all(broken)


def test_missing_csv_asks_to_run_generator(tmp_path):
    with pytest.raises(LoadError, match="erst den Generator ausführen"):
        load_all(tmp_path)
