import pytest

import game_files
from conftest import make_assets, make_catalog, make_table
from game_data import bundle_of, find_text
from language_table import LanguageTable, TableError
from unity_file import AssetFile, UnityError


def test_table_round_trip():
    table = LanguageTable(make_table())
    assert table.to_bytes() == make_table()
    assert table.terms[1].texts[table.column("zh-CN")] == "隐藏"
    with pytest.raises(TableError):
        table.column("xx")


@pytest.mark.parametrize("size", [40, 200, -20])
def test_damaged_table_is_refused(size):
    with pytest.raises(TableError):
        LanguageTable(make_table()[:size])


def test_replacing_one_object():
    data = make_assets(b"\1" * 40, make_table(), b"\2" * 50)
    assets, item = find_text(data)
    built = assets.replaced(item, make_table({"A/b": ("x" * 5000, "y", "z")}))
    new, moved = find_text(built)
    assert LanguageTable(new.raw(moved)).terms[0].name == "A/b"
    assert [new.raw(o) for o in new.objects if o != moved] == [assets.raw(o) for o in assets.objects if o != item]


def test_not_an_asset_file():
    good = make_assets(make_table())
    for bad in (b"", b"PK" * 100, good[:-1]):
        with pytest.raises(UnityError):
            AssetFile(bad)
    with pytest.raises(UnityError, match="found 0"):
        find_text(make_assets(bytes(60)))


def test_font_bundle_from_the_games_list():
    assert bundle_of(make_catalog("abc.bundle"), game_files.FONT_ASSET) == "abc.bundle"
    with pytest.raises(UnityError):
        bundle_of(make_catalog("abc.bundle"), "Another font")
    with pytest.raises(UnityError):
        bundle_of(b"{}", game_files.FONT_ASSET)


