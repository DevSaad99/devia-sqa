const { test, expect } = require("@playwright/test");

test("user can mark missing-context questions as not sure and save them", async ({ page }) => {
  const title = `Clarification test ${Date.now()}`;
  await page.goto("/");
  await page.getByRole("navigation", { name: "Main navigation" })
    .getByRole("link", { name: "New idea", exact: true }).click();
  await expect(page.getByRole("heading", { level: 1, name: "New idea" })).toBeVisible();
  await page.getByLabel("Idea title").fill(title);
  await page.getByLabel("Description").fill("Synthetic idea for the clarification use case.");
  await page.getByRole("button", { name: "Save idea" }).click();

  await expect(page).toHaveURL(/\/ideas\/[^/]+\/edit$/);
  await page.getByRole("link", { name: "Review missing context" }).click();
  await expect(page.getByRole("heading", { name: "A few details can make the next steps more useful" })).toBeVisible();

  const notSureButtons = page
    .getByRole("button", { name: "I’m not sure", exact: true })
    .filter({ visible: true });
  const questionCount = await notSureButtons.count();
  expect(questionCount).toBeGreaterThan(0);
  expect(questionCount).toBeLessThanOrEqual(5);
  for (let index = 0; index < questionCount; index += 1) {
    await notSureButtons.nth(index).click();
  }

  await page.getByRole("button", { name: "Save answers" }).click();
  await expect(page.getByRole("status")).toContainText("Your answers and choices are saved with the idea context.");
});
