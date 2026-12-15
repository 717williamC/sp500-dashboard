const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const root = path.resolve(process.argv[2] || path.join(__dirname, "private"));
(async () => {
  const browser = await chromium.launch({
    executablePath: process.env.CHROMIUM || "/usr/bin/chromium",
  });
  try {
    for (const width of [1440, 390, 320]) {
      const p = await browser.newPage({
        viewport: { width, height: 900 },
        offline: true,
      });
      const failures = [];
      p.on("pageerror", (e) => failures.push(e.message));
      p.on("request", (req) => failures.push(req.url()));
      p.on("console", (msg) => {
        if (msg.type() === "error") failures.push(msg.text());
      });
      await p.setContent(
        fs.readFileSync(path.join(root, "index.html"), "utf8"),
      );
      assert.equal(await p.innerText("h1"), "Market Overview");
      const route = async (hash, h1) => {
        await p.evaluate((s) => (location.hash = s), hash);
        await p.waitForFunction(
          (title) => document.querySelector("h1")?.textContent === title,
          h1,
        );
      };
      if (process.argv[3]) {
        assert.ok((await p.innerText("#health")).includes(process.argv[3]));
        assert.equal(await p.locator("#health.recovery").count(), 1);
      }
      await route("opportunities", "Top Opportunities");
      assert.match(await p.innerText("#content"), /descriptive-sampled-v1/);
      assert.match(
        await p.innerText("#health"),
        /Partial watchlist · 40 of 69/,
      );
      for (const model of await p.evaluate(() =>
        Object.keys(D.experimental.weights),
      )) {
        await p.selectOption("#group", { label: model });
        assert.equal(
          await p.locator("#table tbody tr").count(),
          await p.evaluate((m) => D.experimental.eligible[m], model),
        );
      }
      for (const [label, n] of [
        ["Watchlist", 40],
        ["Reconstructed watchlist", 69],
      ]) {
        await p.selectOption("#group", { label });
        assert.equal(await p.locator("#table tbody tr").count(), n);
      }
      await p.click("#versions summary");
      assert.match(await p.innerText("#archive"), /Global percentiles/);
      assert.ok(
        await p.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth,
        ),
      );
      await route("company/MPC/CVX", "Company comparison");
      assert.match(await p.innerText(".contrast"), /Momentum 8.00 higher/);
      assert.match(await p.innerText("#content"), /Historical company trends unavailable/);
      await route("lab", "Quant Lab · Locked");
      assert.match(await p.innerText("#body"), /Restricted/);
      assert.equal(
        await p.evaluate(() => "events" in D || "baseline" in D),
        false,
      );
      await p.evaluate(() => {
        Date.now = () => Date.parse(D.monitor.current.deadline);
        checkDeadline();
        refreshHealth();
      });
      assert.match(await p.innerText("#health"), /Technical · Stale/);
      if (!process.argv[3]) {
        assert.match(await p.innerText("#health"), /STALE · Refresh overdue/);
      }
      await route("record", "Recorded Picks");
      assert.match(await p.innerText("#body"), /PLTR/);
      const prev = await p
        .locator("#archive a")
        .first()
        .getAttribute("href", { timeout: 1000 })
        .catch(() => null);
      if (prev) {
        assert.match(prev, /^versions\/[0-9a-f]{64}\/index.html$/);
        const old = await browser.newPage({ offline: true });
        await old.setContent(fs.readFileSync(path.join(root, prev), "utf8"));
        assert.match(
          await old.innerText("#health"),
          /Archived comparison only/,
        );
        await old.close();
      }
      assert.deepEqual(failures, []);
      await p.close();
      console.log(width, "OK");
    }
  } finally {
    await browser.close();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
