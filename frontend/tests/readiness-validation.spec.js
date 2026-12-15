const { test, expect } = require("@playwright/test");

test("version comparison explains how the two sample versions differ", async ({ page }) => {
  await page.goto("/ideas/demo/compare");

  await expect(page.getByRole("heading", { level: 1, name: "Version comparison" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Compare idea versions" })).toBeVisible();
  await expect(page.getByText("Mock data", { exact: true })).toBeVisible();
});

test("validation screen presents low-cost actions and next decisions", async ({ page }) => {
  await page.goto("/ideas/demo/validation");

  await expect(page.getByRole("heading", { level: 1, name: "Validation plan" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Low-cost ways to learn" })).toBeVisible();
  await expect(page.getByText("Mock data", { exact: true })).toBeVisible();
});
