"use client";

import { useState, type FormEvent } from "react";

import { button, Notice, Segmented, Spinner } from "@/components/ui";
import { api, ApiError, type Item, type Rule } from "@/lib/api";
import { INTERVALS, RULES } from "@/lib/format";

/** El campo principal de la app: pegar un link. Va en tamaño de título. */
export function Intake({ onAdded }: { onAdded: (item: Item) => void }) {
  const [url, setUrl] = useState("");
  const [intervalHours, setIntervalHours] = useState<(typeof INTERVALS)[number]>(6);
  const [rule, setRule] = useState<Rule>("any_change");
  const [target, setTarget] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ tone: "ok" | "error"; text: string } | null>(null);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setMessage(null);
    try {
      const item = await api<Item>("/me/items", {
        method: "POST",
        body: {
          url,
          interval_hours: intervalHours,
          rule,
          target_price: rule === "below_target" ? Number(target.replace(/\D/g, "")) || null : null,
        },
      });
      onAdded(item);
      setUrl("");
      setMessage({ tone: "ok", text: "Listo. Estamos leyendo el precio." });
    } catch (err) {
      setMessage({ tone: "error", text: err instanceof ApiError ? err.message : "No pudimos guardar el link" });
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={onSubmit}>
      <div className="flex flex-wrap items-center rounded-[26px] bg-surface p-2 ring-1 ring-line transition-shadow focus-within:ring-2 focus-within:ring-cafe sm:flex-nowrap sm:rounded-full sm:py-2.5 sm:pr-2.5 sm:pl-0">
        {/* Ojal de etiqueta de precio */}
        <span aria-hidden className="mr-[22px] ml-[30px] hidden size-3.5 shrink-0 rounded-full bg-bg ring-2 ring-line ring-inset sm:block" />
        <label htmlFor="url" className="sr-only">
          Link del producto
        </label>
        <input
          id="url"
          value={url}
          onChange={(e) => setUrl(e.target.value)}
          inputMode="url"
          autoComplete="off"
          spellCheck={false}
          placeholder="Pega el link de un producto"
          required
          className="min-w-0 flex-1 bg-transparent px-3.5 py-3 text-[22px] font-semibold tracking-[-0.035em] outline-none placeholder:font-medium placeholder:text-[#b7b2ac] sm:px-0 sm:text-[clamp(22px,3.6vw,40px)]"
        />
        <button type="submit" disabled={busy} className={`${button.cafe} h-[52px] w-full px-7 text-[14px] sm:h-16 sm:w-auto`}>
          {busy && <Spinner />}
          {busy ? "Guardando" : "Seguir precio"}
        </button>
      </div>

      <div className="mt-[18px] flex flex-wrap items-center gap-x-7 gap-y-3.5 px-1 sm:pl-[30px]">
        <div className="flex flex-col items-start gap-1.5 text-[13px] text-muted sm:flex-row sm:items-center sm:gap-2.5">
          <span>Revisar cada</span>
          <Segmented
            name="interval"
            label="Frecuencia de revisión"
            options={INTERVALS.map((h) => ({ value: h, label: `${h} h` }))}
            value={intervalHours}
            onChange={setIntervalHours}
          />
        </div>
        <div className="flex flex-col items-start gap-1.5 text-[13px] text-muted sm:flex-row sm:items-center sm:gap-2.5">
          <span>Avisarme</span>
          <Segmented name="rule" label="Cuándo avisar" options={RULES} value={rule} onChange={setRule} />
        </div>
        {rule === "below_target" && (
          <label className="flex items-center gap-2.5 text-[13px] text-muted">
            Cuando llegue a
            <input
              value={target}
              onChange={(e) => setTarget(e.target.value)}
              inputMode="numeric"
              placeholder="$19.990"
              required
              className="h-[34px] w-[130px] rounded-full border border-line bg-surface px-3.5 text-[13px] font-semibold text-ink outline-none focus:border-cafe"
            />
          </label>
        )}
      </div>

      {message && (
        <div className="mt-4 px-1 sm:pl-[30px]">
          <Notice tone={message.tone}>{message.text}</Notice>
        </div>
      )}
    </form>
  );
}
