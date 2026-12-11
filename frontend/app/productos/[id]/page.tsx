"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { use, useCallback, useEffect, useState, type FormEvent } from "react";

import { PriceChart } from "@/components/price-chart";
import { statusLine } from "@/components/status";
import { button, Delta, Notice, Segmented, Spinner, Thumb, TopBar } from "@/components/ui";
import { api, ApiError, type HistorySeries, type Item, type Product, type Rule } from "@/lib/api";
import { itemTitle, money, RULES, storeLabel, timeAgo } from "@/lib/format";
import { RequireSession, useSession } from "@/lib/session";

export default function ItemPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  return (
    <RequireSession>
      <ItemDetail itemId={Number(id)} />
    </RequireSession>
  );
}

function ItemDetail({ itemId }: { itemId: number }) {
  const { user, logout } = useSession();
  const [item, setItem] = useState<Item | null>(null);
  const [product, setProduct] = useState<Product | null>(null);
  const [history, setHistory] = useState<HistorySeries[]>([]);
  const [missing, setMissing] = useState(false);

  const load = useCallback(async () => {
    try {
      const it = await api<Item>(`/me/items/${itemId}`);
      setItem(it);
      if (it.product) {
        const [prod, hist] = await Promise.all([
          api<Product>(`/products/${it.product.id}`),
          api<HistorySeries[]>(`/products/${it.product.id}/history?days=180`),
        ]);
        setProduct(prod);
        setHistory(hist);
      } else {
        setProduct(null);
        setHistory(await api<HistorySeries[]>(`/me/items/${itemId}/history?days=180`));
      }
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) setMissing(true);
    }
  }, [itemId]);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <>
      <TopBar email={user!.email} onLogout={logout} />
      <main className="mx-auto w-full max-w-[1080px] px-5 pb-24 sm:px-7">
        <Link href="/" className="inline-flex items-center gap-2 text-[13px] font-medium text-muted hover:text-ink">
          <span aria-hidden>‹</span> Todos tus productos
        </Link>

        {missing ? (
          <div className="py-24">
            <h1 className="mb-2 text-[26px] font-bold tracking-[-0.03em]">No encontramos ese producto</h1>
            <p className="text-ink-soft">Puede que lo hayas dejado de seguir.</p>
          </div>
        ) : !item ? (
          <div className="grid place-items-center py-24 text-muted">
            <Spinner />
          </div>
        ) : (
          <div className="grid gap-9 pt-6 lg:grid-cols-[minmax(0,1fr)_340px] lg:gap-14">
            <div className="min-w-0">
              <Header item={item} />
              <PriceHero item={item} />
              <Facts item={item} />
              <section className="mt-9 rounded-[28px] bg-surface px-5 pt-6 pb-4 sm:px-7" aria-labelledby="chart-title">
                <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
                  <h2 id="chart-title" className="text-[15px] font-bold">
                    Historial de precio internet
                  </h2>
                  <span className="text-[12px] text-muted">Mínimo de cada día</span>
                </div>
                <PriceChart series={history} highlight={item.listing_id} />
              </section>
              {product && product.offers.length > 1 && <Comparison product={product} myListing={item.listing_id} />}
            </div>
            <Settings item={item} onSaved={setItem} />
          </div>
        )}
      </main>
    </>
  );
}

function Header({ item }: { item: Item }) {
  return (
    <div className="flex items-start gap-5">
      <Thumb src={item.image_url} store={item.store} size={96} />
      <div className="min-w-0">
        <div className="text-[12px] font-medium text-muted">{storeLabel(item.store)}</div>
        <h1 className="mt-1 mb-2 max-w-[34ch] text-[clamp(20px,2.4vw,26px)] leading-[1.25] font-bold tracking-[-0.03em]">
          {itemTitle(item)}
        </h1>
        <a href={item.url} target="_blank" rel="noopener noreferrer" className="text-[13px] font-semibold text-cafe-dark hover:underline">
          Abrir en la tienda
        </a>
      </div>
    </div>
  );
}

function PriceHero({ item }: { item: Item }) {
  const p = item.now;
  const status = statusLine(item);
  return (
    <div className="mt-11">
      <div className="flex flex-wrap items-end gap-x-5 gap-y-2">
        <div className="price text-[clamp(52px,8vw,92px)] tracking-[-0.055em]" style={{ lineHeight: 0.9 }}>
          {money(p.price, p.currency)}
        </div>
        <div className="mb-2.5">
          <Delta changePct={item.last_change?.change_pct} size="lg" />
        </div>
      </div>
      <p className="mt-3 text-[13px] text-ink-soft">
        Precio internet: lo que paga cualquier persona.
        {p.card_price && <> Con la tarjeta de la tienda: <strong className="font-semibold text-ink">{money(p.card_price)}</strong>.</>}
        {p.list_price && <> Precio normal: <span className="line-through">{money(p.list_price)}</span>.</>}
      </p>
      <p className={`mt-1 text-[12px] ${status.tone === "warn" ? "text-danger" : "text-muted"}`}>
        {status.text}
        {item.last_change && <>. Último cambio {timeAgo(item.last_change.changed_at)}, desde {money(item.last_change.previous_price)}</>}
      </p>
    </div>
  );
}

function Facts({ item }: { item: Item }) {
  const s = item.stats;
  const facts = [
    { label: "Más bajo", value: money(s.min_price) },
    { label: "Más alto", value: money(s.max_price) },
    { label: "Promedio diario", value: money(s.avg_price) },
    { label: "Días con datos", value: String(s.days_observed) },
  ];
  return (
    <dl className="mt-8 grid grid-cols-2 border-t border-line sm:grid-cols-4">
      {facts.map((f, i) => (
        <div
          key={f.label}
          className={`border-line pt-3.5 pr-4 ${i % 2 ? "border-l pl-4" : ""} ${i > 0 ? "sm:border-l sm:pl-4" : ""}`}
        >
          <dt className="mb-0.5 text-[12px] text-muted">{f.label}</dt>
          <dd className="text-[16px] font-semibold tracking-[-0.02em]">{f.value}</dd>
        </div>
      ))}
    </dl>
  );
}

function Comparison({ product, myListing }: { product: Product; myListing: number }) {
  const spread = product.best_price && product.worst_price ? Number(product.worst_price) - Number(product.best_price) : 0;
  return (
    <section className="mt-10" aria-labelledby="compare-title">
      <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
        <h2 id="compare-title" className="text-[15px] font-bold">
          El mismo producto en {product.offers.length} tiendas
        </h2>
        {spread > 0 && <span className="text-[12px] text-muted">Diferencia entre la más barata y la más cara: {money(spread)}</span>}
      </div>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[520px] border-collapse text-[13px]">
          <thead>
            <tr className="border-b border-line text-left text-[12px] text-muted">
              <th className="py-2 pr-3 font-medium">Tienda</th>
              <th className="py-2 pr-3 text-right font-medium">Internet</th>
              <th className="py-2 pr-3 text-right font-medium">Con tarjeta</th>
              <th className="py-2 pr-3 text-right font-medium">Normal</th>
              <th className="py-2 text-right font-medium" />
            </tr>
          </thead>
          <tbody>
            {product.offers.map((o) => {
              const best = o.position === 1 && o.now.price !== null;
              return (
                <tr key={o.listing_id} className={`border-b border-line ${o.listing_id === myListing ? "bg-surface" : ""}`}>
                  <td className="py-3 pr-3 font-semibold">
                    {storeLabel(o.store)}
                    {best && <span className="ml-2 rounded-full bg-cafe-tint px-2 py-0.5 text-[11px] font-bold text-cafe-dark">Más barato</span>}
                  </td>
                  <td className="price py-3 pr-3 text-right text-[17px]">{money(o.now.price)}</td>
                  <td className="py-3 pr-3 text-right text-ink-soft">{money(o.now.card_price)}</td>
                  <td className="py-3 pr-3 text-right text-muted">{money(o.now.list_price)}</td>
                  <td className="py-3 text-right">
                    <a href={o.url} target="_blank" rel="noopener noreferrer" className="font-semibold text-cafe-dark hover:underline">
                      Ver
                    </a>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function Settings({ item, onSaved }: { item: Item; onSaved: (item: Item) => void }) {
  const router = useRouter();
  const [rule, setRule] = useState<Rule>(item.rule);
  const [target, setTarget] = useState(item.target_price ? String(Math.round(Number(item.target_price))) : "");
  const [active, setActive] = useState(item.is_active);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ tone: "ok" | "error"; text: string } | null>(null);

  async function save(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setMessage(null);
    try {
      const updated = await api<Item>(`/me/items/${item.id}`, {
        method: "PATCH",
        body: {
          rule,
          is_active: active,
          ...(rule === "below_target" ? { target_price: Number(target.replace(/\D/g, "")) || null } : {}),
        },
      });
      onSaved(updated);
      setMessage({ tone: "ok", text: "Cambios guardados" });
    } catch (err) {
      setMessage({ tone: "error", text: err instanceof ApiError ? err.message : "No se pudo guardar" });
    } finally {
      setBusy(false);
    }
  }

  async function unfollow() {
    if (!confirm("¿Dejar de seguir este producto? Dejarás de recibir sus alertas.")) return;
    await api(`/me/items/${item.id}`, { method: "DELETE" });
    router.replace("/");
  }

  return (
    <aside className="self-start rounded-[28px] bg-surface p-6 lg:sticky lg:top-6" aria-label="Alerta de precio">
      <h2 className="mb-5 text-[16px] font-bold tracking-[-0.02em]">Alerta por correo</h2>
      <form onSubmit={save}>
        <label className="mb-5 flex cursor-pointer items-center justify-between gap-3 text-[13px] font-semibold">
          <span>Avisarme por correo</span>
          <input type="checkbox" checked={active} onChange={(e) => setActive(e.target.checked)} className="peer sr-only" />
          <span
            aria-hidden
            className="relative h-6 w-10 shrink-0 rounded-full bg-line transition-colors peer-checked:bg-cafe peer-focus-visible:outline-2 peer-focus-visible:outline-cafe after:absolute after:top-[3px] after:left-[3px] after:size-[18px] after:rounded-full after:bg-white after:transition-transform peer-checked:after:translate-x-4"
          />
        </label>

        <div className="mb-5 flex flex-col gap-2">
          <span className="text-[12px] font-semibold text-ink-soft">Cuándo</span>
          <div className="[&_.segmented]:flex [&_.segmented]:flex-col">
            <Segmented name="rule" label="Cuándo avisar" options={RULES} value={rule} onChange={setRule} />
          </div>
        </div>

        {rule === "below_target" && (
          <label className="mb-5 flex flex-col gap-2">
            <span className="text-[12px] font-semibold text-ink-soft">Precio objetivo</span>
            <input
              value={target}
              onChange={(e) => setTarget(e.target.value)}
              inputMode="numeric"
              placeholder="19990"
              required
              className="h-[42px] rounded-[10px] border border-line bg-white px-3.5 text-[14px] outline-none focus:border-cafe"
            />
          </label>
        )}

        <button type="submit" disabled={busy} className={button.dark}>
          {busy && <Spinner />}
          Guardar cambios
        </button>
        {message && (
          <div className="mt-3">
            <Notice tone={message.tone}>{message.text}</Notice>
          </div>
        )}
      </form>

      <p className="mt-5 text-[12px] text-muted">
        Se revisa cada {item.check_interval_hours} h. Si varias personas siguen el mismo link, se usa la frecuencia más alta.
      </p>

      <div className="mt-6 border-t border-line pt-5">
        <button onClick={unfollow} className={button.danger}>
          Dejar de seguir
        </button>
      </div>
    </aside>
  );
}
