import type {
  ApproachVector,
  DataSourceType,
  EscalationAlert,
  Junction,
  MqttStatus,
  QueueCalculationResult,
  SignalState,
  SystemState,
} from './types';

const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '');

export function getWebSocketUrl(): string {
  const configured = import.meta.env.VITE_WS_URL;
  if (configured) return configured;
  if (API_BASE) {
    return `${API_BASE.replace(/^http/, 'ws')}/ws/dashboard`;
  }
  const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  return `${proto}//${window.location.host}/ws/dashboard`;
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { 'Content-Type': 'application/json', ...(init?.headers ?? {}) },
    ...init,
  });
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const err = await res.json();
      detail = err.detail || JSON.stringify(err);
    } catch {
      // ignore parse failure
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export const api = {
  getState: () => requestJson<SystemState>('/api/v1/state'),

  overrideJunction: (
    junctionId: string,
    payload: {
      state: SignalState;
      vector?: ApproachVector;
      queue_density_vehicles?: number;
      flush_duration_sec?: number;
      reason?: string;
    }
  ) =>
    requestJson<Junction>(`/api/v1/iccc/override/${encodeURIComponent(junctionId)}`, {
      method: 'POST',
      body: JSON.stringify({
        operator_id: 'ICCC-DEMO-OPERATOR',
        reason: payload.reason ?? 'Control room manual override',
        vector: payload.vector ?? 'NORTH',
        ...payload,
      }),
    }),

  sendAmbulanceTelemetry: (payload: {
    ambulance_id: string;
    lat: number;
    lon: number;
    speed_kmh: number;
    heading: ApproachVector;
    route_junction_ids: string[];
    siren_active: boolean;
    queue_density_vehicles?: number;
    is_simulated?: boolean;
  }) =>
    requestJson<{ status: string; active_escalation: EscalationAlert | null }>(
      '/api/v1/telemetry/ambulance',
      {
        method: 'POST',
        body: JSON.stringify({ ...payload, is_simulated: payload.is_simulated ?? true }),
      }
    ),

  triggerAcoustic: (payload: {
    node_id: string;
    junction_id: string;
    approach_vector: ApproachVector;
    doppler_approaching: boolean;
    confidence: number;
    queue_density_vehicles: number;
    source?: string;
  }) =>
    requestJson<{ status: string; reason?: string; flush_seconds?: number }>(
      '/api/v1/triggers/acoustic',
      {
        method: 'POST',
        body: JSON.stringify({
          ...payload,
          source: payload.source ?? 'DASHBOARD_EDGE_SIM',
        }),
      }
    ),

  calculateQueueFlush: (payload: {
    queue_vehicles: number;
    lanes: number;
    saturation_flow_vps: number;
    startup_lost_time_sec: number;
    data_source?: DataSourceType;
  }) =>
    requestJson<QueueCalculationResult>('/api/v1/queue/calculate', {
      method: 'POST',
      body: JSON.stringify({ data_source: 'MANUAL_INPUT', ...payload }),
    }),

  acknowledgeEscalation: (alertId: string) =>
    requestJson<EscalationAlert>(
      `/api/v1/escalations/${encodeURIComponent(alertId)}/acknowledge`,
      { method: 'POST' }
    ),

  resolveEscalation: (alertId: string) =>
    requestJson<EscalationAlert>(
      `/api/v1/escalations/${encodeURIComponent(alertId)}/resolve`,
      { method: 'POST' }
    ),

  reconnectMqtt: () =>
    requestJson<MqttStatus>('/api/v1/mqtt/reconnect', { method: 'POST' }),

  resetDemo: () =>
    requestJson<{ status: string; state: SystemState }>('/api/v1/demo/reset', {
      method: 'POST',
    }),
};
