import React, { useEffect, useRef, useState } from 'react';
import L from 'leaflet';
import { RefreshCw, WifiOff } from 'lucide-react';
import type {
  AmbulanceStatus,
  BeatConstable,
  EscalationAlert,
  Junction,
} from '../types';

interface CorridorMapProps {
  junctions: Junction[];
  constables: BeatConstable[];
  ambulances: AmbulanceStatus[];
  activeEscalations: EscalationAlert[];
  selectedJunctionId: string | null;
  onSelectJunction: (id: string) => void;
}

const NAVI_MUMBAI_CENTER: [number, number] = [19.0326, 73.0207];
const DEFAULT_ZOOM = 14;
const OSM_TILE_URL = 'https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png';
const OSM_ATTRIBUTION =
  '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap</a> contributors';

function makeJunctionIcon(junction: Junction, selected: boolean): L.DivIcon {
  const palette = {
    NORMAL: { bg: '#131922', border: '#64748b', fg: '#e2e8f0', pulse: '', glow: '' },
    FLUSH: {
      bg: '#042519',
      border: '#00e5a0',
      fg: '#00e5a0',
      pulse: 'prana-pulse-go',
      glow: 'box-shadow: 0 0 14px rgba(0,229,160,0.45);',
    },
    RECOVERY: {
      bg: '#261803',
      border: '#ffb020',
      fg: '#ffb020',
      pulse: 'prana-pulse-warn',
      glow: 'box-shadow: 0 0 14px rgba(255,176,32,0.4);',
    },
  }[junction.state];

  const outline = selected ? 'box-shadow: 0 0 0 2px #38bdf8, 0 0 14px rgba(56,189,248,0.5);' : palette.glow;
  const tag =
    junction.state === 'FLUSH'
      ? `FLUSH ${junction.active_green_vector ?? ''}`
      : junction.state === 'RECOVERY'
      ? 'RECOVER'
      : 'NORM';

  return L.divIcon({
    className: '',
    iconSize: [44, 52],
    iconAnchor: [22, 16],
    popupAnchor: [0, -14],
    html: `
      <div style="display:flex; flex-direction:column; align-items:center;">
        <div class="${palette.pulse}" style="position:relative; width:30px; height:30px; border-radius:9999px; background:${palette.bg}; border:2px solid ${palette.border}; display:flex; align-items:center; justify-content:center; color:${palette.fg}; font-weight:700; font-size:10px; font-family:'JetBrains Mono',monospace; ${outline}">
          ${junction.id.replace('JNC-', '')}
        </div>
        <div style="margin-top:3px; padding:1px 5px; border-radius:2px; background:rgba(9,12,16,0.95); border:1px solid ${palette.border}; color:${palette.fg}; font-size:8.5px; font-weight:600; font-family:'JetBrains Mono',monospace; white-space:nowrap; letter-spacing:0.06em;">
          ${tag}
        </div>
      </div>
    `,
  });
}

function makeAmbulanceIcon(amb: AmbulanceStatus): L.DivIcon {
  const color = amb.is_stalled ? '#ff4545' : amb.siren_active ? '#38bdf8' : '#cbd5e1';
  const bg = amb.is_stalled ? '#2b0909' : '#082032';
  const pulse = amb.is_stalled
    ? 'prana-pulse-crit'
    : amb.siren_active
    ? 'prana-pulse-sky'
    : '';
  const glow = amb.is_stalled
    ? 'box-shadow: 0 0 16px rgba(255,69,69,0.55);'
    : 'box-shadow: 0 0 14px rgba(56,189,248,0.45);';

  return L.divIcon({
    className: '',
    iconSize: [42, 48],
    iconAnchor: [21, 15],
    popupAnchor: [0, -14],
    html: `
      <div style="display:flex; flex-direction:column; align-items:center;">
        <div class="${pulse}" style="position:relative; width:28px; height:28px; border-radius:2px; background:${bg}; border:2px solid ${color}; display:flex; align-items:center; justify-content:center; color:${color}; font-weight:800; font-size:13px; transform:rotate(45deg); ${glow}">
          <span style="transform:rotate(-45deg); line-height:1;">+</span>
        </div>
        <div style="margin-top:6px; padding:1px 5px; border-radius:2px; background:rgba(9,12,16,0.95); border:1px solid ${color}; color:${color}; font-size:8.5px; font-weight:700; font-family:'JetBrains Mono',monospace; white-space:nowrap; letter-spacing:0.04em;">
          ${amb.ambulance_id} · ${Math.round(amb.speed_kmh)} KMH
        </div>
      </div>
    `,
  });
}

function makeConstableIcon(constable: BeatConstable): L.DivIcon {
  // Visual anchor offset keeps marker at exact GPS coordinate while preventing junction overlap
  return L.divIcon({
    className: '',
    iconSize: [24, 24],
    iconAnchor: [-24, 10],
    popupAnchor: [38, -8],
    html: `
      <div style="display:flex; align-items:center; gap:3px;">
        <div style="width:17px; height:17px; border-radius:3px; background:#172554; border:1.5px solid #60a5fa; color:#dbeafe; font-size:8.5px; font-weight:700; font-family:'JetBrains Mono',monospace; display:flex; align-items:center; justify-content:center; box-shadow:0 2px 10px rgba(59,130,246,0.35);" title="${constable.name}">
          P
        </div>
        <span style="padding:0 4px; border-radius:2px; background:rgba(9,12,16,0.94); border:1px solid #3b82f6; color:#93c5fd; font-size:7.5px; font-weight:600; font-family:'JetBrains Mono',monospace; white-space:nowrap;">
          ${constable.constable_id}
        </span>
      </div>
    `,
  });
}

export const CorridorMap: React.FC<CorridorMapProps> = ({
  junctions,
  constables,
  ambulances,
  activeEscalations,
  selectedJunctionId,
  onSelectJunction,
}) => {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<L.Map | null>(null);
  const tileLayerRef = useRef<L.TileLayer | null>(null);
  const layerGroupRef = useRef<L.LayerGroup | null>(null);
  const fittedRef = useRef(false);
  const tileErrorCountRef = useRef(0);
  const tileLoadCountRef = useRef(0);

  const [tileError, setTileError] = useState(false);

  const createOsmLayer = (map: L.Map) => {
    tileErrorCountRef.current = 0;
    tileLoadCountRef.current = 0;
    setTileError(false);

    if (tileLayerRef.current) {
      map.removeLayer(tileLayerRef.current);
      tileLayerRef.current = null;
    }

    const layer = L.tileLayer(OSM_TILE_URL, {
      attribution: OSM_ATTRIBUTION,
      maxZoom: 19,
      minZoom: 10,
      className: 'prana-osm-tiles',
    });

    layer.on('tileload', () => {
      tileLoadCountRef.current += 1;
      setTileError(false);
    });

    layer.on('tileerror', () => {
      tileErrorCountRef.current += 1;
      if (tileLoadCountRef.current === 0 && tileErrorCountRef.current >= 2) {
        setTileError(true);
      }
    });

    layer.addTo(map);
    tileLayerRef.current = layer;
  };

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;

    const map = L.map(containerRef.current, {
      center: NAVI_MUMBAI_CENTER,
      zoom: DEFAULT_ZOOM,
      zoomControl: true,
    });

    createOsmLayer(map);
    layerGroupRef.current = L.layerGroup().addTo(map);
    mapRef.current = map;

    return () => {
      map.remove();
      mapRef.current = null;
      tileLayerRef.current = null;
      layerGroupRef.current = null;
    };
  }, []);

  const handleRetryTiles = () => {
    if (mapRef.current) createOsmLayer(mapRef.current);
  };

  useEffect(() => {
    const map = mapRef.current;
    const group = layerGroupRef.current;
    if (!map || !group) return;

    group.clearLayers();

    const junctionById = new Map<string, Junction>();
    for (const j of junctions) junctionById.set(j.id, j);

    // 1. Emergency corridor spine
    const orderedJunctions = [...junctions].sort((a, b) => a.lat - b.lat);
    if (orderedJunctions.length >= 2) {
      const corridorCoords: [number, number][] = orderedJunctions.map((j) => [j.lat, j.lon]);
      const anyFlush = junctions.some((j) => j.state === 'FLUSH');
      const anyRecovery = junctions.some((j) => j.state === 'RECOVERY');

      L.polyline(corridorCoords, {
        color: anyFlush ? '#00e5a0' : anyRecovery ? '#ffb020' : '#38bdf8',
        weight: anyFlush ? 6 : 3,
        opacity: anyFlush ? 0.95 : 0.65,
        dashArray: anyFlush ? undefined : '7 8',
      }).addTo(group);

      if (!fittedRef.current) {
        map.fitBounds(L.latLngBounds(corridorCoords).pad(0.35), { maxZoom: 15 });
        fittedRef.current = true;
      }
    }

    // 2. Active ambulance planned route
    for (const amb of ambulances) {
      const routePoints: [number, number][] = [[amb.lat, amb.lon]];
      for (const jId of amb.route_junction_ids) {
        const j = junctionById.get(jId);
        if (j && j.state !== 'RECOVERY') {
          routePoints.push([j.lat, j.lon]);
        }
      }
      if (routePoints.length >= 2) {
        L.polyline(routePoints, {
          color: amb.is_stalled ? '#ff4545' : '#38bdf8',
          weight: 2.5,
          opacity: 0.92,
          dashArray: '5 6',
        }).addTo(group);
      }
    }

    // 3. Junction markers & dynamic radius rings
    for (const j of junctions) {
      if (j.state === 'FLUSH') {
        L.circle([j.lat, j.lon], {
          radius: 350,
          color: '#00e5a0',
          weight: 1.5,
          fillColor: '#00e5a0',
          fillOpacity: 0.12,
          dashArray: '3 5',
        }).addTo(group);
      } else if (j.state === 'RECOVERY') {
        L.circle([j.lat, j.lon], {
          radius: 220,
          color: '#ffb020',
          weight: 1.5,
          fillColor: '#ffb020',
          fillOpacity: 0.12,
          dashArray: '4 5',
        }).addTo(group);
      }

      const marker = L.marker([j.lat, j.lon], {
        icon: makeJunctionIcon(j, j.id === selectedJunctionId),
        zIndexOffset: 250,
      }).addTo(group);

      marker.bindPopup(`
        <div style="min-width:200px; font-size:11.5px; font-family:'IBM Plex Sans',sans-serif;">
          <div style="font-family:'JetBrains Mono',monospace; font-weight:700; color:#f4f4f5;">${j.id}</div>
          <div style="color:#a1a1aa; margin-bottom:6px;">${j.name}</div>
          <div style="display:flex; justify-content:space-between; color:#d4d4d8;">
            <span>STATE</span>
            <strong style="font-family:'JetBrains Mono',monospace; color:${
              j.state === 'FLUSH' ? '#00e57a' : j.state === 'RECOVERY' ? '#ffb020' : '#a1a1aa'
            }">${j.state}</strong>
          </div>
          <div style="display:flex; justify-content:space-between; color:#a1a1aa; margin-top:2px;">
            <span>VECTOR</span><span style="font-family:'JetBrains Mono',monospace;">${j.active_green_vector ?? 'AUTO'}</span>
          </div>
          <div style="display:flex; justify-content:space-between; color:#a1a1aa; margin-top:2px;">
            <span>QUEUE</span><span style="font-family:'JetBrains Mono',monospace;">${j.queue_density_vehicles || j.default_queue_vehicles} VEH</span>
          </div>
          <div style="color:#71717a; font-family:'JetBrains Mono',monospace; margin-top:6px; font-size:9.5px; border-top:1px solid #232328; padding-top:4px;">
            ${j.lat.toFixed(5)}, ${j.lon.toFixed(5)}
          </div>
        </div>
      `);
      marker.on('click', () => onSelectJunction(j.id));
    }

    // 4. Beat Constables (exact GPS coordinate, anchor offset)
    for (const c of constables) {
      L.marker([c.lat, c.lon], {
        icon: makeConstableIcon(c),
        zIndexOffset: 150,
      })
        .bindPopup(
          `
          <div style="font-size:11.5px; min-width:190px;">
            <div style="font-family:'JetBrains Mono',monospace; font-weight:700; color:#f4f4f5;">${c.constable_id} · ${c.badge}</div>
            <div style="color:#a1a1aa; margin-bottom:4px;">${c.name} (Simulated)</div>
            <div style="color:#71717a; font-family:'JetBrains Mono',monospace; font-size:9.5px;">
              ${c.lat.toFixed(5)}, ${c.lon.toFixed(5)}
            </div>
            <div style="color:#52525b; font-size:9.5px; margin-top:3px;">Demo record only — not live dispatch.</div>
          </div>
        `
        )
        .addTo(group);
    }

    // 5. Choke-Point Escalation 50m Pin Circles
    for (const esc of activeEscalations) {
      L.circle([esc.lat, esc.lon], {
        radius: esc.location_pin_radius_m || 50,
        color: '#ff3b30',
        weight: 2,
        fillColor: '#ff3b30',
        fillOpacity: 0.22,
      })
        .bindPopup(
          `
          <div style="font-size:11.5px; min-width:205px;">
            <div style="font-family:'JetBrains Mono',monospace; font-weight:700; color:#ff3b30;">STALL PIN · ${esc.alert_id}</div>
            <div style="color:#e4e4e7; margin:4px 0;">${esc.reason}</div>
            <div style="color:#a1a1aa; font-family:'JetBrains Mono',monospace; font-size:10px;">
              R=${esc.location_pin_radius_m}M · ${esc.constable.constable_id} (${Math.round(esc.distance_to_constable_m)}M)
            </div>
            <div style="color:#ffb020; font-size:9.5px; margin-top:4px;">Simulated alert — no real officer contacted.</div>
          </div>
        `
        )
        .addTo(group);

      L.polyline(
        [
          [esc.lat, esc.lon],
          [esc.constable.lat, esc.constable.lon],
        ],
        {
          color: '#ff3b30',
          weight: 1.5,
          dashArray: '3 4',
          opacity: 0.9,
        }
      ).addTo(group);
    }

    // 6. Ambulances
    for (const amb of ambulances) {
      L.marker([amb.lat, amb.lon], {
        icon: makeAmbulanceIcon(amb),
        zIndexOffset: 400,
      })
        .bindPopup(
          `
          <div style="font-size:11.5px; min-width:190px;">
            <div style="font-family:'JetBrains Mono',monospace; font-weight:700; color:${
              amb.is_stalled ? '#ff3b30' : '#00e57a'
            };">${amb.ambulance_id}</div>
            <div style="color:#d4d4d8; margin-top:3px; font-family:'JetBrains Mono',monospace; font-size:10.5px;">
              ${amb.speed_kmh.toFixed(1)} KM/H · HDG ${amb.heading}
            </div>
            <div style="color:#a1a1aa; font-family:'JetBrains Mono',monospace; font-size:10px; margin-top:2px;">
              NEXT: ${amb.next_junction_id ?? 'CLEAR'} (${
              amb.distance_to_next_m != null ? `${Math.round(amb.distance_to_next_m)}M` : '--'
            })
            </div>
            <div style="color:#71717a; font-family:'JetBrains Mono',monospace; margin-top:5px; font-size:9.5px; border-top:1px solid #232328; padding-top:3px;">
              ${amb.lat.toFixed(5)}, ${amb.lon.toFixed(5)}
            </div>
          </div>
        `
        )
        .addTo(group);
    }
  }, [junctions, constables, ambulances, activeEscalations, selectedJunctionId, onSelectJunction]);

  return (
    <div className="relative h-[420px] w-full overflow-hidden rounded-[3px] border border-ops-line bg-[#0b0b0d] sm:h-[470px]">
      <div ref={containerRef} className="h-full w-full z-0" />

      {/* Tactical corner reticles */}
      <span className="pointer-events-none absolute left-0 top-0 z-[520] h-3 w-3 border-l-2 border-t-2 border-ops-go/80" />
      <span className="pointer-events-none absolute right-0 top-0 z-[520] h-3 w-3 border-r-2 border-t-2 border-ops-sky/80" />
      <span className="pointer-events-none absolute bottom-0 left-0 z-[520] h-3 w-3 border-b-2 border-l-2 border-ops-sky/70" />
      <span className="pointer-events-none absolute bottom-0 right-0 z-[520] h-3 w-3 border-b-2 border-r-2 border-ops-go/70" />

      {/* Sector tag */}
      <div className="pointer-events-none absolute left-3 top-3 z-[500] flex items-center gap-2 rounded-[2px] border border-ops-lineStrong bg-[#090c10]/92 px-2.5 py-1 font-mono text-[10px] tracking-[0.08em] text-zinc-200 backdrop-blur-sm">
        <span className="h-1.5 w-1.5 rounded-full bg-ops-go prana-live-dot" />
        <span className="font-bold text-ops-go">SECTOR NM-01</span>
        <span className="text-zinc-600">/</span>
        <span className="text-zinc-300">SEAWOODS → NERUL LP → DY PATIL</span>
      </div>

      {/* Offline tile fallback notice */}
      {tileError && (
        <div className="absolute right-3 top-3 z-[600] flex items-center gap-2 rounded-[2px] border border-ops-warn/60 bg-[#171104]/95 px-2.5 py-1 font-mono text-[10px] text-ops-warn">
          <WifiOff className="h-3 w-3 shrink-0" />
          <span>OSM TILES OFFLINE · GRID MODE</span>
          <button
            onClick={handleRetryTiles}
            className="flex items-center gap-1 border border-ops-warn/50 px-1.5 py-0.5 text-[9px] hover:bg-ops-warn/15"
          >
            <RefreshCw className="h-2.5 w-2.5" /> RETRY
          </button>
        </div>
      )}

      {/* Flat legend */}
      <div className="pointer-events-none absolute bottom-3 left-3 z-[500] flex flex-wrap items-center gap-3 rounded-[2px] border border-ops-lineStrong bg-[#090c10]/92 px-2.5 py-1 font-mono text-[9.5px] tracking-[0.06em] text-zinc-300 backdrop-blur-sm">
        <span className="flex items-center gap-1.5 text-slate-400">
          <span className="h-2 w-2 rounded-full bg-slate-500" /> NORMAL
        </span>
        <span className="flex items-center gap-1.5 text-ops-go">
          <span className="h-2 w-2 rounded-full bg-ops-go shadow-[0_0_6px_#00e5a0]" /> FLUSH 350M
        </span>
        <span className="flex items-center gap-1.5 text-ops-warn">
          <span className="h-2 w-2 rounded-full bg-ops-warn shadow-[0_0_6px_#ffb020]" /> RECOVERY
        </span>
        <span className="flex items-center gap-1.5 text-ops-sky">
          <span className="inline-block h-2 w-2 rotate-45 border border-ops-sky bg-[#082032]" /> UNIT
        </span>
        <span className="flex items-center gap-1.5 text-blue-400">
          <span className="h-2 w-2 rounded-[2px] bg-blue-500" /> PC (SIM)
        </span>
        <span className="flex items-center gap-1.5 text-ops-crit">
          <span className="h-2 w-2 rounded-full border border-ops-crit bg-ops-crit/35" /> STALL 50M
        </span>
      </div>
    </div>
  );
};
