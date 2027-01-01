import { expect, test } from "@playwright/test";

// One dispatcher's day, against the real API. Only two things are faked: map
// tiles (no outside calls) and the 409, which needs two requests in the same
// instant and is covered for real by backend/apps/assignments/tests.
test("start page example, guided path, conflicts, fleet plan, copilot, sign out", async ({ page }) => {
  const problems: string[] = [];
  page.on("pageerror", (e) => problems.push(e.message));
  page.on("console", (m) => {
    // The 400, 409 and 503 below are expected; the browser logs each one.
    if (m.type() === "error" && !/status of (400|409|503)|\[HaulRank API\] error response/.test(m.text())) {
      problems.push(m.text());
    }
  });
  await page.route("https://tile.openstreetmap.org/**", (r) => r.fulfill({ status: 204 }));

  await page.goto("/map");
  await expect(page).toHaveURL(/\/login$/);
  await page.goto("/login?expired=1");
  await expect(page.getByRole("alert")).toContainText("Your session expired");

  // The public start page: a working example before any sign-in.
  const example = page.getByRole("region", { name: "Try it with sample loads" });
  const first = example.getByRole("listitem").first();
  await expect(first).toContainText("Load B");
  await expect(example.getByRole("status")).toContainText("Load A pays $100 more");
  await example.getByLabel("The truck is in").selectOption("Oklahoma City");
  await expect(first).toContainText("Load A");
  await example.getByLabel(/Driver can still drive/).fill("4");
  await expect(example.getByRole("status")).toContainText("None of these loads fits");

  await page.getByRole("button", { name: "Open the demo" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Loads" })).toBeVisible();

  // The guided path follows what the user really does.
  const tour = page.getByRole("complementary", { name: "Guided tour" });
  await expect(tour).toContainText("Step 1 of 6");
  await tour.getByRole("button", { name: "Show me" }).press("Enter");
  await expect(page.locator('[data-guide="rank"] button')).toBeFocused();
  await page.keyboard.press("Enter");
  const table = page.getByRole("table", { name: "Ranked loads" });
  await expect(table.getByRole("row").nth(1)).toBeVisible();

  await expect(tour).toContainText("Step 2 of 6");
  await page.getByRole("button", { name: /^Compare with load #/ }).click();
  await expect(page.getByRole("table", { name: /against load/ })).toContainText("Left after fuel");
  await expect(tour).toContainText("Step 3 of 6");

  // Why: the score in parts, with a text alternative, and the written version.
  await page.getByRole("button", { name: /^Why load #\d+\?$/ }).first().click();
  const why = page.getByRole("region", { name: /^Why load/ });
  await expect(why.getByRole("img", { name: /Pay \d+ of 30, Empty miles \d+ of 25, Fuel \d+ of 20/ })).toBeVisible();
  await why.getByRole("button", { name: /^Empty miles/ }).click();
  await expect(why.getByText(/with no cargo|already at the pickup/)).toBeVisible();
  await expect(why.getByRole("heading", { name: "In words" })).toBeVisible();

  // Offer the selected load.
  const offered = (await why.getByRole("heading", { level: 2 }).textContent())!.match(/\d+/)![0];
  await why.getByRole("button", { name: `Offer load #${offered}` }).click();
  await expect(page.getByRole("status").filter({ hasText: `Load #${offered} offered` })).toBeVisible();
  await expect(why.getByText(/Offered, truck #/)).toBeVisible();
  await expect(tour).toContainText("Step 4 of 6");

  // Lost race: the server answers 409.
  await page.route("**/api/assignments/", (r) =>
    r.request().method() === "POST"
      ? r.fulfill({
          status: 409,
          headers: { "Access-Control-Allow-Origin": "*" },
          json: { detail: "This load was just taken", code: "load_already_taken" },
        })
      : r.fallback(),
  );
  const offerButtons = table.getByRole("button", { name: /^Offer load/ });
  await offerButtons.first().click();
  await expect(page.getByRole("alert")).toContainText("This load was just taken");
  await page.unroute("**/api/assignments/");

  // Stale screen: someone else offers the load first, then we click Offer.
  const stale = (await offerButtons.first().getAttribute("aria-label"))!.match(/\d+/)![0];
  await page.evaluate(
    async ({ load }) => {
      const resource = performance.getEntriesByType("resource").find((e) => e.name.includes("/api/trucks/"))!;
      const base = new URL(resource.name).origin;
      const headers = { Authorization: `Bearer ${localStorage.getItem("access")}`, "Content-Type": "application/json" };
      const trucks = await (await fetch(`${base}/api/trucks/`, { headers })).json();
      await fetch(`${base}/api/assignments/`, { method: "POST", headers, body: JSON.stringify({ load, truck: trucks[0].id }) });
    },
    { load: Number(stale) },
  );
  await table.getByRole("button", { name: `Offer load #${stale}` }).click();
  await expect(page.getByRole("alert")).toContainText("Load already assigned");

  // Advance the first offer to dispatched.
  await page.getByRole("link", { name: "Assignments", exact: true }).click();
  const card = (column: string) =>
    page.getByRole("region", { name: column, exact: true }).getByRole("listitem").filter({ hasText: `Load #${offered} ·` });
  await card("Offered").getByRole("button", { name: "Mark accepted" }).click();
  await card("Accepted").getByRole("button", { name: "Mark dispatched" }).click();
  await expect(card("Dispatched")).toBeVisible();

  // The demo account moves its own truck; every fix is flagged simulated.
  await tour.getByRole("link", { name: "Go to Map" }).click();
  await expect(page.getByRole("region", { name: "Truck map" })).toBeVisible();
  await page.getByRole("button", { name: "Play the drive" }).click();
  await expect(page.getByText("simulated", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Confirm delivered" }).click();
  await expect(page.getByRole("status").filter({ hasText: `Load #${offered} marked delivered` })).toBeVisible();
  await expect(tour).toContainText("That is the whole job");
  // Finished is remembered, and the tour can be started again.
  await page.reload();
  await tour.getByRole("button", { name: "Done" }).click();
  await page.reload();
  await expect(page.getByRole("region", { name: "Truck map" })).toBeVisible();
  await expect(tour).toHaveCount(0);
  await page.getByRole("button", { name: "Tour" }).click();
  await expect(tour).toContainText("Step 1 of 6");
  await tour.getByRole("button", { name: "End tour" }).click();
  await page.getByRole("link", { name: "Assignments", exact: true }).click();
  await expect(card("Delivered")).toBeVisible();

  await page.getByRole("link", { name: "Fleet plan" }).click();
  await page.getByRole("button", { name: "Optimize fleet" }).click();
  await expect(page.getByRole("table", { name: "Planned loads" })).toBeVisible();
  await expect(page.getByRole("table", { name: "Driver compliance" })).toBeVisible();

  await page.getByRole("link", { name: "Copilot" }).click();
  await page.getByRole("button", { name: "Ask", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText("The copilot is not available right now");

  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/login$/);
  await page.goto("/");
  await expect(page).toHaveURL(/\/login$/);
  expect(problems).toEqual([]);
});
