export type SignalState = 'NORMAL' | 'FLUSH' | 'RECOVERY';
export type ApproachVector = 'NORTH' | 'SOUTH' | 'EAST' | 'WEST';
export type EscalationStatus = 'ACTIVE' | 'ACKNOWLEDGED' | 'RESOLVED';
export type DataSourceType = 'SIMULATED' | 'ACOUSTIC_EDGE' | 'MANUAL_INPUT' | 'TRAFFIC_API';

export interface Junction {
  id: string;
  name: string;
  lat: number;
  lon: number;
  lanes: number;
  saturation_flow_vps: number;
  default_queue_vehicles: number;
  state: SignalState;
  active_green_vector: ApproachVector | null;
  queue_density_vehicles: number;
  queue_data_source: DataSourceType;
  flush_duration_sec: number;
  flush_started_at: number | null;
  flush_ends_at: number | null;
  recovery_ends_at: number | null;
  perpendicular_bonus_sec: number;
  preempted_by: string | null;
  last_trigger_source: string | null;
  last_event_id: string | null;
  command_version: number;
  last_updated_at: number;
  last_hw_ack_at: number | null;
  last_hw_mode: string | null;
}

export interface BeatConstable {
  constable_id: string;
  name: string;
  badge: string;
  lat: number;
  lon: number;
  junction_id: string;
  status: string;
}

export interface AmbulanceStatus {
  ambulance_id: string;
  lat: number;
  lon: number;
  speed_kmh: number;
  heading: ApproachVector;
  route_junction_ids: string[];
  siren_active: boolean;
  queue_density_vehicles: number | null;
  timestamp: number;
  is_simulated: boolean;
  next_junction_id: string | null;
  next_junction_name: string | null;
  distance_to_next_m: number | null;
  eta_to_next_sec: number | null;
  is_stalled: boolean;
}

export interface EscalationAlert {
  alert_id: string;
  ambulance_id: string;
  junction_id: string;
  junction_name: string;
  constable: BeatConstable;
  lat: number;
  lon: number;
  junction_lat: number;
  junction_lon: number;
  speed_kmh: number;
  distance_to_junction_m: number;
  distance_to_constable_m: number;
  location_pin_radius_m: number;
  reason: string;
  status: EscalationStatus;
  notification_adapter: string;
  real_officer_notified: boolean;
  created_at: number;
  acknowledged_at: number | null;
  resolved_at: number | null;
}

export interface AlertChannelResult {
  adapter: string;
  mode: string;
  live_credentials_configured: boolean;
  delivery_status: string;
  payload: Record<string, unknown>;
}

export interface ZeroInstallAlertRecord {
  alert_id: string;
  timestamp: number;
  ambulance_id: string;
  junction_id: string;
  junction_name: string;
  eta_seconds: number;
  status: string;
  is_simulated: boolean;
  channels: Record<string, AlertChannelResult>;
}

export interface CorridorEvent {
  event_id: string;
  timestamp: number;
  category: string;
  severity: 'INFO' | 'WARNING' | 'CRITICAL' | 'SUCCESS';
  title: string;
  message: string;
  junction_id: string | null;
  ambulance_id: string | null;
  source: string;
  metadata: Record<string, unknown>;
}

export interface MqttStatus {
  enabled: boolean;
  paho_available: boolean;
  connected: boolean;
  broker: string;
  port: number;
  topic_prefix: string;
  subscribed_topics: string[];
  tx_count: number;
  rx_count: number;
  rx_errors: number;
  last_error: string | null;
  last_message_at: number | null;
  last_tx_payload: Record<string, unknown> | null;
  last_rx_payload: Record<string, unknown> | null;
  public_demo_broker_warning: string;
}

export interface SystemMetrics {
  active_ambulances: number;
  active_emergency_corridors: number;
  recovery_junctions: number;
  total_junctions: number;
  normal_junctions: number;
  active_escalations: number;
  total_escalations: number;
  total_zero_install_alerts: number;
  total_events: number;
}

export interface SystemState {
  server_time: number;
  uptime_sec: number;
  simulation_mode: boolean;
  safety_notice: string;
  mqtt: MqttStatus;
  junctions: Junction[];
  constables: BeatConstable[];
  ambulances: AmbulanceStatus[];
  active_escalations: EscalationAlert[];
  escalation_history: EscalationAlert[];
  recent_zero_install_alerts: ZeroInstallAlertRecord[];
  recent_events: CorridorEvent[];
  metrics: SystemMetrics;
  config: Record<string, number>;
}

export interface QueueCalculationResult {
  queue_vehicles: number;
  lanes: number;
  saturation_flow_vps: number;
  effective_flow_vps: number;
  startup_lost_time_sec: number;
  raw_drain_time_sec: number;
  flush_duration_sec: number;
  min_clamp_sec: number;
  max_clamp_sec: number;
  was_clamped: boolean;
  data_source: DataSourceType;
  is_simulated: boolean;
}
