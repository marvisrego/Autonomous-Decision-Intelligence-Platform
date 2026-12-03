import { expect, test } from "@playwright/test";

test("revenue analysis, live events, graph, evidence, reports and history", async ({
  page,
}) => {
  await page.goto("/");
  await expect(page.getByText("6,000 orders", { exact: false })).toBeVisible();
  await page.getByRole("button", { name: /Investigate revenue/ }).click();
  await page
    .getByRole("textbox", { name: "Business question" })
    .press("Control+Enter");
  await expect(page.locator(".status")).toHaveText("completed", {
    timeout: 30000,
  });
  await expect(
    page.getByText("MOCK ORCHESTRATION", { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Revenue over time" }),
  ).toBeVisible();
  await page.getByRole("tab", { name: "Execution graph" }).click();
  await expect(page.locator(".react-flow")).toBeVisible();
  await page.getByRole("tab", { name: "SQL & evidence" }).click();
  await expect(
    page.getByText("Revenue source query 1", { exact: false }),
  ).toBeVisible();
  await page.getByRole("tab", { name: /Event log/ }).click();
  await expect(page.getByText("task succeeded", { exact: true })).toBeVisible();
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "↓ HTML" }).click();
  expect((await download).suggestedFilename()).toMatch(/\.html$/);
  await page.getByRole("button", { name: /Run history/ }).click();
  await expect(
    page.getByRole("heading", { name: "Your analyses" }),
  ).toBeVisible();
  await page.locator(".history-list button").first().click();
  await expect(page.locator(".status")).toHaveText("completed");
});

test("mobile navigation, theme, data and honest evaluation empty state", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await page.getByRole("button", { name: "Switch to light theme" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  await page.getByRole("button", { name: "Data catalog", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "NovaMart data catalog" }),
  ).toBeVisible();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
  await page.getByRole("button", { name: "Evaluation", exact: true }).click();
  await expect(
    page.getByRole("heading", {
      name: "No architecture benchmark has been published yet.",
    }),
  ).toBeVisible();
});

test("combined analysis exposes actual forecasting and customer metrics", async ({
  page,
}) => {
  test.skip(
    process.env.AEGIS_RUN_FORECAST_TESTS !== "true",
    "Forecast fitting requires explicit AEGIS_RUN_FORECAST_TESTS=true opt-in.",
  );
  await page.goto("/");
  await page
    .getByRole("textbox", { name: "Business question" })
    .fill(
      "Diagnose revenue, forecast sales for 30 days and prioritize inactive customers",
    );
  await page
    .getByRole("button", { name: "Run analysis", exact: false })
    .click();
  await expect(page.locator(".status")).toHaveText("completed", {
    timeout: 45000,
  });
  await expect(
    page.getByRole("heading", { name: "30-day revenue outlook" }),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Customer inactivity & retention" }),
  ).toBeVisible();
  await expect(
    page.getByText("90-day inactivity risk", { exact: true }),
  ).toBeVisible();
});
