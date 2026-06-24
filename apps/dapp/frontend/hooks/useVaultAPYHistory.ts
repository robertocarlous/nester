import { useQuery } from "@tanstack/react-query";
import { apiRequest } from "@/lib/api/client";

export interface APYDataPoint {
  date: string;
  apy: string;
}

export interface APYHistoryResponse {
  vault_id: string;
  period: string;
  interval: string;
  current_apy: string;
  avg_apy: string;
  min_apy: string;
  max_apy: string;
  data_complete: boolean;
  data_points: APYDataPoint[];
}

export function useVaultAPYHistory(vaultId: string, period = "7d") {
  return useQuery({
    queryKey: ["vault-apy-history", vaultId, period],
    queryFn: () =>
      apiRequest<APYHistoryResponse>(
        `/vaults/${vaultId}/apy-history?period=${period}`,
      ),
    staleTime: 15 * 60 * 1000,
    enabled: !!vaultId,
  });
}
