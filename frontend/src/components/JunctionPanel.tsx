import React from 'react';
import type { ApproachVector, Junction, SignalState } from '../types';

interface JunctionPanelProps {
  junctions: Junction[];
  selectedJunctionId: string | null;
  nowSec: number;
  busyKey: string | null;
  onSelect: (id: string) => void;
  onOverride: (junctionId: string, state: SignalState, vector?: ApproachVector) => void;
}

function formatCountdown(seconds: number): string {
  const s = Math.max(0, Math.floor(seconds));
  const m = Math.floor(s / 60);
  const rem = s % 60;
  return m > 0 ? `${m}m ${rem.toString().padStart(2, '0')}s` : `${rem}s`;
}

export const JunctionPanel: React.FC<JunctionPanelProps> = ({
  junctions,
  selectedJunctionId,
  nowSec,
  busyKey,
  onSelect,
  onOverride,
}) => {
  return (
    <div className="grid grid-cols-1 gap-3 lg:grid-cols-3">
      {junctions.map((j) => {
        const isSelected = j.id === selectedJunctionId;
        const flushRem =
          j.state === 'FLUSH' && j.flush_ends_at ? Math.max(0, j.flush_ends_at - nowSec) : 0;
        const recoveryRem =
          j.state === 'RECOVERY' && j.recovery_ends_at
            ? Math.max(0, j.recovery_ends_at - nowSec)
            : 0;

        const cardStyle =
          j.state === 'FLUSH'
            ? 'border-l-ops-go bg-gradient-to-br from-[#062319] to-ops-surface'
            : j.state === 'RECOVERY'
            ? 'border-l-ops-warn bg-gradient-to-br from-[#241906] to-ops-surface'
            : 'border-l-ops-sky/70 bg-ops-surface';

        const stateLabel =
          j.state === 'FLUSH'
            ? 'Green Wave Active'
            : j.state === 'RECOVERY'
            ? 'Recovery Phase'
            : 'Normal Cycle';

        const stateBadge =
          j.state === 'FLUSH'
            ? 'bg-ops-go/15 text-emerald-200 border-ops-go/40'
            : j.state === 'RECOVERY'
            ? 'bg-ops-warn/15 text-amber-200 border-ops-warn/40'
            : 'bg-slate-700/40 text-slate-200 border-slate-500/40';

        const hwSeenRecently = j.last_hw_ack_at != null && nowSec - j.last_hw_ack_at < 30;

        return (
          <div
            key={j.id}
            onClick={() => onSelect(j.id)}
            className={`cursor-pointer rounded-lg border border-l-4 ${cardStyle} ${
              isSelected
                ? 'border-ops-sky/80 shadow-[0_0_22px_rgba(56,189,248,0.14)]'
                : 'border-ops-line'
            } p-4 transition-all hover:border-slate-500`}
          >
            {/* Title + Signal lamp */}
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-mono text-xs font-bold text-ops-sky">{j.id}</span>
                  <span className={`rounded-full border px-2.5 py-0.5 text-xs font-semibold ${stateBadge}`}>
                    {stateLabel}
                  </span>
                </div>
                <h3 className="mt-1.5 font-display text-sm font-semibold leading-snug text-white">
                  {j.name}
                </h3>
              </div>

              {/* 3-aspect physical traffic light */}
              <div
                className="flex shrink-0 flex-col gap-1.5 rounded-md border border-slate-600 bg-[#080b0f] p-1.5"
                title={`Signal: ${stateLabel}`}
              >
                <span
                  className={`h-2.5 w-2.5 rounded-full ${
                    j.state === 'NORMAL'
                      ? 'bg-ops-crit shadow-[0_0_7px_#ff4545]'
                      : 'bg-slate-800'
                  }`}
                />
                <span
                  className={`h-2.5 w-2.5 rounded-full ${
                    j.state === 'RECOVERY'
                      ? 'bg-ops-warn shadow-[0_0_8px_#ffb020]'
                      : 'bg-slate-800'
                  }`}
                />
                <span
                  className={`h-2.5 w-2.5 rounded-full ${
                    j.state === 'FLUSH'
                      ? 'bg-ops-go shadow-[0_0_9px_#00e5a0]'
                      : 'bg-slate-800'
                  }`}
                />
              </div>
            </div>

            {/* Clear readable metrics */}
            <div className="mt-3 grid grid-cols-2 gap-2.5 text-xs">
              <div className="rounded-md bg-[#0a0e14]/90 px-3 py-2">
                <div className="text-slate-400">Open Lane</div>
                <div className="mt-0.5 font-semibold text-white">
                  {j.active_green_vector
                    ? `${j.active_green_vector.charAt(0)}${j.active_green_vector.slice(1).toLowerCase()}bound`
                    : 'Auto Cycle'}
                </div>
              </div>
              <div className="rounded-md bg-[#0a0e14]/90 px-3 py-2">
                <div className="text-slate-400">Waiting Cars</div>
                <div className="tabular mt-0.5 font-semibold text-white">
                  {j.queue_density_vehicles || j.default_queue_vehicles} vehicles
                </div>
              </div>
            </div>

            {/* Plain-English status line */}
            <div className="mt-2.5 flex items-center justify-between rounded-md bg-[#0a0e14]/90 px-3 py-2 text-xs">
              {j.state === 'FLUSH' ? (
                <>
                  <span className="text-emerald-200">
                    Green held ({j.flush_duration_sec}s calculated)
                  </span>
                  <span className="tabular font-mono font-bold text-ops-go">
                    {formatCountdown(flushRem)} left
                  </span>
                </>
              ) : j.state === 'RECOVERY' ? (
                <>
                  <span className="text-amber-200">
                    Cross-road +{j.perpendicular_bonus_sec}s green
                  </span>
                  <span className="tabular font-mono font-bold text-ops-warn">
                    {formatCountdown(recoveryRem)} left
                  </span>
                </>
              ) : (
                <>
                  <span className="text-slate-300">
                    {j.lanes} lanes · {hwSeenRecently ? 'ESP32 Live' : 'Simulated node'}
                  </span>
                  <span className="text-slate-400">Standard cycle</span>
                </>
              )}
            </div>

            {/* Plain-English operator buttons */}
            <div
              className="mt-3 grid grid-cols-2 gap-2 text-xs font-medium"
              onClick={(e) => e.stopPropagation()}
            >
              <button
                disabled={busyKey === `${j.id}:FLUSH:NORTH`}
                onClick={() => onOverride(j.id, 'FLUSH', 'NORTH')}
                className="flex items-center justify-center gap-1.5 rounded-md border border-ops-go/45 bg-ops-go/12 py-1.5 text-emerald-100 transition hover:bg-ops-go/25 disabled:opacity-40"
              >
                <span className="h-2 w-2 rounded-full bg-ops-go" /> Green North
              </button>
              <button
                disabled={busyKey === `${j.id}:FLUSH:EAST`}
                onClick={() => onOverride(j.id, 'FLUSH', 'EAST')}
                className="flex items-center justify-center gap-1.5 rounded-md border border-ops-sky/45 bg-ops-sky/12 py-1.5 text-sky-100 transition hover:bg-ops-sky/25 disabled:opacity-40"
              >
                <span className="h-2 w-2 rounded-full bg-ops-sky" /> Green East
              </button>
              <button
                disabled={busyKey === `${j.id}:RECOVERY`}
                onClick={() => onOverride(j.id, 'RECOVERY')}
                className="flex items-center justify-center gap-1.5 rounded-md border border-ops-warn/45 bg-ops-warn/12 py-1.5 text-amber-100 transition hover:bg-ops-warn/25 disabled:opacity-40"
              >
                <span className="h-2 w-2 rounded-full bg-ops-warn" /> Start Recovery
              </button>
              <button
                disabled={busyKey === `${j.id}:NORMAL`}
                onClick={() => onOverride(j.id, 'NORMAL')}
                className="rounded-md border border-ops-lineStrong bg-ops-raised py-1.5 text-slate-200 transition hover:border-slate-400 hover:text-white disabled:opacity-40"
              >
                Reset Normal
              </button>
            </div>
          </div>
        );
      })}
    </div>
  );
};
