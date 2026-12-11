import { expect, test } from "@playwright/test";
import { WS_OVERRIDE } from "../../playwright.config";

test("play a card against the bot", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));

  await page.goto(WS_OVERRIDE);
  await page.getByLabel("Your name").fill("Smoke");
  await page.getByRole("button", { name: "Play the bot" }).click();
  await page.getByRole("button", { name: /^7 cards/ }).click();

  // the dealt table appears and, once the bot is done, it's our turn
  await expect(page.locator(".hud .me")).toContainText("Smoke");
  await expect(page.locator(".table.my-turn")).toBeVisible({ timeout: 20_000 });
  const handBefore = await page.locator(".hand .card").count();
  const myCards = page.locator(".row.mine img.card"); // goal top + discard tops (empty piles are divs)
  const mineBefore = await myCards.count();

  // tap a playable card, then one of its highlighted piles
  await page.locator(".card.playable").first().click();
  await expect(page.locator(".pile.legal").first()).toBeVisible();
  await page.locator(".pile.legal").first().click();

  // the server accepted it: the card lands on a pile and leaves where it was
  await expect(page.locator(".landed").first()).toBeVisible();
  await expect(page.locator(".toast.show")).toHaveCount(0);
  // (retried: .landed may still be the bot's last card, before our reply arrives)
  await expect(async () => {
    const changed = (await page.locator(".hand .card").count()) !== handBefore
      || (await page.locator(".hud .me small").textContent()) !== " · goal 7"
      // a discard ends the turn, and the hand may be refilled before we look
      || (await myCards.count()) !== mineBefore;
    expect(changed).toBe(true);
  }).toPass({ timeout: 5_000 });
  expect(errors).toEqual([]);
});

test("asks phones held upright to rotate", async ({ browser }) => {
  const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
  await page.goto(WS_OVERRIDE);
  await page.getByRole("button", { name: "Play the bot" }).click();
  await page.getByRole("button", { name: /^7 cards/ }).click();
  await expect(page.getByText("Turn your phone sideways to play")).toBeVisible();
  await page.setViewportSize({ width: 844, height: 390 });
  await expect(page.getByText("Turn your phone sideways to play")).toBeHidden();
  await expect(page.locator(".table")).toBeVisible();
});
