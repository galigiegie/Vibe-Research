import assert from "node:assert/strict";
import fs from "node:fs";
import test from "node:test";
import vm from "node:vm";
import ts from "typescript";
import { chatStream } from "../src/verticals/finance/lib/llm.ts";
import { backend } from "../src/verticals/finance/lib/backend.ts";

function sourceOf() {
  const text = fs.readFileSync(new URL("../src/verticals/finance/pages/DailyReview.tsx", import.meta.url), "utf8");
  const source = ts.createSourceFile("DailyReview.tsx", text, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX);
  const expressions = new Map<string, ts.Expression>();
  function visit(n: ts.Node): void {
    if (ts.isVariableDeclaration(n) && n.initializer) expressions.set(n.name.getText(source), n.initializer);
    ts.forEachChild(n, visit);
  }
  visit(source);
  const compile = (name: string) => ts.transpileModule(`(${expressions.get(name)!.getText(source)})`, {
    compilerOptions: { target: ts.ScriptTarget.ES2022 },
  }).outputText;
  return { text, compile };
}

test("全球指数失败进入可见状态与 AI 摘要，不静默消失", async () => {
  const { text, compile } = sourceOf();
  let globalErr: string | null = null;
  let globalDone = false;
  const fetchingRef = { current: false };
  const noop = () => {};
  const load = vm.runInNewContext(compile("loadPage"), {
    Error, String, Promise,
    fetchingRef,
    api: {
      globalIndices: async () => { throw new Error("全球指数未接入"); },
      macroProbability: async () => { throw new Error("宏观概率未接入"); },
    },
    setGlobalIdx: noop,
    setGlobalDone: (v: boolean) => { globalDone = v; },
    setGlobalErr: (v: string | null) => { globalErr = v; },
    setMacro: noop,
    setMacroErr: noop,
  }) as (refresh?: boolean) => Promise<void>;
  const first = load();
  await load();
  assert.equal(fetchingRef.current, true, "前一轮尚未结束时重复刷新不能叠加请求");
  await first;
  assert.equal(fetchingRef.current, false);
  assert.equal(globalDone, true);
  assert.match(globalErr!, /全球指数未接入/);
  const summary = vm.runInNewContext(compile("dataSummary"), {
    bizDay: "2026-10-08", globalErr, globalIdx: null, globalDone, macroErr: "宏观概率未接入", macro: null,
  });
  assert.match(summary, /【海外指数】.*未接入/);
  assert.match(summary, /【缺口】这一屏没取到海外指数/);
  assert.match(summary, /【业务日】2026-10-08/);
  assert.doesNotMatch(text, /backend\.page\(/, "复盘页不再请求 A 股复盘查询");
});

test("复盘按钮通过真实 chatStream 发出一次页面数据", async () => {
  const { compile } = sourceOf();
  const summary = "【业务日】2026-10-09（美东）\n【缺口】这一屏没取到海外指数";
  const messages: string[] = [];
  const errors: unknown[] = [];
  const loading: boolean[] = [];
  const days: unknown[] = [];
  const original = backend.chat;
  backend.chat = async (message) => {
    messages.push(message);
    return { reply: "客观复盘", redacted: 0 } as Awaited<ReturnType<typeof backend.chat>>;
  };
  try {
    const run = vm.runInNewContext(compile("runReview"), {
      dataSummary: summary, hasLlm: () => true, chatStream,
      dataReady: true, fetchingRef: { current: false }, reviewLoading: false,
      setReviewErr: (error: unknown) => errors.push(error), setNeedConfig: () => {},
      setReviewLoading: (value: boolean) => loading.push(value), setReview: () => {},
      bizDay: "2026-10-09", setReviewDay: (d: unknown) => days.push(d),
    }) as () => Promise<void>;
    await run();
    assert.deepEqual(errors, [null]);
    assert.deepEqual(loading, [true, false]);
    assert.deepEqual(days, ["2026-10-09"]);
    assert.equal(messages.length, 1);
    assert.match(messages[0]!, /不要就它下任何结论/);
    assert.match(messages[0]!, /引用数字时带上它的读法护栏/);
    assert.ok(messages[0]!.includes(summary));
  } finally { backend.chat = original; }
});

test("加载中不能发起复盘；指数取完才算这一屏就绪", async () => {
  const { text, compile } = sourceOf();
  for (const [dataReady, fetching, reviewing] of [[false, true, false], [true, true, false], [true, false, true], [true, false, false]]) {
    let sent = 0;
    const noop = () => {};
    const run = vm.runInNewContext(compile("runReview"), {
      dataReady, fetchingRef: { current: fetching }, reviewLoading: reviewing,
      hasLlm: () => true, dataSummary: "【缺口】指数未取得", chatStream: async () => { sent++; },
      setReviewErr: noop, setNeedConfig: noop, setReviewLoading: noop, setReview: noop, bizDay: "2026-10-09", setReviewDay: noop,
    }) as () => Promise<void>;
    await run();
    assert.equal(sent, dataReady && !fetching && !reviewing ? 1 : 0);
  }
  assert.equal(vm.runInNewContext(compile("dataReady"), { globalDone: false }), false);
  assert.equal(vm.runInNewContext(compile("dataReady"), { globalDone: true }), true);
  assert.match(text, /disabled=\{reviewLoading \|\| !dataReady\}/);
});
