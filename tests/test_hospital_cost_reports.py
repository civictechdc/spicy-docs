import hashlib
import io
from pathlib import Path
from zipfile import ZipFile

import pytest

from spicy_docs.sources.hospital_cost_reports import (
    FORM,
    HospitalCostReportArchive,
    HospitalCostReportError,
)


def original(*, rpt=None, numeric=None, alpha=None, extra=False):
    out = io.BytesIO()
    with ZipFile(out, "w") as z:
        z.writestr(
            "hosp10_2010_RPT.csv",
            rpt or "1,2,010001,,1,05/01/2010,12/31/2010,01/01/2012,Y,N,1,00001,,01/01/2012,F,,,01/01/2012\r\n",
        )
        z.writestr(
            "hosp10_2010_NMRC.csv",
            numeric if numeric is not None else "1,S300001,01400,00200,0\r\n1,S300001,01401,00200,\r\n",
        )
        z.writestr("hosp10_2010_alpha.csv", alpha or '1,S200001,00200,00100,"HOSPITAL, A"\r\n')
        if extra:
            z.writestr("changed.txt", "unsupported")
    return out.getvalue()


def read(body, **overrides):
    return HospitalCostReportArchive(
        io.BytesIO(body),
        **{
            "sha256": "sha256:" + hashlib.sha256(body).hexdigest(),
            "byte_size": len(body),
            "form": FORM,
            "year": 2010,
            **overrides,
        },
    )


def test_native_cells_and_byte_locators():
    reader = read(original())
    rows = list(reader.rows("nmrc"))
    assert [row["raw"]["value_raw"] for row in rows] == ["0", ""]
    assert rows[0]["raw"]["clmn_num"] == "00200"
    assert rows[1]["source_locator"]["byte_offset"] == rows[0]["source_locator"]["byte_length"]
    alpha = list(reader.rows("alphnmrc"))
    assert alpha[0]["raw"]["value_raw"] == "HOSPITAL, A"
    reports = list(reader.rows("rpt"))
    assert reports[0]["raw"]["npi"] == ""
    reader.verify_unchanged()


def test_repeated_observations_are_preserved():
    rows = list(read(original(numeric="1,S300001,01400,00200,0\n" * 2)).rows("nmrc"))
    assert len(rows) == 2
    assert rows[0]["source_locator"] != rows[1]["source_locator"]


@pytest.mark.parametrize("overrides", [{"form": "CMS-2552-96"}, {"year": 2011}, {"sha256": "sha256:" + "0" * 64}])
def test_selection_refuses(overrides):
    with pytest.raises(HospitalCostReportError):
        read(original(), **overrides)


def test_changed_layout_and_missing_columns_refuse():
    with pytest.raises(ValueError):
        read(original(extra=True))
    with pytest.raises(HospitalCostReportError, match="field count"):
        list(read(original(numeric="1,S300001,01400,00200,0,NEW\n")).rows("nmrc"))


def test_bad_coordinate_and_empty_table_refuse():
    with pytest.raises(HospitalCostReportError, match="coordinates"):
        list(read(original(numeric="1,S300001,01400,0200,0\n")).rows("nmrc"))
    with pytest.raises(HospitalCostReportError, match="empty"):
        list(read(original(numeric="")).rows("nmrc"))


def test_real_cms_lettered_allocation_column_is_literal():
    # Retained HOSP10FY2010 ZIP e632cd64...; NMRC record 387.
    rows = list(read(original(numeric="235,B000001,00500,04A00,1047872\n")).rows("nmrc"))
    assert rows[0]["raw"]["clmn_num"] == "04A00"
    assert rows[0]["raw"]["value_raw"] == "1047872"


def test_original_report_excerpts_preserve_version_scope_and_measure_cells():
    fixtures = Path(__file__).parent / "fixtures" / "hospital_cost_reports"
    out = io.BytesIO()
    with ZipFile(out, "w") as archive:
        for source in sorted(fixtures.glob("*.csv")):
            archive.writestr(source.name, source.read_bytes())
    reader = read(out.getvalue())
    reports = list(reader.rows("rpt"))
    assert reports[0]["raw"]["prvdr_num"] == "492007"
    assert reports[0]["raw"]["trnsmtl_num"] == "A"
    assert reports[0]["raw"]["npi"] == ""
    numeric = list(reader.rows("nmrc"))
    assert [row["raw"]["value_raw"] for row in numeric] == ["1047872", "10906280", "28099723", "11286092", "35"]
    assert numeric[0]["raw"]["clmn_num"] == "04A00"
    alpha = list(reader.rows("alphnmrc"))
    assert alpha[0]["raw"]["value_raw"].startswith("00100CAP REL COSTS")


def test_real_cms_starred_alpha_worksheet_is_literal():
    # Retained HOSP10FY2010 ZIP e632cd64...; ALPHA record 185.
    rows = list(read(original(alpha="235,B10000*,00100,00100,CAP\r\n")).rows("alphnmrc"))
    assert rows[0]["raw"]["wksht_cd"] == "B10000*"
    assert rows[0]["raw"]["value_raw"] == "CAP"
