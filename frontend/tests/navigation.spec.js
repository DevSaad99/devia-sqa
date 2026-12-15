const { test, expect } = require("@playwright/test");

test("Ideas workspace loads with its main navigation", async ({ page }) => {
  await page.goto("/");

  await expect(page.getByRole("heading", { level: 1, name: "Ideas" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Your ideas", exact: true })).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Main navigation" })).toBeVisible();
});

test("mobile navigation opens and takes the user to New idea", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");

  await page.getByRole("button", { name: "Open navigation" }).click();
  const navigation = page.getByRole("navigation", { name: "Main navigation" });
  await expect(navigation.getByRole("link", { name: "Research", exact: true })).toBeVisible();
  await navigation.getByRole("link", { name: "New idea", exact: true }).click();

  await expect(page).toHaveURL(/\/ideas\/new$/);
  await expect(page.getByRole("heading", { level: 1, name: "New idea" })).toBeVisible();
});
