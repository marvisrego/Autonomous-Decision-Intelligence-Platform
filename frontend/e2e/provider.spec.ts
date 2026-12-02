import { expect, test } from "@playwright/test";

test("provider history shows validated briefing, canonical citations and truthful graph labels", async ({
  page,
}) => {
  const id = "00000000-0000-4000-8000-000000000001";
  const run = {
    run_id: id,
    question: "Explain the revenue definition",
    status: "completed",
    execution_type: "real_provider",
    created_at: "2026-12-02T10:00:00Z",
    result: {
      plan: { tasks: [{ task_id: "research", capability: "research" }] },
      results: {
        research: {
          retrieval: "dense_bm25_rrf_nvidia_rerank",
          citations: [
            {
              chunk_id: "test-source",
              document_id: "test-document",
              version: 1,
              title: "Revenue contract",
              text: "Successful refunds reduce revenue on the refund date.",
              checksum: "test-checksum",
              rerank_score: 2.5,
            },
          ],
          limitations: ["Fictional internal policy."],
        },
      },
      report: {
        claims: [
          {
            task_id: "research",
            text: "Refunds follow the refund date.",
            citation_chunk_ids: ["test-source"],
          },
        ],
        limitations: ["Synthetic demonstration."],
      },
      judge: { decision: "PASS", explanation: "The claim matches its source." },
      failures: {},
      limitations: ["No architecture benchmark is claimed."],
    },
  };
  await page.route("**/api/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/api/config")
      return route.fulfill({
        json: {
          execution_type: "real_provider",
          environment: "development",
          database_profile: "cloud",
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
    if (path === "/api/runs") return route.fulfill({ json: [run] });
    if (path === `/api/runs/${id}`) return route.fulfill({ json: run });
    if (path.endsWith("/events"))
      return route.fulfill({
        contentType: "text/event-stream",
        body: `id: 1\ndata: ${JSON.stringify({ sequence: 1, event_type: "run_finished", emitted_at: run.created_at, payload: { status: "completed" } })}\n\n`,
      });
    return route.fulfill({ status: 404 });
  });
  await page.goto("/");
  await page.getByRole("button", { name: /Run history/ }).click();
  await page.locator(".history-list button").first().click();
  await expect(
    page.getByRole("heading", { name: "Validated analyst briefing" }),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Knowledge & source citations" }),
  ).toBeVisible();
  await page.getByText("Revenue contract · version 1", { exact: true }).click();
  await expect(
    page.getByText("Successful refunds reduce revenue on the refund date.", {
      exact: true,
    }),
  ).toBeVisible();
  await expect(
    page.getByText("No live LLM calls.", { exact: false }),
  ).toHaveCount(0);
  await page.getByRole("tab", { name: "Execution graph" }).click();
  await expect(
    page.getByText("Planner · NVIDIA", { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByText("Research · accepted", { exact: true }),
  ).toBeVisible();
});
