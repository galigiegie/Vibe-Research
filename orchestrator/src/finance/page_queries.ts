/**
 * **界面查询声明**(金融垂类):每一屏要哪些数据、在回答什么问题。
 *
 * 前端只说查询名,端点 id 与参数在这里。这一版只保留美股、港股和全球产业 / 宏观还能取到的块。
 */
import type { PageQueryDef } from "../plugin.ts";

const block = (id: string, title: string, endpoint: string, note: string): PageQueryDef["blocks"][number] =>
  ({ id, title, note, endpoint, required: false });

/** 今日总览、复盘、信号、雷达、产业研究共用的全球块。不再挂 A 股涨停、龙虎榜、板块排名。 */
export const FINANCE_PAGE_QUERIES: Record<string, PageQueryDef> = {
  today: {
    title: "今日总览",
    intent: "美股与港股指数、宏观概率和全球快讯",
    blocks: [
      block("indices", "美股与港股指数", "tx_quotes_batch", "道指、纳指、恒生、恒生科技"),
      block("macro_prob", "宏观概率", "macro_probability", "预测市场对宏观事件的定价"),
      block("global_news", "全球快讯", "em_global_news", "全球财经 7×24"),
    ],
  },
  review: {
    title: "每日复盘",
    intent: "美股与港股指数、宏观日历和产业温度计",
    blocks: [
      block("indices", "美股与港股指数", "tx_quotes_batch", "道指、纳指、恒生、恒生科技"),
      block("macro_cal", "宏观日历", "macro_calendar", "重要宏观数据的公布日"),
      block("macro_prob", "宏观概率", "macro_probability", "预测市场对宏观事件的定价"),
      block("gpu", "算力租金", "gpu_rent_thermometer", "GPU 现货租金"),
    ],
  },
  signals: {
    title: "产业信号",
    intent: "算力、存储、台股月营收和招聘",
    blocks: [
      block("gpu", "算力租金", "gpu_rent_thermometer", "GPU 现货租金"),
      block("tw", "台股月营收", "tw_monthly_revenue", "台湾上市公司月营收"),
      block("dram", "DRAM 现货", "dram_spot_thermo", "DRAM 现货价格"),
      block("hire", "招聘信号", "hiring_anchor_signal", "锚点公司招聘"),
    ],
  },
  radar: {
    title: "资讯雷达",
    intent: "科技头条、赛道 RSS 和全球快讯",
    blocks: [
      block("tech", "科技头条", "techmeme_headlines", "Techmeme"),
      block("rss", "赛道 RSS", "rss_news", "公开 RSS"),
      block("global_news", "全球快讯", "em_global_news", "全球财经 7×24"),
    ],
  },
  sectors: {
    title: "产业研究",
    intent: "赛道资讯、科技头条和招聘,不排 A 股行业涨跌",
    blocks: [
      block("rss", "赛道 RSS", "rss_news", "公开 RSS"),
      block("tech", "科技头条", "techmeme_headlines", "Techmeme"),
      block("hire", "招聘信号", "hiring_anchor_signal", "锚点公司招聘"),
    ],
  },
};
