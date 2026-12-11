import type { Item } from "@/lib/api";
import { timeAgo } from "@/lib/format";

/** Texto corto que explica en qué está cada producto. */
export function statusLine(item: Item): { text: string; tone: "normal" | "warn" | "muted" } {
  switch (item.status) {
    case "pending":
      return { text: "Leyendo el precio…", tone: "muted" };
    case "blocked":
      return { text: "Esta tienda bloquea la revisión automática", tone: "warn" };
    case "not_found":
      return { text: "El producto ya no existe en la tienda", tone: "warn" };
    case "error":
      return { text: "No pudimos leer el precio. Lo volveremos a intentar", tone: "warn" };
    case "paused":
      return { text: "En pausa", tone: "muted" };
    default:
      return {
        text: `Revisado ${timeAgo(item.last_checked_at)}, cada ${item.check_interval_hours} h`,
        tone: "normal",
      };
  }
}
