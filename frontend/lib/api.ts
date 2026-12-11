// Cliente de la API. Todas las llamadas van a /api/..., que Next.js reenvía
// a FastAPI (ver next.config.ts). La cookie de sesión viaja sola.

export type Rule = "any_change" | "drop" | "below_target";
export type ListingStatus = "pending" | "active" | "error" | "blocked" | "not_found" | "paused";

export interface User {
  id: number;
  email: string;
  created_at: string;
  links_count: number;
  links_limit: number;
}

export interface PriceNow {
  price: string | null;
  list_price: string | null;
  card_price: string | null;
  currency: string | null;
  in_stock: boolean | null;
  observed_at: string | null;
}

export interface PriceStats {
  min_price: string | null;
  max_price: string | null;
  avg_price: string | null;
  days_observed: number;
}

export interface Item {
  id: number;
  listing_id: number;
  url: string;
  title: string | null;
  store: string;
  image_url: string | null;
  brand: string | null;
  status: ListingStatus;
  check_interval_hours: number;
  last_checked_at: string | null;
  rule: Rule;
  target_price: string | null;
  is_active: boolean;
  created_at: string;
  now: PriceNow;
  stats: PriceStats;
  last_change: { previous_price: string; change_pct: string; changed_at: string } | null;
  product: { id: number; name: string; stores: number; best_price: string | null; is_best_here: boolean } | null;
}

export interface StoreOffer {
  listing_id: number;
  store: string;
  url: string;
  title: string | null;
  status: ListingStatus;
  position: number;
  now: PriceNow;
  stats: PriceStats;
  following: boolean;
}

export interface Product {
  id: number;
  name: string;
  brand: string | null;
  image_url: string | null;
  best_price: string | null;
  worst_price: string | null;
  offers: StoreOffer[];
}

export interface HistorySeries {
  listing_id: number;
  store: string;
  points: { day: string; price: string; card_price: string | null; list_price: string | null }[];
}

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

function detailMessage(detail: unknown): string {
  if (typeof detail === "string") return detail;
  // Errores de validación de FastAPI: lista de {msg, loc}
  if (Array.isArray(detail) && detail[0]?.msg) {
    return String(detail[0].msg).replace(/^Value error, /, "");
  }
  return "Algo salió mal. Intenta de nuevo";
}

export async function api<T>(path: string, init: { method?: string; body?: unknown } = {}): Promise<T> {
  const res = await fetch(`/api${path}`, {
    method: init.method ?? "GET",
    headers: init.body !== undefined ? { "Content-Type": "application/json" } : undefined,
    body: init.body !== undefined ? JSON.stringify(init.body) : undefined,
    credentials: "same-origin",
    cache: "no-store",
  });
  if (res.status === 204) return undefined as T;
  const data = await res.json().catch(() => null);
  if (!res.ok) throw new ApiError(res.status, detailMessage(data?.detail));
  return data as T;
}
