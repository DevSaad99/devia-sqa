const { test, expect } = require("@playwright/test");

test("improvements screen shows proposed changes and trade-offs", async ({ page }) => {
  await page.goto("/ideas/demo/improvements");

  await expect(page.getByRole("heading", { level: 1, name: "Improvements" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Options tied to open findings" })).toBeVisible();
  await expect(page.getByText("Mock data", { exact: true })).toBeVisible();
});

test("revision review identifies the proposed revision as an unconfirmed draft", async ({ page }) => {
  await page.goto("/ideas/demo/revision-review");

  await expect(page.getByRole("heading", { level: 1, name: "Revision review" })).toBeVisible();
  await expect(page.getByText("Draft preview.", { exact: false })).toBeVisible();
  await expect(page.getByText("Mock data", { exact: true })).toBeVisible();
});
