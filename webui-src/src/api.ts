// 控制台后端调用封装。
//
// 端点写法（AstrBot 约定，别改）：不带前导斜杠、不带插件名，如 "overview"、"config"。
// Dashboard 会把它拼成 /api/v1/plugins/extensions/<plugin>/<endpoint>；
// normalizePluginEndpoint 会校验端点（不能含 ? 或 #），查询参数一律走 params。
import { whenBridgeReady } from "./bridge";

const PAGE_PLUGIN_NAME = "astrbot_plugin_moe_star_whisper";
const DEFAULT_TIMEOUT_MS = 20000;

/** 不同 AstrBot 版本对端点前缀处理略有差异，逐个候选尝试（首个成功即返回）。 */
function endpointCandidates(routePath: string): string[] {
  const clean = routePath.replace(/^\/+/, "");
  const list = [clean, "/" + clean, `${PAGE_PLUGIN_NAME}/${clean}`, `/${PAGE_PLUGIN_NAME}/${clean}`];
  return [...new Set(list.map((s) => s.replace(/\/+/g, "/")).filter(Boolean))];
}

/** 后端明确回的业务错误：绝不能当成「路由不存在」去换候选重试（POST 会重复写）。 */
class BusinessError extends Error {
  readonly isBusiness = true;
}

const ROUTE_MISSING_RE = /未找到.*路由|route.*not.*found|not.*found.*route/i;

function isRouteMissing(payload: any): boolean {
  if (!payload || typeof payload !== "object") return false;
  // v1.11.10：只认显式 404 状态码 / 桥接层的路由缺失标记。
  // 以前拿 message 全文做 /404|not found/i 包含匹配，业务错误（uid 或群号里带
  // 404、后端 "record not found"）会被误判成路由缺失，换 4 种端点写法重试，
  // config / debug/redraw / debug/reset 可能重复写入，还把真实错误吞掉。
  const rawStatus = typeof payload.status === "number" ? payload.status : payload.statusCode;
  const code = Number(payload.code ?? rawStatus);
  if (code === 404) return true;
  if (payload.routeMissing === true || payload.error === "route_not_found") return true;
  const detail = String(payload.error || "") + " " + String(payload.detail || "");
  return ROUTE_MISSING_RE.test(detail);
}

function isRouteMissingError(e: any): boolean {
  // 业务错误一律不重试，即使它的文案里恰好含 404 / not found
  if (e instanceof BusinessError || e?.isBusiness === true) return false;
  if (isRouteMissing(e)) return true;
  const text = String(e?.message || e?.toString?.() || e || "");
  return ROUTE_MISSING_RE.test(text) || /\b404\b|not found/i.test(text);
}

function withTimeout<T>(promise: Promise<T>, ms: number, label: string): Promise<T> {
  return new Promise<T>((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error(`请求超时（${label}，${ms}ms）`)), ms);
    promise.then(
      (v) => {
        clearTimeout(timer);
        resolve(v);
      },
      (e) => {
        clearTimeout(timer);
        reject(e);
      }
    );
  });
}

/** 解信封：Dashboard 已剥一层 data，这里再兼容 status/data 与 code/data 两种形状。 */
function unwrap(payload: any): any {
  if (payload && typeof payload === "object") {
    if (payload.status === "error") throw new BusinessError(payload.message || "请求失败");
    if (payload.status === "ok" && "data" in payload) return payload.data;
    if (Object.prototype.hasOwnProperty.call(payload, "code")) {
      if (payload.code !== 0) throw new BusinessError(payload.message || "请求失败");
      return payload.data;
    }
  }
  return payload;
}

async function request(
  path: string,
  method: "GET" | "POST",
  params?: Record<string, any>,
  timeoutMs?: number
): Promise<any> {
  const br = await whenBridgeReady();
  const candidates = endpointCandidates(path);
  const errors: string[] = [];
  const ms = timeoutMs ?? DEFAULT_TIMEOUT_MS;

  for (const candidate of candidates) {
    try {
      const payload =
        method === "GET"
          ? await withTimeout(br.apiGet(candidate, params), ms, "GET " + candidate)
          : await withTimeout(br.apiPost(candidate, params || {}), ms, "POST " + candidate);
      if (isRouteMissing(payload)) {
        errors.push(String(payload?.message || payload?.error || "未找到该路由"));
        continue;
      }
      return unwrap(payload);
    } catch (e: any) {
      // 只有「路由不存在」才值得换一种写法重试；业务错误必须立刻抛出
      // （POST 尤其如此——重试可能造成重复写入）。
      if (!isRouteMissingError(e)) throw e;
      errors.push(e?.message || String(e));
    }
  }
  throw new Error(errors[0] || "未找到可用的控制台 API 路由");
}

/** GET，endpoint 如 "overview"、"records"。查询参数走 params。 */
export function apiGet<T = any>(endpoint: string, params?: Record<string, any>, timeoutMs?: number): Promise<T> {
  return request(endpoint, "GET", params, timeoutMs) as Promise<T>;
}

/** POST，endpoint 如 "config"、"debug/redraw"。 */
export function apiPost<T = any>(endpoint: string, body?: Record<string, any>, timeoutMs?: number): Promise<T> {
  return request(endpoint, "POST", body, timeoutMs) as Promise<T>;
}

// ------------------------------------------------------------------ //
// 图卡取图：页面在 sandbox iframe 里，读不到服务器上 card_path 指向的本地文件，
// 也没有带鉴权的静态图片 URL；统一走 /card 桥接接口回 base64 拼 data URL。
// 缓存只做短时预览用（重绘后 60s 内会自然刷新），且限容量避免大图常驻内存。
// ------------------------------------------------------------------ //
const CARD_CACHE_TTL_MS = 60_000;
const CARD_CACHE_MAX = 24;
const cardCache = new Map<string, { at: number; url: string }>();

export async function cardDataUrl(uid: string, date: string, thumb = false): Promise<string> {
  const key = `${uid}|${date}|${thumb ? "t" : "f"}`;
  const hit = cardCache.get(key);
  if (hit && Date.now() - hit.at < CARD_CACHE_TTL_MS) return hit.url;
  const raw = await apiGet<{ mime: string; data: string }>(
    "card", { uid, date, thumb: thumb ? 1 : 0 }, 30000
  );
  const url = `data:${raw?.mime || "image/png"};base64,${raw?.data || ""}`;
  cardCache.set(key, { at: Date.now(), url });
  if (cardCache.size > CARD_CACHE_MAX) {
    const oldest = cardCache.keys().next().value;
    if (oldest) cardCache.delete(oldest);
  }
  return url;
}

// ------------------------------------------------------------------ //
// 类型（与 webui_api.py 返回形状对应，只声明用到的字段）
// ------------------------------------------------------------------ //

export interface Totals {
  draws: number;
  users: number;
  groups: number;
  days: number;
  cards: number;
}

export interface DayStat {
  date: string;
  draws: number;
  users: number;
  avg_score: number;
  lucky?: number;
  unlucky?: number;
  great?: number;
  bad?: number;
}

export interface RecordRow {
  uid: string;
  nickname: string;
  avatar?: string;
  date: string;
  grade: string;
  score: number;
  group_id: string;
  group_name: string;
  created_at: string;
  streak: number;
  lucky_color: string;
  lucky_item: string;
  llm_used: boolean;
  sign_text: string;
  has_card: boolean;
}

export interface Overview {
  version: string;
  today: string;
  range_from: string;
  totals: Totals;
  day: DayStat;
  trend: DayStat[];
  grades: Record<string, number>;
  recent: RecordRow[];
  recent_users: UserRow[];
  counts: Record<string, number>;
  /** v1.11.12：真实累计发放 / 消耗（counts.ledger 只是流水笔数，别混用）。 */
  stardust?: { income: number; spend: number };
  switches: Record<string, any>;
}

/** 抽过签的用户（用户列表页 / 总览快捷入口）。 */
export interface UserRow {
  uid: string;
  nickname: string;
  avatar: string;
  draws: number;
  first_date: string;
  last_date: string;
  avg_score: number;
  best_score: number;
  groups: number;
  last_group_id: string;
  last_group_name: string;
}

export interface UsersPayload {
  users: { total: number; page: number; size: number; rows: UserRow[] };
  keyword: string;
  order: string;
}

/** 群活跃行（口径：每条记录=用户当天第一次抽签所在的群，不会重复计算）。 */
export interface GroupRow {
  group_id: string;
  group_name: string;
  draws: number;
  users: number;
  avg_score: number;
  great: number;
  bad: number;
  cards: number;
  last_date: string;
}

export interface RecordsPayload {
  records: { total: number; page: number; size: number; rows: RecordRow[] };
  groups: { group_id: string; group_name: string; draws: number }[];
  grades: string[];
  filters: Record<string, any>;
  today: string;
}

export interface StatsPayload {
  days: number;
  range_from: string;
  range_to: string;
  trend: DayStat[];
  grades: Record<string, number>;
  grades_all: Record<string, number>;
  grade_daily: { date: string; grade: string; n: number }[];
  hours: number[];
  groups: GroupRow[];
  groups_all: GroupRow[];
  group_share: { name: string; value: number }[];
  private: { draws: number; users: number };
  jobs: {
    by_status: Record<string, { n: number; avg_ms: number }>;
    total: number;
    ok: number;
    success_rate: number;
    by_day: { date: string; total: number; ok: number }[];
  };
  ledger: {
    by_reason: { reason: string; total: number; n: number }[];
    by_day: { day: string; income: number; spend: number }[];
    income: number;
    spend: number;
  };
  dims: Record<string, number>;
  dims_sampled: number;
  lucky_items: { name: string; n: number }[];
  lucky_colors: { name: string; hex: string; n: number }[];
  constellations: { name: string; n: number }[];
  streaks: Record<string, number>;
}

export interface UserPayload {
  uid: string;
  today: string;
  nickname: string;
  last_group_id: string;
  last_group_name: string;
  fortune: {
    grade: string;
    score: number;
    streak: number;
    sign_text: string;
    lucky_color: string;
    card_path: string;
    group_id: string;
    group_name: string;
    has_card: boolean;
    reroll_count: number;
    llm_used: boolean;
    llm_note: string;
  } | null;
  profile: {
    constellation: string;
    birthday: string;
    streak: number;
    max_streak: number;
    last_draw_date: string;
    nickname: string;
    seed_nonce: number;
  };
  balance: number;
  items: Record<string, number>;
  /** v1.11.12：等级 / 成就 / 今日任务（老后端可能没有，故可选）。 */
  economy?: {
    stats: {
      balance: number;
      total_earned: number;
      total_spent: number;
      fun_kinds: number;
      draw_days: number;
      max_streak: number;
    };
    level: {
      level: number;
      title: string;
      floor: number;
      next: number | null;
      progress: number;
      to_next: number;
    };
    achievements: { name: string; desc: string; cur: number; need: number; done: boolean }[];
    done_achievements: number;
    tasks: Record<string, boolean>;
    tasks_done: number;
    tasks_total: number;
  };
  draw_jobs: {
    id: number;
    status: string;
    workflow: string;
    error: string;
    duration_ms: number;
    image_path: string;
  }[];
  history: {
    date: string;
    grade: string;
    score: number;
    streak: number;
    lucky_color: string;
    has_card: boolean;
    group_id: string;
    group_name: string;
  }[];
  ledger: { delta: number; reason: string; ref_date: string; created_at: string }[];
  calendar: { date: string; grade: string; score: number; has_card?: boolean }[];
  recent_uids: string[];
  config: Record<string, any>;
}

export interface ConfigPayload {
  schema: Record<string, any>;
  values: Record<string, any>;
  meta: { plugin: string; version: string; writable: boolean; field_count: number };
}

/** 推送事件（push_log 表，持久化保留最近 500 条，重启不丢）。 */
export interface PushEvent {
  ts: string;
  kind: string;
  message: string;
  gid?: string;
  targets?: string[];
  platform?: string;
  with_card?: boolean;
  error?: string;
}

/** 「每日推送」面板（/pushlog）：实时状态 + 目标群 + 最近事件。 */
export interface PushLogPayload {
  enabled: boolean;
  push_time: string;
  timezone: string;
  next_at: string;
  wait_seconds: number;
  targets: { group_id: string; group_name: string; platform: string; sendable: boolean }[];
  disabled_active: number;
  /** 群号 -> 群名（fortunes 的群名快照，事件文案用它把群号翻译成群名）。 */
  group_names: Record<string, string>;
  /** 事件（分页）：首页面板取最近几条，完整日志在「推送记录」页翻页看。 */
  events: PushEvent[];
  events_meta: { total: number; page: number; size: number };
}

/** 推送留档行（push_history 表，一群一天一条，永不清理）。 */
export interface PushHistoryRow {
  group_id: string;
  group_name: string;
  date: string;
  ts: string;
  caption: string;
  card_path: string;
  has_card: boolean;
}

/** 推送记录页（/pushhistory）：每日推送永久留档。 */
export interface PushHistoryPayload {
  history: { total: number; page: number; size: number };
  rows: PushHistoryRow[];
  groups: { group_id: string; group_name: string; draws: number }[];
  filters: { days: number; date_from: string; group_id: string };
  today: string;
}

/** 节日日历（/calendar）：某年某月的每天农历/节气/节日与出图彩蛋。 */
export interface CalendarFestival {
  name: string;
  kind: string;
  kind_label: string;
  custom: string;
}

export interface CalendarEgg {
  name: string;
  name_en: string;
  kind: string;
  custom: string;
  scene_zh: string;
  phrases: string[];
}

export interface CalendarDay {
  date: string;
  day: number;
  weekday: number;
  is_today: boolean;
  lunar_text: string;
  ganzhi_text: string;
  lunar_key: string;
  jieqi: string;
  festivals: CalendarFestival[];
  egg: CalendarEgg | null;
}

export interface CalendarEvent {
  date: string;
  day: number;
  jieqi: string;
  festivals: CalendarFestival[];
  egg: CalendarEgg | null;
}

export interface CalendarPayload {
  year: number;
  month: number;
  today: string;
  first_weekday: number;
  days: CalendarDay[];
  events: CalendarEvent[];
}
