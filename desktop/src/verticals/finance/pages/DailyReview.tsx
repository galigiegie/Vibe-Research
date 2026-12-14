import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Globe, Loader2, RefreshCw } from "lucide-react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { noRemoteImages } from "../../../core/ai/noRemoteImages";
import { PageHeader } from "@/components/ui/PageHeader";
import { useAiPage } from "../../../core/ai/pageContext";
import { GlassCard } from "@/components/ui/GlassCard";
import { Disclaimer } from "@/components/ui/Disclaimer";
import { SaveNoteButton } from "@/components/ui/SaveNoteButton";
import { api, type GlobalIndex, type MacroProbability } from "@/lib/api";
import { signedTone } from "@/lib/priceTone";
import { chatStream, hasLlm } from "@/lib/llm";

/** 美东日历日,当作这一屏的业务日 */
function nyDay(now = new Date()): string {
  return now.toLocaleDateString("en-CA", { timeZone: "America/New_York" });
}

function pct(v: number | null): string {
  if (v === null) return "—";
  return `${v > 0 ? "+" : ""}${v.toFixed(2)}%`;
}

/**
 * 每日复盘:美股指数和宏观概率。
 */
export function DailyReview() {
  const [globalIdx, setGlobalIdx] = useState<GlobalIndex[] | null>(null);
  const [globalErr, setGlobalErr] = useState<string | null>(null);
  const [globalDone, setGlobalDone] = useState(false);
  const [macro, setMacro] = useState<MacroProbability | null>(null);
  const [macroErr, setMacroErr] = useState<string | null>(null);
  const fetchingRef = useRef(false);
  const [review, setReview] = useState("");
  const [reviewErr, setReviewErr] = useState<string | null>(null);
  const [reviewLoading, setReviewLoading] = useState(false);
  const [reviewDay, setReviewDay] = useState<string | null>(null);
  const [needConfig, setNeedConfig] = useState(false);
  const bizDay = nyDay();

  const loadPage = async (refresh = false) => {
    if (fetchingRef.current) return;
    fetchingRef.current = true;
    setGlobalErr(null);
    setGlobalDone(false);
    setMacroErr(null);
    try {
      setGlobalIdx(await api.globalIndices(refresh));
    } catch (e) {
      setGlobalIdx(null);
      setGlobalErr(e instanceof Error ? e.message : String(e));
    } finally {
      setGlobalDone(true);
    }
    try {
      setMacro(await api.macroProbability(refresh));
    } catch (e) {
      setMacro(null);
      setMacroErr(e instanceof Error ? e.message : String(e));
    }
    fetchingRef.current = false;
  };

  useEffect(() => { void loadPage(); }, []);

  const dataReady = globalDone;
  const dataSummary = [
    `【业务日】${bizDay}（美东）`,
    globalErr
      ? `【海外指数】${globalErr}`
      : (globalIdx ?? []).map((g) => `${g.name} ${g.price ?? "—"} ${pct(g.change_pct)}${g.note ? `（${g.note}）` : ""}`).join("\n") || "【海外指数】还没有",
    globalErr ? "【缺口】这一屏没取到海外指数" : "",
    macroErr ? `【缺口】宏观概率 ${macroErr}` : (macro?.items ?? []).slice(0, 8).map((it) => `${it.topic} ${it.title} ${it.prob ?? "—"}`).join("\n"),
    macro?.how_to_read?.length ? `【读法·宏观概率】${macro.how_to_read.join("；")}` : "",
  ].filter(Boolean).join("\n");

  const runReview = async () => {
    if (!dataReady || fetchingRef.current || reviewLoading) return;
    if (!hasLlm()) { setNeedConfig(true); return; }
    setNeedConfig(false);
    setReviewErr(null);
    setReviewLoading(true);
    setReviewDay(bizDay);
    try {
      let text = "";
      await chatStream(
        [{ role: "user", content: "根据这一屏的事实写一份复盘。不要就它下任何结论。引用数字时带上它的读法护栏。只整理指数和宏观,不预测涨跌,不给买卖建议。" }],
        dataSummary,
        { onDelta: (t) => { text = t; setReview(text); } },
      );
    } catch (e) {
      setReviewErr(e instanceof Error ? e.message : String(e));
    } finally {
      setReviewLoading(false);
    }
  };

  useAiPage({
    key: "daily-review",
    title: "每日复盘",
    context: dataSummary,
    suggestions: ["道指和纳指今天各自怎样", "宏观概率里哪几条快到期", "这一屏缺了什么"],
  });

  return (
    <div>
      <PageHeader
        title="每日复盘"
        subtitle="美股指数,加上宏观事件的市场定价。数字是公开行情的整理,不预测涨跌。"
        actions={
          <button onClick={() => void loadPage(true)} className="inline-flex items-center gap-1.5 rounded-lg border border-border px-3 py-1.5 text-xs hover:bg-muted/40">
            <RefreshCw className="h-3.5 w-3.5" /> 刷新
          </button>
        }
      />
      <GlassCard className="mb-4">
        <h2 className="mb-2 flex items-center gap-1.5 text-sm font-semibold"><Globe className="h-4 w-4 text-primary" /> 美股指数</h2>
        {globalErr && <p className="text-sm text-warning">{globalErr}</p>}
        {!globalErr && !globalDone && <p className="flex items-center gap-2 text-sm text-muted-foreground"><Loader2 className="h-4 w-4 animate-spin" /> 正在取指数…</p>}
        {globalIdx && (
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
            {globalIdx.map((g) => (
              <div key={g.key} className="rounded-lg border border-border px-3 py-2" title={g.note || undefined}>
                <p className="text-[11px] text-muted-foreground">{g.region} · {g.name}</p>
                <p className="font-mono text-lg">{g.price ?? "—"}</p>
                <p className={`font-mono text-xs ${signedTone(g.change_pct, "text-muted-foreground")}`}>{pct(g.change_pct)}</p>
              </div>
            ))}
          </div>
        )}
      </GlassCard>
      <GlassCard className="mb-4">
        <h2 className="mb-2 text-sm font-semibold">宏观概率</h2>
        {macroErr && <p className="text-sm text-warning">{macroErr}</p>}
        {macro && (
          <ul className="space-y-1.5 text-sm">
            {macro.items.slice(0, 8).map((it) => (
              <li key={`${it.topic}:${it.title}:${it.leg}`} className="flex justify-between gap-3">
                <span className="min-w-0 truncate">{it.topic} · {it.title || it.leg}</span>
                <span className="shrink-0 font-mono text-muted-foreground">{it.prob === null ? "—" : `${it.prob}`}</span>
              </li>
            ))}
          </ul>
        )}
        {macro?.how_to_read?.length ? <p className="mt-2 text-[11px] text-muted-foreground">{macro.how_to_read.join("；")}</p> : null}
      </GlassCard>
      <GlassCard>
        <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold">让 AI 按这一屏写复盘</h2>
          <button onClick={() => void runReview()} disabled={reviewLoading || !dataReady}
            className="rounded-lg bg-primary px-3 py-1.5 text-xs text-primary-foreground disabled:opacity-50">
            {reviewLoading ? "正在写…" : "写一份复盘"}
          </button>
        </div>
        {needConfig && <p className="text-sm text-warning">还没接入 AI。到左侧「接入 AI」选一个来源并通过测试后再写。</p>}
        {reviewErr && <p className="text-sm text-warning">{reviewErr}</p>}
        {reviewDay !== bizDay && (
          <p className="mb-2 text-xs text-muted-foreground">这份复盘是按 {reviewDay ?? "业务日未知"} 的数据写的,和现在这一屏的业务日不一样。</p>
        )}
        {review ? (
          <>
            <div className="prose prose-sm max-w-none text-sm">
              <ReactMarkdown remarkPlugins={[remarkGfm]} components={noRemoteImages}>{review}</ReactMarkdown>
            </div>
            <div className="mt-3"><SaveNoteButton kind="复盘" title={`每日复盘 ${reviewDay ?? "（业务日未知）"}`} content={review} /></div>
          </>
        ) : !needConfig && !reviewErr && !reviewLoading ? (
          <p className="mt-3 text-sm text-muted-foreground">
            快速复盘会把这一屏已经取到的客观数据、缺口与读法护栏交给所选模型整理；它不会启动完整研究工具链。
            需要完整的多阶段流程，请进入<Link to="/research" className="text-primary hover:underline">个股研究</Link>。
          </p>
        ) : null}
      </GlassCard>
      <Disclaimer />
    </div>
  );
}
