"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { Intake } from "@/components/intake";
import { ItemRow } from "@/components/item-row";
import { TopBar } from "@/components/ui";
import { api, type Item } from "@/lib/api";
import { pct } from "@/lib/format";
import { RequireSession, useSession } from "@/lib/session";

export default function HomePage() {
  return (
    <RequireSession>
      <Dashboard />
    </RequireSession>
  );
}

const POLL_MS = 2500;
const POLL_MAX = 24; // ~1 minuto

function Dashboard() {
  const { user, logout, refresh } = useSession();
  const [items, setItems] = useState<Item[] | null>(null);
  const polls = useRef(0);

  const load = useCallback(async () => {
    setItems(await api<Item[]>("/me/items"));
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  // Mientras haya productos "leyendo el precio", se vuelve a consultar cada 2,5 s
  const pending = items?.some((i) => i.status === "pending") ?? false;
  useEffect(() => {
    if (!pending) {
      polls.current = 0;
      return;
    }
    if (polls.current >= POLL_MAX) return;
    const t = setTimeout(() => {
      polls.current += 1;
      void load();
    }, POLL_MS);
    return () => clearTimeout(t);
  }, [pending, items, load]);

  const drops = (items ?? []).filter((i) => i.last_change && Number(i.last_change.change_pct) < 0);
  const cheaperElsewhere = (items ?? []).filter((i) => i.product && i.product.stores > 1 && !i.product.is_best_here);
  const biggestDrop = drops.length ? Math.min(...drops.map((i) => Number(i.last_change!.change_pct))) : null;

  return (
    <>
      <TopBar email={user!.email} onLogout={logout} />
      <main className="mx-auto w-full max-w-[1080px] px-5 sm:px-7">
        <section className="pt-5 pb-12 sm:pt-10 sm:pb-14" aria-labelledby="intake-title">
          <h1 id="intake-title" className="sr-only">
            Seguir un producto nuevo
          </h1>
          <p className="mb-[18px] max-w-[48ch] text-[15px] text-ink-soft">
            Copia el link desde la página del producto. Revisamos el precio por ti y te escribimos a{" "}
            <strong className="font-semibold text-ink">{user!.email}</strong> cuando cambie.
          </p>
          <Intake
            onAdded={(item) => {
              setItems((prev) => [item, ...(prev ?? []).filter((i) => i.id !== item.id)]);
              void refresh();
            }}
          />
        </section>

        {items === null ? null : items.length === 0 ? (
          <EmptyState />
        ) : (
          <section aria-labelledby="list-title" className="pb-20">
            <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-2.5 border-b border-line pb-[18px]">
              <h2 id="list-title" className="text-[22px] font-bold tracking-[-0.03em]">
                Tus productos
              </h2>
              <div className="flex flex-wrap gap-x-[22px] gap-y-1 text-[13px] text-muted">
                <span>
                  <strong className="font-bold text-ink">{items.length}</strong> de {user!.links_limit}
                </span>
                {drops.length > 0 && (
                  <span>
                    <strong className="font-bold text-cafe-dark">{drops.length}</strong> bajaron de precio
                  </span>
                )}
                {biggestDrop !== null && (
                  <span>
                    Mayor baja <strong className="font-bold text-cafe-dark">{pct(biggestDrop)}</strong>
                  </span>
                )}
                {cheaperElsewhere.length > 0 && (
                  <span>
                    <strong className="font-bold text-cafe-dark">{cheaperElsewhere.length}</strong> más baratos en otra
                    tienda
                  </span>
                )}
              </div>
            </div>
            <ul>
              {items.map((item) => (
                <ItemRow key={item.id} item={item} onChanged={load} />
              ))}
            </ul>
          </section>
        )}
      </main>
    </>
  );
}

function EmptyState() {
  return (
    <section className="grid max-w-[620px] items-center gap-7 pt-11 pb-24 sm:grid-cols-[auto_1fr]">
      <div aria-hidden className="relative h-16 w-[110px] rounded-l-[14px] rounded-r-[32px] border-2 border-dashed border-line">
        <span className="absolute top-1/2 right-[18px] size-3 -translate-y-1/2 rounded-full border-2 border-dashed border-line" />
      </div>
      <div>
        <h3 className="mb-1.5 text-[18px] font-bold tracking-[-0.02em]">Todavía no sigues ningún producto</h3>
        <p className="max-w-[48ch] text-[14px] text-ink-soft">
          Pega arriba el link de algo que quieras comprar. Funciona con la mayoría de las tiendas online que muestran
          el precio en la página.
        </p>
      </div>
    </section>
  );
}
