import { useCallback, useEffect, useRef, useState } from 'react';
import { Moon, RefreshCw, RotateCcw, Sun } from 'lucide-react';
import { api, getWebSocketUrl } from './api';
import { AlertAndEventPanel } from './components/AlertAndEventPanel';
import { AmbulanceMonitor } from './components/AmbulanceMonitor';
import { CorridorMap } from './components/CorridorMap';
import { JunctionPanel } from './components/JunctionPanel';
import { SimulationPanel } from './components/SimulationPanel';
import type {
  AmbulanceStatus,
  ApproachVector,
  CorridorEvent,
  EscalationAlert,
  Junction,
  MqttStatus,
  SignalState,
  SystemState,
  ZeroInstallAlertRecord,
} from './types';

function computeMetrics(state: SystemState) {
  const activeCorridors = state.junctions.filter((j) => j.state === 'FLUSH').length;
  const recoveryJunctions = state.junctions.filter((j) => j.state === 'RECOVERY').length;
  return {
    active_ambulances: state.ambulances.length,
    active_emergency_corridors: activeCorridors,
    recovery_junctions: recoveryJunctions,
    total_junctions: state.junctions.length,
    normal_junctions: state.junctions.length - activeCorridors - recoveryJunctions,
    active_escalations: state.active_escalations.length,
    total_escalations: state.escalation_history.length,
    total_zero_install_alerts: state.recent_zero_install_alerts.length,
    total_events: state.recent_events.length,
  };
}

function PranaLogo() {
  return (
    <svg
      width="30"
      height="30"
      viewBox="0 0 26 26"
      fill="none"
      className="shrink-0"
      aria-hidden="true"
    >
      <defs>
        <linearGradient id="prana-grad" x1="2" y1="2" x2="24" y2="24" gradientUnits="userSpaceOnUse">
          <stop stopColor="#00e5a0" />
          <stop offset="1" stopColor="#38bdf8" />
        </linearGradient>
      </defs>
      <rect
        x="1"
        y="1"
        width="24"
        height="24"
        rx="5"
        fill="rgba(0,229,160,0.1)"
        stroke="url(#prana-grad)"
        strokeWidth="1.4"
      />
      <path
        d="M3.5 14H8L10.3 7.4L13.5 18.6L16.3 11.2L18 14H22.5"
        stroke="url(#prana-grad)"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

export default function App() {
  const [state, setState] = useState<SystemState | null>(null);
  const [theme, setTheme] = useState<'dark' | 'light'>(() => {
    const saved = window.localStorage.getItem('prana-theme');
    return saved === 'light' ? 'light' : 'dark';
  });
  const [wsConnected, setWsConnected] = useState(false);

  useEffect(() => {
    const root = document.documentElement;
    if (theme === 'light') {
      root.classList.add('light');
      root.classList.remove('dark');
    } else {
      root.classList.remove('light');
      root.classList.add('dark');
    }
    window.localStorage.setItem('prana-theme', theme);
  }, [theme]);
  const [backendError, setBackendError] = useState<string | null>(null);
  const [selectedJunctionId, setSelectedJunctionId] = useState<string>('JNC-01');
  const [nowSec, setNowSec] = useState<number>(() => Date.now() / 1000);
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [toast, setToast] = useState<{ msg: string; kind: 'ok' | 'err' } | null>(null);
  const toastTimer = useRef<number | null>(null);

  const notify = useCallback((msg: string, kind: 'ok' | 'err' = 'ok') => {
    setToast({ msg, kind });
    if (toastTimer.current) window.clearTimeout(toastTimer.current);
    toastTimer.current = window.setTimeout(() => setToast(null), 4000);
  }, []);

  useEffect(() => {
    const id = window.setInterval(() => setNowSec(Date.now() / 1000), 1000);
    return () => window.clearInterval(id);
  }, []);

  useEffect(() => {
    let active = true;
    let ws: WebSocket | null = null;
    let reconnectTimer: number | null = null;
    let pingTimer: number | null = null;

    const loadInitial = async () => {
      try {
        const snapshot = await api.getState();
        if (active) {
          setState(snapshot);
          setBackendError(null);
        }
      } catch (e) {
        if (active) {
          setBackendError(
            e instanceof Error ? e.message : 'Cannot reach the server on port 8001.'
          );
        }
      }
    };

    const connectWs = () => {
      if (!active) return;
      try {
        ws = new WebSocket(getWebSocketUrl());
      } catch {
        setWsConnected(false);
        reconnectTimer = window.setTimeout(connectWs, 3000);
        return;
      }

      ws.onopen = () => {
        if (!active) return;
        setWsConnected(true);
        setBackendError(null);
        pingTimer = window.setInterval(() => {
          if (ws && ws.readyState === WebSocket.OPEN) ws.send('ping');
        }, 20000);
      };

      ws.onmessage = (evt) => {
        if (!active) return;
        try {
          const msg = JSON.parse(evt.data) as { event: string; data: unknown };
          if (msg.event === 'INITIAL_STATE') {
            setState(msg.data as SystemState);
            return;
          }
          if (msg.event === 'PONG') return;

          setState((prev) => {
            if (!prev) return prev;
            const next: SystemState = { ...prev };

            if (msg.event === 'SIGNAL_STATE_CHANGED') {
              const updated = msg.data as Junction;
              next.junctions = prev.junctions.map((j) => (j.id === updated.id ? updated : j));
            } else if (msg.event === 'AMBULANCE_POSITION') {
              const amb = msg.data as AmbulanceStatus;
              const exists = prev.ambulances.some((a) => a.ambulance_id === amb.ambulance_id);
              next.ambulances = exists
                ? prev.ambulances.map((a) => (a.ambulance_id === amb.ambulance_id ? amb : a))
                : [...prev.ambulances, amb];
            } else if (msg.event === 'CONSTABLE_ESCALATION') {
              const alert = msg.data as EscalationAlert;
              next.active_escalations = [
                ...prev.active_escalations.filter((a) => a.alert_id !== alert.alert_id),
                alert,
              ];
              next.escalation_history = [
                ...prev.escalation_history.filter((a) => a.alert_id !== alert.alert_id),
                alert,
              ].slice(-50);
            } else if (msg.event === 'ESCALATION_UPDATED') {
              const alert = msg.data as EscalationAlert;
              next.escalation_history = prev.escalation_history.map((a) =>
                a.alert_id === alert.alert_id ? alert : a
              );
              next.active_escalations =
                alert.status === 'RESOLVED'
                  ? prev.active_escalations.filter((a) => a.alert_id !== alert.alert_id)
                  : prev.active_escalations.map((a) =>
                      a.alert_id === alert.alert_id ? alert : a
                    );
            } else if (msg.event === 'ZERO_INSTALL_ALERT') {
              const record = msg.data as ZeroInstallAlertRecord;
              next.recent_zero_install_alerts = [
                ...prev.recent_zero_install_alerts.filter((r) => r.alert_id !== record.alert_id),
                record,
              ].slice(-25);
            } else if (msg.event === 'CORRIDOR_EVENT') {
              const event = msg.data as CorridorEvent;
              next.recent_events = [...prev.recent_events, event].slice(-50);
            } else if (msg.event === 'MQTT_STATUS') {
              next.mqtt = msg.data as MqttStatus;
            }

            next.metrics = computeMetrics(next);
            return next;
          });
        } catch {
          // ignore malformed frames
        }
      };

      ws.onclose = () => {
        if (pingTimer) window.clearInterval(pingTimer);
        if (!active) return;
        setWsConnected(false);
        reconnectTimer = window.setTimeout(connectWs, 3000);
      };

      ws.onerror = () => ws?.close();
    };

    loadInitial();
    connectWs();

    return () => {
      active = false;
      if (reconnectTimer) window.clearTimeout(reconnectTimer);
      if (pingTimer) window.clearInterval(pingTimer);
      ws?.close();
    };
  }, []);

  const handleOverride = async (
    junctionId: string,
    signalState: SignalState,
    vector?: ApproachVector
  ) => {
    const key = `${junctionId}:${signalState}${vector ? `:${vector}` : ''}`;
    setBusyKey(key);
    try {
      await api.overrideJunction(junctionId, {
        state: signalState,
        vector,
        reason: `Manual control room override to ${signalState}`,
      });
      const label =
        signalState === 'FLUSH'
          ? `Green Wave (${vector})`
          : signalState === 'RECOVERY'
          ? 'Cross-Traffic Recovery'
          : 'Normal Cycle';
      notify(`${junctionId} switched to ${label}`, 'ok');
    } catch (e) {
      notify(e instanceof Error ? e.message : 'Override failed', 'err');
    } finally {
      setBusyKey(null);
    }
  };

  const handleReset = async () => {
    setBusyKey('RESET');
    try {
      const res = await api.resetDemo();
      setState(res.state);
      notify('All junctions reset to Normal Cycle.', 'ok');
    } catch (e) {
      notify(e instanceof Error ? e.message : 'Reset failed', 'err');
    } finally {
      setBusyKey(null);
    }
  };

  const handleMqttReconnect = async () => {
    try {
      const status = await api.reconnectMqtt();
      setState((prev) => (prev ? { ...prev, mqtt: status } : prev));
      notify(
        status.connected
          ? `Hardware link connected (${status.broker})`
          : status.last_error || 'Hardware link offline — using simulated mode',
        status.connected ? 'ok' : 'err'
      );
    } catch (e) {
      notify(e instanceof Error ? e.message : 'Reconnect failed', 'err');
    }
  };

  const liveClock = new Date(nowSec * 1000).toLocaleTimeString([], {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  });

  const m = state?.metrics;

  return (
    <div className="min-h-screen bg-ops-bg text-slate-100">
      {/* Top navigation bar */}
      <header className="sticky top-0 z-[1000] border-b border-ops-line bg-ops-bg/95 backdrop-blur-md">
        <div className="h-[2.5px] w-full bg-gradient-to-r from-ops-go via-ops-sky to-transparent" />
        <div className="mx-auto flex max-w-[1640px] flex-wrap items-center justify-between gap-3 px-4 py-3">
          {/* Brand */}
          <div className="flex items-center gap-3">
            <PranaLogo />
            <div>
              <div className="flex items-center gap-2.5">
                <h1 className="bg-gradient-to-r from-white via-emerald-100 to-sky-300 bg-clip-text font-display text-xl font-bold tracking-[0.1em] text-transparent">
                  PRANA
                </h1>
                <span className="rounded bg-amber-500/15 px-2 py-0.5 text-xs font-medium text-amber-300">
                  Demo Simulation
                </span>
              </div>
              <p className="text-xs text-slate-300">
                Emergency Ambulance Green-Corridor Control Room · Navi Mumbai
              </p>
            </div>
          </div>

          {/* Readable status pills */}
          <div className="flex flex-wrap items-center gap-2.5 text-xs">
            <span className="tabular hidden rounded-md border border-ops-line bg-ops-surface px-3 py-1.5 font-mono text-slate-200 md:inline">
              {liveClock}
            </span>

            <span
              className={`flex items-center gap-2 rounded-md border px-3 py-1.5 font-medium ${
                wsConnected
                  ? 'border-ops-go/40 bg-ops-go/10 text-emerald-200'
                  : 'border-ops-crit/50 bg-ops-crit/15 text-red-200'
              }`}
            >
              <span
                className={`h-2 w-2 rounded-full ${
                  wsConnected ? 'bg-ops-go prana-live-dot' : 'bg-ops-crit'
                }`}
              />
              {wsConnected ? 'Server Connected' : 'Server Offline'}
            </span>

            <button
              onClick={handleMqttReconnect}
              title="Click to reconnect MQTT hardware broker"
              className={`flex items-center gap-2 rounded-md border px-3 py-1.5 font-medium transition hover:brightness-110 ${
                state?.mqtt.connected
                  ? 'border-ops-sky/40 bg-ops-sky/10 text-sky-200'
                  : 'border-ops-warn/45 bg-ops-warn/10 text-amber-200'
              }`}
            >
              <RefreshCw className="h-3.5 w-3.5" />
              {state?.mqtt.connected ? 'Hardware Link Live' : 'Hardware Simulated'}
            </button>

            <button
              onClick={() => setTheme((prev) => (prev === 'dark' ? 'light' : 'dark'))}
              title={theme === 'dark' ? 'Switch to Light Mode' : 'Switch to Dark Mode'}
              className="flex items-center gap-1.5 rounded-md border border-ops-lineStrong bg-ops-raised px-3 py-1.5 font-medium text-slate-100 transition hover:border-slate-400"
            >
              {theme === 'dark' ? (
                <>
                  <Sun className="h-3.5 w-3.5 text-amber-300" /> Light
                </>
              ) : (
                <>
                  <Moon className="h-3.5 w-3.5 text-indigo-300" /> Dark
                </>
              )}
            </button>

            <button
              disabled={busyKey === 'RESET' || !wsConnected}
              onClick={handleReset}
              className="flex items-center gap-1.5 rounded-md border border-ops-lineStrong bg-ops-raised px-3 py-1.5 font-medium text-slate-100 transition hover:border-slate-400 hover:bg-slate-800 disabled:opacity-45"
            >
              <RotateCcw className="h-3.5 w-3.5" /> Reset All
            </button>
          </div>
        </div>

        {/* Clear human-readable summary strip */}
        <div className="border-t border-ops-line bg-ops-surface/95">
          <div className="mx-auto grid max-w-[1640px] grid-cols-2 divide-x divide-ops-line sm:grid-cols-5">
            <div className="relative px-4 py-2.5">
              <span className="absolute inset-x-0 top-0 h-[2px] bg-ops-sky/60" />
              <div className="text-xs font-medium text-slate-300">Active Ambulances</div>
              <div className="tabular mt-0.5 font-display text-2xl font-bold text-ops-sky">
                {m?.active_ambulances ?? 0}
              </div>
            </div>
            <div className="relative px-4 py-2.5">
              <span className="absolute inset-x-0 top-0 h-[2px] bg-ops-go/70" />
              <div className="text-xs font-medium text-slate-300">Green Corridors</div>
              <div className="tabular mt-0.5 font-display text-2xl font-bold text-ops-go">
                {m?.active_emergency_corridors ?? 0}
              </div>
            </div>
            <div className="relative px-4 py-2.5">
              <span className="absolute inset-x-0 top-0 h-[2px] bg-ops-warn/65" />
              <div className="text-xs font-medium text-slate-300">Recovery Phase</div>
              <div className="tabular mt-0.5 font-display text-2xl font-bold text-ops-warn">
                {m?.recovery_junctions ?? 0}
                <span className="text-sm font-normal text-slate-400">
                  {' '}
                  of {m?.total_junctions ?? 3}
                </span>
              </div>
            </div>
            <div className="relative px-4 py-2.5">
              <span className="absolute inset-x-0 top-0 h-[2px] bg-ops-crit/60" />
              <div className="text-xs font-medium text-slate-300">Traffic Stalls</div>
              <div className="tabular mt-0.5 font-display text-2xl font-bold text-ops-crit">
                {m?.active_escalations ?? 0}
              </div>
            </div>
            <div className="relative col-span-2 px-4 py-2.5 sm:col-span-1">
              <span className="absolute inset-x-0 top-0 h-[2px] bg-ops-violet/60" />
              <div className="text-xs font-medium text-slate-300">Public Alerts Sent</div>
              <div className="tabular mt-0.5 font-display text-2xl font-bold text-indigo-300">
                {m?.total_zero_install_alerts ?? 0}
              </div>
            </div>
          </div>
        </div>
      </header>

      {/* Main Content */}
      <main className="mx-auto max-w-[1640px] space-y-4 px-4 py-4">
        {backendError && !state && (
          <div className="rounded-lg border border-ops-crit/60 bg-[#1f0a0a] px-4 py-3 text-sm text-red-200">
            <strong>Cannot connect to server:</strong> {backendError}. Make sure the Python backend
            is running on port 8001.
          </div>
        )}

        {toast && (
          <div
            className={`fixed bottom-5 right-5 z-[1200] rounded-lg border px-4 py-2.5 text-sm font-medium shadow-2xl ${
              toast.kind === 'ok'
                ? 'border-ops-go/60 bg-[#062016] text-emerald-200'
                : 'border-ops-crit/60 bg-[#260b0b] text-red-200'
            }`}
          >
            {toast.msg}
          </div>
        )}

        {!state ? (
          <div className="flex h-64 items-center justify-center rounded-lg border border-ops-line bg-ops-surface text-sm text-slate-300">
            Connecting to PRANA server…
          </div>
        ) : (
          <div className="grid grid-cols-1 gap-4 xl:grid-cols-12">
            {/* Left column: Map + Junction cards */}
            <div className="space-y-4 xl:col-span-8">
              <CorridorMap
                junctions={state.junctions}
                constables={state.constables}
                ambulances={state.ambulances}
                activeEscalations={state.active_escalations}
                selectedJunctionId={selectedJunctionId}
                onSelectJunction={setSelectedJunctionId}
              />

              <div>
                <div className="mb-2.5 flex items-baseline justify-between px-0.5">
                  <h2 className="font-display text-base font-semibold text-white">
                    Traffic Signal Junctions
                  </h2>
                  <p className="text-xs text-slate-300">
                    Click a junction to select it, or use buttons to change its signal state
                  </p>
                </div>
                <JunctionPanel
                  junctions={state.junctions}
                  selectedJunctionId={selectedJunctionId}
                  nowSec={nowSec}
                  busyKey={busyKey}
                  onSelect={setSelectedJunctionId}
                  onOverride={handleOverride}
                />
              </div>
            </div>

            {/* Right column: Live Ambulance + Demo Controls + Activity Tabs */}
            <div className="space-y-4 xl:col-span-4">
              <AmbulanceMonitor ambulances={state.ambulances} />
              <SimulationPanel
                selectedJunctionId={selectedJunctionId}
                onNotify={notify}
              />
              <AlertAndEventPanel
                events={state.recent_events}
                escalations={state.escalation_history}
                zeroInstallAlerts={state.recent_zero_install_alerts}
                onNotify={notify}
              />
            </div>
          </div>
        )}

        {/* Clear, honest prototype footer */}
        <footer className="rounded-lg border border-ops-line bg-ops-surface/80 px-4 py-3 text-xs leading-relaxed text-slate-300">
          <strong className="text-amber-300">Prototype Safety Notice:</strong> PRANA runs in{' '}
          <strong>simulation mode</strong> for the IIT Madras Road Safety Innovation Challenge
          2027. It does <strong>not</strong> control real traffic lights, call real police officers,
          or trigger live Google Maps / Mappls / Swiggy / Zomato / Uber / Ola alerts without
          authorized partner access.
        </footer>
      </main>
    </div>
  );
}
