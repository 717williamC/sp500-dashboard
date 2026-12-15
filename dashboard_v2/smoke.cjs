const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const path = require("node:path");
const fs = require("node:fs");

(async () => {
  const browser = await chromium.launch({
    executablePath: process.env.CHROMIUM || "/usr/bin/chromium",
  });
  try {
    for (const width of [1440, 390, 320]) {
      const page = await browser.newPage({
        viewport: { width, height: 900 },
        offline: true,
      });
      const errors = [];
      page.on("pageerror", (e) => errors.push(e.message));
      page.on("request", (r) => {
        if (!r.url().startsWith("file:")) errors.push(r.url());
      });
      await page.setContent(
        fs.readFileSync(path.resolve(__dirname, "dist/index.html"), "utf8"),
      );
      page.setDefaultTimeout(3000);
      await page.screenshot({
        path: path.resolve(__dirname, "dist", width + ".png"),
        fullPage: true,
      });
      await page.click("#sources");
      assert.match(await page.innerText("dialog"), /SEC cache/);
      await page.keyboard.press("Escape");
      await page.click('[data-etf="QQQ"]');
      await page.click('[data-span="21"]');
      assert.match(
        await page.getAttribute(".plot", "aria-label"),
        /QQQ.*21 sessions/,
      );
      for (const id of [
        "opportunities",
        "technical",
        "fundamentals",
        "sectors",
        "models",
        "lab",
        "record",
        "overview",
      ]) {
        if (width < 1140) await page.click("#menu");
        const nav = page.locator('nav a[href="#' + id + '"]');
        const title = await nav.textContent();
        await nav.click();
        await page.waitForFunction(
          (t) => document.querySelector("h1").textContent === t,
          title,
        );
        assert(
          await page.evaluate(
            () => document.documentElement.scrollWidth <= innerWidth,
          ),
          id + " overflow",
        );
        if (id === "technical") {
          await page.fill("#query", "MMM");
          await page.click("th button");
          await page.click('button[data-t="MMM"]');
          assert.match(await page.innerText("dialog"), /Legacy Buy Score/);
          await page.keyboard.press("Escape");
          await page.selectOption("#group", { label: "Golden Cross" });
        }
        if (id === "opportunities") {
          await page.selectOption("#group", { label: "Watchlist" });
          assert.match(await page.innerText("#note"), /published qualifiers/);
        }
        if (id === "models")
          assert.equal(await page.locator(".models article").count(), 6);
        if (id === "lab")
          assert.match(
            await page.innerText("#body"),
            /Net results unavailable/,
          );
        if (id === "record")
          assert.match(await page.innerText("#body"), /maturity unverified/);
      }
      if (width === 390) {
        const html = fs.readFileSync(
          path.resolve(__dirname, "dist/index.html"),
          "utf8",
        );
        const altered = html.replace(
          /(<script type="application\/json" id="snapshot">)(.*?)(<\/script>)/,
          (_, start, text, end) =>
            start +
            JSON.stringify({
              ...JSON.parse(text),
              etfs: [],
              equities: [],
              breadth: {},
              sector: [],
              technical: null,
              fundamental: "2001-01-01",
            }) +
            end,
        );
        await page.goto("about:blank");
        await page.setContent(altered);
        await page.click("#sources");
        assert.match(
          await page.innerText("dialog"),
          /Technical · Unavailable · Missing/,
        );
        assert.match(
          await page.innerText("dialog"),
          /Fundamentals · 2001-01-01 · Stale/,
        );
        await page.keyboard.press("Escape");
        assert.match(await page.innerText("#chart"), /Unavailable/);
        assert.match(await page.innerText("#body"), /Unavailable/);
        assert.equal(
          await page.evaluate(() => status("2001-01-01", 1)),
          "Stale",
        );
        assert.equal(
          await page.evaluate(() => status("2099-01-01", 1)),
          "Future date",
        );
        assert.equal(await page.evaluate(() => status(null, 1)), "Undated");
        assert.equal(await page.evaluate(() => status(null, 0)), "Missing");
      }
      assert.deepEqual(errors, []);
      await page.close();
      console.log(width, "OK");
    }
  } finally {
    await browser.close();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
