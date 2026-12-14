import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import { readPalette } from "../src/verticals/finance/components/ui/chartPalette.ts";
import { parseBacktestView } from "../src/verticals/finance/lib/backtestView.ts";
import { signedTone } from "../src/verticals/finance/lib/priceTone.ts";
import { textOf, withRenderer } from "./helpers/render.ts";

const read = (p: string) => readFileSync(new URL(`../${p}`, import.meta.url), "utf8");

test("涨是绿、跌是红；零和缺失用调用方给的中性色", () => {
  assert.equal(signedTone(1.2, "text-muted-foreground"), "text-rise");
  assert.equal(signedTone(-0.4, "text-muted-foreground"), "text-fall");
  assert.equal(signedTone(0, "text-muted-foreground"), "text-muted-foreground");
  assert.equal(signedTone(0, "text-muted-foreground", ""), "");
  assert.equal(signedTone(null, "text-muted-foreground/40", "text-muted-foreground"), "text-muted-foreground/40");
  assert.equal(signedTone(undefined, ""), "");
  assert.equal(signedTone(Number.NaN, "text-muted-foreground"), "text-muted-foreground");
});

test("图表调色板读 --rise / --fall，不借用完成色和报错色", () => {
  const prevDoc = globalThis.document;
  const prevGet = globalThis.getComputedStyle;
  const vars: Record<string, string> = { "--rise": "151 71% 42%", "--fall": "4 74% 49%", "--danger": "0 0% 0%", "--success": "0 0% 100%" };
  Object.assign(globalThis, {
    document: { documentElement: {} },
    getComputedStyle: () => ({ getPropertyValue: (name: string) => vars[name] ?? "" }),
  });
  try {
    const p = readPalette();
    assert.equal(p.rise, "hsl(151, 71%, 42%)", "涨读 --rise，不读 --danger");
    assert.equal(p.fall, "hsl(4, 74%, 49%)", "跌读 --fall，不读 --success");
  } finally {
    Object.assign(globalThis, { document: prevDoc, getComputedStyle: prevGet });
  }
  const bare = readPalette();
  assert.equal(bare.rise, "#1FB86E");
  assert.equal(bare.fall, "#F2494B");
  assert.doesNotMatch(read("src/verticals/finance/components/ui/chartPalette.ts"), /--danger|--success/);
});

test("Tailwind 有 text-rise / text-fall / bg-rise / bg-fall 这一组", () => {
  const tw = read("tailwind.config.ts");
  assert.match(tw, /rise:\s*"hsl\(var\(--rise\)\)"/);
  assert.match(tw, /fall:\s*"hsl\(var\(--fall\)\)"/);
});

test("回测表上正收益是涨色、负收益和回撤是跌色", async () => {
  const view = parseBacktestView({
    ok: true,
    result: {
      benchmark_is_self: false,
      benchmark: { label: "标普500 ETF" },
      plan: { currency: "USD" },
      metrics: { total_return: 0.1, annual_return: 0.02, max_drawdown: -0.25, sharpe: 0.4, fill_count: 3, execution_fees: 10 },
      tables: {
        drawdowns: [{ start: "2022-01-01", trough: "2022-02-01", end: null, depth: -0.2, bars_to_trough: 20, bars_to_recover: null, bars: 30 }],
      },
      robustness: {
        segments: {
          n_windows: 2, profitable_windows: 1,
          windows: [
            { window: 1, start: "2021-01-01", end: "2021-06-01", return: 0.05, sharpe: 1, max_dd: -0.1, trades: 3 },
            { window: 2, start: "2021-06-01", end: "2021-12-01", return: -0.15, sharpe: -0.2, max_dd: -0.2, trades: 2 },
          ],
        },
      },
      cost_compare: {
        cost_free: { total_return: -0.2, annual_return: -0.05, max_drawdown: -0.3, sharpe: 0.1, fill_count: 4 },
        drag: { total_return: 0.3, annual_return: 0.05 },
        note: "",
      },
    },
  });
  assert.ok(view);
  await withRenderer(async (r) => {
    const { BacktestCharts } = await r.load("/src/verticals/finance/components/BacktestCharts.tsx");
    const html = r.html(BacktestCharts, { view });
    assert.match(html, /text-rise[^>]*>10\.0%</);
    assert.match(html, /text-fall[^>]*>-20\.0%</);
    assert.match(html, /text-rise[^>]*>5\.0%</);
    assert.match(html, /text-fall[^>]*>-15\.0%</);
    assert.match(html, /text-fall[^>]*>-20\.00%</, "回撤深度用跌色");
    assert.doesNotMatch(html, /text-danger|text-success/);
    assert.match(textOf(html), /未恢复/);
  });
});
