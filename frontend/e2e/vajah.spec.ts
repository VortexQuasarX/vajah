import { expect, test } from "@playwright/test";

test("end-to-end family case creation, consent/interview, review handoff, claims, and PWA manifest", async ({
  page,
  request,
}) => {
  // 1. Offline PWA assets are served cleanly
  const manifestRes = await request.get("/manifest.webmanifest");
  expect(manifestRes.status()).toBe(200);
  const manifestJson = await manifestRes.json();
  expect(manifestJson.short_name).toBe("Vajah");

  const swRes = await request.get("/sw.js");
  expect(swRes.status()).toBe(200);

  // 2. Sign in as seeded family account
  await page.goto("/");
  await page.locator('input:not([type="password"])').first().fill("user_family");
  await page.locator('input[type="password"]').fill("user123");
  await page.locator("form").getByRole("button", { name: "Sign In" }).click();

  await expect(page.getByText(/Start a call with Vajah/i)).toBeVisible({ timeout: 15_000 });

  // 2b. Verify hands-free Voice Call screen (/call) loads cleanly and links to form fallback
  await page.getByRole("link", { name: /Start a call with Vajah/i }).click();
  await page.waitForURL(/\/call$/, { timeout: 15_000 });
  await expect(page.getByRole("heading", { name: "Talk with Vajah" })).toBeVisible();
  await page.getByRole("link", { name: "Fill a form instead" }).click();
  await page.waitForURL(/\/cases\/new$/, { timeout: 15_000 });

  // 3. Create a new English case
  await page.getByRole("button", { name: "English", exact: true }).click();
  await page.getByPlaceholder("e.g. Murugan S").fill("E2E Family Case");
  await page.getByRole("button", { name: /Start Interview/i }).click();

  await page.waitForURL(/\/cases\/[^/]+\/interview$/, { timeout: 15_000 });
  const match = page.url().match(/\/cases\/([^/]+)\/interview$/);
  expect(match).not.toBeNull();
  const caseId = match![1];

  // 4. Record oral consent and answer a symptom turn via text fallback
  const fallbackInput = page.getByPlaceholder(/Or type here/i);
  await expect(fallbackInput).toBeVisible({ timeout: 15_000 });

  await fallbackInput.fill("yes");
  await page.getByRole("button", { name: "Send text" }).click();
  await expect(page.getByText(/when did this sad passing happen/i)).toBeVisible({ timeout: 15_000 });

  await fallbackInput.fill("Three weeks ago he had high fever and cough for 3 days");
  await page.getByRole("button", { name: "Send text" }).click();
  await expect(page.getByText(/Three weeks ago he had high fever and cough/i)).toBeVisible({ timeout: 15_000 });
  await expect(page.getByText(/^[1-9]\d* \/ 18 filled$/)).toBeVisible({ timeout: 15_000 });

  // 5. Read-back review -> confirm -> hand off to health worker -> revoke
  await page.goto(`/cases/${caseId}/review`);
  const confirmBtn = page.getByRole("button", { name: /Yes, Everything is Correct/i });
  await expect(confirmBtn).toBeVisible({ timeout: 15_000 });
  await confirmBtn.click();

  await expect(page.getByText(/Confirmed by family/i)).toBeVisible({ timeout: 15_000 });
  const workerInput = page.getByLabel("Health worker username");
  await expect(workerInput).toBeVisible();
  await workerInput.fill("asha_rohtak");
  await page.getByRole("button", { name: "Hand off" }).click();

  await expect(page.getByText(/Handed off to asha_rohtak/i)).toBeVisible({ timeout: 15_000 });
  await page.reload();
  await expect(page.getByText(/Shared with/i)).toBeVisible({ timeout: 15_000 });
  await expect(page.getByText("asha_rohtak")).toBeVisible();

  await page.getByRole("button", { name: "Revoke" }).click();
  await expect(page.getByText(/Health worker handoff revoked/i)).toBeVisible({ timeout: 15_000 });

  // 6. Navigate to Benefits & Claims wizard
  await page.getByRole("link", { name: /Benefits & Claims/i }).click();
  await page.waitForURL(/\/cases\/[^/]+\/claims$/, { timeout: 15_000 });
  await expect(page.getByText(/Voice-First Benefits Assessment/i)).toBeVisible({ timeout: 15_000 });
});
