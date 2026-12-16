// The server API (app/routes/api). Every call carries the token; a 401 ends the sign-in.
import { callRoute, keep, KEPT_MESSAGE, WAIT_MESSAGE, webRoute, workingOffline } from "./offline";
import { API_BASE } from "./host";

export class ApiError extends Error {
  status: number;
  code: string;
  field?: string;
  fields?: Record<string, string>;

  constructor(status: number, code: string, message: string, field?: string, fields?: Record<string, string>) {
    super(message);
    this.status = status;
    this.code = code;
    this.field = field;
    this.fields = fields;
  }
}

const TOKEN_KEY = "cw.token";
const listeners = new Set<(message: string) => void>();

export function getToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setToken(token: string | null): void {
  try {
    if (token) localStorage.setItem(TOKEN_KEY, token);
    else localStorage.removeItem(TOKEN_KEY);
  } catch {
    /* storage unavailable: the sign-in lasts until the window closes */
  }
}

/** Called with a message when the server ends the sign-in. */
/** Someone took the business offline (the website said 423): the frame asks for /me again to show it. */
/** Something was saved: reload the pages on screen, and the rest in the background (cache.ts refreshPages). */
export function somethingSaved(): void {
  window.dispatchEvent(new Event("cw-saved"));
}

export function offlineLockSeen(): void {
  window.dispatchEvent(new Event("cw-offline-lock"));
}

export function onSignedOut(fn: (message: string) => void): () => void {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

interface CallOptions {
  method?: "GET" | "POST";
  body?: unknown;
  background?: boolean; // the app checking (not the person): doesn't count as activity
  signal?: AbortSignal;
  offlineCode?: string; // sending back what was recorded offline (offline.ts)
}

export function call<T>(path: string, options: CallOptions = {}): Promise<T> {
  const method = (options.method ?? "GET").toUpperCase();
  if (method === "GET" || options.signal || options.offlineCode) return sendCall<T>(path, options);
  return once(onceKey(`call ${method}`, path, options.body), () => sendCall<T>(path, options));
}

async function sendCall<T>(path: string, options: CallOptions = {}): Promise<T> {
  // Working offline: changes are kept on this computer (or wait for the internet)
  if (!options.offlineCode) {
    const route = callRoute(path, options.method);
    if (route === "keep") {
      keep("call", path, options.body);
      return { message: KEPT_MESSAGE, take_from: [], now_low: [], ok: true } as T;
    }
    if (route === "wait") throw new ApiError(0, "needs_internet", WAIT_MESSAGE);
  }
  const headers: Record<string, string> = { Accept: "application/json" };
  if (options.offlineCode) headers["X-CW-Offline"] = options.offlineCode;
  const token = getToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  if (options.body !== undefined) headers["Content-Type"] = "application/json";
  if (options.background) headers["X-CW-Background"] = "1";

  let response: Response;
  try {
    response = await fetch(`${API_BASE}/api/v1${path}`, {
      method: options.method ?? "GET",
      headers,
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
      signal: options.signal,
      credentials: "omit",
    });
  } catch (e) {
    if ((e as Error).name === "AbortError") throw e;
    throw new ApiError(0, "offline", "CountWell One can't be reached. Check your internet connection and try again.");
  }

  let data: Record<string, unknown> = {};
  try {
    data = await response.json();
  } catch {
    /* not JSON: an error page or nothing */
  }
  if (!response.ok) {
    const message =
      (data.message as string) || (data.detail as string) || (data.error as string) || `Error ${response.status}`;
    const code = typeof data.error === "string" && !data.detail ? data.error : String(response.status);
    if (response.status === 401 && token && !path.startsWith("/auth/") && !workingOffline()) {
      setToken(null);
      listeners.forEach((fn) => fn(message));
    }
    if (response.status === 423) offlineLockSeen();
    throw new ApiError(response.status, code, message, data.field as string | undefined,
      (data.fields as Record<string, string> | undefined) ?? undefined);
  }
  if (options.method === "POST" && !options.background && !/^\/(keepalive|auth\/|offline\/)/.test(path)) somethingSaved();
  return data as T;
}

/** A picture or a file from the API (with the token), as a local address for <img src>. Null if there is none. */
export async function callBlobUrl(path: string): Promise<string | null> {
  const token = getToken();
  try {
    const response = await fetch(`${API_BASE}/api/v1${path}`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
      credentials: "omit",
    });
    if (!response.ok) return null;
    return URL.createObjectURL(await response.blob());
  } catch {
    return null;
  }
}

// ---- What the server answers (see app/routes/api) -------------------------------------------------

export interface Colors {
  bar: string | null;
  primary: string | null;
  second: string | null;
  third: string | null;
}

export interface BusinessCard {
  name: string;
  username: string;
  currency: string;
  logo: string | null;
  colors: Colors;
  css: string[];
  /** Settings → Manufacturing */
  manufacturing: boolean;
}

export interface PageLink {
  key: string;
  label: string;
  icon: string;
  group: number;
  ready: boolean;
  /** The number next to the page in the list on the left (administrators: sales and purchases not seen yet) */
  badge?: number;
}

export interface Me {
  user: {
    id: number;
    name: string;
    first_name: string;
    username: string;
    email: string | null;
    role: string;
    role_label: string;
    must_change_password: boolean;
    photo: boolean;
    photo_version: number;
  };
  business: BusinessCard;
  /** Branches: the one this sign-in works in, and where else the person may work */
  branch: { key: string; name: string };
  branches?: { key: string; name: string; here: boolean }[];
  pages: PageLink[];
  counts: { notifications: number; messages: number };
  web: string;
  /** Settings → Clock in */
  clock: { required: boolean; in_today: boolean; today: string };
  /** Working offline: may this person, and is someone offline now */
  offline: { mode: boolean; allowed: boolean; lock: { by: string; since: string | null; mine: boolean; message: string } | null };
}

export interface Dashboard {
  currency: string;
  money: boolean;
  days: number;
  ranges: { days: number; label: string }[];
  range_label: string;
  compare_text: string;
  group: string;
  month_label: string;
  kpis: {
    sales: number;
    sales_change: number | null;
    orders: number;
    orders_last: number;
    profit: number | null;
    profit_change: number | null;
    profit_margin: number | null;
    income: number | null;
    income_change: number | null;
    money_out: number | null;
    money_out_change: number | null;
    net: number | null;
    net_last: number | null;
    employees: number;
  };
  chart: {
    labels: string[];
    span?: number[] | null;
    sales: number[];
    orders: number[];
    income: number[] | null;
    out: number[] | null;
    profit: number[] | null;
  };
  out_categories: { name: string; amount: number }[];
  low_stock: { sku: string; name: string; quantity: number; min_level: number; unit: string }[];
  watch: { sku: string; name: string; quantity: number; min_level: number; unit: string; low: boolean }[];
  payroll: { paid: number; paid_count: number; staff_count: number; remaining: number; unpaid: string[] } | null;
  recent_sales: {
    number: string;
    customer: string;
    date: string;
    total: number;
    pending: number;
    items: string;
    notes: string;
  }[];
}

// ---- Sales, Stock, Finance (app/routes/api/pages.py) ----------------------------------------------

export interface Seen {
  on: boolean;
  tip: string;
}

export interface SaleRow {
  id: number;
  seen: Seen;
  ref: string;
  number: string;
  date: string;
  customer: string;
  items: string;
  notes: string;
  total: number;
  pending: number;
  paid_later: number;
  price: "under" | "over" | null;
  price_diff: number;
  by: string;
  picked: string;
  /** Returns: what came back, whether this person may return it, the pop-up's rows */
  returned: { quantity: number; refund: number; numbers: string[] } | null;
  can_return?: boolean;
  return_lines?: { id: number; name: string; sold: number; returned: number; price: number; in_stock_list: boolean }[];
  /** The order's steps: null = handed over at the counter */
  status: string | null;
  step?: string;
  step_label?: string;
  steps?: { status: string; label: string; at: string | null; by: string; emailed: boolean }[];
  deliver_to?: string;
  paid?: number;
  pay_state?: "paid" | "part" | "unpaid";
  partner_id?: number | null;
  partner?: { phone: string; email: string } | null;
  /** a receipt prints during the first 24 hours; after that it is only a copy (⋮ › Proof) */
  can_print?: boolean;
}

/** A saved partner (the Partners page; the customer of an order) */
export interface PartnerChoice {
  id: number;
  name: string;
  phone: string;
  email: string;
  address: string;
}

export interface SalesPage {
  currency: string;
  admin: boolean;
  month_label: string;
  q: string;
  price: string | null;
  kpis: { month_total: number; month_orders: number; change: number | null; compare_label?: string; last_total?: number; average: number; today_total: number; today_orders: number };
  sales: SaleRow[];
  pending: { ref: string; number: string; customer: string; date: string; pending: number; total: number }[];
  top_customers: { name: string; amount: number }[];
  top_products: { name: string; amount: number }[];
  products: { id: number; sku: string; name: string; quantity: number; unit: string; price: number }[];
  customers: string[];
  /** the chips above the list: To deliver, Delivered, Not paid */
  step: string | null;
  step_counts: { open: number; unpaid: number };
  statuses: { key: string; label: string }[];
  partners: PartnerChoice[];
}

export interface StockLocation {
  id: number;
  name: string;
  bulk: boolean;
  items: number;
}

export interface StockPage {
  currency: string;
  decimals: boolean | number;
  can_buy: boolean;
  admin: boolean;
  can_move: boolean;
  can_place: boolean;
  /** product photos: managers and administrators add and remove them */
  can_photo: boolean;
  /** the tax rates a product can be sold with (administrators, when the business is registered for tax) */
  tax_rates?: { id: number; label: string; default: boolean }[];
  pricing: { transport: number; expenses: number | null; keep: number; expenses_known: boolean } | null;
  all_locations: StockLocation[];
  q: string;
  where: string;
  kpis: { items: number; low: number; value: number; last_purchase: string | null };
  waiting: { id: number; name: string; sku: string; quantity: number; unit: string; place: string; place_id: number }[];
  products: StockProduct[];
  movements: { kind: string; name: string; quantity: number; date: string; total: number | null }[];
  locations: { id: number; name: string; products: number; items: number; bulk: boolean }[];
  locations_found: number;
  locations_total: number;
  moves: { name: string; quantity: number; from: string; to: string }[];
  purchases: StockPurchase[];
  can_rent?: boolean;
  rentals: StockRental[];
  /** Property › Business equipment */
  equipment: StockEquipment[];
}

/** Manufacture (Settings → Manufacturing): its own page. Quantities are in QoP (quantity of preference). */
export interface Making {
  currency: string;
  /** digits after the point in the currency (RWF 0, USD 2) */
  decimals?: number;
  days: string;
  label: string;
  periods: { key: string; label: string }[];
  can_recipe: boolean;
  can_make: boolean;
  admin: boolean;
  totals: { runs: number; made: number; spoiled: number; cost: number; other: number };
  /** what each product really cost in the period */
  products: { id: number; name: string; unit: string; runs: number; made: number; spoiled: number; good: number; spoiled_pct: number; unit_cost: number; price: number; margin: number | null }[];
  /** the inputs used against the recipes */
  inputs: { id: number; name: string; unit: string; planned: number; used: number; extra: number; extra_pct: number | null; cost: number }[];
  /** every product, to pick inputs from */
  items: { id: number; name: string; sku: string; unit: string; quantity: number; cost: number }[];
  recipes: MakingRecipe[];
  runs: MakingRun[];
  /** {product id: [input ids its runs used]}, for the threads between Inputs and Outputs */
  links: Record<string, string[]>;
}

export interface MakingRecipe {
  ref: string;
  product_id: number;
  name: string;
  unit: string;
  makes: number;
  note: string;
  quantity: number;
  price: number;
  batch_cost: number;
  item_cost: number;
  kept: number | null;           // % of the price kept after the cost (whole %, halves up); null with no price
  inputs: { product_id: number; name: string; unit: string; quantity: number }[];
}

export interface MakingRun {
  no: string;
  date: string;
  product_id: number;
  ref: string;
  name: string;
  batches: number;
  made: number;
  spoiled: number;
  good: number;
  other_cost: number;
  other_note: string;
  note: string;
  unit_cost: number;
  total: number;
  by: string;
  cancelled: boolean;
  used: { product_id: number; name: string; planned: number; quantity: number; cost: number }[];
}

export interface StockRental {
  id?: number;
  name: string;
  quantity: number;
  active: boolean;
  rate: string;
  paid_pct: number | null;
  rate_value?: number;
  rate_unit?: string;
  rate_label?: string;
  cost?: number;
  acquired_on?: string | null;
  note?: string;
  breakeven_on?: string | null;
  income?: number;
  expenses?: number;
  net?: number;
  paid_back?: boolean;
  missing?: number;
  estimate_label?: string | null;
  count?: number;
  /** how many years it is used: its cost is spread over them */
  years?: number;
}

/** Stock › Property › Business equipment: what it cost, used up so far, value now. */
export interface StockEquipment {
  id: number;
  name: string;
  quantity: number;
  cost: number;
  acquired_on: string | null;
  note: string;
  months: number;
  months_left: number;
  years: number;
  per_month: number;
  used: number;
  value: number;
}

export interface StockProduct {
  id: number;
  ref: string;
  sku: string;
  name: string;
  quantity: number;
  unit: string;
  min_level: number;
  cost: number;
  price: number;
  low: boolean;
  deletable: boolean;
  /** what the product is, in words */
  description: string;
  where: { id: number; name: string; quantity: number; bulk: boolean }[];
  /** its tax rate (Settings → Receipts and tax); empty = the default rate */
  tax?: number | null;
}

export interface StockPurchase {
  id: number;
  product_id: number;
  /** the product's ref and description */
  product_ref: string;
  description?: string;
  seen: Seen;
  photos: string[];
  date: string;
  number: string;
  name: string;
  sku: string;
  quantity: number;
  cost: number;
  total: number;
  notes: string;
  by: string;
  /** Returns: sent back so far, in stock now, may this person send it back */
  returned: number;
  in_stock: number;
  can_return: boolean;
}

export interface FinanceRow {
  id: number;
  date: string;
  number: string;
  kind: string;
  /** "Income", "Owner & loans", "Refund" … */
  kind_label: string;
  category: string;
  description: string;
  source: string;
  party: string;
  amount: number;
  seen: Seen;
  seen_kind: string;
  seen_id: number;
  edit: boolean | null;
  salary: { id: number; label: string; basic: number; bonus: number; date: string } | null;
  page: string | null;
  locked: boolean;
}

export interface SaleDetail {
  ref: string;
  number: string;
  customer: string;
  date: string;
  notes: string;
  total: number;
  pending: number;
  paid_now: number;
  later: number;
  is_pending: boolean;
  lines: { product_id: number; name: string; quantity: number; unit_price: number }[];
  held: Record<string, number>;
  payments: { id: number; amount: number; date: string; note: string }[];
  /** the saved partner it is for; empty = Walk-in customer */
  partner_id: number | null;
}

/** ⋮ › History of an order, a purchase or an item (app/utils/history.py), newest first */
export interface HistoryEntry {
  text: string;
  no: string;
  note: string;
  who: string;
  at: string | null;
  lines: [string, string, string][];
}

/** The Partners page */
export interface Partner extends PartnerChoice {
  kind: string;
  icon: string;
  color: string;
  contact: string;
  note: string;
  orders: number;
  last_order: string | null;
}

export interface PartnersPage {
  partners: Partner[];
  total: number;
  q: string;
  kind: string;
  types: { key: string; icon: string; color: string }[];
  can_edit: boolean;
}

/** AI suggests: off (with its price), terms to agree, or the suggestions */
export interface InsightCard {
  id: string;
  kind: string;
  /** urgent (Do first), goal (More profit), tip (Worth a look), info (Good to know) */
  level: string;
  title: string;
  text: string;
  how: [string, string][];
}

export interface InsightsPage {
  state: "off" | "terms" | "on";
  admin: boolean;
  currency: string;
  fee: number | null;
  fee_currency: string;
  days_left: number | null;
  until: string | null;
  branch: string;
  page?: {
    level: string;
    summary: string;
    window_days: number;
    tiles: { label: string; value: string; span?: number | null }[];
    cards: InsightCard[];
    restock: { sku: string; name: string; lead: number | null }[];
    ai_words: boolean;
  };
}

/** Finance → Owners (administrators): money with owners who linked their CountWell Personal */
export interface FinanceOwners {
  rows: {
    code: string;
    name: string;
    put_in: number;
    taken_out: number;
    since: string | null;
    personal: boolean;
    waiting: { code: string; direction: "in" | "out"; by_business: boolean; date: string | null; amount: number; person_amount: number | null; person_currency: string | null; note: string; kind: string }[];
    undo_asks: { code: string; amount: number; date: string | null; reason: string }[];
    recent: { code: string; date: string | null; kind: string; amount: number; undo_asked: boolean; both: boolean; can_undo: boolean }[];
  }[];
  kinds: { key: string; label: string }[];
  undo_days: number;
  today: string;
}

export interface FinancePage {
  /** false for managers: no income, salaries, cash or edits */
  admin?: boolean;
  currency: string;
  period: string;
  period_text: string;
  kind: string;
  q: string;
  periods: { key: string; label: string }[];
  kinds: { key: string; label: string; count: number }[];
  kpis: {
    income: number;
    income_count: number;
    expense: number;
    expense_count: number;
    salary: number;
    net: number;
    /** stock and property bought: money out, not expenses */
    stock: number;
    stock_count: number;
    property: number;
    property_count: number;
    /** owner & loans (in − out) and refunds (to customers − from suppliers), and all money in / out */
    financing: number;
    financing_count: number;
    refunds: number;
    refund_count: number;
    money_in: number;
    money_out: number;
    staff: number;
    paid_this_month: number;
    this_month_label: string;
  };
  pl: {
    sales: number;
    cogs: number;
    gross: number;
    /** what customers brought back was sold for, and the tax inside the sales */
    returns: number;
    tax_inside?: number;
    gross_margin: number | null;
    other_income_total: number;
    running_total: number;
    salaries: number;
    net: number;
    net_margin: number | null;
    other_income: { name: string; amount: number }[];
    running: { name: string; amount: number }[];
  };
  owners?: FinanceOwners | null;
  capacity: {
    configured: boolean;
    status: string | null;
    cash: number | null;
    affordable: number | null;
    burn: number;
    runway_months: number | null;
    used_pct: number | null;
    window_label: string;
    months_measured: number;
    avg_cash_in: number;
    avg_cash_out: number;
    avg_running: number;
    avg_salaries: number;
    avg_operating: number;
    stock_value: number;
    cash_counted?: number;
    in_since?: number;
    out_since?: number;
    debts?: number;
    debts_counted?: number;
    net_cash?: number;
    reserve?: number;
    capacity?: number;
    headroom?: number;
    reserve_in_months?: number | null;
    runway_until?: string | null;
    reserve_months?: number;
    target_months?: number;
    cash_set_at?: string | null;
  };
  product_profit: { name: string; quantity: number; revenue: number; profit: number; margin: number | null }[];
  money_in: { name: string; amount: number }[];
  money_out: { name: string; amount: number }[];
  transactions: FinanceRow[];
  categories: { income: string[]; expense: string[]; all: string[] };
  salary: {
    staff: { id: number; name: string; salary: number; job: string; last: string }[];
    paid: Record<string, Record<string, { so_far: number; last: string; times: number }>>;
    periods: { key: string; label: string }[];
  };
  rentals: { id: number; name: string; active: boolean }[];
  rental_categories: string[];
}

/** An answer with problems per field ({"fields": {"notes": "Add a note"}}). */
export function fieldErrors(e: unknown): Record<string, string> {
  return e instanceof ApiError && e.fields ? e.fields : {};
}

// ---- The website's own forms (app/routes/api/bridge.py) -----------------------------------------

export interface WebResult {
  credentials?: Credentials;
  /** where the website page sent the browser next (e.g. a survey's new address) */
  location?: string | null;
  keep?: string;
  ok: boolean;
  status: number;
  messages: { text: string; tone: "good" | "info" | "bad" }[];
  errors: Record<string, string>;
  error: string | null;
  json: unknown;
}

type Fields = Record<string, string | number | boolean | null | undefined | (string | number)[]>;

/** Send a website form (path after /<business>/, e.g. "stock/move"). Never throws for a refused form: look at
 * .ok / .errors. Files: pass a FormData. */
// what a two-step page keeps between steps, signed by the server and handed back (bridge.py KEEP); memory only
let kept = "";

// ---- Every action is sent once ---------------------------------------------------------------------
// a repeat of the same call while the first is on its way (or just answered) gets the first one's answer
const ONCE_MS = 1500;
const onceInFlight = new Map<string, Promise<unknown>>();
function onceKey(kind: string, path: string, body: unknown): string {
  if (body instanceof FormData) {
    const parts: string[] = [];
    body.forEach((v, k) => parts.push(`${k}=${typeof v === "string" ? v : `${(v as File).name}:${(v as File).size}`}`));
    return `${kind} ${path} ${parts.join("&")}`;
  }
  return `${kind} ${path} ${JSON.stringify(body ?? null)}`;
}
function once<T>(key: string, send: () => Promise<T>): Promise<T> {
  const running = onceInFlight.get(key);
  if (running) return running as Promise<T>;
  const p = send();
  onceInFlight.set(key, p);
  const done = () => setTimeout(() => onceInFlight.get(key) === p && onceInFlight.delete(key), ONCE_MS);
  p.then(done, done);
  return p;
}

export function webAction(path: string, fields: Fields | FormData = {}, opts: { fetchHeader?: boolean; offlineCode?: string } = {}): Promise<WebResult> {
  if (opts.offlineCode) return sendWebAction(path, fields, opts);      // (sending what was kept offline: each one counts)
  return once(onceKey("web", path, fields), () => sendWebAction(path, fields, opts));
}

async function sendWebAction(path: string, fields: Fields | FormData = {}, opts: { fetchHeader?: boolean; offlineCode?: string } = {}): Promise<WebResult> {
  if (!opts.offlineCode) {
    const route = webRoute(path, fields instanceof FormData);
    if (route === "keep") {
      keep("web", path, fields);
      return { ok: true, status: 200, messages: [{ text: KEPT_MESSAGE, tone: "info" }], errors: {}, error: null, json: null, location: null };
    }
    if (route === "wait") return { ok: false, status: 0, messages: [], errors: {}, error: WAIT_MESSAGE, json: null };
  }
  const token = getToken();
  const headers: Record<string, string> = { Accept: "application/json" };
  if (token) headers.Authorization = `Bearer ${token}`;
  if (kept) headers["X-CW-Keep"] = kept;
  if (opts.fetchHeader) headers["X-Requested-With"] = "fetch";
  if (opts.offlineCode) headers["X-CW-Offline"] = opts.offlineCode;
  const isForm = fields instanceof FormData;
  if (!isForm) headers["Content-Type"] = "application/json";
  let response: Response;
  try {
    response = await fetch(`${API_BASE}/api/v1/web/${path}`, {
      method: "POST",
      headers,
      body: isForm ? (fields as FormData) : JSON.stringify(fields),
      credentials: "omit",
    });
  } catch {
    return { ok: false, status: 0, messages: [], errors: {}, error: "CountWell One can't be reached. Check your internet connection.", json: null };
  }
  let data: Partial<WebResult> & { message?: string } = {};
  try {
    data = await response.json();
  } catch {
    /* not JSON */
  }
  if (response.status === 401 && token && !workingOffline()) {
    setToken(null);
    listeners.forEach((fn) => fn(data.message || "Please sign in again."));
  }
  if (typeof data.keep === "string") kept = data.keep;
  if (response.status === 423 || /working offline/i.test(String(data.error ?? ""))) offlineLockSeen();
  if (data.ok) somethingSaved();
  return {
    location: data.location ?? null,
    ok: Boolean(data.ok),
    status: data.status ?? response.status,
    messages: data.messages ?? [],
    errors: data.errors ?? {},
    error: data.error ?? data.message ?? (response.ok ? null : `Error ${response.status}`),
    json: data.json ?? null,
    credentials: data.credentials,
  };
}

/** A file from the website (a photo, the labels PDF) as a local address. */
export function webFileUrl(path: string): Promise<string | null> {
  return callBlobUrl(`/web/${path}`);
}

/** Same, with the website's reason when it refuses (stickers too big …). */
export async function webFile(path: string): Promise<{ url: string | null; error: string | null }> {
  const token = getToken();
  try {
    const response = await fetch(`${API_BASE}/api/v1/web/${path}`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
      credentials: "omit",
    });
    if (!response.ok) {
      let message: string | null = null;
      try {
        message = ((await response.json()) as { message?: string }).message ?? null;
      } catch {
        /* not JSON */
      }
      return { url: null, error: message ?? `Error ${response.status}` };
    }
    return { url: URL.createObjectURL(await response.blob()), error: null };
  } catch {
    return { url: null, error: "CountWell One can't be reached. Check your internet connection." };
  }
}

// ---- Employees and Org chart (app/routes/api/people.py) ------------------------------------------------

export interface EmployeeRow {
  id: number;
  ref: string;
  name: string;
  first_name: string;
  last_name: string;
  email: string;
  phone: string;
  job_title: string;
  start_date: string | null;
  salary: number;
  access: string;
  access_label: string;
  has_login: boolean;
  username: string;
  timezone: string;
  self: boolean;
  status: string;
  display_status: string;
  status_now: "active" | "inactive" | "left";
  seen: { how: "live" | "ago" | "never"; label: string; tone?: "" | "warn" | "bad"; at: string | null; device?: "phone" | "computer" | "app" | null } | null;
  /** online-and-offline businesses, managers: may they work offline (null: doesn't apply) */
  offline?: boolean | null;
  can: { edit: boolean; pay: boolean; status: boolean; manage: boolean; delete: boolean };
}

export interface EmployeesPage {
  currency: string;
  admin: boolean;
  business: string;
  kpis: { headcount: number; payroll: number; invited: number; average: number };
  people: EmployeeRow[];
  jobs: { name: string; count: number }[];
  access_choices: { key: string; label: string }[];
  access_all: { key: string; label: string }[];
  job_titles: string[];
  zones: { name: string; label: string }[];
  business_zone: string;
  recent_payments: { name: string; period: string; date: string; net: number; basic: number; bonus: number }[];
  salary: FinancePage["salary"] | null;
}

export interface OrgPage {
  business: string;
  can_edit: boolean;
  can_edit_partners: boolean;
  people: { id: number; ref: string; name: string; first_name: string; job_title: string; role: string; manager_id: number | null; below: number[] }[];
  roots: number[];
  children: Record<string, number[]>;
  managers: number;
  biggest: number;
  partners: { id: number; name: string; kind: string; contact: string; note: string; icon: string; color: string; phone?: string; email?: string; address?: string }[];
  partner_types: string[];
}

/** What the website showed once after Add employee / Reset password. */
export interface Credentials {
  title: string;
  name: string;
  username: string;
  password: string;
  access: string;
  mail: { to: string; sent: boolean; reason: string | null } | null;
}
