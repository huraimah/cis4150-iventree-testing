"""Duaa's browser-level stock check against a dedicated InvenTree instance."""

import os

import pytest
from selenium import webdriver
from selenium.common.exceptions import WebDriverException
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from system_tests.support import (
    find_source_stock_item,
    get_stock_item,
    open_api_session,
    stock_quantity,
    system_config,
)

pytestmark = [pytest.mark.ui]


@pytest.fixture
def browser_stock():
    """Open a browser and select the dedicated, existing source stock item."""
    config = system_config()
    session = open_api_session(config)
    driver = None
    try:
        item = find_source_stock_item(session, config)
        options = webdriver.ChromeOptions()
        options.add_argument("--headless=new")
        options.add_argument("--no-sandbox")
        options.add_argument("--disable-dev-shm-usage")
        options.add_argument("--window-size=1440,1000")
        options.accept_insecure_certs = True

        remote_url = os.environ.get("INVENTREE_SYSTEM_WEBDRIVER_URL")
        try:
            if remote_url:
                driver = webdriver.Remote(
                    command_executor=remote_url,
                    options=options,
                )
            else:
                driver = webdriver.Chrome(options=options)
        except WebDriverException as exc:
            pytest.skip(f"Selenium browser is unavailable: {exc.msg}")

        yield config, session, item, driver
    finally:
        if driver is not None:
            driver.quit()
        session.close()


@pytest.mark.req_s02
def test_ui_req_s02_zero_quantity_add_is_a_noop(browser_stock):
    """The Add Stock UI defaults to zero and submitting it leaves stock unchanged."""
    config, session, item, driver = browser_stock
    before = get_stock_item(session, config, item["pk"])
    wait = WebDriverWait(driver, 25)

    driver.get(f"{config.api_base_url}/web/")
    driver.get(f"{config.base_url}/web/stock/item/{item['pk']}/")

    username_input = WebDriverWait(driver, 25).until(
        EC.visibility_of_element_located(
            (By.CSS_SELECTOR, 'input[aria-label="login-username"]')
        )
    )
    username_input.send_keys(config.username)
    driver.find_element(
        By.CSS_SELECTOR, 'input[aria-label="login-password"]'
    ).send_keys(config.password)
    driver.find_element(By.CSS_SELECTOR, 'button[type="submit"]').click()

    wait.until(
        EC.invisibility_of_element_located(
            (By.CSS_SELECTOR, 'input[aria-label="login-username"]')
        )
    )
    driver.get(f"{config.base_url}/web/stock/item/{item['pk']}/")

    wait.until(
        EC.element_to_be_clickable(
            (By.CSS_SELECTOR, 'button[aria-label="action-menu-stock-operations"]')
        )
    ).click()
    wait.until(
        EC.element_to_be_clickable(
            (By.XPATH, "//*[@role='menuitem' and normalize-space()='Add Stock']")
        )
    ).click()

    quantity_input = wait.until(
        EC.visibility_of_element_located(
            (By.CSS_SELECTOR, 'input[aria-label="number-field-quantity"]')
        )
    )
    assert quantity_input.get_attribute("value") == "0"
    modal = wait.until(
        EC.visibility_of_element_located((By.CSS_SELECTOR, '[role="dialog"]'))
    )

    driver.find_element(
        By.XPATH, "//button[normalize-space()='Submit']"
    ).click()
    wait.until(EC.invisibility_of_element(modal))

    after = get_stock_item(session, config, item["pk"])
    assert stock_quantity(after) == stock_quantity(before)
