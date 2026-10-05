"""Historical renditions keep their publisher identity through adapter selection."""

import pytest

from spicy_docs.sources.scorecards import ADAPTER_PUBLISHERS, get_adapter


@pytest.mark.parametrize(
    ("adapter", "publisher"),
    [
        ("ntu_historical", "ntu"),
        ("planned_parenthood_current", "planned_parenthood"),
        ("us_chamber_html", "us_chamber"),
        ("us_chamber_legacy_html", "us_chamber"),
        ("sba", "sba"),
        ("niac_action", "niac_action"),
        ("niac_action_historical", "niac_action"),
        ("nam", "nam"),
        ("sba_profiles", "sba"),
        ("ila_catalogue", "ila"),
        ("ila_details", "ila"),
        ("awi", "animal_welfare_institute"),
        ("awi_profile", "animal_welfare_institute"),
        ("afge", "afge"),
        ("afge_pdf", "afge"),
        ("afge_recent_pdf", "afge"),
        ("afge_noted_pdf", "afge"),
        ("peace_action", "peace_action"),
        ("peace_action_2010", "peace_action"),
        ("boilermakers", "boilermakers"),
        ("lugar_mccourt", "lugar_mccourt"),
        ("radical_middle", "radical_middle"),
        ("national_farmers_union", "national_farmers_union"),
        ("sace_action", "sace_action"),
        ("reproductive_freedom", "reproductive_freedom"),
        ("freedomworks", "freedomworks"),
        ("freedomworks_wordpress", "freedomworks"),
        ("smart_transportation", "smart_transportation"),
        ("smart_transportation_2013_14", "smart_transportation"),
        ("ipaa_momentum", "ipaa"),
        ("carpenters_ncsrcc", "carpenters_ncsrcc"),
        ("flyersrights", "flyersrights"),
        ("now", "now"),
        ("railway_clerks", "railway_clerks"),
        ("life_underwriters", "life_underwriters"),
        ("bipac", "bipac"),
    ],
)
def test_named_rendition_selects_its_reader_without_creating_another_publisher(adapter, publisher):
    assert ADAPTER_PUBLISHERS[adapter] == publisher
    assert get_adapter(adapter).__name__ == "spicy_docs.sources.scorecards." + adapter
