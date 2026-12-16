import { expect, test } from "@playwright/test";
import type { Page } from "@playwright/test";

async function start(page: Page) {
  await page.goto("/");
  await page.getByRole("button", { name: "Start a new profile" }).click();
  await expect(page.getByRole("heading", { name: "Your profile" })).toBeVisible();
}

async function addProfile(page: Page, skills: string, interests = "artificial intelligence") {
  await page.getByText("Detailed profile (optional)").click();
  await page.getByLabel("Roles").fill("Backend developer");
  await page.getByLabel("Add skills").fill(skills);
  await page.getByLabel("Add interests").fill(interests);
  await page.getByRole("button", { name: "Save profile" }).click();
  await page.getByRole("button", { name: "Refresh analysis" }).click();
}

test("discovery produces and restores a persisted plan", async ({ page }) => {
  await start(page);
  await addProfile(page, "Java, SQL");
  await page.getByRole("button", { name: "Explore career options" }).click();
  await expect(page.getByRole("heading", { name: "Choose a direction" })).toBeVisible();
  await page.getByRole("button", { name: /^Backend engineering/ }).click();
  await page.getByRole("button", { name: /^Roadmap/ }).click();
  await expect(page.getByRole("heading", { name: "A path toward Backend engineering" })).toBeVisible();
  await expect(page.locator(".roadmap li")).toHaveCount(4);
  await expect(page.locator(".source-list")).toContainText("not verified");
  await page.reload();
  await expect(page.getByRole("heading", { name: "A path toward Backend engineering" })).toBeVisible();
  await page.getByText("Detailed profile (optional)").click();
  await expect(page.getByLabel("Java")).toBeVisible();
});

test("one summary starts discovery with at least six options", async ({ page }) => {
  await start(page);
  const profile = page.getByRole("region", { name: "Your profile" });
  await expect(profile.locator("input:visible, textarea:visible")).toHaveCount(1);
  await page.getByLabel("About you").fill("I build Java services and enjoy environmental data.");
  await page.getByRole("button", { name: "Save profile" }).click();
  await page.reload();
  await expect(page.getByLabel("About you")).toHaveValue("I build Java services and enjoy environmental data.");
  await page.getByRole("button", { name: "Refresh analysis" }).click();
  await page.getByRole("button", { name: "Explore career options" }).click();
  await expect(page.getByRole("heading", { name: "Choose a direction" })).toBeVisible();
  const directions = await page.locator(".candidate strong").allTextContents();
  expect(new Set(directions.map((name) => name.trim().toLowerCase())).size).toBeGreaterThanOrEqual(6);
  await page.getByRole("button", { name: /^Backend engineering/ }).click();
  await page.getByRole("button", { name: /^Roadmap/ }).click();
  await expect(page.getByRole("heading", { name: "A path toward Backend engineering" })).toBeVisible();
  await page.getByRole("button", { name: "New session" }).click();
  await page.getByLabel("I already know my direction").fill("Backend engineering");
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  await expect(page.getByRole("heading", { name: "How would you like support?" })).toBeVisible();
  await expect(page.locator(".format-card")).toHaveCount(4);
  await page.getByRole("button", { name: /^Material list/ }).click();
  await expect(page.locator(".results")).toContainText("Your material list");
});

test("known target skips discovery and creates a study plan", async ({ page }) => {
  await start(page);
  await addProfile(page, "Python");
  await page.getByLabel("I already know my direction").fill("Data engineering");
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  await page.getByRole("button", { name: /^Study plan/ }).click();
  await expect(page.getByRole("heading", { name: "A path toward Data engineering" })).toBeVisible();
  await expect(page.getByText("Your study plan", { exact: false })).toBeVisible();
  await page.getByLabel("Python").selectOption("advanced");
  await page.getByRole("button", { name: "Save profile" }).click();
  await page.getByRole("button", { name: "Refresh analysis" }).click();
  await expect(page.locator(".results")).toContainText("Python · advanced");
});

test("clarification resumes after adding missing skills", async ({ page }) => {
  await start(page);
  await page.getByRole("button", { name: "Explore career options" }).click();
  await expect(page.getByText("A little more information", { exact: true })).toBeVisible();
  await page.getByText("Detailed profile (optional)").click();
  await page.getByLabel("Add skills").fill("SQL");
  await page.getByLabel("Add interests").fill("environmental data");
  await page.getByRole("button", { name: "Save profile" }).click();
  await page.getByRole("button", { name: "Refresh analysis" }).click();
  await expect(page.getByRole("heading", { name: "Choose a direction" })).toBeVisible();
});

test("conflict preserves a draft and requires review", async ({ page, request }) => {
  await start(page);
  const user = (await page.locator(".session-bar code").first().innerText()).trim();
  const url = `http://127.0.0.1:18373/users/${user}/profile`;
  const profile = await (await request.get(url)).json();
  await page.getByLabel("About you").fill("My summary draft");
  await page.getByText("Detailed profile (optional)").click();
  await page.getByLabel("Work experience").fill("My unsaved draft");
  const update = await request.put(url, {
    data: {
      expectedVersion: profile.profileVersion,
      careerSummary: "Saved elsewhere",
      workExperience: { industry: "Manufacturing", roles: ["Analyst"], description: "Updated elsewhere" },
    },
  });
  expect(update.ok()).toBeTruthy();
  await page.getByRole("button", { name: "Save profile" }).click();
  await expect(page.getByText("Review the latest saved profile before saving your draft.")).toBeVisible();
  await expect(page.getByText(/Updated elsewhere/)).toBeVisible();
  await expect(page.getByText("Saved summary: Saved elsewhere.")).toBeVisible();
  await expect(page.getByLabel("About you")).toHaveValue("My summary draft");
  await expect(page.getByLabel("Work experience")).toHaveValue("My unsaved draft");
  await expect(page.getByRole("button", { name: "Save profile" })).toBeDisabled();
  await page.getByRole("button", { name: "I reviewed the latest profile; keep my draft" }).click();
  await expect(page.getByRole("button", { name: "Save profile" })).toBeEnabled();
  await page.getByRole("button", { name: "Save profile" }).click();
  await page.reload();
  await expect(page.getByLabel("About you")).toHaveValue("My summary draft");
  await page.getByLabel("About you").fill("");
  await page.getByRole("button", { name: "Save profile" }).click();
  await page.reload();
  await expect(page.getByLabel("About you")).toHaveValue("");
});

test("profile inputs cannot change while their save is in flight", async ({ page }) => {
  await start(page);
  let release = () => {};
  let markSeen = () => {};
  const pending = new Promise<void>((resolve) => { release = resolve; });
  const seen = new Promise<void>((resolve) => { markSeen = resolve; });
  await page.route("**/api/users/*/profile", async (route) => {
    if (route.request().method() === "PUT") {
      markSeen();
      await pending;
    }
    await route.continue();
  });
  await page.getByText("Detailed profile (optional)").click();
  await page.getByLabel("Add skills").fill("Java");
  await page.getByRole("button", { name: "Save profile" }).click();
  await seen;
  await expect(page.getByLabel("Add skills")).toBeDisabled();
  release();
  await expect(page.getByLabel("Add skills")).toBeEnabled();
  await expect(page.getByLabel("Java")).toBeVisible();
});

test("failed agent report offers a successful retry", async ({ page }) => {
  await start(page);
  await addProfile(page, "failure-once");
  await page.getByRole("button", { name: "Explore career options" }).click();
  await expect(page.getByText("Simulated provider failure", { exact: false }).first()).toBeVisible();
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByRole("heading", { name: "Choose a direction" })).toBeVisible();
});

test("external profile changes hide the stale plan until refreshed", async ({ page, request }) => {
  await start(page);
  await addProfile(page, "Python");
  await page.getByLabel("I already know my direction").fill("Data engineering");
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  await page.getByRole("button", { name: /^Roadmap/ }).click();
  await expect(page.getByRole("heading", { name: "A path toward Data engineering" })).toBeVisible();
  const user = (await page.locator(".session-bar code").first().innerText()).trim();
  const url = `http://127.0.0.1:18373/users/${user}/profile`;
  const profile = await (await request.get(url)).json();
  const update = await request.put(url, {
    data: { expectedVersion: profile.profileVersion, declaredSkills: [{ name: "SQL" }] },
  });
  expect(update.ok()).toBeTruthy();
  await page.getByRole("button", { name: "Reload session" }).click();
  await expect(page.getByText("Your profile has changed.")).toBeVisible();
  await expect(page.getByRole("heading", { name: "A path toward Data engineering" })).toBeHidden();
  await page.getByRole("button", { name: "Refresh analysis" }).click();
  await expect(page.getByRole("heading", { name: "A path toward Data engineering" })).toBeVisible();
  await expect(page.locator(".results")).toContainText(`Profile v${profile.profileVersion + 1}`);
});

test("unsafe model source URLs are not rendered as links", async ({ page }) => {
  await start(page);
  await addProfile(page, "unsafe-link");
  await page.getByLabel("I already know my direction").fill("Data engineering");
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  await page.getByRole("button", { name: /^Roadmap/ }).click();
  await expect(page.locator(".source-list")).toContainText("not independently verified");
  await expect(page.getByRole("link", { name: "Unsafe source" })).toHaveCount(0);
  await expect(page.getByRole("link", { name: "Safe source" })).toHaveAttribute("href", "https://example.com/");
});

test("mobile layout is keyboard accessible without horizontal overflow", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await page.goto("/");
  await page.keyboard.press("Tab");
  await expect(page.getByRole("link", { name: "SkillPath home" })).toBeFocused();
  await page.keyboard.press("Tab");
  await expect(page.getByRole("button", { name: "Start a new profile" })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: "Your profile" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);
});
