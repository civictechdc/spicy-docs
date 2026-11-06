"""Compare retained formula output with a separately authored original-source oracle."""

from decimal import Decimal

PARAMETERS = {
    "staffing_base": ("clerk_hire_base", "USD"),
    "office_base": ("office_base", "USD"),
    "rent_area": ("office_area", "square_feet"),
    "mail_multiplier": ("mail_multiplier", "factor"),
    "mail_share": ("mail_percentage", "percent"),
    "travel_multiplier": ("mileage_multiplier", "factor"),
    "travel_minimum": ("travel_minimum", "USD"),
    "travel_plus_percent": ("mileage_increase", "percent"),
    "travel_round_trips": ("round_trips", "round_trips"),
    "office_expense_lookback": ("office_expense_lookback", "years"),
    "travel_base": ("travel_base", "USD"),
    "one_way_trips_total": ("one_way_trips", "one_way_trips"),
    "one_way_trips_member": ("member_one_way_trips", "one_way_trips"),
    "one_way_trips_staff": ("staff_one_way_trips", "one_way_trips"),
    "lodging_and_meals_duration": ("lodging_and_meals_days", "days"),
}
COMPONENT_COUNTS = {
    "main_component_count",
    "official_expense_subcomponent_count",
    "standard_office_component_count",
    "variable_office_component_count",
}


def check_source_expectations(page, variant, occurrence):
    """Assert values, source roles, bounds and explicit limitations in both directions."""
    assert page["source_sha256"] == occurrence["original"]["sha256"]
    assert page["source_size_bytes"] == occurrence["original"]["bytes"]
    assert page["source_page"] == occurrence["source_page"]
    assert page["status"] == "allowance_formula_facts_read"
    rows = page["records"]
    assert [row["occurrence"] for row in rows] == list(range(len(rows)))

    def one(parameter):
        matches = [row for row in rows if row["parameter"] == parameter]
        assert len(matches) == 1, (parameter, len(matches))
        return matches[0]

    def value(parameter, expected, unit):
        row = one(parameter)
        assert set(row["values"]) == {"value"}
        assert Decimal(row["values"]["value"]) == Decimal(expected), parameter
        assert row["value_specs"]["value"]["unit"] == unit
        return row

    for name, fact in variant["parameters"].items():
        parameter, unit = PARAMETERS[name]
        value(parameter, fact["value"], unit)
    actual_parameters = {row["parameter"] for row in rows if row["row_kind"] == "formula_parameter"}
    assert actual_parameters - COMPONENT_COUNTS == {PARAMETERS[name][0] for name in variant["parameters"]}
    assert len(actual_parameters) == sum(row["row_kind"] == "formula_parameter" for row in rows)
    if "travel_minimum" in variant["parameters"]:
        row = one("travel_minimum")
        assert (row["bound"], row["inclusive"], row["applies_to"]) == ("lower", True, "travel_amount")
    if "lodging_and_meals_duration" in variant["parameters"]:
        assert one("lodging_and_meals_days")["applies_to"] == ["lodging", "meals"]

    expected_year = variant["formula_governed_year"] if variant["governed_year_basis"] == "printed_formula" else None
    assert {row["target_year"] for row in rows} == {expected_year}
    assert {row["amended"] for row in rows} == {variant["amended"]}
    period = variant["section_period"] or {"start": None, "end": None}
    assert {row["period_start"] for row in rows} == {period["start"]}
    assert {row["period_end"] for row in rows} == {period["end"]}
    assert page["issues"] == ([] if expected_year is not None else ["formula_target_year_not_stated"])

    bands = [row for row in rows if row["row_kind"] == "mileage_rate_band"]
    assert len(bands) == len(variant["mileage_bands"])
    for actual, expected in zip(bands, variant["mileage_bands"], strict=True):
        fields = {"rate"}
        assert Decimal(actual["values"]["rate"]) == Decimal(expected["rate"]["value"])
        assert actual["value_specs"]["rate"] == {"scale": 2, "unit": "USD/mile"}
        for bound in ("lower", "upper"):
            fact = expected[bound]
            assert actual[bound + "_inclusive"] == fact["inclusive"]
            if fact["value"] is not None:
                fields.add(bound)
                assert Decimal(actual["values"][bound]) == Decimal(fact["value"])
                assert actual["value_specs"][bound] == {"scale": 0, "unit": "miles"}
        assert set(actual["values"]) == fields

    relation = variant["relationships"]
    mail = one("mail_calculation")
    literal = "x" if relation["mail_operation_literal"] == "multiplication_x" else relation["mail_operation_literal"]
    assert mail["operation_literal"] == literal
    assert mail["operation"] == relation["mail_operation_normalized"]
    assert mail["limit"] == ("not_more_than" if relation["mail_cap_language"] == "not_more_than" else None)
    assert bool(mail.get("repairs")) == (relation["mail_operation_status"] == "approved_source_bound_correction")
    assert not mail["values"]
    assert one("gsa_rental_rate")["input_year"] == relation["rental_rate"]["printed_year"]
    references = [row for row in rows if row["row_kind"] == "external_input_reference"]
    expected_refs = {"gsa_rental_rate", "postal_rate", "postal_addresses"}
    expected_refs |= {"district_distance"} if bands else {"weighted_air_travel_cost", "gsa_per_diem"}
    assert {row["parameter"] for row in references} == expected_refs
    assert len(references) == len(expected_refs)
    assert all(row["input_value_status"] == "not_supplied" and not row["values"] for row in references)
    if not bands:
        air = one("air_travel_calculation")
        assert air["operation"] is None and not air["values"]
        assert air["evaluation_status"] == "printed_expression_requires_unit_review"
        assert air["issues"] == ["printed_travel_expression_uses_days_with_dollar_terms"]

    if variant["component_basis_year_literal"] is not None:
        row = one("component_basis_year")
        assert row["reference_year_literal"] == str(variant["component_basis_year_literal"])
        assert row["reference_year"] == variant["component_basis_year_normalized"]
        assert bool(row.get("repairs")) == (
            variant["component_basis_year_status"] == "approved_source_bound_correction"
        )
    adjustment = variant["adjustment"]
    operation = adjustment["operation_observation"]
    names = {
        "fraction_of_prior_authorization": "prior_authorization_percentage",
        "increase_prior_member_amount_percent": "percentage_increase",
        "increase_prior_member_amount_by_approx_average_percent": "percentage_increase",
        "increase_prior_member_amount_USD": "amount_increase",
        "use_prior_member_amount_level_funding": "prior_amount_reused",
        "use_prior_congressional_district_amount": "prior_amount_reused",
    }
    if operation in names:
        row = one(names[operation])
        assert row["basis_year"] == adjustment["prior_basis_year"]
        assert row["approximate"] == adjustment["approximate"]
        if adjustment["value"] is not None:
            value(names[operation], adjustment["value"], adjustment["unit"])
        else:
            assert not row["values"]
        if adjustment["percentage_base"]:
            assert row["basis"] == adjustment["percentage_base"]
    if "component_reductions" in adjustment:
        actual = [row for row in rows if row["parameter"] == "prior_authorization_reduction"]
        assert len(actual) == len(adjustment["component_reductions"])
        assert [(Decimal(row["values"]["value"]), row["basis_year"]) for row in actual] == [
            (Decimal(row["value"]), row["base_year"]) for row in adjustment["component_reductions"]
        ]
    if "additional_reduction" in adjustment:
        fact = adjustment["additional_reduction"]
        assert value("sequestration_reduction", fact["value"], fact["unit"])["effective_date"] == fact["effective_date"]
        assert one("proportional_recalculation")["basis_year"] == adjustment["prior_basis_year"]
    if "additional_increase" in adjustment:
        fact = adjustment["additional_increase"]
        assert value("security_increase", fact["value"], fact["unit"])["effective_month"] == fact["effective_month"]
    assert all(item["disposition"] != "unresolved_numeric" for item in page["numeric_dispositions"])
    assert page["unread"][0]["reason"] == "replacement_annual_allowance_not_evaluated"
    assert (len(page["unread"]) == 2) == bool(variant["non_formula_annual_rows_on_page"])
