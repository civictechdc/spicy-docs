"""Bill listing identities cannot substitute enrollment for a law resource."""

import json
from dataclasses import replace
from pathlib import Path

import pytest

from spicy_docs.sources.congress.bill_status import (
    BillIdentity,
    BillTextFormat,
    BillTextVersion,
    bill_package_id_from_url,
    parse_bill_status,
)
from spicy_docs.sources.congress.bill_versions import (
    VersionCodeError,
    bill_text_package_id,
    bill_version_package_id,
    govinfo_suffix,
    printing_version_code,
    version_slug,
)

FIXTURE = Path(__file__).parent / "fixtures" / "govinfo_bills" / "printing-resource-listings.json"
LISTINGS = json.loads(FIXTURE.read_text())["listings"]


def listed(row):
    congress, bill_type, number = row["bill_id"].split("-")
    identity = BillIdentity(int(congress), bill_type, int(number))
    formats = tuple(BillTextFormat(**item) for item in json.loads(row["offered_formats_json"]))
    packages = {item.package_id for item in formats if item.package_id is not None}
    return identity, BillTextVersion(row["label"], row["version_date"], formats, next(iter(packages), None))


@pytest.mark.parametrize("row", LISTINGS, ids=lambda row: row["bill_id"] + ":" + row["label"])
def test_retained_law_listing_never_derives_an_enrolled_acquisition_target(row):
    identity, version = listed(row)
    slug = version_slug(version.type)
    if version.type == "Public Law":
        assert slug == "public-law"
        assert printing_version_code(version) == "public-law"
        assert version.package_id is None
        assert all("/PLAW-" in format_.url for format_ in version.formats)
        with pytest.raises(VersionCodeError, match="no BILLS acquisition target"):
            bill_version_package_id(identity, slug)
    else:
        assert slug == "enrolled-bill"
        assert bill_version_package_id(identity, slug) == f"BILLS-{identity.congress}hr{identity.number}enr"


def test_public_law_vocabulary_has_no_enrolled_suffix():
    with pytest.raises(VersionCodeError, match="no BILLS acquisition target"):
        govinfo_suffix("public-law")


@pytest.mark.parametrize("row", LISTINGS, ids=lambda row: row["bill_id"] + ":" + row["label"])
def test_selected_target_preserves_retained_listing_facts(row):
    identity, version = listed(row)
    before = (version.type, version.date, version.formats, version.package_id)
    expected = None if version.type == "Public Law" else version.package_id
    assert bill_text_package_id(identity, version) == expected
    assert (version.type, version.date, version.formats, version.package_id) == before


@pytest.mark.parametrize("label", ["Public Law", "Private Law"])
@pytest.mark.parametrize("stale_package", [None, "BILLS-118hr5009enr"])
@pytest.mark.parametrize("offered", [False, True])
def test_law_labels_refuse_bills_even_with_stale_package_fields(label, stale_package, offered):
    identity = BillIdentity(118, "hr", 5009)
    package = "BILLS-118hr5009enr"
    formats = (BillTextFormat(f"https://www.govinfo.gov/content/pkg/{package}/xml/{package}.xml", None, package),)
    version = BillTextVersion(label, "2024-12-24T04:59:59Z", formats if offered else (), stale_package)
    assert printing_version_code(version) == version_slug(label)
    assert bill_text_package_id(identity, version) is None
    with pytest.raises(VersionCodeError):
        bill_version_package_id(identity, version_slug(label))


@pytest.mark.parametrize("suffix", ["eas2", "eh1s", "rh23"])
@pytest.mark.parametrize(
    "folder,extension", [("xml", "xml"), ("uslm", "xml"), ("html", "htm"), ("text", "txt"), ("pdf", "pdf")]
)
def test_supported_offers_preserve_exact_numbered_packages(suffix, folder, extension):
    identity = BillIdentity(119, "hr", 6644)
    package = f"BILLS-119hr6644{suffix}"
    url = f"https://www.govinfo.gov/content/pkg/{package}/{folder}/{package}.{extension}"
    version = BillTextVersion("Engrossed Amendment Senate", None, (BillTextFormat(url, None, None),), None)
    assert bill_package_id_from_url(identity, url) == package
    assert bill_text_package_id(identity, version) == package
    assert bill_text_package_id(identity, replace(version, package_id=package)) == package


def test_same_package_renditions_are_one_source_target():
    identity = BillIdentity(119, "hconres", 11)
    package = "BILLS-119hconres11enr"
    formats = tuple(
        BillTextFormat(f"https://www.govinfo.gov/content/pkg/{package}/{folder}/{package}.xml", None, package)
        for folder in ("xml", "uslm")
    )
    assert bill_text_package_id(identity, BillTextVersion("Enrolled Bill", None, formats, package)) == package


@pytest.mark.parametrize(
    "url",
    [
        "https://www.govinfo.gov/content/pkg/PLAW-118publ159/uslm/PLAW-118publ159.xml",
        "https://www.govinfo.gov/content/pkg/PLAW-118pvt1/uslm/PLAW-118pvt1.xml",
        "https://example.invalid/unrecognized.xml",
        "",
    ],
)
def test_explicit_unsupported_offers_never_fall_back_even_under_nonlaw_label(url):
    identity = BillIdentity(118, "hr", 5009)
    version = BillTextVersion("Enrolled Bill", None, (BillTextFormat(url, None, None),), None)
    assert bill_text_package_id(identity, version) is None
    assert bill_text_package_id(identity, replace(version, package_id="BILLS-118hr5009enr")) is None


def test_conflicting_supported_packages_refuse_instead_of_selecting_one():
    identity = BillIdentity(119, "hr", 6644)
    first, second = "BILLS-119hr6644eas", "BILLS-119hr6644eas2"
    version = BillTextVersion(
        "Engrossed Amendment Senate",
        None,
        (BillTextFormat(f"https://www.govinfo.gov/content/pkg/{second}/xml/{second}.xml", None, None),),
        first,
    )
    with pytest.raises(VersionCodeError, match="disagree"):
        bill_text_package_id(identity, version)
    with pytest.raises(VersionCodeError, match="disagree"):
        bill_text_package_id(
            identity, replace(version, package_id=None, formats=(replace(version.formats[0], package_id=first),))
        )


@pytest.mark.parametrize(
    "package", ["BILLS-118hr6644eas2", "BILLS-119s6644eas2", "BILLS-119hr6645eas2", "PLAW-119publ1"]
)
def test_unrelated_stated_and_offered_targets_refuse(package):
    identity = BillIdentity(119, "hr", 6644)
    with pytest.raises(VersionCodeError):
        bill_text_package_id(identity, BillTextVersion("Engrossed Amendment Senate", None, (), package))
    if package.startswith("BILLS-"):
        url = f"https://www.govinfo.gov/content/pkg/{package}/xml/{package}.xml"
        with pytest.raises(VersionCodeError):
            bill_text_package_id(
                identity, BillTextVersion("Engrossed Amendment Senate", None, (BillTextFormat(url, None, None),), None)
            )


def test_missing_offers_are_distinct_from_unsupported_offers():
    identity = BillIdentity(118, "hr", 5009)
    version = BillTextVersion("Enrolled Bill", None, (), None)
    assert bill_text_package_id(identity, version) == "BILLS-118hr5009enr"
    assert bill_text_package_id(identity, replace(version, type="Future label")) is None
    assert bill_text_package_id(identity, replace(version, type=None)) is None


def test_retained_billstatus_keeps_law_metadata_separate_from_enrolled_and_numbered_targets():
    identity = BillIdentity(119, "hr", 6644)
    status = parse_bill_status((FIXTURE.parent / "status-119hr6644.xml").read_bytes(), identity=identity)
    versions = {printing_version_code(version): version for version in status.text_versions}
    law = versions["public-law"]
    assert law.type == "Public Law" and law.formats and law.package_id is None
    assert bill_text_package_id(identity, law) is None
    assert bill_text_package_id(identity, versions["enrolled-bill"]) == "BILLS-119hr6644enr"
    assert bill_text_package_id(identity, versions["eas2"]) == "BILLS-119hr6644eas2"
