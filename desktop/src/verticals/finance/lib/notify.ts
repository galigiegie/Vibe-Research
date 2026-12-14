/**
 * 定时提醒与收件箱的界面数据(后端见 orchestrator/src/notify.ts + finance/schedule.ts)。
 * Bot token 后端只回显打码后的样子;这里也不缓存用户填的原文。
 */
export interface NotifyJob {
  id: string;
  label: string;
  description: string;
  default_at: string;
  at: string;
  enabled: boolean;
  last_day: string | null;
  last_run_at: string | null;
  status: "ok" | "failed" | "blocked" | "skipped" | "running" | null;
  note: string;
  running: boolean;
}

export type WebhookKind = "telegram";

export interface NotifyWebhook { id: string; kind: WebhookKind; kind_label: string; label: string; enabled: boolean; token: string; chat_id: string }

/** 推送渠道表单上的说明。token 不写进这句话。 */
export const TELEGRAM_HELP = "在 Telegram 里打开 @BotFather,发送 /newbot,按提示起名。它会给你一串 token,形如 123456789:AAH…,填在上面。token 只存在本机,保存后页面上只显示打码。然后给这个机器人发一条消息:私聊直接发;群组要先把机器人拉进群并说一句话;频道要把它加为管理员。chat id 可以是你的数字 id、群 id(一般是负数)或频道用户名(如 @channelname)。点「读取最近的 chat id」会由本机向 Telegram 查询最近跟机器人说过话的会话;也可以自己在浏览器打开 https://api.telegram.org/bot<token>/getUpdates(把 <token> 换成你的 token),在返回的 chat.id 里找。查自己的数字 id 还可以给 @userinfobot 发一条消息。";

export interface InboxItem { id: string; at: string; job: string; job_label: string; title: string; lines: string[]; link?: string; read: boolean; kind: "message" | "notice" }

export interface NotifyOverview {
  scheduler: {
    running: boolean;
    registered: boolean;
    time_zone: string | null;
    gate_note: string;
    gate: { day: string; status: "open" | "closed" | "unavailable"; reason?: string; checked_at: string } | null;
    ui_base: string;
  };
  jobs: NotifyJob[];
  settings: {
    system: boolean;
    system_supported: boolean;
    quiet: { enabled: boolean; from: string; to: string };
    cooldown_min: number;
    webhooks: NotifyWebhook[];
  };
  inbox: { items: InboxItem[]; unread: number; total: number };
}

/** 收件箱有变化(标已读、清空、手动运行)时广播,侧栏的未读数跟着刷新 */
export const NOTIFY_CHANGED = "vr-notify-changed";

export function jobStatusLabel(job: Pick<NotifyJob, "status" | "running">): { text: string; tone: "ok" | "warn" | "bad" | "muted" } {
  if (job.running || job.status === "running") return { text: "运行中", tone: "muted" };
  switch (job.status) {
    case "ok": return { text: "已运行", tone: "ok" };
    case "failed": return { text: "失败", tone: "bad" };
    case "blocked": return { text: "等待中", tone: "warn" };
    case "skipped": return { text: "今天不运行", tone: "muted" };
    default: return { text: "还没运行过", tone: "muted" };
  }
}

/** 本地时间显示(收件箱时间是 UTC ISO) */
export function formatInboxTime(iso: string, now = new Date()): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const sameDay = d.toDateString() === now.toDateString();
  return d.toLocaleString("zh-CN", sameDay ? { hour: "2-digit", minute: "2-digit" } : { month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" });
}
