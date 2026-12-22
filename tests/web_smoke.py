"""Optional Playwright check. Use only with a disposable local Day 5 lab."""

from playwright.sync_api import sync_playwright


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.goto("http://127.0.0.1:8787")
        page.click("#new")
        for i in [-1, 0, 1, 2, 3, 4, 5]:
            page.locator("nav button").nth(max(i, 0)).click()
            page.wait_for_selector("#busy:not(:empty)")
            if i < 3:
                page.click("#deny" if i < 0 else "#approve")
            page.wait_for_selector("#busy:empty", state="attached")
            if i < 0:
                assert "denied" in page.inner_text("#error")
            else:
                assert not page.inner_text("#error")
            if i == 2:
                assert page.inner_text("#count") == "10 scores"
            if i == 4:
                assert page.inner_text("#chart").split() == ["A", "22.0", "B", "7.8"]
            if i == 5:
                assert page.inner_text("#chart").split() == ["A", "5", "B", "1"]
        page.get_by_role("tab", name="MCP Protocol").click()
        assert "tools/call" in page.inner_text("#raw")
        page.get_by_role("tab", name="SQL").click()
        assert "sum(CASE" in page.inner_text("#sqlText")
        assert "pg_database" not in page.inner_text("#sqlText")
        page.get_by_role("tab", name="Visualization").click()
        page.select_option("#view", "columns")
        assert page.locator("#chart .column").count() == 2
        browser.close()


if __name__ == "__main__":
    main()
