import { expect, test } from "@playwright/test";

test("example.com 页面标题可访问", async ({ page }) => {
  await page.goto("/");
  await expect(page).toHaveTitle(/Example Domain/);
});
