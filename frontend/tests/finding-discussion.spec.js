const { test, expect } = require("@playwright/test");

test("finding discussion screen shows the selected finding and its history", async ({ page }) => {
  await page.goto("/ideas/demo/findings/finding-1");

  await expect(page.getByRole("heading", { level: 1, name: "Finding discussion" })).toBeVisible();
  await expect(page.getByText("Finding history", { exact: true })).toBeVisible();
  await expect(page.getByText("Mock data", { exact: true })).toBeVisible();
});
