// Offline, reviewed December 14 producer export. Compare every week against source JSON.
const { chromium } = require("playwright");
const fs = require("node:fs"),
  assert = require("node:assert/strict");
const html = fs.readFileSync(process.argv[2] + "/index.html", "utf8");
const feed = fs.readFileSync(process.argv[3] + "/weekly.html", "utf8");
const weekly = JSON.parse(feed.split("const D = ")[1].split(";\n")[0]);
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
      p.on("request", (r) => failures.push(r.url()));
      p.setDefaultTimeout(4000);
      await p.setContent(html);
      const route = async (hash) => {
        await p.evaluate((h) => (location.hash = h), hash);
        await p.waitForSelector(
          'nav a[aria-current=page][href="#' + hash + '"]',
          { state: "attached" },
        );
      };
      const fits = async () =>
        assert.ok(
          await p.evaluate(
            () => document.documentElement.scrollWidth <= innerWidth,
          ),
          "overflow " + width + " " + (await p.innerText("h1")),
        );
      await p.locator('a[href="#weekly"]').last().click();
      await p.waitForSelector("#wk");
      assert.equal(await p.innerText("h1"), "Weekly Market Report");
      assert.equal(await p.locator("#wk option").count(), 52);
      assert.deepEqual(await p.evaluate(() => L.weekly), weekly);
      assert.equal(await p.locator(".news a").count(), 13);
      assert.equal(await p.locator(".gauge").count(), 6);
      assert.equal(await p.locator(".sbox").count(), 2);
      for (const k of ["r12m", "r13w", "r4w", "r1w"]) {
        await p.click('[data-p="' + k + '"]');
        assert.equal(
          await p.getAttribute('[data-p="' + k + '"]', "aria-pressed"),
          "true",
        );
      }
      await fits();
      await p.click('[data-k="r1w"]');
      const values = () =>
        p
          .locator("#tbl tbody tr td:nth-child(2)")
          .evaluateAll((cells) => cells.map((x) => parseFloat(x.innerText)));
      const a = await values();
      assert.equal(a.length, 55);
      assert.equal(a[0], Math.max(...a));
      await p.click('[data-k="r1w"]');
      assert.equal((await values())[0], Math.min(...a));
      await p.click('[data-k=""]');
      assert.equal(await p.locator("#tbl .gh").count(), weekly.groups.length);
      const counts = await p.evaluate(() => {
        let econ = 0,
          news = 0,
          assets = 0,
          late = 0;
        for (const [i, r] of L.weekly.reports.entries()) {
          $("wk").value = String(i);
          $("wk").onchange();
          const body = $("weekCards").textContent;
          for (const line of [
            ...r.summary,
            ...r.signals.lines.map((l) => l.why),
            ...r.econ.map((e) => e.text),
          ])
            if (!body.includes(line)) throw Error("Missing content " + r.week);
          if (!r.news && !body.includes("AI news and sources unavailable"))
            throw Error("Missing warning");
          econ += document.querySelectorAll(".econ li").length;
          news += document.querySelectorAll(".news li").length;
          assets += document.querySelectorAll("#tbl tbody tr:not(.gh)").length;
          late += body.split("Released after").length - 1;
        }
        return { econ, news, assets, late };
      });
      assert.deepEqual(counts, { econ: 138, news: 5, assets: 2860, late: 2 });
      await p.evaluate(() => {
        const r = L.weekly.reports[0];
        r.news.events[0].sources = [{ url: "javascript:alert(1)" }];
        r.econ = null;
        $("wk").value = "0";
        $("wk").onchange();
      });
      assert.match(
        await p.innerText("#weekCards"),
        /FRED releases unavailable/,
      );
      assert.equal(await p.locator('.news a[href^="javascript:"]').count(), 0);
      await route("technical");
      await fits();
      assert.equal(await p.locator("#table tbody tr").count(), 503);
      assert.match(await p.textContent("#body"), /8-day EMA/);
      await p.selectOption("#tableSector", "Financials");
      assert.ok((await p.locator("#table tbody tr").count()) < 503);
      await route("fundamentals");
      await p.selectOption("#group", { label: "Sector medians" });
      assert.equal(await p.locator("#table tbody tr").count(), 12);
      await fits();
      await route("sectors");
      await p.selectOption("#group", { label: "All ETFs" });
      assert.equal(await p.locator("#table tbody tr").count(), 25);
      await fits();
      await route("watchlist");
      for (const [name, count] of [
        ["risk", 40],
        ["watch", 40],
        ["sugg", 4],
      ]) {
        await p.selectOption("#listName", name);
        assert.equal(await p.locator("#listCards article").count(), count);
        await fits();
      }
      assert.match(await p.innerText("#listCards"), /THIEL PETER/);
      await p.locator("#listCards h2 a").first().click();
      await p.waitForSelector("#primary");
      assert.match(await p.textContent("#content"), /Annual period ends/);
      await fits();
      assert.deepEqual(failures, []);
      console.log(width, counts, "OK");
      await p.close();
    }
  } finally {
    await browser.close();
  }
})().catch((e) => {
  console.error(e.message.slice(0, 300), e.stack.split("\n").slice(-2));
  process.exitCode = 1;
});
