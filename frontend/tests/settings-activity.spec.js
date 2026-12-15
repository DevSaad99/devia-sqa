const { test, expect } = require("@playwright/test");

test("model settings shows provider configuration without exposing credentials", async ({ page }) => {
  await page.goto("/settings/models");

  await expect(page.getByRole("heading", { level: 1, name: "Model settings" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Configured models" })).toBeVisible();
  await expect(page.getByText("Credentials stay on the backend.", { exact: false })).toBeVisible();
});

test("activity demo is clearly labeled as sample activity", async ({ page }) => {
  await page.goto("/runs/demo/activity");

  await expect(page.getByRole("heading", { level: 1, name: "Activity" })).toBeVisible();
  await expect(page.getByText("Sample events only. No agent actions have run.", { exact: true })).toBeVisible();
  await expect(page.getByText("Mock data", { exact: true })).toBeVisible();
});
