"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";

import { Brand, button, Notice, Spinner } from "@/components/ui";
import { api, ApiError } from "@/lib/api";

export default function LoginPage() {
  return (
    <div className="grid min-h-screen lg:grid-cols-[1.05fr_1fr]">
      <Showcase />
      <section className="grid place-items-center px-6 py-12">
        <AuthForm />
      </section>
    </div>
  );
}

/** Panel café con una etiqueta de precio que cambia una sola vez al cargar. */
function Showcase() {
  return (
    <section className="relative flex min-h-[420px] flex-col justify-between overflow-hidden bg-cafe px-7 py-8 text-white sm:px-12 sm:py-9">
      <Brand light />
      <div>
        <div
          aria-hidden
          className="my-10 inline-flex -rotate-[4deg] items-center gap-5 rounded-l-[18px] rounded-r-[44px] bg-surface py-[18px] pr-[30px] pl-[22px] text-ink shadow-[0_24px_40px_-24px_rgba(60,40,25,0.55)]"
        >
          <span className="size-3.5 shrink-0 rounded-full bg-cafe" />
          <span className="relative h-11 w-[170px]">
            <span className="tag-old price absolute inset-0 text-[38px] leading-[44px]">$24.990</span>
            <span className="tag-new price absolute inset-0 text-[38px] leading-[44px] font-normal text-cafe-dark">
              $19.990
            </span>
          </span>
          <span className="tag-badge rounded-full bg-cafe-tint px-2.5 py-1 text-[12px] font-bold text-cafe-dark">▼ 20%</span>
        </div>
        <h1 className="max-w-[11ch] text-[clamp(34px,4.4vw,58px)] leading-[1.02] font-bold tracking-[-0.045em]">
          Agrega tus links y sigue sus precios.
        </h1>
        <p className="mt-[18px] max-w-[34ch] text-[15px] text-white/80">
          Sigue productos de distintas tiendas, mira cómo cambia su precio y en cuál está más barato.
        </p>
      </div>
      <span />
    </section>
  );
}

function AuthForm() {
  const router = useRouter();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const isLogin = mode === "login";

  // Si ya hay una sesión activa, no tiene sentido mostrar el formulario
  useEffect(() => {
    api("/auth/me")
      .then(() => router.replace("/"))
      .catch(() => undefined);
  }, [router]);

  async function onSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    setBusy(true);
    setError(null);
    try {
      await api(isLogin ? "/auth/login" : "/auth/register", {
        method: "POST",
        body: { email: form.get("email"), password: form.get("password") },
      });
      router.replace("/");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "No pudimos conectarnos. Intenta de nuevo");
      setBusy(false);
    }
  }

  return (
    <form onSubmit={onSubmit} className="w-full max-w-[360px]">
      <h2 className="mb-1.5 text-[26px] font-bold tracking-[-0.035em]">{isLogin ? "Entrar" : "Crear cuenta"}</h2>
      <p className="mb-7 text-[14px] text-ink-soft">
        {isLogin ? "Revisa cómo van los precios que sigues." : "Las alertas de precio llegarán a este correo."}
      </p>

      <label className="mb-4 flex flex-col gap-2">
        <span className="text-[12px] font-semibold text-ink-soft">Correo</span>
        <input
          name="email"
          type="email"
          autoComplete="email"
          required
          className="h-12 rounded-[10px] border border-line bg-surface px-3.5 text-[14px] outline-none focus:border-cafe"
        />
      </label>
      <label className="mb-4 flex flex-col gap-2">
        <span className="text-[12px] font-semibold text-ink-soft">Contraseña</span>
        <input
          name="password"
          type="password"
          autoComplete={isLogin ? "current-password" : "new-password"}
          minLength={isLogin ? undefined : 8}
          required
          className="h-12 rounded-[10px] border border-line bg-surface px-3.5 text-[14px] outline-none focus:border-cafe"
        />
        {!isLogin && <span className="text-[12px] text-muted">Al menos 8 caracteres.</span>}
      </label>

      <button type="submit" disabled={busy} className={`${button.dark} mt-2 h-[50px] w-full text-[14px]`}>
        {busy && <Spinner />}
        {isLogin ? "Entrar" : "Crear cuenta"}
      </button>

      {error && (
        <div className="mt-3.5">
          <Notice tone="error">{error}</Notice>
        </div>
      )}

      <p className="mt-6 text-center text-[13px] text-muted">
        {isLogin ? "¿Primera vez? " : "¿Ya tienes cuenta? "}
        <button
          type="button"
          onClick={() => {
            setMode(isLogin ? "register" : "login");
            setError(null);
          }}
          className="font-semibold text-cafe-dark"
        >
          {isLogin ? "Crear cuenta" : "Entrar"}
        </button>
      </p>
    </form>
  );
}
