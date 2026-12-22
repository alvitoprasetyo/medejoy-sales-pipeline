import pytest

from anonymize.layouts import LAYOUTS, Layout, LayoutError, find_headers


def test_header_mismatch_reports_column_not_value():
    with pytest.raises(LayoutError) as e:
        find_headers(LAYOUTS["L20"], [["Tanggal", "RAHASIA"]])
    assert "kolom 1" in str(e.value) and "RAHASIA" not in str(e.value)


def test_missing_header_row_is_reported():
    with pytest.raises(LayoutError):
        find_headers(LAYOUTS["L16"], [["x"]])


def test_repeated_headers_are_all_found():
    layout = Layout(1, ("A", None, "B"), {0: "code"}, data_col=0)
    head = ["A", None, "B "]
    assert find_headers(layout, [[None] * 3, head, [1, 2, 3], head]) == [1, 3]


def test_unchecked_title_accepts_anything():
    layout = Layout(0, ("?", "B"), {1: "code"}, data_col=1)
    assert find_headers(layout, [["apa saja", "B"]]) == [0]


def test_file_without_header():
    assert find_headers(LAYOUTS["L21"], [["01-02-2020"]]) == []


@pytest.mark.parametrize("name", LAYOUTS)
def test_every_role_is_known_and_inside_header(name):
    layout = LAYOUTS[name]
    tables = [layout.roles] + ([layout.alt[1]] if layout.alt else [])
    for roles in tables:
        assert all(c < len(layout.header) for c in roles)
        for role in roles.values():
            assert set(layout.fields(role)) <= Layout.ROLES
    assert layout.data_col in layout.roles
    assert layout.roles[layout.date_col] == "date" or "{date}" in layout.roles[layout.date_col]
    assert set(layout.total_cols) <= set(layout.roles)
