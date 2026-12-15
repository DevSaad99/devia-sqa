const { test, expect } = require("@playwright/test");

test("user can save a new idea draft", async ({ page }) => {
  const title = `Playwright idea ${Date.now()}`;
  await page.goto("/ideas/new");

  await page.getByLabel("Idea title").fill(title);
  await page.getByLabel("Description").fill("A synthetic idea created by the automated browser test.");
  await page.getByRole("button", { name: "Save idea" }).click();

  await expect(page).toHaveURL(/\/ideas\/[^/]+\/edit$/);
  await expect(page.getByRole("heading", { name: "Edit idea draft" })).toBeVisible();
  await expect(page.getByRole("main").getByLabel("Idea title").last()).toHaveValue(title);
});
