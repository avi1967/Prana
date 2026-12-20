import React, { useState } from 'react';
import { Play } from 'lucide-react';
import { api } from '../api';
import type { ApproachVector } from '../types';

interface SimulationPanelProps {
  selectedJunctionId: string;
  onNotify: (msg: string, kind?: 'ok' | 'err') => void;
}

const JNC_01 = { lat: 19.0222, lon: 73.0185 };
const ROUTE = ['JNC-01', 'JNC-02', 'JNC-03'];

export const SimulationPanel: React.FC<SimulationPanelProps> = ({
  selectedJunctionId,
  onNotify,
}) => {
  const [ambId, setAmbId] = useState('AMB-MH43-108');
  const [speed, setSpeed] = useState(42);
  const [queueDensity, setQueueDensity] = useState(42);
  const [sirenActive, setSirenActive] = useState(true);
  const [heading, setHeading] = useState<ApproachVector>('NORTH');
  const [runningSeq, setRunningSeq] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);

  const runAction = async (key: string, fn: () => Promise<string>) => {
    setBusy(key);
    try {
      const msg = await fn();
      onNotify(msg, 'ok');
    } catch (e) {
      onNotify(e instanceof Error ? e.message : 'Action failed', 'err');
    } finally {
      setBusy(null);
    }
  };

  const runGuidedSequence = async () => {
    setRunningSeq(true);
    try {
      onNotify('Step 1/3: Resetting corridor and approaching JNC-01…', 'ok');
      await api.resetDemo();
      await new Promise((r) => setTimeout(r, 700));

      await api.sendAmbulanceTelemetry({
        ambulance_id: ambId,
        lat: 19.0188,
        lon: JNC_01.lon,
        speed_kmh: 45,
        heading: 'NORTH',
        route_junction_ids: ROUTE,
        siren_active: true,
        queue_density_vehicles: queueDensity,
      });
      await new Promise((r) => setTimeout(r, 2200));

      onNotify('Step 2/3: Ambulance stuck at 4 km/h — constable alert sent!', 'ok');
      await api.sendAmbulanceTelemetry({
        ambulance_id: ambId,
        lat: 19.0209,
        lon: JNC_01.lon,
        speed_kmh: 4,
        heading: 'NORTH',
        route_junction_ids: ROUTE,
        siren_active: true,
        queue_density_vehicles: queueDensity,
      });
      await new Promise((r) => setTimeout(r, 2600));

      onNotify('Step 3/3: Cleared JNC-01 — cross-traffic recovery started.', 'ok');
      await api.sendAmbulanceTelemetry({
        ambulance_id: ambId,
        lat: JNC_01.lat,
        lon: JNC_01.lon,
        speed_kmh: 42,
        heading: 'NORTH',
        route_junction_ids: ROUTE,
        siren_active: true,
      });
    } catch (e) {
      onNotify(e instanceof Error ? e.message : 'Demo sequence failed', 'err');
    } finally {
      setRunningSeq(false);
    }
  };

  return (
    <div className="rounded-lg border border-ops-line bg-ops-surface p-4">
      <div>
        <h2 className="font-display text-base font-semibold text-white">Demo Controls</h2>
        <p className="text-xs text-slate-300">
          Run the automatic demo or test each step manually
        </p>
      </div>

      {/* Main action */}
      <button
        disabled={runningSeq || busy !== null}
        onClick={runGuidedSequence}
        className="mt-3 flex w-full items-center justify-center gap-2 rounded-md bg-gradient-to-r from-ops-go to-ops-sky px-4 py-2.5 text-sm font-bold text-[#041412] shadow-[0_6px_22px_rgba(0,229,160,0.22)] transition hover:brightness-110 active:translate-y-[0.5px] disabled:opacity-50"
      >
        <Play className="h-4 w-4 fill-current" />
        {runningSeq ? 'Running Demo Sequence…' : 'Run Full 5-Step Demo'}
      </button>

      {/* Readable sliders and inputs */}
      <div className="mt-3.5 grid grid-cols-2 gap-3 text-xs">
        <div>
          <label className="block font-medium text-slate-300">Ambulance Name</label>
          <input
            value={ambId}
            onChange={(e) => setAmbId(e.target.value)}
            className="mt-1 w-full rounded-md border border-ops-lineStrong bg-[#0a0e14] px-2.5 py-1.5 font-mono text-xs text-white focus:border-ops-sky focus:outline-none"
          />
        </div>
        <div>
          <label className="block font-medium text-slate-300">Direction</label>
          <select
            value={heading}
            onChange={(e) => setHeading(e.target.value as ApproachVector)}
            className="mt-1 w-full rounded-md border border-ops-lineStrong bg-[#0a0e14] px-2.5 py-1.5 text-xs text-white focus:border-ops-sky focus:outline-none"
          >
            <option value="NORTH">Northbound</option>
            <option value="SOUTH">Southbound</option>
            <option value="EAST">Eastbound</option>
            <option value="WEST">Westbound</option>
          </select>
        </div>
        <div>
          <label className="flex justify-between font-medium text-slate-300">
            <span>Speed</span>
            <span className={speed < 10 ? 'font-bold text-ops-crit' : 'text-ops-sky'}>
              {speed} km/h
            </span>
          </label>
          <input
            type="range"
            min={0}
            max={80}
            value={speed}
            onChange={(e) => setSpeed(Number(e.target.value))}
            className="mt-2 h-1.5 w-full cursor-pointer appearance-none rounded bg-slate-700 accent-[#00e5a0]"
          />
        </div>
        <div>
          <label className="flex justify-between font-medium text-slate-300">
            <span>Traffic Queue</span>
            <span className="text-ops-warn">{queueDensity} cars</span>
          </label>
          <input
            type="range"
            min={5}
            max={120}
            value={queueDensity}
            onChange={(e) => setQueueDensity(Number(e.target.value))}
            className="mt-2 h-1.5 w-full cursor-pointer appearance-none rounded bg-slate-700 accent-[#ffb020]"
          />
        </div>
      </div>

      <label className="mt-3 flex cursor-pointer items-center gap-2 text-xs text-slate-200">
        <input
          type="checkbox"
          checked={sirenActive}
          onChange={(e) => setSirenActive(e.target.checked)}
          className="h-3.5 w-3.5 accent-[#00e5a0]"
        />
        Siren is ON (turns upcoming lights green automatically)
      </label>

      {/* Plain-English step buttons */}
      <div className="mt-3.5 grid grid-cols-2 gap-2 text-xs font-medium">
        <button
          disabled={busy !== null || runningSeq}
          onClick={() =>
            runAction('approach', async () => {
              await api.sendAmbulanceTelemetry({
                ambulance_id: ambId,
                lat: 19.0188,
                lon: JNC_01.lon,
                speed_kmh: speed,
                heading,
                route_junction_ids: ROUTE,
                siren_active: sirenActive,
                queue_density_vehicles: queueDensity,
              });
              return `${ambId} is approaching JNC-01 (380m away)`;
            })
          }
          className="rounded-md border border-ops-sky/45 bg-ops-sky/12 px-2.5 py-2 text-sky-100 transition hover:bg-ops-sky/25 disabled:opacity-40"
        >
          1. Approach JNC-01
        </button>

        <button
          disabled={busy !== null || runningSeq}
          onClick={() =>
            runAction('stall', async () => {
              setSpeed(4);
              await api.sendAmbulanceTelemetry({
                ambulance_id: ambId,
                lat: 19.0209,
                lon: JNC_01.lon,
                speed_kmh: 4,
                heading,
                route_junction_ids: ROUTE,
                siren_active: true,
                queue_density_vehicles: queueDensity,
              });
              return `Simulated traffic jam (4 km/h) near JNC-01`;
            })
          }
          className="rounded-md border border-ops-crit/45 bg-ops-crit/12 px-2.5 py-2 text-red-100 transition hover:bg-ops-crit/25 disabled:opacity-40"
        >
          2. Simulate Traffic Jam
        </button>

        <button
          disabled={busy !== null || runningSeq}
          onClick={() =>
            runAction('clear', async () => {
              await api.sendAmbulanceTelemetry({
                ambulance_id: ambId,
                lat: JNC_01.lat,
                lon: JNC_01.lon,
                speed_kmh: Math.max(speed, 30),
                heading,
                route_junction_ids: ROUTE,
                siren_active: true,
              });
              return `${ambId} passed JNC-01 — recovery phase started`;
            })
          }
          className="rounded-md border border-ops-warn/45 bg-ops-warn/12 px-2.5 py-2 text-amber-100 transition hover:bg-ops-warn/25 disabled:opacity-40"
        >
          3. Clear JNC-01
        </button>

        <button
          disabled={busy !== null || runningSeq}
          onClick={() =>
            runAction('approach2', async () => {
              await api.sendAmbulanceTelemetry({
                ambulance_id: ambId,
                lat: 19.0298,
                lon: 73.0195,
                speed_kmh: Math.max(speed, 40),
                heading: 'NORTH',
                route_junction_ids: ROUTE,
                siren_active: sirenActive,
                queue_density_vehicles: queueDensity,
              });
              return `${ambId} moved toward JNC-02`;
            })
          }
          className="rounded-md border border-ops-violet/45 bg-ops-violet/12 px-2.5 py-2 text-indigo-100 transition hover:bg-ops-violet/25 disabled:opacity-40"
        >
          Move to JNC-02
        </button>

        <button
          disabled={busy !== null || runningSeq}
          onClick={() =>
            runAction('acoustic_ok', async () => {
              const res = await api.triggerAcoustic({
                node_id: 'AC-01',
                junction_id: selectedJunctionId,
                approach_vector: heading,
                doppler_approaching: true,
                confidence: 0.94,
                queue_density_vehicles: queueDensity,
              });
              return `Siren detected on ${selectedJunctionId}: ${res.status}${
                res.flush_seconds ? ` (${res.flush_seconds}s green)` : ''
              }`;
            })
          }
          className="rounded-md border border-ops-go/45 bg-ops-go/12 px-2.5 py-2 text-emerald-100 transition hover:bg-ops-go/25 disabled:opacity-40"
        >
          Trigger Siren ({selectedJunctionId})
        </button>

        <button
          disabled={busy !== null || runningSeq}
          onClick={() =>
            runAction('acoustic_low', async () => {
              const res = await api.triggerAcoustic({
                node_id: 'AC-01',
                junction_id: selectedJunctionId,
                approach_vector: heading,
                doppler_approaching: true,
                confidence: 0.5,
                queue_density_vehicles: queueDensity,
              });
              return `Low-confidence sound filtered: ${res.status}`;
            })
          }
          className="rounded-md border border-ops-lineStrong bg-ops-raised px-2.5 py-2 text-slate-200 transition hover:border-slate-400 hover:text-white disabled:opacity-40"
        >
          Test Noise Filter
        </button>
      </div>
    </div>
  );
};
