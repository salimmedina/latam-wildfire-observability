from datetime import date

import pytest

from src.utils.common import date_chunks, ddl_statements


def test_ddl_statements_are_complete_and_use_the_catalog():
    statements = ddl_statements("mi_catalogo")
    assert all(s.startswith("CREATE ") and s.count("'") % 2 == 0 for s in statements)
    assert all("mi_catalogo" in s and "${" not in s for s in statements)
    assert sum(s.startswith("CREATE TABLE") for s in statements) == 13


def test_date_chunks_cover_the_range_without_overlap():
    assert date_chunks(date(2025, 1, 1), date(2025, 1, 7), 5) == [
        (date(2025, 1, 1), date(2025, 1, 5)),
        (date(2025, 1, 6), date(2025, 1, 7)),
    ]
    assert date_chunks(date(2025, 1, 2), date(2025, 1, 1), 5) == []
    with pytest.raises(ValueError):
        date_chunks(date(2025, 1, 1), date(2025, 1, 2), 0)
