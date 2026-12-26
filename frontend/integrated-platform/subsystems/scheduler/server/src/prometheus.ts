import type { KubeConfig } from '@kubernetes/client-node';
import nodeFetch from 'node-fetch';

export interface PrometheusVector {
  metric: Record<string, string>;
  value: [number, string];
}

export interface PrometheusMatrix {
  metric: Record<string, string>;
  values: Array<[number, string]>;
}

export interface MonitorQueryClient {
  query(expression: string, at: number): Promise<PrometheusVector[]>;
  queryRange(
    expression: string,
    start: number,
    end: number,
    stepSeconds: number,
  ): Promise<PrometheusMatrix[]>;
}

interface PrometheusResponse {
  status?: string;
  error?: string;
  data?: {
    resultType?: string;
    result?: unknown[];
  };
}

export class PrometheusRequestError extends Error {
  constructor(message: string, readonly status?: number) {
    super(message);
    this.name = 'PrometheusRequestError';
  }
}

function parseNumber(value: string): number | null {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : null;
}

export function parsePrometheusVector(payload: string): PrometheusVector[] {
  const parsed = JSON.parse(payload) as PrometheusResponse;
  if (parsed.status !== 'success') {
    throw new PrometheusRequestError(parsed.error ?? 'Prometheus query failed');
  }

  return (parsed.data?.result ?? []).flatMap((item) => {
    const row = item as Partial<PrometheusVector>;
    if (!row.metric || !Array.isArray(row.value) || row.value.length !== 2) return [];
    const timestamp = Number(row.value[0]);
    if (!Number.isFinite(timestamp)) return [];
    return [{ metric: row.metric, value: [timestamp, row.value[1]] as [number, string] }];
  });
}

export function parsePrometheusMatrix(payload: string): PrometheusMatrix[] {
  const parsed = JSON.parse(payload) as PrometheusResponse;
  if (parsed.status !== 'success') {
    throw new PrometheusRequestError(parsed.error ?? 'Prometheus query failed');
  }

  return (parsed.data?.result ?? []).flatMap((item) => {
    const row = item as Partial<PrometheusMatrix>;
    if (!row.metric || !Array.isArray(row.values)) return [];
    return [{ metric: row.metric, values: row.values }];
  });
}

export function numericValue(value: string): number | null {
  if (value === 'NaN' || value === '+Inf' || value === '-Inf') return null;
  return parseNumber(value);
}

/**
 * Read Prometheus through the Kubernetes API Service Proxy. Prometheus remains
 * ClusterIP-only; the browser never receives cluster credentials or a raw
 * PromQL endpoint.
 */
export class KubernetesPrometheusClient implements MonitorQueryClient {
  private readonly proxyBase: string;
  private readonly fetchOptions: Promise<Record<string, unknown>>;

  constructor(
    private readonly kubeConfig: KubeConfig,
    private readonly options: {
      namespace: string;
      service: string;
      port: number;
      timeoutMs: number;
    },
  ) {
    const cluster = kubeConfig.getCurrentCluster();
    if (!cluster) throw new Error('Kubernetes kubeconfig has no active cluster');

    const serviceName = `http:${options.service}:${options.port}`;
    this.proxyBase = `${cluster.server}/api/v1/namespaces/${encodeURIComponent(options.namespace)}`
      + `/services/${encodeURIComponent(serviceName)}/proxy`;
    this.fetchOptions = kubeConfig.applyToFetchOptions({}) as Promise<Record<string, unknown>>;
  }

  private async request(path: string, params: URLSearchParams): Promise<string> {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), this.options.timeoutMs);

    try {
      const options = await this.fetchOptions;
      const response = await nodeFetch(`${this.proxyBase}${path}?${params.toString()}`, {
        ...options,
        method: 'GET',
        signal: controller.signal,
      });
      const body = await response.text();
      if (!response.ok) {
        throw new PrometheusRequestError(
          `Prometheus returned HTTP ${response.status}: ${body.slice(0, 500)}`,
          response.status,
        );
      }
      return body;
    } catch (error) {
      if (error instanceof Error && error.name === 'AbortError') {
        throw new PrometheusRequestError(`Prometheus request timed out after ${this.options.timeoutMs}ms`);
      }
      throw error;
    } finally {
      clearTimeout(timeout);
    }
  }

  async query(expression: string, at: number): Promise<PrometheusVector[]> {
    const params = new URLSearchParams({
      query: expression,
      time: String(at),
    });
    return parsePrometheusVector(await this.request('/api/v1/query', params));
  }

  async queryRange(
    expression: string,
    start: number,
    end: number,
    stepSeconds: number,
  ): Promise<PrometheusMatrix[]> {
    const params = new URLSearchParams({
      query: expression,
      start: String(start),
      end: String(end),
      step: String(stepSeconds),
    });
    return parsePrometheusMatrix(await this.request('/api/v1/query_range', params));
  }
}
