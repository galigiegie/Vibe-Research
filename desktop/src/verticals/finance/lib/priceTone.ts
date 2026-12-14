/**
 * 美股行情色：涨 / 正收益用 text-rise（绿），跌 / 负收益 / 回撤用 text-fall（红）。
 * 零和缺失用调用方给的中性类名。不借用 text-success / text-danger，那是完成和报错。
 */
export function signedTone(v: number | null | undefined, missing: string, flat = missing): string {
  if (v == null || Number.isNaN(v)) return missing;
  if (v > 0) return "text-rise";
  if (v < 0) return "text-fall";
  return flat;
}
