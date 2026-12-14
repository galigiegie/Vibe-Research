/**
 * 美股代码的唯一规范形：`AAPL` / `BRK.B` / `U` / `^GSPC`。
 *
 * 用户可以粘贴 `usAAPL` / `US:AAPL`，指数可以粘贴 `^gspc`。六位数字和港股代码不收。
 * 类型里仍留着 CN / HK，是为了旧台账行还能被标成「不是美股」而不是静默当成美元。
 * Yahoo 的 `^` 指数没有腾讯 `us` 键（腾讯用 `usDJI` / `usIXIC` / `usINX`）。查询时跳过，名单里保留。
 */

export type MarketCode = "CN" | "HK" | "US";
export type CurrencyCode = "CNY" | "HKD" | "USD";

const US_TICKER = /^[A-Z][A-Z0-9]{0,9}(?:[.-][A-Z0-9]{1,4})?$/;
const US_INDEX = /^\^[A-Z][A-Z0-9]{0,9}$/;

export function normalizeMarketSymbol(value: unknown): string | null {
  const raw = String(value ?? "").trim();
  if (!raw) return null;

  if (/^\d/.test(raw) || /\.hk$/i.test(raw) || /^hk[:.]?\d{1,5}$/i.test(raw)) return null;

  if (raw.startsWith("^")) {
    const index = raw.toUpperCase();
    return US_INDEX.test(index) ? index : null;
  }

  // 兼容腾讯批量行情的 `usAAPL` 以及常见的 `US:AAPL`。
  // 🔴 不能对无分隔符写 `/i`：`USB` 本身就是合法美股代码，会被误拆成 `B`。
  let m = /^us([A-Z][A-Za-z0-9]{0,9}(?:[.-][A-Za-z0-9]{1,4})?)$/.exec(raw);
  if (!m) m = /^us[:.]([a-z][a-z0-9]{0,9}(?:[.-][a-z0-9]{1,4})?)$/i.exec(raw);
  const ticker = (m?.[1] ?? raw).toUpperCase();
  return US_TICKER.test(ticker) ? ticker : null;
}

export function marketOfSymbol(value: unknown): MarketCode | null {
  const symbol = normalizeMarketSymbol(value);
  if (!symbol) return null;
  return "US";
}

export function currencyOfSymbol(value: unknown): CurrencyCode | null {
  const market = marketOfSymbol(value);
  return market === "US" ? "USD" : null;
}

export function currencyLabel(currency: CurrencyCode): string {
  return currency === "CNY" ? "人民币" : currency === "HKD" ? "港元" : "美元";
}

/**
 * 台账规范形 → 腾讯批量行情入参。
 * `^` 指数（`^SOX`、`^TNX`、`^GSPC`）腾讯这套键认不了；返回 null，调用方不放进批量请求，页面显示 —。
 */
export function quoteQueryOfSymbol(value: unknown): string | null {
  const symbol = normalizeMarketSymbol(value);
  if (!symbol || symbol.startsWith("^")) return null;
  const market = marketOfSymbol(symbol);
  if (market === "US") return `us${symbol}`;
  return null;
}

/** 腾讯返回的 record_key → 台账规范形。 */
export function symbolFromQuoteKey(value: unknown): string | null {
  const raw = String(value ?? "").trim();
  if (/^hk\d/i.test(raw)) return null;
  const us = /^us(.+)$/i.exec(raw);
  if (us) return normalizeMarketSymbol(us[1]);
  return normalizeMarketSymbol(raw);
}

/**
 * **新输入**的美股股份类别统一成点号：Yahoo 写法 BRK-B → BRK.B。腾讯只认 BRK.B（BRK-B 回空，自选里一直没有行情），
 * 同一只也不该在自选里出现两种写法。只用在输入 / 粘贴处 —— 已经存进台账的旧写法照原样读，免得删不掉。
 */
export function classDot(symbol: string | null): string | null {
  return symbol ? symbol.replace(/^([A-Z][A-Z0-9]{0,9})-([A-Z])$/, "$1.$2") : null;
}

/** 逗号 / 空格 / 换行 / 顿号均可一次粘贴。 */
export function parseMarketSymbols(raw: string): string[] {
  const out: string[] = [];
  for (const token of raw.split(/[\s,，、;；]+/)) {
    const symbol = classDot(normalizeMarketSymbol(token));
    if (symbol && !out.includes(symbol)) out.push(symbol);
  }
  return out;
}

function zonedClock(at: Date, timeZone: string): { weekday: string; minutes: number } {
  const parts = new Intl.DateTimeFormat("en-US", {
    timeZone,
    weekday: "short",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).formatToParts(at);
  const get = (type: Intl.DateTimeFormatPartTypes) => parts.find((p) => p.type === type)?.value ?? "";
  return { weekday: get("weekday"), minutes: Number(get("hour")) * 60 + Number(get("minute")) };
}

/**
 * 当前自选中是否至少有一个市场在交易。
 * 只覆盖工作日和常规时段，不伪装成有三地节假日日历。
 */
export function isAnyMarketTrading(symbols: string[], at = new Date()): boolean {
  const markets = new Set(symbols.map(marketOfSymbol).filter((x): x is MarketCode => x !== null));
  if (markets.size === 0) markets.add("US");

  for (const market of markets) {
    if (isMarketTrading(market, at)) return true;
  }
  return false;
}

export function isMarketTrading(market: MarketCode, at = new Date()): boolean {
  if (market !== "US") return false;
  const { weekday, minutes } = zonedClock(at, "America/New_York");
  if (weekday === "Sat" || weekday === "Sun") return false;
  return minutes >= 9 * 60 + 30 && minutes <= 16 * 60;
}

/** 自动轮询只发正在交易的市场；首次进入和手动刷新仍拉完整列表。 */
export function tradingMarketSymbols(symbols: string[], at = new Date()): string[] {
  return symbols.filter((symbol) => {
    const market = marketOfSymbol(symbol);
    return market !== null && isMarketTrading(market, at);
  });
}
