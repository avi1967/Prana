import React, { useState } from 'react';
import { api } from '../api';
import type {
  CorridorEvent,
  EscalationAlert,
  QueueCalculationResult,
  ZeroInstallAlertRecord,
} from '../types';

interface AlertAndEventPanelProps {
  events: CorridorEvent[];
  escalations: EscalationAlert[];
  zeroInstallAlerts: ZeroInstallAlertRecord[];
  onNotify: (msg: string, kind?: 'ok' | 'err') => void;
}

type TabKey = 'timeline' | 'escalations' | 'alerts' | 'calculator';

function formatTime(ts: number): string {
  return new Date(ts * 1000).toLocaleTimeString([], {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  });
}

export const AlertAndEventPanel: React.FC<AlertAndEventPanelProps> = ({
  events,
  escalations,
  zeroInstallAlerts,
  onNotify,
}) => {
  const [tab, setTab] = useState<TabKey>('timeline');
  const [qVehicles, setQVehicles] = useState(42);
  const [qLanes, setQLanes] = useState(3);
  const [qSat, setQSat] = useState(0.55);
  const [qLost, setQLost] = useState(4.0);
  const [calcResult, setCalcResult] = useState<QueueCalculationResult | null>(null);

  const activeCount = escalations.filter((e) => e.status === 'ACTIVE').length;

  const handleCalc = async () => {
    try {
      const res = await api.calculateQueueFlush({
        queue_vehicles: qVehicles,
        lanes: qLanes,
        saturation_flow_vps: qSat,
        startup_lost_time_sec: qLost,
      });
      setCalcResult(res);
    } catch (e) {
      onNotify(e instanceof Error ? e.message : 'Calculation failed', 'err');
    }
  };

  const handleAck = async (alertId: string) => {
    try {
      await api.acknowledgeEscalation(alertId);
      onNotify(`Alert ${alertId} acknowledged`, 'ok');
    } catch (e) {
      onNotify(e instanceof Error ? e.message : 'Acknowledge failed', 'err');
    }
  };

  const handleResolve = async (alertId: string) => {
    try {
      await api.resolveEscalation(alertId);
      onNotify(`Alert ${alertId} marked resolved`, 'ok');
    } catch (e) {
      onNotify(e instanceof Error ? e.message : 'Resolve failed', 'err');
    }
  };

  const orderedEvents = [...events].reverse();
  const orderedAlerts = [...zeroInstallAlerts].reverse();
  const orderedEscalations = [...escalations].reverse();

  return (
    <div className="flex flex-col overflow-hidden rounded-lg border border-ops-line bg-ops-surface">
      {/* Readable tabs */}
      <div className="grid grid-cols-4 border-b border-ops-line text-xs font-semibold">
        <button
          onClick={() => setTab('timeline')}
          className={`border-b-2 px-1 py-3 transition ${
            tab === 'timeline'
              ? 'border-ops-sky bg-ops-sky/12 text-ops-sky'
              : 'border-transparent text-slate-300 hover:text-white'
          }`}
        >
          Activity Log
        </button>
        <button
          onClick={() => setTab('escalations')}
          className={`flex items-center justify-center gap-1 border-b-2 px-1 py-3 transition ${
            tab === 'escalations'
              ? 'border-ops-crit bg-ops-crit/12 text-ops-crit'
              : 'border-transparent text-slate-300 hover:text-white'
          }`}
        >
          Stalls
          {activeCount > 0 && (
            <span className="rounded-full bg-ops-crit px-1.5 py-0.5 text-[10px] font-bold leading-none text-black">
              {activeCount}
            </span>
          )}
        </button>
        <button
          onClick={() => setTab('alerts')}
          className={`border-b-2 px-1 py-3 transition ${
            tab === 'alerts'
              ? 'border-ops-go bg-ops-go/12 text-ops-go'
              : 'border-transparent text-slate-300 hover:text-white'
          }`}
        >
          Public Alerts
        </button>
        <button
          onClick={() => setTab('calculator')}
          className={`border-b-2 px-1 py-3 transition ${
            tab === 'calculator'
              ? 'border-ops-warn bg-ops-warn/12 text-ops-warn'
              : 'border-transparent text-slate-300 hover:text-white'
          }`}
        >
          Timer Calc
        </button>
      </div>

      {/* Body */}
      <div className="max-h-[380px] overflow-y-auto p-3.5">
        {tab === 'timeline' && (
          <div className="space-y-2.5">
            {orderedEvents.length === 0 ? (
              <div className="py-8 text-center text-sm text-slate-300">
                No events yet. Run the demo or click any junction button to see live updates here.
              </div>
            ) : (
              orderedEvents.map((evt) => {
                const edge =
                  evt.severity === 'CRITICAL'
                    ? 'border-l-ops-crit'
                    : evt.severity === 'WARNING'
                    ? 'border-l-ops-warn'
                    : evt.severity === 'SUCCESS'
                    ? 'border-l-ops-go'
                    : 'border-l-ops-sky';

                return (
                  <div
                    key={evt.event_id}
                    className={`rounded-md border border-ops-line border-l-4 ${edge} bg-ops-raised px-3 py-2.5`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <span className="text-xs font-semibold text-white">{evt.title}</span>
                      <span className="tabular shrink-0 font-mono text-xs text-slate-400">
                        {formatTime(evt.timestamp)}
                      </span>
                    </div>
                    <p className="mt-1 text-xs leading-relaxed text-slate-300">{evt.message}</p>
                  </div>
                );
              })
            )}
          </div>
        )}

        {tab === 'escalations' && (
          <div className="space-y-3">
            {orderedEscalations.length === 0 ? (
              <div className="py-8 text-center text-sm text-slate-300">
                No traffic jams reported. Click <strong>2. Simulate Traffic Jam</strong> to see how
                PRANA alerts the nearest constable.
              </div>
            ) : (
              orderedEscalations.map((esc) => (
                <div
                  key={esc.alert_id}
                  className={`rounded-lg border p-3 text-xs ${
                    esc.status === 'ACTIVE'
                      ? 'border-ops-crit/70 bg-[#230b0b]'
                      : esc.status === 'ACKNOWLEDGED'
                      ? 'border-ops-warn/55 bg-[#201607]'
                      : 'border-ops-line bg-ops-raised opacity-80'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-white">
                      Traffic Jam at {esc.junction_id}
                    </span>
                    <span
                      className={`rounded-full px-2 py-0.5 text-xs font-semibold ${
                        esc.status === 'ACTIVE'
                          ? 'bg-ops-crit/25 text-red-200'
                          : esc.status === 'ACKNOWLEDGED'
                          ? 'bg-ops-warn/25 text-amber-200'
                          : 'bg-ops-go/20 text-emerald-200'
                      }`}
                    >
                      {esc.status === 'ACTIVE'
                        ? 'Needs Help'
                        : esc.status === 'ACKNOWLEDGED'
                        ? 'Acknowledged'
                        : 'Resolved'}
                    </span>
                  </div>
                  <p className="mt-1.5 leading-relaxed text-slate-200">{esc.reason}</p>
                  <div className="mt-2 rounded-md bg-[#0a0e14] px-2.5 py-2 text-slate-200">
                    Nearest constable (simulated): <strong>{esc.constable.name}</strong> (
                    {Math.round(esc.distance_to_constable_m)} m away) · Alert area:{' '}
                    {esc.location_pin_radius_m} m circle on map
                  </div>
                  <p className="mt-1.5 text-xs text-amber-300">
                    Demo only — no real police officer was contacted.
                  </p>
                  {esc.status !== 'RESOLVED' && (
                    <div className="mt-2.5 flex gap-2 font-medium">
                      {esc.status === 'ACTIVE' && (
                        <button
                          onClick={() => handleAck(esc.alert_id)}
                          className="flex-1 rounded-md border border-ops-warn/50 bg-ops-warn/15 py-1.5 text-amber-100 hover:bg-ops-warn/25"
                        >
                          Acknowledge
                        </button>
                      )}
                      <button
                        onClick={() => handleResolve(esc.alert_id)}
                        className="flex-1 rounded-md border border-ops-go/50 bg-ops-go/15 py-1.5 text-emerald-100 hover:bg-ops-go/25"
                      >
                        Mark Resolved
                      </button>
                    </div>
                  )}
                </div>
              ))
            )}
          </div>
        )}

        {tab === 'alerts' && (
          <div className="space-y-3">
            {orderedAlerts.length === 0 ? (
              <div className="py-8 text-center text-sm text-slate-300">
                No public alerts sent yet. They appear automatically when a junction turns green for
                an ambulance.
              </div>
            ) : (
              orderedAlerts.map((alert) => (
                <div
                  key={alert.alert_id}
                  className="rounded-lg border border-ops-lineStrong bg-ops-raised p-3 text-xs"
                >
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-ops-go">
                      Alert for {alert.junction_name}
                    </span>
                    <span className="font-mono text-slate-300">ETA {alert.eta_seconds}s</span>
                  </div>
                  <p className="mt-1 text-amber-300">
                    Simulated broadcast — no live external apps were called.
                  </p>
                  <div className="mt-2 space-y-1.5">
                    {Object.entries(alert.channels).map(([key, ch]) => (
                      <div
                        key={key}
                        className="rounded-md border border-ops-line bg-[#0a0e14] px-2.5 py-2"
                      >
                        <div className="font-medium text-white">{ch.adapter}</div>
                        <div className="mt-0.5 text-slate-300">
                          {String(
                            ch.payload.banner ??
                              ch.payload.led_board_text ??
                              ch.payload.audio_chime ??
                              'Alert payload prepared'
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              ))
            )}
          </div>
        )}

        {tab === 'calculator' && (
          <div className="space-y-3 text-xs">
            <p className="leading-relaxed text-slate-300">
              See how long PRANA keeps the light green based on how many cars are waiting (always
              between <strong>15 and 90 seconds</strong>).
            </p>
            <div className="grid grid-cols-2 gap-3">
              <label className="text-slate-300">
                Waiting Vehicles
                <input
                  type="number"
                  min={0}
                  max={500}
                  value={qVehicles}
                  onChange={(e) => setQVehicles(Number(e.target.value))}
                  className="mt-1 w-full rounded-md border border-ops-lineStrong bg-[#0a0e14] px-2.5 py-1.5 font-mono text-sm text-white"
                />
              </label>
              <label className="text-slate-300">
                Road Lanes
                <input
                  type="number"
                  min={1}
                  max={8}
                  value={qLanes}
                  onChange={(e) => setQLanes(Number(e.target.value))}
                  className="mt-1 w-full rounded-md border border-ops-lineStrong bg-[#0a0e14] px-2.5 py-1.5 font-mono text-sm text-white"
                />
              </label>
              <label className="text-slate-300">
                Cars/sec per Lane
                <input
                  type="number"
                  step={0.05}
                  min={0.1}
                  max={2}
                  value={qSat}
                  onChange={(e) => setQSat(Number(e.target.value))}
                  className="mt-1 w-full rounded-md border border-ops-lineStrong bg-[#0a0e14] px-2.5 py-1.5 font-mono text-sm text-white"
                />
              </label>
              <label className="text-slate-300">
                Startup Delay (s)
                <input
                  type="number"
                  step={0.5}
                  min={0}
                  max={20}
                  value={qLost}
                  onChange={(e) => setQLost(Number(e.target.value))}
                  className="mt-1 w-full rounded-md border border-ops-lineStrong bg-[#0a0e14] px-2.5 py-1.5 font-mono text-sm text-white"
                />
              </label>
            </div>
            <button
              onClick={handleCalc}
              className="w-full rounded-md border border-ops-warn/60 bg-ops-warn/20 py-2 text-sm font-semibold text-amber-100 hover:bg-ops-warn/30"
            >
              Calculate Green Light Time
            </button>
            {calcResult && (
              <div className="rounded-lg border border-ops-go/50 bg-[#062016] p-3">
                <div className="flex items-baseline justify-between">
                  <span className="text-slate-200">Recommended Green Time</span>
                  <span className="tabular font-display text-2xl font-bold text-ops-go">
                    {calcResult.flush_duration_sec} seconds
                  </span>
                </div>
                <p className="mt-1 text-slate-300">
                  Road clears {calcResult.effective_flow_vps} cars/sec (raw estimate:{' '}
                  {calcResult.raw_drain_time_sec}s
                  {calcResult.was_clamped ? ', kept within 15–90s limit' : ''}).
                </p>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
};
