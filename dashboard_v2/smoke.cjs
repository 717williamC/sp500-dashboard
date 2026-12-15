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
      assert.match(
        await page.innerText("#health"),
        /Partial watchlist · 40 of 69/,
      );
      assert.doesNotMatch(await page.innerText("#sources"), /Recent/);
      await page.click("#sources");
      assert.equal(await page.locator("dialog code").count(), 7);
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
          await page.waitForSelector("#primary");
          assert.match(await page.innerText("#content"), /Legacy Buy Score/);
          assert.equal(await page.inputValue("#primary"), "MMM");
          await page.click("summary:text('Experimental scores')");
          assert.match(await page.innerText("#content"), /Quality Momentum/);
          await page.fill("#primary", "MPC");
          await page.press("#primary", "Enter");
          await page.waitForFunction(
            () =>
              location.hash === "#company/MPC" &&
              document.querySelector("h1").textContent.startsWith("MPC"),
          );
          await page.fill("#peer", "CVX");
          await page.press("#peer", "Enter");
          await page.waitForSelector("#content h1:text('Company comparison')");
          assert.equal(await page.locator(".research").count(), 4);
          assert.match(
            await page.innerText(".contrast"),
            /Momentum 8.00 higher/,
          );
          assert.match(
            await page.innerText(".contrast"),
            /Pullback 7.00 lower/,
          );
          assert.match(await page.innerText(".contrast"), /Revenue down 5%/);
          assert.match(
            await page.innerText("#content"),
            /Historical company trends unavailable/,
          );
          assert(
            await page.evaluate(
              () => document.documentElement.scrollWidth <= innerWidth,
            ),
            "company overflow",
          );
          await page.click('[data-hint="RSI (14)"]');
          assert.match(
            await page.innerText("dialog"),
            /relative strength index/,
          );
          await page.keyboard.press("Escape");
          await page.evaluate(() => window.scrollTo(0, 0));
          await page.mouse.move(1, 1);
          await page.screenshot({
            path: path.resolve(__dirname, "dist", "compare-" + width + ".png"),
            fullPage: true,
          });
          await page.click(".research a:text('CVX')");
          await page.waitForFunction(() =>
            document.querySelector("h1").textContent.startsWith("CVX"),
          );
          if (width < 1140) await page.click("#menu");
          await page.click('nav a[href="#technical"]');
          await page.selectOption("#group", { label: "Golden Cross" });
        }
        if (id === "opportunities") {
          assert.equal(await page.inputValue("#group"), "Quality Momentum");
          for (const m of [
            "Quality Momentum",
            "Momentum Pullback",
            "Residual Momentum",
            "Contrarian Recovery",
            "Fundamental Value",
            "Defensive Compounders",
            "Volatility Compression",
            "Sector Rotation",
          ]) {
            await page.selectOption("#group", { label: m });
            assert((await page.locator("#table tbody tr").count()) >= 25);
          }
          await page.selectOption("#modelSector", { label: "Energy" });
          assert(
            await page
              .locator("#table tbody tr")
              .evaluateAll((rows) =>
                rows.every((r) => r.cells[6].innerText === "Energy"),
              ),
          );
          await page.selectOption("#modelSector", { label: "All sectors" });
          await page.selectOption("#group", { label: "Quality Momentum" });
          await page.click(".points");
          assert.match(await page.innerText("dialog"), /Residual momentum/);
          await page.keyboard.press("Escape");
          await page.evaluate(() => window.scrollTo(0, 0));
          await page.screenshot({
            path: path.resolve(
              __dirname,
              "dist",
              "discovery-" + width + ".png",
            ),
          });
          await page.selectOption("#group", { label: "Model overlap" });
          assert.equal(await page.locator("#table tbody tr").count(), 36);
          await page.selectOption("#group", { label: "Factor correlations" });
          assert.equal(await page.locator("#table tbody tr").count(), 136);
          await page.selectOption("#group", { label: "Cross-model agreement" });
          assert.match(await page.innerText("#body"), /correlated/);
          await page.selectOption("#group", { label: "Legacy Buy Score" });
          await page.selectOption("#sector", { label: "Energy" });
          await page.fill("#floor", "92");
          assert((await page.locator("#table tbody tr").count()) >= 2);
          assert(
            await page
              .locator("#table tbody tr")
              .evaluateAll((rows) =>
                rows.every(
                  (r) =>
                    r.cells[5].innerText === "Energy" &&
                    +r.cells[2].innerText >= 92,
                ),
              ),
          );
          await page.selectOption("#group", {
            label: "Reconstructed watchlist",
          });
          assert.equal(await page.locator("#table tbody tr").count(), 69);
          assert.equal(
            await page
              .locator("#table tbody tr:has-text('Reconstructed')")
              .count(),
            29,
          );
          await page.selectOption("#group", { label: "Watchlist" });
          assert.match(await page.innerText("#note"), /published qualifiers/);
        }
        if (id === "lab")
          assert.match(
            await page.innerText("#body"),
            /Legacy pooled difference/,
          );
        if (id === "record")
          assert.match(await page.innerText("#body"), /Pending · 2\/63/);
        if (id === "sectors")
          assert.match(await page.innerText("#body"), /21d vs SPY/);
        if (id === "models")
          assert.equal(await page.locator(".models article").count(), 9);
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
        assert.match(await page.innerText("#health"), /Fundamentals · Stale/);
        assert.match(await page.innerText("#health"), /Source date mismatch/);
        assert.match(
          await page.innerText("#health"),
          /Ticker coverage mismatch/,
        );
        await page.evaluate(() => (location.hash = "#company/NO-SUCH-TICKER"));
        await page.waitForSelector("h1:text('Company unavailable')");
        await page.evaluate(() => (location.hash = "#company/MPC/CVX"));
        await page.waitForSelector("p:text('Comparison unavailable')");
        await page.evaluate(() => (location.hash = "#company/MMM"));
        await page.waitForSelector("#primary");
        assert.match(await page.innerText("#content"), /Stale/);
        assert.match(
          await page.innerText(".research:first-child"),
          /Unavailable/,
        );
      }
      if (width === 320) {
        // Render the actual failure document from a disposable malformed build.
        const failed = require("node:child_process").execFileSync(
          "python",
          [
            "-B",
            "-c",
            `
from dashboard_v2.test_release import Release
case=Release()
case.setUp()
try:
    case.bundle()
    case.docs["technical"]["schema"]="bad"
    case.pin()
    print(case.run_build(*case.args,ok=False))
finally:
    case.doCleanups()
`,
          ],
          { cwd: path.resolve(__dirname, ".."), encoding: "utf8" },
        );
        await page.goto("about:blank");
        await page.setContent(failed);
        assert.equal(await page.textContent("h1"), "Data unavailable");
        assert.equal(await page.locator("#sources").count(), 0);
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
