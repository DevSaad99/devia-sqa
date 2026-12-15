const { test, expect } = require("@playwright/test");

const sampleScreens = [
  ["idea overview", "/ideas/demo/overview", "Idea overview"],
  ["research", "/ideas/demo/research", "Research"],
  ["differentiation", "/ideas/demo/differentiation", "Differentiation"],
];

for (const [useCase, route, heading] of sampleScreens) {
  test(`${useCase} screen opens and is labeled as sample content`, async ({ page }) => {
    await page.goto(route);

    await expect(page.getByRole("heading", { level: 1, name: heading })).toBeVisible();
    await expect(page.getByText("Mock data", { exact: true })).toBeVisible();
  });
}
