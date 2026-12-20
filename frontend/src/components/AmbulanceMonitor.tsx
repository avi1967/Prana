import React from 'react';
import type { AmbulanceStatus } from '../types';

interface AmbulanceMonitorProps {
  ambulances: AmbulanceStatus[];
}

export const AmbulanceMonitor: React.FC<AmbulanceMonitorProps> = ({ ambulances }) => {
  return (
    <div className="rounded-lg border border-ops-line bg-ops-surface p-4">
      <div className="flex items-baseline justify-between">
        <div>
          <h2 className="font-display text-base font-semibold text-white">Live Ambulance</h2>
          <p className="text-xs text-slate-300">Speed, direction, and next junction arrival</p>
        </div>
        <span className="rounded-full bg-ops-sky/15 px-2.5 py-0.5 text-xs font-semibold text-ops-sky">
          {ambulances.length} active
        </span>
      </div>

      {ambulances.length === 0 ? (
        <div className="mt-3 rounded-md border border-dashed border-ops-lineStrong bg-[#0a0e14] p-4 text-center text-sm text-slate-300">
          No ambulance on the road yet. Click{' '}
          <strong className="text-ops-go">Run Full 5-Step Demo</strong> below to start one.
        </div>
      ) : (
        <div className="mt-3 space-y-3">
          {ambulances.map((amb) => {
            const speedPct = Math.min(100, Math.round((amb.speed_kmh / 80) * 100));
            return (
              <div
                key={amb.ambulance_id}
                className={`rounded-lg border p-3.5 ${
                  amb.is_stalled
                    ? 'border-ops-crit/70 bg-[#230b0b]'
                    : 'border-ops-lineStrong bg-ops-raised'
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span
                      className={`h-2.5 w-2.5 rounded-full ${
                        amb.is_stalled
                          ? 'bg-ops-crit prana-live-dot'
                          : amb.siren_active
                          ? 'bg-ops-sky prana-live-dot'
                          : 'bg-slate-400'
                      }`}
                    />
                    <span className="font-mono text-sm font-bold text-white">
                      {amb.ambulance_id}
                    </span>
                    {amb.is_stalled && (
                      <span className="rounded bg-ops-crit px-2 py-0.5 text-xs font-bold text-black">
                        Stuck!
                      </span>
                    )}
                  </div>
                  <span
                    className={`rounded-full px-2.5 py-0.5 text-xs font-medium ${
                      amb.siren_active
                        ? 'bg-ops-go/15 text-emerald-200'
                        : 'bg-slate-700/60 text-slate-300'
                    }`}
                  >
                    {amb.siren_active ? 'Siren On' : 'Siren Off'}
                  </span>
                </div>

                {/* Big speed & arrival */}
                <div className="mt-3 flex items-end justify-between">
                  <div>
                    <div className="text-xs text-slate-400">Current Speed</div>
                    <div className="mt-0.5 flex items-baseline gap-1.5">
                      <span
                        className={`tabular font-display text-3xl font-bold leading-none ${
                          amb.speed_kmh < 10 ? 'text-ops-crit' : 'text-ops-sky'
                        }`}
                      >
                        {amb.speed_kmh.toFixed(0)}
                      </span>
                      <span className="text-sm text-slate-300">km/h</span>
                    </div>
                  </div>
                  <div className="text-right">
                    <div className="text-xs text-slate-400">
                      Arrives at {amb.next_junction_id ?? 'Destination'}
                    </div>
                    <div className="tabular mt-0.5 font-display text-2xl font-bold leading-none text-ops-go">
                      {amb.eta_to_next_sec != null ? `${amb.eta_to_next_sec}s` : 'Cleared'}
                    </div>
                  </div>
                </div>

                {/* Speed bar with 10 km/h stall marker */}
                <div className="relative mt-3 h-2 w-full overflow-hidden rounded-full bg-slate-800">
                  <div
                    className={`h-full rounded-full transition-all duration-300 ${
                      amb.speed_kmh < 10
                        ? 'bg-ops-crit'
                        : 'bg-gradient-to-r from-ops-sky to-ops-go'
                    }`}
                    style={{ width: `${speedPct}%` }}
                  />
                  <span
                    className="absolute bottom-0 top-0 w-0.5 bg-white/90"
                    style={{ left: '12.5%' }}
                    title="Below 10 km/h triggers a traffic stall alert"
                  />
                </div>
                <div className="mt-1 flex justify-between text-xs text-slate-400">
                  <span>Slow (&lt;10 km/h = jam alert)</span>
                  <span>
                    {amb.distance_to_next_m != null
                      ? `${Math.round(amb.distance_to_next_m)} m away`
                      : 'Route complete'}
                  </span>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};
