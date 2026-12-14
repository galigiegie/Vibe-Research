import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { api } from "../src/verticals/finance/lib/api.ts";
import { backend, type FetchResult } from "../src/verticals/finance/lib/backend.ts";
import { mergePolledQuotes, quoteFailure, quoteSnapshotTime } from "../src/verticals/finance/lib/quoteSnapshot.ts";

test("轮询合并：这一轮问了却没返回的股票不留上一轮的旧价；没问的（休市市场）保留（审计 C5）", () => {
  const full = { A: { price: 10 }, B: { price: 20 }, HK1: { price: 300 } };
  assert.deepEqual(mergePolledQuotes(full, { A: { price: 11 } }, ["A", "B"]), { A: { price: 11 }, HK1: { price: 300 } }, "B 这轮没回来：显示「—」");
  assert.deepEqual(mergePolledQuotes(full, { A: { price: 11 }, B: { price: 21 } }, ["A", "B"]), { A: { price: 11 }, B: { price: 21 }, HK1: { price: 300 } });
  assert.deepEqual(mergePolledQuotes(full, { A: { price: 11 } }), { A: { price: 11 } }, "首次 / 手动刷新整体替换");
  const hook = readFileSync(new URL("../src/verticals/finance/hooks/useLiveQuotes.ts", import.meta.url), "utf8");
  assert.ok(hook.includes("setQuotes((prev) => mergePolledQuotes(prev, data, onlyCodes));"));
  assert.ok(!hook.includes("{ ...prev, ...data }"), "不再直接叠在旧快照上");
});

test("自动取数要求 fresh，时间跟随价格证据，不把缓存收到时间冒充源时间", async () => {
  const original = backend.fetch;
  const seen: unknown[] = [];
  const stamp = "2026-09-04T01:30:00Z";
  backend.fetch = async (endpoint, opts) => {
    seen.push({ endpoint, opts });
    return { cached: true, fetched_at: "2026-09-05T01:30:00Z", envelope: {
      fetched_at: "2026-09-05T01:30:00Z", evidence: [
        { record_key: "usAAPL", field: "price", value: 100, period: "2026-09-04", fetched_at: stamp },
        { record_key: "usAAPL", field: "quote_time", value: "2026-09-04 16:00:01", period: "2026-09-04" },
      ],
    } } as FetchResult;
  };
  try {
    const quotes = await api.quote("AAPL", true);
    assert.equal(quotes["AAPL"]?.price, 100);
    assert.equal(quotes["AAPL"]?.fetched_at, stamp);
    assert.equal(quotes["AAPL"]?.quote_time, "2026-09-04 16:00:01", "成交时间原样带下去，首页当日盈亏靠它认节假日");
    assert.equal(quoteSnapshotTime(quotes), Date.parse(stamp));
    assert.deepEqual(seen, [{ endpoint: "tx_quotes_batch", opts: { args: { codes: ["usAAPL"] }, refresh: true } }]);
    const hook = readFileSync(new URL("../src/verticals/finance/hooks/useLiveQuotes.ts", import.meta.url), "utf8");
    assert.match(hook, /api\.quote\(requested, true\)/);
    assert.doesNotMatch(hook, /setUpdatedAt\(Date\.now\(\)\)/);
  } finally { backend.fetch = original; }
});

test("超过 50 只分批取行情，^ 指数不放进请求", async () => {
  const original = backend.fetch;
  const seen: { codes: string[] }[] = [];
  backend.fetch = async (endpoint, opts) => {
    const codes = (opts?.args?.codes ?? []) as string[];
    seen.push({ codes });
    assert.equal(endpoint, "tx_quotes_batch");
    assert.ok(codes.length <= 50, `一批 ${codes.length} 只，超过参数上限`);
    assert.ok(codes.every((c) => !c.includes("^")));
    return { cached: false, fetched_at: "t", envelope: { evidence: [] } } as FetchResult;
  };
  try {
    const symbols = Array.from({ length: 120 }, (_, i) => `A${i}`);
    const quotes = await api.quote([...symbols, "^SOX", "U"].join(","), true);
    assert.deepEqual(seen.map((s) => s.codes.length), [50, 50, 21]);
    assert.equal(seen.at(-1)?.codes.at(-1), "usU");
    assert.equal(quotes["^SOX"], undefined);
    assert.equal(Object.keys(quotes).length, 0);
  } finally { backend.fetch = original; }
});

test("混合市场显示最早快照；空值与缺时间不伪造新时间", () => {
  const old = { price: 10, fetched_at: "2026-09-03T12:00:00Z" };
  const fresh = { price: 20, fetched_at: "2026-09-04T12:00:00Z" };
  assert.equal(quoteSnapshotTime({ old, fresh }), Date.parse(old.fetched_at));
  assert.equal(quoteSnapshotTime({}), null);
  assert.equal(quoteSnapshotTime({ empty: { price: null, fetched_at: fresh.fetched_at } }), null);
  assert.equal(quoteSnapshotTime({ old, unknown: { price: 30 } }), null);
  assert.equal(quoteSnapshotTime({ bad: { price: 30, fetched_at: "bad" } }), null);
});

test("取数失败不把旧价留着当现价：手动刷新失败马上撤价并提示，轮询连续失败才撤（第四轮审计 C1）", () => {
  const prev = { A: { price: 10 }, B: { price: 20 }, HK1: { price: 300 } };
  const manual = quoteFailure(1);
  assert.ok(manual, "手动 / 首次取数第一次失败就要处理（自动取数关着时没有下一拍来纠正）");
  assert.deepEqual(manual.drop(prev), {});
  assert.match(manual.error, /行情获取失败/);
  assert.equal(quoteFailure(1, ["A", "B"]), null, "轮询第一次失败先不打扰");
  const polled = quoteFailure(2, ["A", "B"]);
  assert.ok(polled);
  assert.deepEqual(polled.drop(prev), { HK1: { price: 300 } }, "只撤这一轮问了的，休市市场的快照保留");
  const hook = readFileSync(new URL("../src/verticals/finance/hooks/useLiveQuotes.ts", import.meta.url), "utf8");
  assert.match(hook, /const failed = quoteFailure\(failuresRef\.current, onlyCodes\);\s*if \(failed\) \{ setQuotes\(failed\.drop\); setError\(failed\.error\); \}/);
});
