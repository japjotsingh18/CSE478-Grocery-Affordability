import csv
import math
from collections import defaultdict
from pathlib import Path

from playwright.sync_api import sync_playwright

project = Path(__file__).resolve().parent.parent
url = "http://localhost:8000/index.html"
products = ["Eggs", "Milk", "Bread"]
prices = defaultdict(dict)

with (project / "data/grocery_prices.csv").open() as file:
    for row in csv.DictReader(file):
        prices[row["date"]][row["product"]] = float(row["price"])


def expected(month, quantities):
    missing = [product for product in products
               if quantities[product] > 0 and product not in prices[month]]
    if missing:
        return None
    return sum(prices[month].get(product, 0) * quantities[product]
               for product in products)


def set_number(page, selector, value):
    page.locator(selector).fill(str(value))


def assert_close(actual, expected_value):
    assert math.isclose(float(actual), expected_value, rel_tol=0, abs_tol=1e-12)


with sync_playwright() as playwright:
    browser = playwright.chromium.launch()
    errors = []
    page = browser.new_page(viewport={"width": 1100, "height": 900})
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(url)
    page.wait_for_selector("#basket-chart .basket-month-point")

    assert page.locator("main section").count() == 7  # six visualizations plus About the Data
    assert page.locator("#chart path.line").count() == 3
    assert page.locator("#heatmap .heatmap-cell").count() == 132
    assert page.locator("#scatterplot .scatter-point").count() == 3
    assert page.locator("#treemap .treemap-tile").count() == 3
    assert page.locator("#boxplot .boxplot-year").count() == 11
    assert page.locator("#basket-chart .basket-month-point").count() == 130
    print("PASS — Explorer and all five existing visualizations render")

    default_quantities = {product: 1 for product in products}
    october_2026 = expected("2026-10", default_quantities)
    january_2016 = expected("2016-01", default_quantities)
    selected_point = page.locator(".basket-month-point[data-month='2026-10']")
    assert_close(selected_point.get_attribute("data-total"), october_2026)
    assert page.locator("#basket-selected-month").input_value() == "2026-10"
    assert page.locator("#basket-comparison-month").input_value() == "2016-01"
    assert_close(page.locator("#basket-comparison").get_attribute("data-difference"),
                 october_2026 - january_2016)
    assert_close(page.locator("#basket-comparison").get_attribute("data-percent-change"),
                 (october_2026 - january_2016) / january_2016)
    print("PASS — Default totals and comparison use full-precision CSV calculations")

    quantities = {"Eggs": 2.5, "Milk": 0.75, "Bread": 3.25}
    set_number(page, "#basket-eggs", quantities["Eggs"])
    set_number(page, "#basket-milk", quantities["Milk"])
    set_number(page, "#basket-bread", quantities["Bread"])
    set_number(page, "#basket-budget", 7.5)
    page.select_option("#basket-selected-month", "2020-03")
    page.select_option("#basket-comparison-month", "2018-06")
    selected_total = expected("2020-03", quantities)
    comparison_total = expected("2018-06", quantities)
    assert_close(page.locator(".basket-month-point[data-month='2020-03']").get_attribute("data-total"),
                 selected_total)
    assert_close(page.locator("#basket-comparison").get_attribute("data-difference"),
                 selected_total - comparison_total)
    for product in products:
        row = page.locator(f"#basket-breakdown-body tr[data-product='{product}']")
        assert_close(row.get_attribute("data-quantity"), quantities[product])
        assert_close(row.get_attribute("data-cost"), prices["2020-03"][product] * quantities[product])
        segment = page.locator(f"#basket-budget-bar .budget-segment[data-product='{product}']")
        assert_close(segment.get_attribute("data-cost"), prices["2020-03"][product] * quantities[product])
        assert segment.get_attribute("fill") == page.locator(
            f"#chart .line[data-product='{product}']").get_attribute("stroke")
    assert "over" in page.locator("#basket-budget-status").inner_text().lower()
    print("PASS — Quantities, budget, months, table, trend, and segmented bar update together")

    page.select_option("#basket-selected-month", "2025-10")
    assert page.locator(".basket-month-point[data-month='2025-10']").get_attribute("data-complete") == "false"
    assert page.locator(".basket-month-point[data-month='2025-10']").get_attribute("data-total") == ""
    assert "incomplete" in page.locator("#basket-selected-summary").inner_text().lower()
    assert "unavailable" in page.locator("#basket-budget-status").inner_text().lower()
    assert page.locator("#basket-budget-bar svg").count() == 0
    assert page.locator("#basket-breakdown-body td", has_text="Unavailable").count() >= 3
    print("PASS — Missing observations are disclosed and never converted to zero")

    for selector in ["#basket-eggs", "#basket-milk", "#basket-bread"]:
        set_number(page, selector, 0)
    set_number(page, "#basket-budget", 0)
    assert page.locator(".basket-month-point[data-month='2025-10']").get_attribute("data-complete") == "true"
    assert_close(page.locator(".basket-month-point[data-month='2025-10']").get_attribute("data-total"), 0)
    assert "exactly matches" in page.locator("#basket-budget-status").inner_text()
    assert page.locator("#basket-comparison").get_attribute("data-percent-change") == ""
    print("PASS — Zero quantities and a zero budget are handled without false missing costs")

    page.select_option("#basket-selected-month", "2026-10")
    set_number(page, "#basket-eggs", 1)
    assert "over" in page.locator("#basket-budget-status").inner_text().lower()
    page.locator("#basket-eggs").fill("")
    assert page.locator("#basket-eggs").get_attribute("aria-invalid") == "true"
    assert page.locator("#basket-validation").is_visible()
    assert page.locator("#basket-chart svg").count() == 0
    page.locator("#basket-eggs").fill("-1")
    assert page.locator("#basket-validation").is_visible()
    page.locator("#basket-eggs").fill("1")
    assert page.locator("#basket-validation").is_hidden()
    print("PASS — Invalid, negative, and zero values receive explicit states")

    target = page.locator(".basket-month-point[data-month='2019-04']")
    target.focus()
    page.keyboard.press("Enter")
    assert page.locator("#basket-selected-month").input_value() == "2019-04"
    target = page.locator(".basket-month-point[data-month='2021-07']")
    target.focus()
    page.keyboard.press("Space")
    assert page.locator("#basket-selected-month").input_value() == "2021-07"
    print("PASS — Historical chart months are keyboard-selectable and linked")

    mobile = browser.new_page(viewport={"width": 390, "height": 800})
    mobile_errors = []
    mobile.on("pageerror", lambda error: mobile_errors.append(str(error)))
    mobile.goto(url)
    mobile.wait_for_selector("#basket-chart .basket-month-point")
    assert not mobile.evaluate(
        "document.documentElement.scrollWidth > document.documentElement.clientWidth")
    assert mobile.locator("#basket-chart .basket-month-point").count() == 130
    assert mobile.locator("#basket-budget-bar svg").count() == 1
    assert not errors and not mobile_errors, errors + mobile_errors
    print("PASS — Desktop and mobile layouts have no horizontal overflow or JavaScript errors")
    browser.close()
