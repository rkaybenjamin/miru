"use client";

import Link from "next/link";
import { useState, type ReactNode } from "react";

import { pct, storeInitial } from "@/lib/format";

export function Brand({ light = false }: { light?: boolean }) {
  return (
    <span className="inline-flex items-baseline text-[22px] font-extrabold tracking-[-0.045em]" aria-label="miru">
      miru
      <i className={`ml-0.5 inline-block size-[7px] rounded-full ${light ? "bg-white" : "bg-cafe"}`} aria-hidden />
    </span>
  );
}

export function TopBar({ email, onLogout }: { email: string; onLogout: () => void }) {
  return (
    <header className="mx-auto flex w-full max-w-[1080px] items-center justify-between px-5 py-6 sm:px-7">
      <Link href="/" aria-label="Inicio">
        <Brand />
      </Link>
      <div className="flex items-center gap-4 text-[13px] text-muted">
        <span className="hidden sm:inline">{email}</span>
        <button onClick={onLogout} className="font-medium text-ink-soft hover:text-cafe-dark">
          Cerrar sesión
        </button>
      </div>
    </header>
  );
}

const buttonBase =
  "inline-flex items-center justify-center gap-2 rounded-full font-semibold whitespace-nowrap transition-colors disabled:opacity-55";

export const button = {
  dark: `${buttonBase} h-[42px] px-5 text-[13px] bg-ink text-surface hover:bg-cafe-dark`,
  cafe: `${buttonBase} h-[42px] px-5 text-[13px] bg-cafe text-white hover:bg-cafe-dark`,
  ghost: `${buttonBase} h-[34px] px-3.5 text-[12px] border border-line hover:border-ink-soft`,
  danger: `${buttonBase} h-[34px] px-3.5 text-[12px] border border-[#e2c7c1] text-danger hover:bg-danger-tint`,
};

export function Spinner() {
  return <span className="spinner" aria-hidden />;
}

export function Thumb({ src, store, size = 76 }: { src: string | null; store: string; size?: number }) {
  const [failed, setFailed] = useState(false);
  return (
    <div
      className="grid shrink-0 place-items-center overflow-hidden rounded-2xl bg-surface"
      style={{ width: size, height: size }}
    >
      {src && !failed ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img
          src={src}
          alt=""
          loading="lazy"
          referrerPolicy="no-referrer"
          onError={() => setFailed(true)}
          className="size-full object-contain p-2 mix-blend-multiply"
        />
      ) : (
        <span className="text-[22px] font-extrabold text-cafe">{storeInitial(store)}</span>
      )}
    </div>
  );
}

/** Variación de precio: café si bajó (buena noticia), gris si subió. */
export function Delta({ changePct, size = "sm" }: { changePct: string | null | undefined; size?: "sm" | "lg" }) {
  if (changePct === null || changePct === undefined || Number(changePct) === 0) return null;
  const down = Number(changePct) < 0;
  const scale = size === "lg" ? "px-3 py-1.5 text-[13px]" : "px-2.5 py-0.5 text-[11px]";
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full font-bold ${scale} ${
        down ? "bg-cafe-tint text-cafe-dark" : "bg-surface-2 text-ink-soft"
      }`}
    >
      <span aria-hidden>{down ? "▼" : "▲"}</span>
      <span className="sr-only">{down ? "Bajó" : "Subió"}</span>
      {pct(changePct)}
    </span>
  );
}

export function Segmented<T extends string | number>({
  name,
  label,
  options,
  value,
  onChange,
}: {
  name: string;
  label: string;
  options: readonly { value: T; label: string }[];
  value: T;
  onChange: (v: T) => void;
}) {
  return (
    <div className="segmented" role="radiogroup" aria-label={label}>
      {options.map((o) => (
        <label key={String(o.value)}>
          <input type="radio" name={name} checked={o.value === value} onChange={() => onChange(o.value)} />
          <span>{o.label}</span>
        </label>
      ))}
    </div>
  );
}

export function Notice({ tone, children }: { tone: "ok" | "error"; children: ReactNode }) {
  return (
    <p role={tone === "error" ? "alert" : "status"} className={`text-[13px] font-medium ${tone === "error" ? "text-danger" : "text-cafe-dark"}`}>
      {children}
    </p>
  );
}
