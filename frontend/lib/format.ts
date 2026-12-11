const clp = new Intl.NumberFormat("es-CL", {
  style: "currency",
  currency: "CLP",
  maximumFractionDigits: 0,
});

export function money(value: string | number | null | undefined, currency?: string | null): string {
  if (value === null || value === undefined || value === "") return "—";
  const n = Number(value);
  if (!currency || currency === "CLP") return clp.format(n);
  try {
    return new Intl.NumberFormat("es-CL", { style: "currency", currency }).format(n);
  } catch {
    return clp.format(n);
  }
}

export function pct(value: string | number): string {
  const n = Math.abs(Number(value));
  return `${n < 10 ? n.toFixed(1).replace(".", ",") : Math.round(n)}%`;
}

export function timeAgo(iso: string | null): string {
  if (!iso) return "nunca";
  const minutes = Math.round((Date.now() - new Date(iso).getTime()) / 60000);
  if (minutes < 1) return "recién";
  if (minutes < 60) return `hace ${minutes} min`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `hace ${hours} h`;
  const days = Math.round(hours / 24);
  if (days < 30) return `hace ${days} ${days === 1 ? "día" : "días"}`;
  return new Date(iso).toLocaleDateString("es-CL", { day: "numeric", month: "short" });
}

export function shortDay(day: string): string {
  // "2026-12-08" → "8 dic" (se interpreta como fecha local, sin corrimiento de zona)
  const [y, m, d] = day.split("-").map(Number);
  return new Date(y, m - 1, d).toLocaleDateString("es-CL", { day: "numeric", month: "short" });
}

export function storeLabel(domain: string): string {
  const known: Record<string, string> = {
    "simple.ripley.cl": "Ripley",
    "ripley.cl": "Ripley",
    "falabella.com": "Falabella",
    "paris.cl": "Paris",
    "mercadolibre.cl": "Mercado Libre",
  };
  return known[domain] ?? domain;
}

export const INTERVALS = [1, 3, 6, 12, 24] as const;

export const RULES = [
  { value: "any_change", label: "Cualquier cambio" },
  { value: "drop", label: "Solo si baja" },
  { value: "below_target", label: "Precio objetivo" },
] as const;

/** Inicial de la tienda para la miniatura: "simple.ripley.cl" → "R". */
export function storeInitial(domain: string): string {
  return storeLabel(domain).replace(/^www\./, "").slice(0, 1).toUpperCase();
}

const KEEP_UPPER = /^(?:[A-Z]{1,3}\d*|\d+[A-Z]+|[A-Z]+\d+[A-Z\d]*)$/; // EDP, 4K, 128GB, USB…

/** Títulos que la tienda publica en MAYÚSCULAS se muestran como "Título Normal". */
export function niceTitle(title: string): string {
  const letters = title.replace(/[^A-Za-zÁÉÍÓÚÑáéíóúñ]/g, "");
  const upper = letters.replace(/[^A-ZÁÉÍÓÚÑ]/g, "").length;
  if (letters.length < 6 || upper / letters.length < 0.8) return title;
  return title
    .split(/(\s+)/)
    .map((w) => (KEEP_UPPER.test(w) ? w : w.charAt(0) + w.slice(1).toLowerCase()))
    .join("");
}

/** Si la tienda no dejó leer el nombre, se arma uno legible desde el link. */
export function titleFromUrl(url: string): string {
  try {
    const parts = new URL(url).pathname.split("/").filter(Boolean);
    const slug = parts.filter((p) => p.includes("-")).sort((a, b) => b.length - a.length)[0] ?? parts.at(-1) ?? "";
    const words = decodeURIComponent(slug).replace(/\.\w+$/, "").replace(/[-_]+/g, " ").trim();
    return words ? words.charAt(0).toUpperCase() + words.slice(1) : url;
  } catch {
    return url;
  }
}

export function itemTitle(item: { title: string | null; url: string }): string {
  return item.title ? niceTitle(item.title) : titleFromUrl(item.url);
}
