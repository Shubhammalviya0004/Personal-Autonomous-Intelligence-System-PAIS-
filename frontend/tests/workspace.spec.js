import { test, expect } from "@playwright/test";

test("authenticated workspace, memory corrections, projects, privacy and mobile layout", async ({
  page,
}) => {
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.goto("/", { waitUntil: "domcontentloaded" });
  await page
    .getByRole("button", { name: "New here? Create an account" })
    .click();
  await page
    .getByLabel("Email address")
    .fill(`browser-${Date.now()}@example.com`);
  await page
    .getByLabel("Password", { exact: true })
    .fill("browser-test-password-42");
  await page
    .getByRole("button", { name: "Create account", exact: true })
    .click();
  await expect(
    page.getByRole("heading", { name: "What’s on your mind?" }),
  ).toBeVisible();
  await expect(page.locator("html")).toHaveCSS(
    "background-color",
    "rgb(16, 19, 18)",
  );
  await page.reload({ waitUntil: 'domcontentloaded' });
  await expect(page.getByRole('heading', { name: 'What’s on your mind?' })).toBeVisible();
  await page.screenshot({
    path: "test-results/workspace-desktop.png",
    fullPage: true,
  });
  await page.getByRole("button", { name: "Digital twin", exact: true }).click();
  await page.getByRole("button", { name: "Add memory" }).click();
  await page.getByLabel("Content").fill("Preferred backend framework: FastAPI");
  await page.getByLabel("Category").selectOption("preference");
  await page.getByLabel("Subject").fill("backend framework");
  await page.getByRole("button", { name: "Save memory" }).click();
  await expect(
    page.getByText("Preferred backend framework: FastAPI", { exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Edit memory" }).click();
  await page.getByLabel("Content").fill("Preferred backend framework: Django");
  await page.getByRole("button", { name: "Save memory" }).click();
  await expect(
    page.getByText("Preferred backend framework: Django", { exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Development", exact: true }).click();
  await page.getByRole("button", { name: "New project" }).click();
  await page.getByLabel("Name", { exact: true }).fill("Browser-tested project");
  await page.getByLabel("Description").fill("Functional project workflow");
  await page.getByRole("button", { name: "Create workspace" }).click();
  await expect(
    page
      .getByRole("heading", { name: "Browser-tested project", exact: true })
      .first(),
  ).toBeVisible();
  await page.getByRole("button", { name: "Research lab", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "What would you like to investigate?" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Settings", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Your intelligence. Your rules." }),
  ).toBeVisible();
  const toggle = page.getByRole("switch", {
    name: "Learn explicit preferences",
  });
  await toggle.click();
  await expect(toggle).toHaveAttribute("aria-checked", "false");
  expect(await page.evaluate(() => Object.keys(localStorage))).toEqual([
    "pais-theme",
  ]);
  await page.getByRole("button", { name: "Toggle color theme" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole("button", { name: "Toggle navigation" }).click();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBe(true);
  await page.screenshot({
    path: "test-results/workspace-mobile.png",
    fullPage: true,
  });
  expect(errors).toEqual([]);
});
