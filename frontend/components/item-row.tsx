"use client";

import Link from "next/link";
import { useState } from "react";

import { statusLine } from "@/components/status";
import { button, Delta, Spinner, Thumb } from "@/components/ui";
import { api, ApiError, type Item } from "@/lib/api";
import { itemTitle, money, storeLabel } from "@/lib/format";

/** Fila del "libro de precios": un producto que sigo. */
export function ItemRow({ item, onChanged }: { item: Item; onChanged: () => void }) {
  const [checking, setChecking] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const status = statusLine(item);
  const href = `/productos/${item.id}`;
  const p = item.now;
  const product = item.product;
  const canCheck = ["active", "error", "pending"].includes(item.status);

  async function checkNow() {
    setChecking(true);
    setNote(null);
    try {
      await api(`/me/items/${item.id}/check`, { method: "POST" });
      setTimeout(onChanged, 2500);
      setNote("Revisando…");
    } catch (err) {
      setNote(err instanceof ApiError ? err.message : "No se pudo revisar ahora");
    } finally {
      setChecking(false);
    }
  }

  return (
    <li
      className={`grid grid-cols-[56px_minmax(0,1fr)] items-start gap-x-4 gap-y-2.5 border-b border-line py-[18px] md:grid-cols-[76px_minmax(0,1fr)_190px_150px] md:items-center md:gap-6 ${item.is_active ? "" : "opacity-55"}`}
    >
      <Link href={href} tabIndex={-1} aria-hidden className="hidden md:block">
        <Thumb src={item.image_url} store={item.store} />
      </Link>
      <Link href={href} tabIndex={-1} aria-hidden className="md:hidden">
        <Thumb src={item.image_url} store={item.store} size={56} />
      </Link>

      <div className="min-w-0">
        <div className="text-[12px] font-medium text-muted">{storeLabel(item.store)}</div>
        <Link
          href={href}
          className="my-0.5 line-clamp-2 text-[15px] leading-[1.35] font-semibold tracking-[-0.01em] hover:text-cafe-dark"
        >
          {itemTitle(item)}
        </Link>
        <div className={`text-[12px] ${status.tone === "warn" ? "text-danger" : "text-muted"}`}>
          {item.status === "pending" && <span className="spinner mr-1.5 inline-block size-2.5 align-[-1px]" aria-hidden />}
          {status.text}
        </div>
        {product && product.stores > 1 && p.price !== null && (
          <div className="mt-1.5 text-[12px] font-semibold text-cafe-dark">
            {product.is_best_here
              ? `El precio más bajo de ${product.stores} tiendas`
              : `En otra tienda está a ${money(product.best_price)}`}
          </div>
        )}
      </div>

      {/* Celular: debajo del nombre, alineado a la izquierda · Escritorio: columna propia, a la derecha */}
      <div
        className={`col-start-2 flex-wrap items-baseline gap-x-2.5 gap-y-1 md:col-start-auto md:block md:text-right ${
          p.price === null ? "hidden" : "flex"
        }`}
      >
        {p.list_price && (
          <div className="order-3 text-[12px] text-muted line-through md:order-none">{money(p.list_price)}</div>
        )}
        <div className="price text-[22px] md:text-[26px]">{money(p.price, p.currency)}</div>
        <div className="flex flex-wrap items-center gap-1.5 md:mt-1.5 md:justify-end">
          <Delta changePct={item.last_change?.change_pct} />
          {p.card_price && (
            <span className="text-[11px] font-medium text-muted">con tarjeta {money(p.card_price)}</span>
          )}
        </div>
      </div>

      <div className="col-start-2 flex items-center gap-3 md:col-start-auto md:justify-end">
        {note && <span className="text-[11px] text-muted md:hidden">{note}</span>}
        {canCheck && (
          <button onClick={checkNow} disabled={checking} className={button.ghost} title={note ?? undefined}>
            {checking && <Spinner />}
            Revisar ahora
          </button>
        )}
      </div>
    </li>
  );
}
