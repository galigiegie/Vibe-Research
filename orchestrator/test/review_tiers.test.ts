import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

import "../src/finance/register.ts";
import "../src/finance/register_tasks.ts";
import { complianceGate } from "../src/gate.ts";
import { detectPython } from "../src/init.ts";
import { ServiceError, type ServiceContext } from "../src/service.ts";
import { listViews } from "../src/views.ts";
import { SNAPSHOT_SCHEMA, snapshotKey } from "../src/snapshot.ts";
import { TIERS, TIERS_SOURCE, buildTiers, parsePool, parseReasons, reviewTiers, sealTime, tierOf, type ZtStock } from "../src/finance/review_tiers.ts";
import { TIERS as UI_TIERS } from "../../desktop/src/verticals/finance/lib/reviewTiers.ts";

const REPO = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");
const PY = process.env.VRA_PYTHON ?? detectPython(REPO) ?? detectPython(path.join(REPO, "..")) ?? "python3";

const st = (symbol: string, industry: string, boards: number | null = 1, name = `股${symbol}`): ZtStock => ({ symbol, name, industry, boards });

test("四档的名字和规则:前后端一致", () => {
  assert.deepEqual(UI_TIERS, TIERS);
  assert.deepEqual(TIERS.map((t) => t.id), ["mainline", "today", "scattered", "single"]);
});

test("涨停池解析:池不是数组返回 null;代码要 6 位、去重;行业空写「未分类」;连板数不合法写 null", () => {
  for (const d of [null, {}, { data: null }, { data: { pool: null } }, { data: { pool: "x" } }]) assert.equal(parsePool(d), null);
  assert.deepEqual(parsePool({ data: { pool: [] } }), []);
  assert.deepEqual(parsePool({ data: { pool: [
    { c: "600001", n: "*ST 某 某", hybk: " 半导体 ", lbc: 3, fbt: 93021 },
    { c: "600001", n: "重复", hybk: "银行", lbc: 1 },
    { c: "60000", n: "短", hybk: "银行", lbc: 1 }, { c: 600002, n: "数字代码", hybk: "银行" }, null, "x",
    { c: "000001", n: "平安银行", hybk: "", lbc: 0, fbt: 96000 },
    { c: "000002", n: "万科A", lbc: 1.5, fbt: "92500" },
    { c: "000003", hybk: "地产", lbc: "2", fbt: 150001 },
  ] } }), [
    { symbol: "600001", name: "*ST某某", industry: "半导体", boards: 3, first_seal: "09:30:21" },
    { symbol: "000001", name: "平安银行", industry: "未分类", boards: null, first_seal: null },
    { symbol: "000002", name: "万科A", industry: "未分类", boards: null, first_seal: null },
    { symbol: "000003", name: "", industry: "地产", boards: null, first_seal: null },
  ]);
});

test("首封时间:HMMSS 整数转 HH:MM:SS;分秒越界、竞价前、收盘后、非整数都给 null", () => {
  assert.equal(sealTime(92500), "09:25:00");
  assert.equal(sealTime(130512), "13:05:12");
  assert.equal(sealTime(150000), "15:00:00");
  for (const v of [91459, 150001, 96000, 93061, 92500.5, "92500", null, undefined]) assert.equal(sealTime(v), null, String(v));
});

test("行业内排序:连板数 → 首封早的 → 没有首封时间的排后 → 代码", () => {
  const s = (symbol: string, boards: number, first_seal: string | null): ZtStock => ({ symbol, name: symbol, industry: "出版", boards, first_seal });
  const g = buildTiers([s("600003", 2, "10:00:00"), s("600001", 2, null), s("600002", 2, "09:25:00"), s("600009", 4, "14:00:00"), s("600004", 2, "09:25:00")], [null, null], new Map());
  assert.deepEqual(g[0]!.stocks.map((x) => x.symbol), ["600009", "600002", "600004", "600003", "600001"]);
});

test("题材标签:「A+B+C」拆开、去空去重;同一只取第一条;格式不对的跳过", () => {
  const m = parseReasons({ data: [
    { code: "600001", reason: "芯片+ 存储 ++芯片" }, { code: "600001", reason: "别的" },
    { code: "600002", reason: "" }, { code: 600003, reason: "x" }, { code: "600004" }, null,
  ] });
  assert.deepEqual([...m.entries()], [["600001", ["芯片", "存储"]]]);
  assert.equal(parseReasons(null).size, 0);
  assert.equal(parseReasons({ data: {} }).size, 0);
});

test("分档边界:≥3 且前两天都 ≥2 才算连续集中;前两天有没取到的不算连续", () => {
  assert.equal(tierOf(3, [2, 2]), "mainline");
  assert.equal(tierOf(9, [5, 2]), "mainline");
  assert.equal(tierOf(3, [2, 1]), "today");
  assert.equal(tierOf(3, [1, 2]), "today");
  assert.equal(tierOf(3, [null, 9]), "today");
  assert.equal(tierOf(3, [9, null]), "today");
  assert.equal(tierOf(2, [9, 9]), "scattered");
  assert.equal(tierOf(1, [9, 9]), "single");
});

test("分组:前一天池里没有的行业记 0,池没取到记 null;排序 档位 → 只数 → 行业名;个股按连板数;标签取最多的 3 个", () => {
  const today = [st("600001", "半导体"), st("600002", "半导体", 3), st("300001", "半导体", 2), st("688001", "半导体"),
    st("600010", "汽车"), st("600011", "汽车"), st("600012", "汽车"), st("600020", "电力"), st("600021", "电力"), st("600030", "银行")];
  const p1 = [st("1", "半导体"), st("2", "半导体"), st("3", "汽车"), st("4", "汽车")];
  const reasons = new Map([["600001", ["芯片", "存储"]], ["600002", ["芯片", "封装", "存储"]], ["688001", ["芯片"]], ["300001", ["存储", "芯片", "光刻"]]]);
  const g = buildTiers(today, [p1, null], reasons);
  assert.deepEqual(g.map((x) => [x.industry, x.tier, x.today, x.prev]), [
    ["半导体", "today", 4, [2, null]], ["汽车", "today", 3, [2, null]], ["电力", "scattered", 2, [0, null]], ["银行", "single", 1, [0, null]],
  ]);
  assert.deepEqual(g[0]!.stocks.map((s) => s.symbol), ["600002", "300001", "600001", "688001"]);
  assert.deepEqual(g[0]!.tags, [{ tag: "芯片", count: 4 }, { tag: "存储", count: 3 }, { tag: "封装", count: 1 }]);
  assert.equal(g[0]!.note, "前两个交易日的涨停池没取全,分不出是不是连续");
  assert.equal(g[2]!.note, "", "不到 3 只的不用写");
  const full = buildTiers(today, [p1, [st("5", "半导体"), st("6", "半导体"), st("7", "汽车")]], reasons);
  assert.deepEqual(full.map((x) => [x.industry, x.tier, x.prev, x.note]), [
    ["半导体", "mainline", [2, 2], ""], ["汽车", "today", [2, 1], ""], ["电力", "scattered", [0, 0], ""], ["银行", "single", [0, 0], ""],
  ]);
  assert.deepEqual(buildTiers([], [p1, p1], reasons), []);
  // 同一档里只数多的在前,只数一样才按行业名
  const same = buildTiers([...["1", "2", "3"].map((x) => st(`60000${x}`, "安防")), ...["4", "5", "6", "7"].map((x) => st(`60000${x}`, "半导体"))], [null, null], new Map());
  assert.deepEqual(same.map((x) => x.industry), ["半导体", "安防"]);
});

// ── 整条链路:假取数器(读仓库根目录的 cfg.json,每次调用记一行 calls.log) ──
const FAKE = String.raw`import json,sys,os
a=sys.argv; ep=a[a.index('--endpoint')+1]; out=a[a.index('--out-dir')+1]
sym=a[a.index('--symbol')+1] if '--symbol' in a else ''
args=json.loads(a[a.index('--args')+1]) if '--args' in a else {}
cfg=json.load(open('cfg.json'))
open('calls.log','a').write(json.dumps({'ep':ep,'sym':sym,'args':args})+'\n')
os.makedirs(os.path.join(out,'raw'),exist_ok=True)
n=os.getpid()  # 并发取数时文件名不能撞
def done(env): print(json.dumps(env)); sys.exit(0)
def raw(name,doc):
  ref='raw/%s_%d.json'%(name,n)
  json.dump(doc,open(os.path.join(out,ref),'w'),ensure_ascii=False)
  return ref
if ep=='em_zt_pool':
  d=args.get('date','')
  if d in cfg.get('fail',[]): done({'status':'failed','evidence':[],'errors':[{'source':'eastmoney','error':'HTTP 502'}]})
  pool=cfg.get('pools',{}).get(d)
  ref=raw('em_zt_pool',{'data':None if pool is None else {'pool':pool}})
  if pool is None: done({'status':'partial','degraded':'池为空','evidence':[{'field':'zt_count','value':0,'raw_ref':ref}]})
  done({'status':'ok','evidence':[{'field':'zt_count','value':len(pool),'raw_ref':ref}]})
if ep=='ths_hot_reason':
  d=args.get('date','')
  if d in cfg.get('ths_fail',[]): done({'status':'failed','evidence':[],'errors':[{'source':'ths','error':'HTTP 403'}]})
  rows=cfg.get('reasons',{}).get(d,[])
  ref=raw('ths_hot_reason',{'data':rows})
  done({'status':'ok','evidence':[{'field':'hot_count','value':len(rows),'raw_ref':ref}]})
if ep=='tx_kline':
  rows=cfg.get('klines',{}).get(sym,[])
  if not rows: done({'status':'failed','reason':'腾讯 K 线返回 0 根','evidence':[]})
  ref='raw/extracted_tencent_tencent_kline_%s_%d.json'%(sym,n)
  json.dump({'rows':[{'date':d,'open':1,'high':1,'low':1,'close':1000,'volume':1} for d in rows]},open(os.path.join(out,ref),'w'))
  done({'status':'ok','evidence':[{'field':'kline_points','value':len(rows),'raw_ref':ref}]})
done({'status':'failed','reason':'unknown','evidence':[]})
`;

type Row = { c: string; n: string; hybk: string; lbc: number };
interface Cfg { pools?: Record<string, Row[] | null>; reasons?: Record<string, { code: string; reason: string }[]>; klines?: Record<string, string[]>; fail?: string[]; ths_fail?: string[] }
type Call = { ep: string; sym: string; args: { date?: string; count?: number } };

function fakeCtx(): ServiceContext & { setCfg(c: Cfg): void; calls(): Call[] } {
  const repo = fs.mkdtempSync(path.join(os.tmpdir(), "vra-tiers-"));
  fs.mkdirSync(path.join(repo, "datasources"));
  fs.copyFileSync(path.join(REPO, "datasources", "registry.json"), path.join(repo, "datasources", "registry.json"));
  const scripts = path.join(repo, ".agents", "skills", "data-access", "scripts");
  fs.mkdirSync(scripts, { recursive: true });
  fs.writeFileSync(path.join(scripts, "fetch_endpoint.py"), FAKE);
  const dataRoot = path.join(repo, ".local");
  fs.mkdirSync(dataRoot);
  return {
    repoRoot: repo, dataRoot, python: PY, node: process.execPath,
    setCfg: (c) => fs.writeFileSync(path.join(repo, "cfg.json"), JSON.stringify(c)),
    calls: () => { try { return fs.readFileSync(path.join(repo, "calls.log"), "utf8").trim().split("\n").filter(Boolean).map((l) => JSON.parse(l) as Call); } catch { return []; } },
  };
}
const run = (ctx: ServiceContext, query: Record<string, string>, now: string) => reviewTiers(ctx, query, new AbortController().signal, new Date(now));
const zt = (c: string, hybk: string, lbc = 1, n = `股${c}`): Row => ({ c, n, hybk, lbc });
const many = (prefix: string, hybk: string, k: number) => Array.from({ length: k }, (_, i) => zt(`${prefix}${String(i).padStart(2, "0")}`, hybk));
const eps = (calls: Call[], ep: string) => calls.filter((c) => c.ep === ep);
const cleanup = (ctx: ServiceContext) => fs.rmSync(ctx.repoRoot, { recursive: true, force: true });

test("视图已注册;日期必须是真实的 YYYY-MM-DD,refresh 只认 1", async () => {
  assert.ok(listViews().some((v) => v.id === "review_tiers" && v.label === "涨停分档"));
  const ctx = fakeCtx();
  try {
    ctx.setCfg({});
    for (const q of [{}, { date: "2026-1-8" }, { date: "2026-02-30" }, { date: "20260108" }, { date: "2026-01-08", refresh: "true" }] as Record<string, string>[]) {
      await assert.rejects(run(ctx, q, "2026-01-08T08:00:00Z"), (e: unknown) => e instanceof ServiceError && e.code === "bad_query", JSON.stringify(q));
    }
    assert.deepEqual(ctx.calls(), [], "参数不对什么都不取");
  } finally { cleanup(ctx); }
});

test("涨停分档不再取涨停池", async () => {
  const ctx = fakeCtx();
  try {
    const r = await run(ctx, { date: "2026-01-08" }, "2026-01-08T08:00:00Z");
    assert.equal(r.date, "2026-01-08");
    assert.deepEqual(r.prev_dates, [null, null]);
    assert.equal(r.total, null);
    assert.deepEqual(r.groups, []);
    assert.deepEqual(r.gaps, ["A 股涨停分档不在这套工作台里"]);
    assert.deepEqual(ctx.calls(), []);
  } finally { cleanup(ctx); }
});
