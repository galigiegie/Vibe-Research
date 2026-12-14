import assert from "node:assert/strict";
import test from "node:test";

import {
  currencyOfSymbol,
  isAnyMarketTrading,
  marketOfSymbol,
  normalizeMarketSymbol,
  parseMarketSymbols,
  quoteQueryOfSymbol,
  symbolFromQuoteKey,
  tradingMarketSymbols,
} from "../src/verticals/finance/lib/marketSymbol.ts";

test("美股写法归一成唯一台账代码", () => {
  assert.equal(normalizeMarketSymbol("600519"), null);
  assert.equal(normalizeMarketSymbol("700"), null);
  assert.equal(normalizeMarketSymbol("hk00700"), null);
  assert.equal(normalizeMarketSymbol("00700.hk"), null);
  assert.equal(normalizeMarketSymbol("aapl"), "AAPL");
  assert.equal(normalizeMarketSymbol("usAAPL"), "AAPL");
  assert.equal(normalizeMarketSymbol("US:AAPL"), "AAPL");
  assert.equal(normalizeMarketSymbol("USB"), "USB", "合法的 US 开头美股不能被当成行情前缀拆掉");
  assert.equal(normalizeMarketSymbol("usb"), "USB", "小写美股代码也应按用户代码归一化");
  assert.equal(normalizeMarketSymbol("brk.b"), "BRK.B");
  assert.equal(normalizeMarketSymbol("U"), "U");
  assert.equal(normalizeMarketSymbol("^SOX"), "^SOX");
  assert.equal(normalizeMarketSymbol("^gspc"), "^GSPC");
  assert.equal(normalizeMarketSymbol("^TNX"), "^TNX");
  assert.equal(normalizeMarketSymbol("^"), null);
  assert.equal(normalizeMarketSymbol("^1"), null);
  for (const bad of ["", "1234567", "00700.HK/../../x", "AAPL!", "贵州茅台"]) {
    assert.equal(normalizeMarketSymbol(bad), null, bad);
  }
});

test("批量粘贴去重，只留美股", () => {
  assert.deepEqual(
    parseMarketSymbols("600519, AAPL\n00700.HK、hk00700  MSFT  BRK.B U ^sox"),
    ["AAPL", "MSFT", "BRK.B", "U", "^SOX"],
  );
  // Yahoo 写法 BRK-B 归一成腾讯认的 BRK.B，和 BRK.B 去重；多字母后缀（优先股等）不动
  assert.deepEqual(parseMarketSymbols("BRK-B brk.b BF-B BAC-PL"), ["BRK.B", "BF.B", "BAC-PL"]);
  assert.equal(normalizeMarketSymbol("BRK-B"), "BRK-B", "已存进台账的旧写法照原样读（删得掉）");
});

test("台账代码与腾讯查询键可往返，市场和币种不混", () => {
  const cases = [
    ["AAPL", "usAAPL", "US", "USD"],
    ["MSFT", "usMSFT", "US", "USD"],
    ["U", "usU", "US", "USD"],
  ] as const;
  for (const [symbol, query, market, currency] of cases) {
    assert.equal(quoteQueryOfSymbol(symbol), query);
    assert.equal(symbolFromQuoteKey(query), symbol);
    assert.equal(marketOfSymbol(symbol), market);
    assert.equal(currencyOfSymbol(symbol), currency);
  }
  assert.equal(quoteQueryOfSymbol("^SOX"), null, "腾讯批量键没有 ^ 指数，不放进请求");
  assert.equal(quoteQueryOfSymbol("^GSPC"), null);
  assert.equal(marketOfSymbol("^SOX"), "US");
  assert.equal(symbolFromQuoteKey("^SOX"), "^SOX");
  assert.equal(symbolFromQuoteKey("us^SOX"), "^SOX");
});

test("实时轮询按纽约时间判断", () => {
  // 2026-08-28 是周五。02:00 UTC = 纽约前一天 22:00，已收盘。
  const asiaHours = new Date("2026-08-28T02:00:00Z");
  assert.equal(isAnyMarketTrading(["AAPL"], asiaHours), false);
  assert.equal(isAnyMarketTrading(["600519"], asiaHours), false, "认不出的代码不按别的市场开盘");

  // 14:00 UTC = 纽约夏令时 10:00。
  const usOpen = new Date("2026-08-28T14:00:00Z");
  assert.equal(isAnyMarketTrading(["AAPL"], usOpen), true);
  assert.equal(isAnyMarketTrading(["MSFT", "AAPL"], usOpen), true);
  assert.deepEqual(tradingMarketSymbols(["MSFT", "AAPL"], asiaHours), []);
  assert.deepEqual(tradingMarketSymbols(["MSFT", "AAPL"], usOpen), ["MSFT", "AAPL"]);

  // 16:00 纽约收盘后不再轮询。20:05 UTC = 夏令时 16:05。
  assert.equal(isAnyMarketTrading(["AAPL"], new Date("2026-08-28T20:00:00Z")), true);
  assert.equal(isAnyMarketTrading(["AAPL"], new Date("2026-08-28T20:05:00Z")), false);

  const weekend = new Date("2026-08-30T14:00:00Z");
  assert.equal(isAnyMarketTrading(["AAPL", "MSFT"], weekend), false);
});
