import { expect, test } from "@playwright/test";

const screens = [
  ["/", "Ideas"],
  ["/ideas/new", "New idea"],
  ["/ideas/demo/overview", "Idea overview"],
  ["/ideas/demo/clarification", "Clarification"],
  ["/ideas/demo/research", "Research"],
  ["/ideas/demo/differentiation", "Differentiation"],
  ["/ideas/demo/findings/finding-1", "Finding discussion"],
  ["/ideas/demo/improvements", "Improvements"],
  ["/ideas/demo/revision-review", "Revision review"],
  ["/ideas/demo/compare", "Version comparison"],
  ["/ideas/demo/validation", "Validation plan"],
  ["/settings/models", "Model settings"],
  ["/runs/demo/activity", "Activity"],
] as const;

test("all Phase 1 screens are directly reachable and labeled as mock content", async ({ page }) => {
  for (const [path, title] of screens) {
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1, name: title })).toBeVisible();
    if (path !== "/" && path !== "/ideas/new") {
      await expect(page.getByText("Mock data", { exact: true })).toBeVisible();
    }
  }
});

test("shared control previews loading, empty, partial, error, paused, resumed, and saved states", async ({ page }) => {
  await page.goto("/ideas/demo/overview");
  const state = page.getByLabel("Preview screen state");

  await state.selectOption("loading");
  await expect(page.getByLabel("Loading sample screen")).toBeVisible();
  await state.selectOption("empty");
  await expect(page.getByRole("heading", { name: "Nothing here yet" })).toBeVisible();
  await state.selectOption("partial");
  await expect(page.getByRole("status")).toContainText("Partial sample result");
  await state.selectOption("error");
  await expect(page.getByText("Could not load this sample view", { exact: true })).toBeVisible();
  await state.selectOption("paused");
  await expect(page.getByRole("status")).toContainText("Demo run paused");
  await state.selectOption("resumed");
  await expect(page.getByRole("status")).toContainText("Demo run resumed");
  await state.selectOption("saved");
  await expect(page.getByRole("status")).toContainText("Saved in this demo view");
});

test("reduced-motion preference shortens decorative animation", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/ideas/demo/overview");
  await page.getByLabel("Preview screen state").selectOption("loading");
  const durationSeconds = await page.locator(".animate-pulse").first().evaluate((element) =>
    Number.parseFloat(getComputedStyle(element).animationDuration),
  );
  expect(durationSeconds).toBeLessThanOrEqual(0.00001);
});

test("keyboard can reach the skip link and navigate to main content", async ({ page }) => {
  await page.goto("/");
  await page.keyboard.press("Tab");
  await expect(page.locator(":focus")).toHaveText("Skip to main content");
  await page.keyboard.press("Enter");
  await expect(page.locator("#main-content")).toBeVisible();
});

test("same-origin API proxy forwards requests to FastAPI with a request ID", async ({ request }) => {
  const response = await request.get("/api/v1/health");
  expect(response.ok()).toBe(true);
  expect(response.headers()["x-request-id"]).toMatch(/^[A-Za-z0-9._-]{1,64}$/);
  await expect(response).toBeOK();
  expect(await response.json()).toEqual({ status: "ok", service: "devia-api" });
});

test("model settings reads redacted provider status through the same-origin API", async ({ page }) => {
  await page.goto("/settings/models");
  await expect(page.getByRole("heading", { level: 1, name: "Model settings" })).toBeVisible();
  await expect(page.getByText("No model providers are configured.", { exact: false })).toBeVisible();

  const response = await page.request.get("/api/v1/settings/providers");
  expect(response.ok()).toBe(true);
  expect(await response.json()).toEqual([]);
  const visibleSettings = await page.locator("body").innerText();
  expect(visibleSettings).not.toContain("OPENAI_API_KEY");
});

test("ideas save, reopen, and edit without changing the original snapshot", async ({ page }) => {
  const title = `Phase 4 idea ${Date.now()}`;
  await page.goto("/");
  await page.getByRole("link", { name: "New idea" }).first().click();
  await page.getByRole("textbox", { name: "Idea title" }).fill(title);
  await page.getByRole("textbox", { name: "Description" }).fill("A first draft to preserve.");
  await page.getByRole("textbox", { name: "Category or type (optional)" }).fill("student service");
  await page.getByRole("checkbox", { name: "I’m not sure yet" }).first().check();
  const createResponsePromise = page.waitForResponse((response) =>
    response.url().endsWith("/api/v1/ideas") && response.request().method() === "POST",
  );
  await page.getByRole("button", { name: "Save idea" }).click();
  const createResponse = await createResponsePromise;
  expect(createResponse.ok()).toBe(true);
  const createdIdea = await createResponse.json();
  const ideaId = createdIdea.id as string;

  await expect(page.getByRole("heading", { level: 1, name: "Edit idea" })).toBeVisible();
  await expect(page.getByRole("textbox", { name: "Idea title" })).toHaveValue(title);
  await page.getByRole("link", { name: "Ideas" }).first().click();
  await expect(page.getByRole("heading", { name: title })).toBeVisible();
  await page.locator(`a[href="/ideas/${ideaId}/edit"]`).click();
  await page.getByRole("textbox", { name: "Description" }).fill("A revised working draft.");
  await page.getByRole("button", { name: "Save draft" }).click();
  await expect(page.getByRole("status")).toContainText("The original version is unchanged");

  const versionsResponse = await page.request.get(`/api/v1/ideas/${ideaId}/versions`);
  expect(versionsResponse.ok()).toBe(true);
  const versions = await versionsResponse.json();
  expect(versions).toHaveLength(1);
  expect(versions[0].kind).toBe("original");
  expect(versions[0].snapshot.description).toBe("A first draft to preserve.");
  expect(versions[0].snapshot.context.customer.certainty).toBe("not_sure");
});

test("TC-FR01-02 identifies missing title and description before submitting", async ({ page }) => {
  let submissions = 0;
  await page.route("**/api/v1/ideas", async (route) => {
    if (route.request().method() === "POST") submissions += 1;
    await route.continue();
  });
  await page.goto("/ideas/new");
  const title = page.getByRole("textbox", { name: "Idea title" });
  const description = page.getByRole("textbox", { name: "Description" });

  await description.fill("A service that helps university students.");
  await page.getByRole("button", { name: "Save idea" }).click();
  expect(await title.evaluate((element) => (element as HTMLInputElement).validity.valueMissing)).toBe(true);
  expect(submissions).toBe(0);

  await title.fill("Campus service");
  await description.fill("");
  await page.getByRole("button", { name: "Save idea" }).click();
  expect(await description.evaluate((element) => (element as HTMLTextAreaElement).validity.valueMissing)).toBe(true);
  expect(submissions).toBe(0);
});

test("TC-FR02-01 saves and restores every known context field", async ({ page }) => {
  const title = `TC-FR02-01 context ${Date.now()}`;
  await page.goto("/ideas/new");
  await page.getByRole("textbox", { name: "Idea title" }).fill(title);
  await page.getByRole("textbox", { name: "Description" }).fill("Meal delivery for university students.");
  await page.getByRole("textbox", { name: "Target customer or user" }).fill("University students");
  await page.getByRole("textbox", { name: "City, region, or country" }).fill("Islamabad, Pakistan");
  await page.getByLabel("Budget amount").fill("200000");
  await page.getByLabel("Budget currency").fill("PKR");
  await page.getByRole("textbox", { name: "Goal or intended outcome" }).fill("Serve 100 students");
  await page.getByRole("textbox", { name: "Current stage" }).fill("Pilot planning");
  await page.getByRole("textbox", { name: "Available skills and resources" }).fill("Two riders");
  await page.getByRole("textbox", { name: "Constraints (time, access, regulation, or technology)" }).fill("Limited delivery hours");

  const responsePromise = page.waitForResponse((response) => response.url().endsWith("/api/v1/ideas") && response.request().method() === "POST");
  await page.getByRole("button", { name: "Save idea" }).click();
  const created = await (await responsePromise).json();
  await page.waitForURL(new RegExp(`/ideas/${created.id}/edit`));
  await page.getByRole("link", { name: "Ideas" }).first().click();
  await page.getByRole("heading", { name: title }).waitFor({ state: "visible" });
  await page.locator(`a[href="/ideas/${created.id}/edit"]`).click();

  await expect(page.getByRole("textbox", { name: "Target customer or user" })).toHaveValue("University students");
  await expect(page.getByRole("textbox", { name: "City, region, or country" })).toHaveValue("Islamabad, Pakistan");
  await expect(page.locator('input[aria-label="Budget amount"]:visible')).toHaveValue("200000");
  await expect(page.locator('input[aria-label="Budget currency"]:visible')).toHaveValue("PKR");
  await expect(page.getByRole("textbox", { name: "Goal or intended outcome" })).toHaveValue("Serve 100 students");
  await expect(page.getByRole("textbox", { name: "Current stage" })).toHaveValue("Pilot planning");
  await expect(page.getByRole("textbox", { name: "Available skills and resources" })).toHaveValue("Two riders");
  await expect(page.getByRole("textbox", { name: "Constraints (time, access, regulation, or technology)" })).toHaveValue("Limited delivery hours");
});

test("TC-FR02-02 preserves an unknown budget as not-sure after reopen", async ({ page }) => {
  const title = `TC-FR02-02 budget ${Date.now()}`;
  await page.goto("/ideas/new");
  await page.getByRole("textbox", { name: "Idea title" }).fill(title);
  await page.getByRole("textbox", { name: "Description" }).fill("A service with an undecided budget.");
  await page.getByRole("textbox", { name: "Target customer or user" }).fill("University students");
  await page.getByRole("textbox", { name: "City, region, or country" }).fill("Islamabad, Pakistan");
  await page.getByRole("checkbox", { name: "I’m not sure yet" }).nth(2).check();

  const responsePromise = page.waitForResponse((response) => response.url().endsWith("/api/v1/ideas") && response.request().method() === "POST");
  await page.getByRole("button", { name: "Save idea" }).click();
  const created = await (await responsePromise).json();
  await page.waitForURL(new RegExp(`/ideas/${created.id}/edit`));
  await expect(page.getByRole("checkbox", { name: "I’m not sure yet" }).nth(2)).toBeChecked();
  await expect(page.locator('input[aria-label="Budget amount"]:visible')).toBeDisabled();
  await expect(page.locator('input[aria-label="Budget amount"]:visible')).toHaveValue("");

  const reopened = await page.request.get(`/api/v1/ideas/${created.id}`);
  const body = await reopened.json();
  expect(body.context.budget).toEqual({ amount: null, currency: null, certainty: "not_sure" });
});

test("TC-FR14-02 shows a not-found message for a missing idea", async ({ page }) => {
  await page.goto("/ideas/00000000-0000-4000-8000-000000000000/edit");
  await expect(page.getByRole("alert").filter({ hasText: "Not Found" })).toContainText("Not Found");
  await expect(page.getByRole("alert").filter({ hasText: "Not Found" }).getByRole("link", { name: "Back to ideas" })).toBeVisible();
  await expect(page.getByRole("textbox", { name: "Idea title" })).toHaveCount(0);
});

test("idea form explains safe validation feedback when a known budget is incomplete", async ({ page }) => {
  await page.route("**/api/v1/ideas", async (route) => {
    if (route.request().method() !== "POST") return route.continue();
    await route.fulfill({
      status: 422,
      contentType: "application/json",
      body: JSON.stringify({
        error: {
          code: "invalid_input",
          message: "Request validation failed.",
          details: { issues: [{ location: ["body", "context", "budget"], type: "value_error" }] },
        },
        request_id: "safe-validation-test",
      }),
    });
  });

  await page.goto("/ideas/new");
  await page.getByRole("textbox", { name: "Idea title" }).fill("Samosa cart");
  await page.getByRole("textbox", { name: "Description" }).fill("A small local cart selling fresh samosas.");
  await page.getByRole("button", { name: "Save idea" }).click();

  const alert = page.getByRole("alert").filter({ hasText: "Please check your idea details." });
  await expect(alert).toContainText("enter both an amount and a 3-letter currency");
  await expect(alert).not.toContainText("Request validation failed.");
  await expect(page.getByRole("textbox", { name: "Idea title" })).toHaveValue("Samosa cart");
});

test("clarification saves an answer, not-sure, and skip as distinct context choices", async ({ page }) => {
  const title = `Phase 10 intake ${Date.now()}`;
  await page.goto("/ideas/new");
  await page.getByRole("textbox", { name: "Idea title" }).fill(title);
  await page.getByRole("textbox", { name: "Description" }).fill("A neighborhood tool library.");
  const createResponsePromise = page.waitForResponse((response) =>
    response.url().endsWith("/api/v1/ideas") && response.request().method() === "POST",
  );
  await page.getByRole("button", { name: "Save idea" }).click();
  const created = await (await createResponsePromise).json();
  const ideaId = created.id as string;

  await page.getByRole("link", { name: "Review missing context" }).click();
  await expect(page.getByRole("heading", { name: "A few details can make the next steps more useful" })).toBeVisible();
  await expect(page.getByText("5 questions · maximum 5 per round")).toBeVisible();
  await page.getByRole("button", { name: "Answer" }).nth(0).click();
  await page.getByRole("textbox", { name: "Answer 1" }).fill("Nearby residents");
  await page.getByRole("button", { name: "I’m not sure" }).nth(1).click();
  await page.getByRole("button", { name: "Skip this question" }).nth(2).click();
  await page.getByRole("button", { name: "Skip this question" }).nth(3).click();
  await page.getByRole("button", { name: "Skip this question" }).nth(4).click();
  await page.getByRole("button", { name: "Save answers" }).click();
  await expect(page.getByRole("status")).toContainText("saved with the idea context");
  await expect(page.getByRole("button", { name: "Answers saved" })).toBeDisabled();

  const reopened = await (await page.request.get(`/api/v1/ideas/${ideaId}`)).json();
  expect(reopened.context.customer).toEqual({ value: "Nearby residents", certainty: "known" });
  expect(reopened.context.goal).toEqual({ value: null, certainty: "not_sure" });
  expect(reopened.context.region).toEqual({ value: null, certainty: "unset" });
  const versions = await (await page.request.get(`/api/v1/ideas/${ideaId}/versions`)).json();
  expect(versions[0].snapshot.context.customer.certainty).toBe("unset");

  await page.getByRole("link", { name: "Continue" }).click();
  await expect(page.getByRole("heading", { name: "Understand the idea from the information you provided" })).toBeVisible();
  await page.getByRole("button", { name: "Analyze draft" }).click();
  await expect(page.getByRole("heading", { name: "Waiting for model setup" })).toBeVisible();
  await expect(page.getByText("No model completed this analysis", { exact: false })).toBeVisible();
});

test("analysis UI renders validated findings and the producing model", async ({ page }) => {
  const created = await page.request.post("/api/v1/ideas", {
    headers: { "Idempotency-Key": `analysis-ui-${Date.now()}` },
    data: {
      title: "Neighborhood repair circle",
      description: "A weekly repair meetup where residents share tools and practical skills.",
    },
  });
  expect(created.ok()).toBe(true);
  const idea = await created.json();
  const result = {
    evaluation_id: "evaluation-ui-analysis",
    idea_id: idea.id,
    draft_revision: 1,
    status: "completed",
    assessment_incomplete: false,
    input_fingerprint: "a".repeat(64),
    findings: [{
      id: "finding-ui-analysis",
      finding_type: "concern",
      title: "Repeat attendance is unverified",
      explanation: "The draft does not establish whether residents will return for later meetups.",
      why_it_matters: "Repeat attendance affects the usefulness of shared tools and volunteers.",
      confidence: 0.78,
      impact: "medium",
      basis: "ai_assessment",
      source_ids: [],
      status: "open",
      provenance: { basis: "ai_assessment" },
    }],
    limitations: [],
    provider_id: "local-test-provider",
    model_id: "analysis-test-model",
  };
  await page.route(`**/api/v1/ideas/${idea.id}/analysis`, async (route) => {
    if (route.request().method() === "GET") {
      await route.fulfill({
        status: 404,
        json: { error: { code: "not_found", message: "No analysis is saved", details: null }, request_id: "analysis-ui" },
      });
      return;
    }
    await route.fulfill({ status: 200, json: result });
  });

  await page.goto(`/ideas/${idea.id}/overview`);
  await page.getByRole("button", { name: "Analyze draft" }).click();
  await expect(page.getByRole("heading", { name: result.findings[0].title })).toBeVisible();
  await expect(page.getByText("Generated by local-test-provider · analysis-test-model")).toBeVisible();
  await expect(page.getByText("Repeat attendance affects the usefulness of shared tools and volunteers.")).toBeVisible();
});

test("full evaluation entry pauses for clarification, then opens persisted activity", async ({ page }) => {
  const created = await page.request.post("/api/v1/ideas", {
    headers: { "Idempotency-Key": `full-evaluation-ui-${Date.now()}` },
    data: { title: "Neighborhood tool share", description: "A local tool lending group." },
  });
  expect(created.ok()).toBe(true);
  const idea = await created.json();
  const evaluationId = "evaluation-full-ui";
  const roundId = "clarification-full-ui";
  const questionId = "question-full-ui";

  await page.route(`**/api/v1/ideas/${idea.id}/evaluations`, async (route) => {
    await route.fulfill({ status: 202, json: {
      evaluation_id: evaluationId,
      thread_id: "thread-full-ui",
      status: "waiting_for_clarification",
      completed_nodes: ["load_idea", "context_check"],
      pending_interrupt: { stage: "clarification", round_id: roundId },
      idea_id: idea.id,
      pause_stage: "clarification",
      workflow_mode: "evaluation",
    } });
  });
  await page.route(`**/api/v1/ideas/${idea.id}/clarifications`, async (route) => {
    await route.fulfill({ status: 200, json: {
      id: roundId,
      idea_id: idea.id,
      status: "open",
      questions: [{ question_id: questionId, field_key: "customer", prompt: "Who will use it?", why_it_matters: "It helps focus the pilot." }],
      answers: [],
    } });
  });
  await page.route(`**/api/v1/evaluations/${evaluationId}/clarifications`, async (route) => {
    expect(route.request().postDataJSON()).toMatchObject({ round_id: roundId, answers: [{ question_id: questionId, choice: "not_sure" }] });
    await route.fulfill({ status: 200, json: {
      evaluation_id: evaluationId,
      thread_id: "thread-full-ui",
      status: "waiting_for_user",
      completed_nodes: ["load_idea", "context_check", "analysis"],
      pending_interrupt: { stage: "human_review" },
      idea_id: idea.id,
      pause_stage: "human_review",
      workflow_mode: "evaluation",
    } });
  });
  await page.route(`**/api/v1/evaluations/${evaluationId}`, async (route) => {
    await route.fulfill({ status: 200, json: {
      evaluation_id: evaluationId, idea_id: idea.id, status: "waiting_for_user",
      current_node: "human_review", budget: { workflow_mode: "evaluation", pause_stage: "human_review" },
      dispatch_count: 1, created_at: "2026-12-06T10:00:00Z", updated_at: "2026-12-06T10:01:00Z",
    } });
  });
  await page.route(`**/api/v1/evaluations/${evaluationId}/usage`, async (route) => {
    await route.fulfill({ status: 200, json: {
      evaluation_id: evaluationId, status: "waiting_for_user", dispatch_count: 0,
      input_tokens: null, output_tokens: null, token_total_is_partial: false,
      search_calls: 0, extraction_calls: 0, model_calls: [], tool_calls: [],
    } });
  });
  await page.route(`**/api/v1/evaluations/${evaluationId}/events**`, async (route) => {
    await route.fulfill({ status: 200, json: { evaluation_id: evaluationId, next_after: 0, has_more: false, events: [] } });
  });

  await page.goto(`/ideas/${idea.id}/overview`);
  await page.getByRole("button", { name: "Run full evaluation" }).click();
  await expect(page).toHaveURL(new RegExp(`/ideas/${idea.id}/clarification\\?evaluationId=${evaluationId}`));
  await expect(page.getByText("Who will use it?")).toBeVisible();
  await page.getByRole("button", { name: "I’m not sure" }).click();
  await page.getByRole("button", { name: "Save answers" }).click();
  await expect(page).toHaveURL(`/runs/${evaluationId}/activity`);
  await expect(page.getByText("Current step: human review.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Continue workflow" })).toBeVisible();
});

test("configured Gemini provider completes analysis, revision, and scoring through the UI", async ({ page }) => {
  test.skip(
    process.env.DEVIA_LIVE_GEMINI_SMOKE !== "true",
    "Opt-in live-provider smoke test; requires a configured Gemini key in the local backend environment.",
  );

  const created = await page.request.post("/api/v1/ideas", {
    headers: { "Idempotency-Key": `live-gemini-smoke-${Date.now()}` },
    data: {
      title: "QA sample: neighborhood repair workshop",
      description: "A weekly, low-cost repair workshop for nearby residents. It will start with two volunteer repairers, a donated room at the local library, a sign-up form, and a small set of shared hand tools. The first goal is to host three sessions and learn whether residents attend, bring repairable items, and return. The open questions are volunteer capacity, tool safety, insurance, and how to cover replacement supplies.",
      context: {
        customer: { value: "Nearby residents", certainty: "known" },
        goal: { value: "Test repeat attendance over three weekly sessions", certainty: "known" },
        region: { value: "A local library", certainty: "known" },
      },
    },
  });
  expect(created.ok()).toBe(true);
  const idea = await created.json();

  await page.goto(`/ideas/${idea.id}/overview`);
  const analysisResponsePromise = page.waitForResponse((response) =>
    response.url().endsWith(`/api/v1/ideas/${idea.id}/analysis`) &&
    response.request().method() === "POST",
  );
  await page.getByRole("button", { name: "Analyze draft" }).click();
  const analysisResponse = await analysisResponsePromise;
  expect(analysisResponse.ok()).toBe(true);
  const analysis = await analysisResponse.json();
  expect(["completed", "incomplete"]).toContain(analysis.status);
  expect(analysis.provider_id).toBe("gemini");
  expect(analysis.model_id).toBe("gemini-3.1-flash-lite");
  expect(Array.isArray(analysis.findings)).toBe(true);
  await expect(page.getByText("Generated by gemini · gemini-3.1-flash-lite")).toBeVisible();

  await page.goto(`/ideas/${idea.id}/improvements`);
  const improvementsResponsePromise = page.waitForResponse((response) =>
    response.url().endsWith(`/api/v1/ideas/${idea.id}/improvements`) &&
    response.request().method() === "POST",
  );
  await page.getByRole("button", { name: "Generate suggestions" }).click();
  const improvementsResponse = await improvementsResponsePromise;
  expect(improvementsResponse.ok()).toBe(true);
  const improvements = await improvementsResponse.json();
  if (improvements.status !== "completed") {
    const usageResponse = await page.request.get(
      `/api/v1/evaluations/${improvements.evaluation_id}/usage`,
    );
    const usage = await usageResponse.json();
    console.log("Gemini improvement diagnostics", JSON.stringify({
      status: improvements.status,
      limitation: improvements.limitation,
      dispatch_count: usage.dispatch_count,
      calls: usage.model_calls.map((call: { provider: string; model: string; outcome: string; error_kind: string | null }) => ({
        provider: call.provider,
        model: call.model,
        outcome: call.outcome,
        error_kind: call.error_kind,
      })),
    }));
  }
  expect(improvements.status).toBe("completed");
  expect(improvements.provider_id).toBe("gemini");
  expect(improvements.model_id).toBe("gemini-3.1-flash-lite");
  expect(improvements.improvements.length).toBeGreaterThan(0);
  await expect(page.getByText("gemini · gemini-3.1-flash-lite").first()).toBeVisible();

  await page.getByRole("button", { name: "Accept", exact: true }).first().click();
  await expect(page.locator('div[role="status"]').filter({ hasText: "Saved accepted decision" })).toBeVisible();
  await page.getByRole("button", { name: "Review selected changes" }).click();
  await expect(page.getByRole("heading", { name: "Draft review · not yet confirmed" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Exact selected changes" })).toBeVisible();
  await page.getByRole("button", { name: "Confirm and save version" }).click();
  await expect(page.getByRole("heading", { name: "Confirmed version saved" })).toBeVisible();

  await page.goto(`/ideas/${idea.id}/compare`);
  const rubricResponsePromise = page.waitForResponse((response) =>
    response.url().endsWith(`/api/v1/ideas/${idea.id}/rubric`) &&
    response.request().method() === "POST",
  );
  await page.getByRole("button", { name: "Score saved versions" }).click();
  const rubricResponse = await rubricResponsePromise;
  expect(rubricResponse.ok()).toBe(true);
  const rubric = await rubricResponse.json();
  expect(rubric.status).toBe("completed");
  expect(rubric.scores.length).toBeGreaterThanOrEqual(2);
  expect(rubric.scores[0].provider_id).toBe("gemini");
  expect(rubric.scores[0].model_id).toBe("gemini-3.1-flash-lite");
  for (const score of rubric.scores) expect(score.criteria).toHaveLength(5);
  await expect(page.getByText("Assessment by gemini · gemini-3.1-flash-lite")).toHaveCount(2);
});

test("checkpointed evaluation completes or pauses safely through the UI", async ({ page }) => {
  test.setTimeout(240_000);
  test.skip(
    process.env.DEVIA_LIVE_GEMINI_SMOKE !== "true",
    "Opt-in live workflow test; requires the configured Gemini key in the local backend environment.",
  );

  const created = await page.request.post("/api/v1/ideas", {
    headers: { "Idempotency-Key": `live-full-workflow-${Date.now()}` },
    data: {
      title: "QA sample: neighborhood repair workshop",
      description: "A weekly, low-cost repair workshop for nearby residents. Two volunteer repairers will use a donated library room and shared hand tools. Three sessions will test repeat attendance, repair demand, volunteer capacity, safety, insurance, and supply costs.",
      context: {
        customer: { value: "Nearby residents", certainty: "known" },
        region: { value: "A local library", certainty: "known" },
        budget: { amount: 100, currency: "USD", certainty: "known" },
        goal: { value: "Test repeat attendance across three sessions", certainty: "known" },
        stage: { value: "Planning a small pilot", certainty: "known" },
        skills_resources: { value: "Two volunteer repairers and shared hand tools", certainty: "known" },
        constraints: { value: "One donated room and a $100 supply budget", certainty: "known" },
      },
    },
  });
  expect(created.ok()).toBe(true);
  const idea = await created.json();

  await page.goto(`/ideas/${idea.id}/overview`);
  const startPromise = page.waitForResponse((response) =>
    response.url().endsWith(`/api/v1/ideas/${idea.id}/evaluations`) && response.request().method() === "POST",
    { timeout: 240_000 },
  );
  await page.getByRole("button", { name: "Run full evaluation" }).click();
  const started = await startPromise;
  expect(started.status()).toBe(202);
  const initial = await started.json();
  expect(initial.workflow_mode).toBe("evaluation");
  await expect(page).toHaveURL(new RegExp(`/runs/${initial.evaluation_id}/activity`));
  if (initial.status === "waiting_for_provider") {
    expect(initial.pause_stage).toBe("provider_setup");
    await expect(page.getByRole("link", { name: "Review model settings" })).toBeVisible();
    return;
  }
  expect(initial.status).toBe("waiting_for_user");
  await expect(page.getByRole("link", { name: "Review improvements" })).toBeVisible({ timeout: 60_000 });

  await page.goto(`/ideas/${idea.id}/improvements`);
  await expect(page.getByRole("button", { name: "Accept", exact: true }).first()).toBeVisible({ timeout: 60_000 });
  await page.getByRole("button", { name: "Accept", exact: true }).first().click();
  await expect(page.getByText("Saved accepted decision")).toBeVisible();

  await page.goto(`/runs/${initial.evaluation_id}/activity`);
  await page.getByRole("button", { name: "Continue workflow" }).click();
  await expect(page).toHaveURL(new RegExp(`/ideas/${idea.id}/revision-review`), { timeout: 90_000 });
  await expect(page.getByRole("heading", { name: "Draft review · not yet confirmed" })).toBeVisible();
  await page.getByRole("button", { name: "Confirm and save version" }).click();
  await expect(page.getByRole("heading", { name: "Confirmed version saved" })).toBeVisible({ timeout: 90_000 });

  const statusResponse = await page.request.get(`/api/v1/evaluations/${initial.evaluation_id}`);
  expect(statusResponse.ok()).toBe(true);
  const finalStatus = await statusResponse.json();
  expect(["completed", "waiting_for_provider"]).toContain(finalStatus.status);
  if (finalStatus.status === "waiting_for_provider") {
    expect(finalStatus.budget.pause_stage).toBe("provider_setup");
  }
  const eventsResponse = await page.request.get(`/api/v1/evaluations/${initial.evaluation_id}/events?after=0&limit=100`);
  expect(eventsResponse.ok()).toBe(true);
  const eventPage = await eventsResponse.json();
  const completedEvent = eventPage.events.some((event: { event_type: string }) => event.event_type === "workflow_completed");
  const finalScoringEvent = eventPage.events.find((event: { event_type: string; summary: Record<string, unknown> }) =>
    event.event_type === "workflow_node_completed" && event.summary.node === "confirmed_rubric",
  );
  expect(finalScoringEvent).toBeTruthy();
  const rubricResponse = await page.request.get(`/api/v1/ideas/${idea.id}/rubric`);
  expect(rubricResponse.ok()).toBe(true);
  const rubric = await rubricResponse.json();
  if (finalStatus.status === "completed") {
    expect(completedEvent).toBe(true);
    expect(rubric.status).toBe("completed");
    expect(rubric.scores).toHaveLength(2);
  } else {
    expect(completedEvent).toBe(false);
    expect(finalScoringEvent.summary.status).toBe("waiting_for_provider");
    expect(rubric.status).toBe("waiting_for_provider");
  }
  const versionsResponse = await page.request.get(`/api/v1/ideas/${idea.id}/versions`);
  expect(versionsResponse.ok()).toBe(true);
  expect((await versionsResponse.json()).map((version: { kind: string }) => version.kind)).toEqual(["original", "confirmed"]);
});

test("live research submits a query and renders saved source provenance", async ({ page }) => {
  const ideaResponse = await page.request.post("/api/v1/ideas", {
    headers: { "Idempotency-Key": `phase13-research-${Date.now()}` },
    data: { title: "Neighborhood bike share", description: "A shared bike service for nearby residents." },
  });
  expect(ideaResponse.ok()).toBe(true);
  const idea = await ideaResponse.json();
  const path = `**/api/v1/ideas/${idea.id}/research`;
  let submittedQuery = "";
  await page.route(path, async (route) => {
    if (route.request().method() === "GET") {
      await route.fulfill({ status: 404, json: { error: { code: "not_found", message: "No research has been saved", details: null }, request_id: "test" } });
      return;
    }
    submittedQuery = (route.request().postDataJSON() as { query: string }).query;
    await route.fulfill({
      status: 200,
      json: {
        evaluation_id: "evaluation-13",
        query_id: "query-13",
        status: "completed",
        message: "Sources were saved for review.",
        duplicate_count: 0,
        rejected_count: 0,
        contradictory_evidence_visible: false,
        budgets: { searches_remaining: 4, pages_used: 1, pages_limit: 10 },
        sources: [{
          id: "source-13", title: "Community bike hire", original_url: "https://example.org/bikes",
          canonical_url: "https://example.org/bikes", provider: "tavily",
          retrieved_at: "2026-12-06T10:00:00Z", published_at: "2026-12-01",
          extraction_status: "extracted", freshness_status: "fresh",
          excerpt: "A local public bike-share service.", content_sha256: "a".repeat(64),
          finding_ids: [], evidence_statuses: {},
        }],
      },
    });
  });

  await page.goto(`/ideas/${idea.id}/research`);
  const query = page.getByRole("textbox", { name: "Public research query" });
  await query.fill("community bike hire alternatives");
  await page.getByRole("button", { name: "Search sources" }).click();
  await expect(page.getByRole("heading", { name: "Community bike hire" })).toBeVisible();
  await expect(page.getByText("A local public bike-share service.")).toBeVisible();
  await expect(page.getByText("Retrieved", { exact: false })).toBeVisible();
  expect(submittedQuery).toBe("community bike hire alternatives");
});

test("differentiation saves explicit statuses with a source excerpt", async ({ page }) => {
  const ideaResponse = await page.request.post("/api/v1/ideas", {
    headers: { "Idempotency-Key": `phase13-diff-${Date.now()}` },
    data: { title: "Neighborhood bike share", description: "A shared bike service for nearby residents." },
  });
  expect(ideaResponse.ok()).toBe(true);
  const idea = await ideaResponse.json();
  const path = `**/api/v1/ideas/${idea.id}/differentiation`;
  const candidate = {
    source_id: "source-13", label: "Community bike hire", url: "https://example.org/bikes",
    snapshot_id: "snapshot-13", retrieved_at: "2026-12-06T10:00:00Z",
    excerpt: "Bikes are available for weekend rentals.", extraction_status: "extracted",
    freshness_status: "fresh",
  };
  const captured: { payload: { features: { key: string; entries: { source_id: string | null; status: string; value: string | null; evidence_snapshot_id: string | null }[] }[] } | null } = { payload: null };
  await page.route(path, async (route) => {
    if (route.request().method() === "GET") {
      await route.fulfill({ status: 200, json: { evaluation_id: "evaluation-13", idea_label: idea.title, candidates: [candidate], features: [] } });
      return;
    }
    captured.payload = route.request().postDataJSON() as typeof captured.payload;
    await route.fulfill({
      status: 200,
      json: {
        evaluation_id: "evaluation-13", idea_label: idea.title, candidates: [candidate],
        features: [{ key: "Weekend rentals", cells: [
          { source_id: null, subject_label: idea.title, status: "present", value: "Available for weekend trips", basis: "user_provided", evidence: null },
          { source_id: candidate.source_id, subject_label: candidate.label, status: "present", value: null, basis: "research", evidence: { snapshot_id: candidate.snapshot_id, title: candidate.label, url: candidate.url, retrieved_at: candidate.retrieved_at, excerpt: candidate.excerpt, extraction_status: candidate.extraction_status, freshness_status: candidate.freshness_status } },
        ] }],
      },
    });
  });

  await page.goto(`/ideas/${idea.id}/differentiation`);
  await page.getByRole("textbox", { name: "Feature to compare" }).fill("Weekend rentals");
  await page.getByRole("button", { name: "Add feature" }).click();
  await page.getByRole("combobox", { name: `Weekend rentals status for ${idea.title}` }).selectOption("present");
  await page.getByRole("textbox", { name: "User-provided value for Weekend rentals" }).fill("Available for weekend trips");
  await page.getByRole("combobox", { name: "Weekend rentals status for Community bike hire" }).selectOption("present");
  await page.getByRole("button", { name: "Save comparison" }).click();
  await expect(page.getByRole("status")).toContainText("Comparison saved with its source references");
  const sourceDetails = page.locator("summary:visible").filter({ hasText: "Source excerpt · fresh · extracted" });
  await expect(sourceDetails).toBeVisible();
  await sourceDetails.click();
  await expect(page.locator("p:visible").filter({ hasText: "Bikes are available for weekend rentals." })).toBeVisible();
  expect(captured.payload?.features[0].entries).toEqual([
    { source_id: null, status: "present", value: "Available for weekend trips", evidence_snapshot_id: null },
    { source_id: "source-13", status: "present", value: null, evidence_snapshot_id: "snapshot-13" },
  ]);
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});

test("finding discussion stays scoped and submits evidence with a versioned status decision", async ({ page }) => {
  const ideaResponse = await page.request.post("/api/v1/ideas", {
    headers: { "Idempotency-Key": `phase14-debate-${Date.now()}` },
    data: { title: "Community tool library", description: "A neighborhood service for shared tools." },
  });
  expect(ideaResponse.ok()).toBe(true);
  const idea = await ideaResponse.json();
  const finding = {
    id: "finding-14", finding_type: "concern", title: "Weekend access may be limited",
    explanation: "Local gardeners may not be able to rent tools during weekends.",
    why_it_matters: "Weekend access may affect adoption.", confidence: 0.7, impact: "medium",
    basis: "ai_assessment", source_ids: [], status: "open", provenance: { basis: "ai_assessment" },
  };
  await page.route(`**/api/v1/ideas/${idea.id}/analysis`, async (route) => {
    await route.fulfill({ status: 200, json: {
      evaluation_id: "evaluation-14", idea_id: idea.id, draft_revision: 1,
      status: "completed", assessment_incomplete: false, input_fingerprint: "a".repeat(64),
      findings: [finding], limitations: [], provider_id: "mock", model_id: "mock-model",
    } });
  });
  const evidence = {
    snapshot_id: "snapshot-14", title: "Weekend tool rental hours", url: "https://example.org/hours",
    retrieved_at: "2026-12-06T10:00:00Z", excerpt: "Weekend tool rentals are available.",
    support_status: "contradicting",
  };
  const initialDebate = {
    finding: { ...finding, revision_number: 1 }, thread_id: null, messages: [], history: [],
    available_evidence: [evidence],
  };
  let submitted: Record<string, unknown> | null = null;
  await page.route("**/api/v1/findings/finding-14/debate", async (route) => {
    if (route.request().method() === "GET") {
      await route.fulfill({ status: 200, json: initialDebate });
      return;
    }
    submitted = route.request().postDataJSON() as Record<string, unknown>;
    await route.fulfill({ status: 200, json: {
      finding: { ...finding, status: "dismissed", revision_number: 2 }, thread_id: "thread-14",
      messages: [
        { id: "message-user", speaker: "user", content: "This source confirms weekend tool access is available.", evidence_refs: [evidence.snapshot_id], created_at: "2026-12-06T10:01:00Z" },
        { id: "message-assistant", speaker: "assistant", content: "The finding status changed from open to dismissed at your request. The rationale and linked evidence are recorded as your decision.", evidence_refs: [evidence.snapshot_id], created_at: "2026-12-06T10:01:01Z" },
      ],
      history: [{ id: "revision-14", previous_status: "open", new_status: "dismissed", rationale: "The source confirms weekend availability.", source_refs: [evidence.snapshot_id], provenance: { basis: "user_provided" }, created_at: "2026-12-06T10:01:01Z" }],
      available_evidence: [evidence],
    } });
  });

  await page.goto(`/ideas/${idea.id}/overview`);
  await page.getByRole("link", { name: "Discuss this finding" }).click();
  await expect(page.getByRole("heading", { name: finding.title })).toBeVisible();
  await page.getByRole("textbox", { name: "Your message" }).fill("This source confirms weekend tool access is available.");
  await page.getByLabel(/Weekend tool rental hours/).check();
  await page.getByText("Request a finding status update").click();
  await page.getByLabel("New status").selectOption("dismissed");
  await page.getByLabel(/Rationale/).fill("The source confirms weekend availability.");
  await page.getByRole("button", { name: "Save discussion and status" }).click();
  await expect(page.getByRole("status")).toContainText("Discussion saved");
  await expect(page.getByText("The finding status changed from open to dismissed at your request.")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Finding history" })).toBeVisible();
  expect(submitted).toMatchObject({
    intent: "context", evidence_refs: [evidence.snapshot_id], proposed_status: "dismissed", expected_revision: 1,
  });
});

test("improvements require decisions and confirm only the selected revision draft", async ({ page }) => {
  const ideaResponse = await page.request.post("/api/v1/ideas", {
    headers: { "Idempotency-Key": `phase15-revision-${Date.now()}` },
    data: { title: "Neighborhood tool share", description: "A shared tool service for nearby gardeners." },
  });
  expect(ideaResponse.ok()).toBe(true);
  const idea = await ideaResponse.json();
  const suggestion = {
    id: "improvement-15", finding_id: "finding-15", related_finding_ids: ["finding-15"],
    title: "Offer weekend pickup", proposed_change: "Open a two-hour pickup slot on weekends.",
    expected_effect: "Make tools available outside weekday hours.", effort_estimate: "One volunteer shift; estimate only.",
    tradeoffs: ["Requires volunteer coverage"], assumptions: ["Volunteers can cover the slot"],
    evidence_refs: [], provenance: { basis: "ai_assessment", provider_id: "mock-provider", model_id: "mock-model" }, decision: null,
  };
  const batch = { id: "batch-15", evaluation_id: "evaluation-15", status: "completed", limitation: null, provider_id: "mock-provider", model_id: "mock-model", improvements: [suggestion] };
  const selectedChanges = [{
    improvement_id: suggestion.id, decision_id: "decision-15", finding_ids: [suggestion.finding_id],
    title: suggestion.title, proposed_change: suggestion.proposed_change, expected_effect: suggestion.expected_effect,
    effort_estimate: suggestion.effort_estimate, tradeoffs: suggestion.tradeoffs, assumptions: suggestion.assumptions,
    evidence_refs: [], decision: "accepted",
  }];
  let draft: Record<string, unknown> | null = null;
  await page.route(`**/api/v1/ideas/${idea.id}/improvements`, async (route) => {
    if (route.request().method() === "GET") {
      await route.fulfill({ status: 404, json: { error: { code: "not_found", message: "No saved improvements", details: null }, request_id: "test" } });
    } else {
      await route.fulfill({ status: 200, json: batch });
    }
  });
  await page.route("**/api/v1/improvements/improvement-15/decision", async (route) => {
    await route.fulfill({ status: 200, json: { ...suggestion, decision: { id: "decision-15", decision: "accepted", edited_text: null, rationale: null, revision_number: 1, decided_at: "2026-12-06T10:00:00Z" } } });
  });
  await page.route(`**/api/v1/ideas/${idea.id}/revision-drafts**`, async (route) => {
    if (route.request().method() === "GET") {
      if (draft) await route.fulfill({ status: 200, json: draft });
      else await route.fulfill({ status: 404, json: { error: { code: "not_found", message: "No revision draft", details: null }, request_id: "test" } });
      return;
    }
    const payload = route.request().postDataJSON() as { base_version_id: string; decision_ids: string[] };
    draft = {
      id: "revision-15", status: "draft", base_version_id: payload.base_version_id, base_version_number: 1,
      selected_decision_ids: payload.decision_ids, changes: selectedChanges,
      before: { title: idea.title, description: idea.description, idea_type: idea.idea_type, context: idea.context },
      after: { title: idea.title, idea_type: idea.idea_type, context: idea.context, description: `${idea.description}\n\nPlanned improvements:\n- ${suggestion.title}: ${suggestion.proposed_change}` },
      revision_number: 1, confirmed_version_id: null,
    };
    await route.fulfill({ status: 200, json: draft });
  });
  await page.route("**/api/v1/revision-drafts/revision-15/confirm", async (route) => {
    await route.fulfill({ status: 200, json: { draft: { ...(draft as object), status: "confirmed", confirmed_version_id: "version-15" }, confirmed_version_id: "version-15", version_number: 2, confirmed_at: "2026-12-06T10:10:00Z" } });
  });

  await page.goto(`/ideas/${idea.id}/improvements`);
  await page.getByRole("button", { name: "Generate suggestions" }).click();
  await expect(page.getByRole("heading", { name: suggestion.title })).toBeVisible();
  await page.getByRole("button", { name: "Accept" }).click();
  await expect(page.getByRole("status")).toContainText("Saved accepted decision");
  await page.getByRole("button", { name: "Review selected changes" }).click();
  await expect(page.getByRole("heading", { name: "Draft review · not yet confirmed" })).toBeVisible();
  await expect(page.getByText("Decision decision-15", { exact: false })).toBeVisible();
  await expect(page.getByText("Planned improvements:", { exact: false })).toBeVisible();
  await page.getByRole("button", { name: "Confirm and save version" }).click();
  await expect(page.getByRole("heading", { name: "Confirmed version saved" })).toBeVisible();
  await expect(page.getByText("Version 2 was saved.", { exact: false })).toBeVisible();
});

test("version comparison and validation screens show persisted rubric data", async ({ page }) => {
  const ideaResponse = await page.request.post("/api/v1/ideas", {
    headers: { "Idempotency-Key": `phase16-rubric-${Date.now()}` },
    data: { title: "Community tool library", description: "Share tools with nearby gardeners." },
  });
  expect(ideaResponse.ok()).toBe(true);
  const idea = await ideaResponse.json();
  const criterionKeys = ["customer_clarity", "differentiation", "feasibility", "budget_fit", "evidence_strength"];
  const versions = [
    { version_id: "version-original", version_number: 1, version_kind: "original" },
    { version_id: "version-confirmed", version_number: 2, version_kind: "confirmed" },
  ].map((version) => ({
    ...version,
    criteria: criterionKeys.map((criterion, index) => ({
      criterion, score: index === 3 ? null : [4, 3, 4, null, 2][index],
      explanation: `${criterion} assessment`, evidence_refs: [], what_improves: `Improve ${criterion}`,
    })),
    total_score: 3.25, formula_version: "readiness-mean-v1", provider_id: "mock-provider", model_id: "mock-model",
    validation_actions: [1, 2].map((index) => ({
      id: `${version.version_id}-action-${index}`, assumption: `Gardeners need shared tools (${index})`,
      low_cost_test: `Ask five gardeners about tool ${index}.`, expected_observation: "Record interest and likely borrowing frequency.",
      next_decision: "Trial tools named by at least three people.", evidence_refs: [], status: "proposed", created_at: "2026-12-06T10:00:00Z",
    })),
    limitations: [],
  }));
  const result = {
    run_id: "rubric-run-16", evaluation_id: "evaluation-16", status: "completed",
    formula_version: "readiness-mean-v1",
    formula_description: "Arithmetic mean of rated 1–5 criteria, rounded to two decimals. Not-enough-information criteria are excluded; if none are rated, the total is not available. This is an assessment, not a probability of success.",
    limitation: null, scores: versions,
  };
  let saved = false;
  await page.route(`**/api/v1/ideas/${idea.id}/rubric`, async (route) => {
    if (route.request().method() === "GET") {
      if (saved) {
        await route.fulfill({ status: 200, json: result });
        return;
      }
      await route.fulfill({ status: 404, json: { error: { code: "not_found", message: "No saved rubric", details: null }, request_id: "test" } });
      return;
    }
    saved = true;
    await route.fulfill({ status: 200, json: result });
  });

  await page.goto(`/ideas/${idea.id}/compare`);
  await page.getByRole("button", { name: "Score saved versions" }).click();
  await expect(page.getByRole("heading", { name: "Version readiness comparison" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Original version" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Confirmed version 2" })).toBeVisible();
  await expect(page.getByText("Not enough information", { exact: true })).toHaveCount(2);
  await expect(page.getByText(/not a probability of success/i)).toBeVisible();

  await page.goto(`/ideas/${idea.id}/validation`);
  await expect(page.getByRole("heading", { name: "Assumption-linked validation actions" })).toBeVisible();
  await expect(page.getByText("Ask five gardeners about tool 1.")).toHaveCount(2);
  await expect(page.getByText("Record interest and likely borrowing frequency.")).toHaveCount(4);
  await expect(page.getByText("Trial tools named by at least three people.")).toHaveCount(4);
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});

test("activity replays saved events and shows attempts without starting another evaluation", async ({ page }) => {
  let status = {
    evaluation_id: "evaluation-17", idea_id: "idea-17", status: "waiting_for_user",
    current_node: "human_review", budget: { model_dispatches_limit: 6, searches_remaining: 2 },
    dispatch_count: 2, created_at: "2026-12-06T10:00:00Z", updated_at: "2026-12-06T10:01:00Z",
  };
  let resumes = 0;
  const usage = {
    evaluation_id: "evaluation-17", status: "waiting_for_user", dispatch_count: 2,
    input_tokens: 100, output_tokens: 50, token_total_is_partial: false, search_calls: 1, extraction_calls: 1,
    model_calls: [
      { id: "call-a", attempt_number: 1, provider: "provider-a", model: "model-a", account_group: "account-a", outcome: "failed", error_kind: "rate_limited", latency_ms: 80, usage: {}, created_at: "2026-12-06T10:00:01Z" },
      { id: "call-b", attempt_number: 2, provider: "provider-b", model: "model-b", account_group: "account-b", outcome: "succeeded", error_kind: null, latency_ms: 120, usage: { input_tokens: 100, output_tokens: 50 }, created_at: "2026-12-06T10:00:02Z" },
    ],
    tool_calls: [{ id: "tool-a", tool_name: "tavily.search", outcome: "succeeded", latency_ms: 250, limits: { max_searches: 3, max_results: 10 }, created_at: "2026-12-06T10:00:03Z" }],
  };
  const eventPage = {
    evaluation_id: "evaluation-17", next_after: 1, has_more: false,
    events: [{ id: "event-17", sequence_number: 1, event_type: "analysis_waiting_for_provider", summary: { pause_reason: "provider_unavailable", attempt_count: 2 }, created_at: "2026-12-06T10:00:04Z" }],
  };
  await page.route("**/api/v1/evaluations/evaluation-17**", async (route) => {
    const url = new URL(route.request().url());
    if (url.pathname.endsWith("/resume")) {
      resumes += 1;
      status = { ...status, status: "running" };
      await route.fulfill({ status: 200, json: { evaluation_id: "evaluation-17", thread_id: "saved-thread", status: "resumed", completed_nodes: ["analysis"], work_result: null, pending_interrupt: null } });
    } else if (url.pathname.endsWith("/cancel")) {
      await route.fulfill({ status: 200, json: { evaluation_id: "evaluation-17", thread_id: "saved-thread", status: "cancelled", completed_nodes: ["analysis"], work_result: null, pending_interrupt: null } });
    } else if (url.pathname.endsWith("/events")) {
      const after = Number(url.searchParams.get("after") ?? 0);
      await route.fulfill({ status: 200, json: after < 1 ? eventPage : { ...eventPage, events: [], next_after: after } });
    } else if (url.pathname.endsWith("/usage")) {
      await route.fulfill({ status: 200, json: { ...usage, status: status.status } });
    } else {
      await route.fulfill({ status: 200, json: status });
    }
  });

  await page.goto("/runs/evaluation-17/activity");
  await expect(page.getByText("Current step: human review.")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Persisted progress events" })).toBeVisible();
  await expect(page.getByText("analysis waiting for provider", { exact: true })).toBeVisible();
  await expect(page.getByText("provider-b · model-b")).toBeVisible();
  await expect(page.getByText(/provider switched/)).toBeVisible();
  await expect(page.getByText("100 in · 50 out")).toBeVisible();
  expect(resumes).toBe(0);
  await page.getByRole("button", { name: "Continue workflow" }).click();
  await expect(page.getByText("Current step: human review.")).toBeVisible();
  expect(resumes).toBe(1);
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});

test("desktop and mobile layouts fit the viewport and mobile navigation works by keyboard and click", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/");
  await expect(page.getByRole("status")).toHaveCount(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await page.screenshot({ path: "test-results/phase1-desktop.png" });

  await page.setViewportSize({ width: 390, height: 844 });
  await page.reload();
  await expect(page.getByRole("status")).toHaveCount(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await expect(page.getByRole("navigation", { name: "Main navigation" })).toBeHidden();
  await page.screenshot({ path: "test-results/phase1-mobile.png" });
  await page.getByRole("button", { name: "Open navigation" }).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("navigation", { name: "Main navigation" })).toBeVisible();
  await page.getByRole("link", { name: "Research" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Research" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Open navigation" })).toBeVisible();
});
