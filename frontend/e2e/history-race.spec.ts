import { expect, test } from "@playwright/test";

test("a late final response from an old stream cannot replace the selected history run", async ({
  page,
}) => {
  const first = {
    run_id: "00000000-0000-4000-8000-000000000001",
    question: "First historical run",
    status: "completed",
    execution_type: "mock",
    created_at: "2026-12-02T10:00:00Z",
    result: { results: {}, plan: { tasks: [] }, failures: {}, limitations: [] },
  };
  const second = {
    ...first,
    run_id: "00000000-0000-4000-8000-000000000002",
    question: "Second historical run",
  };
  let oldReads = 0;
  let notifyOldFinal: () => void = () => {};
  let releaseOld: () => void = () => {};
  let notifyHandled: () => void = () => {};
  const requested = new Promise<void>((resolve) => (notifyOldFinal = resolve));
  const release = new Promise<void>((resolve) => (releaseOld = resolve));
  const handled = new Promise<void>((resolve) => (notifyHandled = resolve));
  await page.route("**/api/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/api/config")
      return route.fulfill({
        json: {
          execution_type: "mock",
          database_profile: "local",
          environment: "development",
          supabase_url: "",
          supabase_publishable_key: "",
          fault_injection_enabled: false,
          limitations: [],
        },
      });
    if (path === "/api/dataset")
      return route.fulfill({
        json: {
          dataset_version: "test",
          profile: "small",
          end_date: "2025-12-31",
          row_counts: { orders: 6000, customers: 1000, products: 200 },
        },
      });
    if (path === "/api/runs") return route.fulfill({ json: [first, second] });
    if (path === `/api/runs/${first.run_id}`) {
      oldReads++;
      if (oldReads === 2) {
        notifyOldFinal();
        await release;
        try {
          await route.fulfill({ json: first });
        } catch {
          /* Aborted fetch is the expected corrected behavior. */
        }
        notifyHandled();
        return;
      }
      return route.fulfill({ json: first });
    }
    if (path === `/api/runs/${second.run_id}`)
      return route.fulfill({ json: second });
    if (path.endsWith("/events"))
      return route.fulfill({
        contentType: "text/event-stream",
        body: `id: 1\ndata: ${JSON.stringify({ sequence: 1, event_type: "run_finished", emitted_at: first.created_at, payload: { status: "completed" } })}\n\n`,
      });
    return route.fulfill({ status: 404 });
  });
  await page.goto("/");
  await page.getByRole("button", { name: /Run history/ }).click();
  await page
    .locator(".history-list button")
    .filter({ hasText: first.question })
    .click();
  await requested;
  await page.getByRole("button", { name: /Run history/ }).click();
  await page
    .locator(".history-list button")
    .filter({ hasText: second.question })
    .click();
  await expect(
    page.getByRole("heading", { name: second.question, exact: true }),
  ).toBeVisible();
  releaseOld();
  await handled;
  await page.waitForTimeout(200);
  await expect(
    page.getByRole("heading", { name: second.question, exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { name: first.question, exact: true }),
  ).toHaveCount(0);
});
