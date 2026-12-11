import type { Metadata } from "next";
import localFont from "next/font/local";

import "./globals.css";

// Montserrat variable (todos los grosores en un archivo), incluida en el proyecto:
// el build no depende de descargar fuentes. Licencia: app/fonts/OFL.txt
const montserrat = localFont({
  src: "./fonts/Montserrat-Variable.woff2",
  weight: "100 900",
  variable: "--font-montserrat",
  display: "swap",
});

export const metadata: Metadata = {
  title: "miru",
  description: "Pega el link de un producto y miru revisa su precio por ti.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="es" className={montserrat.variable}>
      <body>{children}</body>
    </html>
  );
}
