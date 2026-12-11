# Web

Next.js 16 (App Router) + TypeScript + Tailwind CSS 4 + Recharts. Corre en **http://localhost:3000**.

## Pantallas

| Ruta | Qué hace |
|---|---|
| `/login` | Entrar o crear cuenta. Si ya hay sesión, redirige a la lista. |
| `/` | **Mis productos.** Campo para pegar un link (con frecuencia de revisión y regla de alerta) y la lista de productos seguidos: precio internet, precio normal tachado, precio con tarjeta, variación y si otra tienda lo tiene más barato. |
| `/productos/{id}` | **Detalle.** Precio actual, mínimo/máximo/promedio histórico, gráfico del precio diario (una línea por tienda si el producto está en varias), tabla comparativa entre tiendas y ajustes de la alerta. |

## Cómo se conecta con la API

```
navegador ──▶ localhost:3000/api/me/items ──▶ (Next.js reenvía) ──▶ api:8000/me/items
```

La web nunca llama a la API directamente desde el navegador: usa `/api/...` en su propio dominio y Next.js lo reenvía (`rewrites` en `next.config.ts`). Así:

- El navegador ve **un solo origen**. La cookie de sesión (`HttpOnly`, `SameSite=Lax`) viaja sola y no hace falta configurar CORS.
- La dirección interna de la API (`API_INTERNAL_URL`) no se expone al navegador.

## Decisiones

**Componentes de cliente y llamadas desde el navegador.** Las pantallas dependen de la sesión del usuario y cambian seguido (productos que se agregan, precios que se actualizan). Un cliente con `fetch` es lo más simple de razonar. El servidor de Next.js solo sirve la app y reenvía `/api`.

**"Leyendo el precio..." con consulta periódica.** Al pegar un link, la API responde de inmediato y lee el precio en segundo plano. Mientras algún producto esté en `pending`, la lista se vuelve a pedir cada 2,5 segundos, con un máximo de un minuto.

**La comparación usa el precio internet.** El precio con tarjeta se muestra al lado, pero no se usa para decidir qué tienda es más barata: no todos tienen la tarjeta de cada tienda.

**Gráfico escalonado.** El precio se mantiene igual hasta que cambia, así que una línea escalonada (`stepAfter`) representa mejor la realidad que una que "interpola" entre dos revisiones. Usa la vista `analytics.listing_daily_price`: un punto por día.

**Títulos legibles.** Si la tienda publica el nombre en MAYÚSCULAS, se muestra como "Título Normal", conservando siglas como EDP o 128GB. Si la tienda bloqueó la lectura y no hay nombre, se arma uno a partir del link.

**Fuente incluida en el proyecto.** Montserrat (licencia SIL OFL, en `app/fonts/OFL.txt`) se sirve desde el propio proyecto en vez de descargarse de Google Fonts al compilar. El build no depende de internet y la página no hace solicitudes a terceros.

## Sistema de diseño

| Token | Valor | Uso |
|---|---|---|
| `bg` | `#EEEEEC` | Fondo, gris muy claro |
| `surface` | `#F8F8F7` | Tarjetas, campos |
| `line` | `#DCDAD6` | Bordes y divisiones |
| `ink` | `#2A2522` | Texto principal |
| `muted` | `#8B847E` | Texto secundario |
| `cafe` | `#A67C58` | Acento: botón principal, marca |
| `cafe-dark` | `#6B4E37` | Bajas de precio, enlaces |
| `cafe-tint` | `#E9DFD5` | Fondo de "bajó de precio" y "más barato" |

Definidos en `app/globals.css` (bloque `@theme` de Tailwind 4).

- **Tipografía:** una sola familia, Montserrat. Los precios van en peso 300 con interletraje negativo y números tabulares, para que se alineen.
- **Elemento principal:** el campo para pegar el link, en tamaño de título. Es lo que más se usa, así que es lo más visible.
- **Lista tipo "libro de precios":** filas separadas por líneas, no tarjetas. Facilita comparar precios de arriba hacia abajo.
- **Movimiento:** una sola animación, la etiqueta de precio del login. Respeta `prefers-reduced-motion`.
