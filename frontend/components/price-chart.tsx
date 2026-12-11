"use client";

import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import type { HistorySeries } from "@/lib/api";
import { money, shortDay, storeLabel } from "@/lib/format";

// Una tienda por color, empezando por el café de la marca
const COLORS = ["#a67c58", "#2a2522", "#8b847e", "#c9a98a", "#5c5550", "#6b4e37"];

/** Precio diario por tienda. Escalonado: el precio se mantiene hasta que cambia. */
export function PriceChart({ series, highlight }: { series: HistorySeries[]; highlight?: number }) {
  const days = Array.from(new Set(series.flatMap((s) => s.points.map((p) => p.day)))).sort();
  const data = days.map((day) => {
    const row: Record<string, string | number | null> = { day };
    for (const s of series) {
      const point = s.points.find((p) => p.day === day);
      row[String(s.listing_id)] = point ? Number(point.price) : null;
    }
    return row;
  });
  const totalPoints = series.reduce((n, s) => n + s.points.length, 0);

  if (totalPoints === 0) {
    return <p className="py-10 text-center text-[13px] text-muted">El historial aparecerá con la primera lectura del precio.</p>;
  }

  return (
    <div>
      <div className="h-[240px] w-full">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
            <CartesianGrid vertical={false} stroke="#dcdad6" strokeDasharray="2 5" />
            <XAxis
              dataKey="day"
              tickFormatter={shortDay}
              tick={{ fontSize: 11, fill: "#8b847e" }}
              tickLine={false}
              axisLine={false}
              minTickGap={24}
            />
            <YAxis
              tickFormatter={(v: number) => money(v)}
              tick={{ fontSize: 11, fill: "#8b847e" }}
              tickLine={false}
              axisLine={false}
              width={78}
              domain={["auto", "auto"]}
            />
            <Tooltip
              formatter={(value, name) => [
                money(value as number),
                storeLabel(series.find((s) => String(s.listing_id) === name)?.store ?? String(name)),
              ]}
              labelFormatter={(day) => shortDay(String(day))}
              contentStyle={{ borderRadius: 12, border: "1px solid #dcdad6", fontSize: 12 }}
            />
            {series.length > 1 && (
              <Legend
                formatter={(name) =>
                  storeLabel(series.find((s) => String(s.listing_id) === name)?.store ?? String(name))
                }
                wrapperStyle={{ fontSize: 12 }}
                iconType="circle"
                iconSize={8}
              />
            )}
            {series.map((s, i) => (
              <Line
                key={s.listing_id}
                dataKey={String(s.listing_id)}
                type="stepAfter"
                stroke={COLORS[i % COLORS.length]}
                strokeWidth={s.listing_id === highlight || series.length === 1 ? 2.5 : 1.6}
                dot={s.points.length <= 2 ? { r: 3.5 } : false}
                connectNulls
                isAnimationActive={false}
              />
            ))}
          </LineChart>
        </ResponsiveContainer>
      </div>
      {days.length < 2 && (
        <p className="mt-2 text-[12px] text-muted">El gráfico crece con cada día de revisiones.</p>
      )}
    </div>
  );
}
