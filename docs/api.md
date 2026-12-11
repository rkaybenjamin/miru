# API

FastAPI. Documentación interactiva (probar cada endpoint desde el navegador): **http://localhost:8000/docs**

## Endpoints

| Método | Ruta | Para qué |
|---|---|---|
| `POST` | `/auth/register` | Crear cuenta (queda con la sesión iniciada) |
| `POST` | `/auth/login` | Iniciar sesión |
| `POST` | `/auth/logout` | Cerrar sesión |
| `GET` | `/auth/me` | Usuario actual y cuántos links le quedan |
| `GET` | `/me/items` | Productos que sigo, con precio actual, estadísticas y comparación |
| `POST` | `/me/items` | Seguir un producto a partir de su link |
| `GET` | `/me/items/{id}` | Detalle de un producto que sigo |
| `PATCH` | `/me/items/{id}` | Cambiar la regla de alerta (`any_change`, `drop`, `below_target`) |
| `DELETE` | `/me/items/{id}` | Dejar de seguir |
| `POST` | `/me/items/{id}/check` | Revisar el precio ahora (en segundo plano) |
| `GET` | `/me/items/{id}/history` | Historial diario de esa publicación |
| `GET` | `/products/{id}` | Comparación del producto entre tiendas |
| `GET` | `/products/{id}/history` | Historial diario por tienda (para el gráfico) |
| `GET` | `/health` | Estado de la API y la base de datos |

Todo lo que está bajo `/me` y `/products` requiere sesión iniciada.

## Cuentas y seguridad

| Aspecto | Cómo se resuelve |
|---|---|
| Contraseñas | **Argon2id** (`argon2-cffi`). Nunca se guarda la contraseña ni un hash rápido como SHA-256. |
| Sesión | Token aleatorio de 256 bits en una cookie `HttpOnly` y `SameSite=Lax`. En la base solo se guarda su **hash SHA-256**: si alguien leyera la tabla `core.sessions`, no podría usar los tokens. |
| Expiración | 30 días, deslizante: cada día de uso la extiende. Cerrar sesión borra la fila. |
| Fuerza bruta | Máximo 10 intentos de login/registro cada 15 minutos por IP (en memoria; suficiente para una instancia). |
| Enumeración de correos | "Correo o contraseña incorrectos" en ambos casos, y la contraseña se verifica contra un hash de relleno cuando el correo no existe, para que la respuesta tarde lo mismo. |
| CSRF | `SameSite=Lax` impide que otros sitios envíen la cookie en un POST, y la API solo acepta JSON. |
| Aislamiento entre usuarios | Cada consulta de `/me/items` filtra por `user_id`. Pedir el producto de otra persona responde 404, no 403, para no confirmar que existe. Hay tests específicos para esto. |
| Producción | `COOKIE_SECURE=true` (la cookie solo viaja por HTTPS) y `CORS_ORIGINS` con el dominio real del frontend. |

Los usuarios creados con `python -m miru add-link` no tienen contraseña y no pueden iniciar sesión hasta que se les asigne una:

```powershell
docker compose run --rm backend python -m miru set-password tu@correo.cl
```

## Decisiones

**Una transacción por request.** La dependencia `get_conn` abre una conexión y hace commit al final (o rollback si hay error). Los endpoints que escriben hacen commit **antes de responder**, para que el cambio ya esté guardado cuando el cliente recibe la respuesta y antes de que corra la tarea en segundo plano.

**Primera lectura en segundo plano.** Al seguir un link, la API responde de inmediato (`status: pending`) y la descarga, el procesamiento y el matching corren después. La respuesta no queda esperando a una tienda lenta. Usa exactamente el mismo pipeline que el cron (`run_ingestion` con `listing_ids=[…]`).

**"Revisar ahora" con espera mínima.** Una misma publicación no se puede revisar a mano más de una vez cada 10 minutos, para no cargar a la tienda.

**Dejar de seguir pausa la publicación solo si nadie más la sigue.** Si otro usuario la sigue, se sigue revisando. Si vuelves a seguirla, se reactiva. El historial nunca se borra.

**La API lee de `analytics`.** Las vistas del esquema `analytics` (migración 0004) concentran la lógica de estadísticas: último precio confiable, precio diario, mínimo/máximo/promedio y último cambio. La API no repite esos cálculos en Python.

## Vistas `analytics`

| Vista | Contenido |
|---|---|
| `listing_latest` | Último precio confiable (no sospechoso) de cada publicación |
| `listing_daily_price` | Un precio por publicación y día: el mínimo del día, en hora de Chile |
| `listing_stats` | Mínimo, máximo y promedio históricos **sobre precios diarios** |
| `listing_last_change` | Último cambio de precio y su variación % |

¿Por qué el promedio es sobre precios diarios y no sobre todas las observaciones? Un producto revisado cada hora tendría 24 veces más peso que uno revisado cada día. Con un precio por día, el promedio representa el tiempo y no la frecuencia de revisión.
