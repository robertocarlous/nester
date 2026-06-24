"use client";

import { useMemo } from "react";
import { useVaultAPYHistory } from "@/hooks/useVaultAPYHistory";

export type SparklinePoint = {
  timestamp: string;
  apy: number;
};

type VaultSparklineChartProps = {
  points: SparklinePoint[];
  period?: string;
};

type VaultSparklineProps = {
  points?: SparklinePoint[];
  vaultId?: string;
  period?: string;
};

const WIDTH = 80;
const HEIGHT = 24;
const PADDING = 1;

export const TREND_COLORS = {
  up: "#16a34a",
  flat: "#d97706",
  down: "#dc2626",
} as const;

export function getTrendColor(first: number, last: number): string {
  if (last >= first) return TREND_COLORS.up;
  if (last >= first * 0.95) return TREND_COLORS.flat;
  return TREND_COLORS.down;
}

export function buildSparklinePolyline(values: number[]): string {
  if (values.length === 0) return "";

  const min = Math.min(...values);
  const max = Math.max(...values);
  const range = max - min || 1;
  const stepX =
    values.length > 1 ? (WIDTH - PADDING * 2) / (values.length - 1) : 0;

  return values
    .map((value, index) => {
      const x = PADDING + index * stepX;
      const y =
        HEIGHT -
        PADDING -
        ((value - min) / range) * (HEIGHT - PADDING * 2);
      return `${x},${y}`;
    })
    .join(" ");
}

function formatPeriodLabel(period: string): string {
  if (period === "7d") return "7 days";
  if (period === "30d") return "30 days";
  return period;
}

function formatApy(apy: number): string {
  return `${apy.toFixed(1)}%`;
}

function buildAriaLabel(period: string, first: number, last: number): string {
  const periodLabel = formatPeriodLabel(period);
  let trend: string;
  if (last >= first) {
    trend = "trending up";
  } else if (last >= first * 0.95) {
    trend = "relatively stable";
  } else {
    trend = "trending down";
  }
  return `APY over last ${periodLabel}: ${trend} from ${formatApy(first)} to ${formatApy(last)}`;
}

export const UUID_VAULT_ID_RE =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export function isBackendVaultId(id: string): boolean {
  return UUID_VAULT_ID_RE.test(id);
}

export function VaultSparklineChart({
  points,
  period = "7d",
}: VaultSparklineChartProps) {
  if (!points.length) return null;

  const apyValues = points.map((p) => p.apy);
  const first = apyValues[0];
  const last = apyValues[apyValues.length - 1];
  const color = getTrendColor(first, last);
  const polylinePoints = buildSparklinePolyline(apyValues);
  const ariaLabel = buildAriaLabel(period, first, last);

  return (
    <svg
      width={WIDTH}
      height={HEIGHT}
      viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
      role="img"
      aria-label={ariaLabel}
      className="mt-1"
    >
      <polyline
        fill="none"
        stroke={color}
        strokeWidth={1.5}
        strokeLinecap="round"
        strokeLinejoin="round"
        points={polylinePoints}
      />
    </svg>
  );
}

function VaultSparklineFromVault({
  vaultId,
  period,
}: {
  vaultId: string;
  period: string;
}) {
  const { data, isLoading, isError } = useVaultAPYHistory(vaultId, period);

  const points = useMemo(() => {
    if (!data?.data_points?.length) return [];
    return data.data_points.map((dp) => ({
      timestamp: dp.date,
      apy: parseFloat(dp.apy),
    }));
  }, [data]);

  if (isLoading || isError || !points.length) return null;

  return <VaultSparklineChart points={points} period={period} />;
}

export function VaultSparkline({
  points,
  vaultId,
  period = "7d",
}: VaultSparklineProps) {
  if (points) {
    return <VaultSparklineChart points={points} period={period} />;
  }

  if (!vaultId) return null;

  return <VaultSparklineFromVault vaultId={vaultId} period={period} />;
}
