import { useMemo, useState } from 'react';
import { formatLocalTime } from '../utils/time.js';

const WIDTH = 640;
const HEIGHT = 290;
const PAD_LEFT = 42;
const PAD_RIGHT = 20;
const PAD_TOP = 24;
const PAD_BOTTOM = 38;
const PLOT_W = WIDTH - PAD_LEFT - PAD_RIGHT;
const PLOT_H = HEIGHT - PAD_TOP - PAD_BOTTOM;

const PALETTE = [
  '#34d399', // emerald
  '#60a5fa', // blue
  '#a78bfa', // violet
  '#f87171', // red
  '#fbbf24', // amber
  '#fb7185', // rose
  '#22d3ee', // cyan
  '#f97316', // orange
];

export default function TrustHistoryChart({ history }) {
  const [hovered, setHovered] = useState(null);
  const [hiddenAgents, setHiddenAgents] = useState({});

  const threshold = history?.probation_threshold ?? 30;
  const rawSeries = history?.series || [];

  const { renderedSeries, maxPoints, allIdsOrdered } = useMemo(() => {
    const idSet = new Set();
    rawSeries.forEach((s) => {
      s.points.forEach((p) => idSet.add(p.id));
    });
    const orderedIds = Array.from(idSet).sort((a, b) => a - b);
    const idIndex = new Map(orderedIds.map((id, i) => [id, i]));
    const denom = Math.max(orderedIds.length - 1, 1);

    const series = rawSeries.map((s, idx) => {
      const color = s.is_attacker
        ? idx === 3
          ? '#f87171'
          : PALETTE[3 + (idx % 4)]
        : PALETTE[idx % 3];

      const pts = s.points.map((p) => {
        const globalIdx = idIndex.get(p.id) ?? 0;
        const x =
          orderedIds.length === 1
            ? PAD_LEFT + PLOT_W / 2
            : PAD_LEFT + (globalIdx / denom) * PLOT_W;
        const y = PAD_TOP + (1 - Math.max(0, Math.min(100, p.trust_score_after)) / 100) * PLOT_H;
        return {
          ...p,
          agentName: s.name,
          color,
          x,
          y,
        };
      });

      const polyline = pts.map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(' ');
      return {
        ...s,
        color,
        pts,
        polyline,
      };
    });

    return {
      renderedSeries: series,
      maxPoints: orderedIds.length,
      allIdsOrdered: orderedIds,
    };
  }, [rawSeries]);

  const toggleAgent = (agentId) => {
    setHiddenAgents((prev) => ({ ...prev, [agentId]: !prev[agentId] }));
  };

  const thresholdY = PAD_TOP + (1 - threshold / 100) * PLOT_H;
  const gridTicks = [0, 25, 50, 75, 100];

  return (
    <div className="chart-container">
      <div className="chart-legend" role="group" aria-label="Toggle agents on chart">
        {renderedSeries.map((s) => {
          const isHidden = Boolean(hiddenAgents[s.agent_id]);
          const latest = s.pts[s.pts.length - 1]?.trust_score_after;
          return (
            <button
              key={s.agent_id}
              type="button"
              className={`legend-chip ${isHidden ? 'muted' : ''}`}
              aria-pressed={!isHidden}
              onClick={() => toggleAgent(s.agent_id)}
            >
              <span className="legend-dot" style={{ background: s.color }} />
              <span>{s.name}</span>
              {latest !== undefined && <strong>{latest}</strong>}
            </button>
          );
        })}
      </div>

      <div className="graph-wrap">
        {allIdsOrdered.length === 0 ? (
          <p className="empty-state">
            No trust score history recorded yet. Run a task or attack simulation to plot live reputation changes.
          </p>
        ) : (
          <svg
            className="chart-svg"
            viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
            role="img"
            aria-label="Trust score history line chart showing agent reputation changes over time"
          >
            {/* Horizontal grid lines */}
            {gridTicks.map((tick) => {
              const y = PAD_TOP + (1 - tick / 100) * PLOT_H;
              return (
                <g key={tick}>
                  <line
                    x1={PAD_LEFT}
                    y1={y}
                    x2={WIDTH - PAD_RIGHT}
                    y2={y}
                    stroke="#1e293b"
                    strokeWidth="1"
                  />
                  <text
                    x={PAD_LEFT - 8}
                    y={y + 4}
                    textAnchor="end"
                    fill="#94a3b8"
                    fontSize="10"
                  >
                    {tick}
                  </text>
                </g>
              );
            })}

            {/* Probation threshold line */}
            <line
              x1={PAD_LEFT}
              y1={thresholdY}
              x2={WIDTH - PAD_RIGHT}
              y2={thresholdY}
              stroke="#fbbf24"
              strokeWidth="1.4"
              strokeDasharray="6 4"
            />
            <text
              x={WIDTH - PAD_RIGHT - 4}
              y={thresholdY - 5}
              textAnchor="end"
              fill="#fbbf24"
              fontSize="9.5"
              fontWeight="600"
            >
              Probation threshold ({threshold})
            </text>

            {/* Agent lines */}
            {renderedSeries.map((s) => {
              if (hiddenAgents[s.agent_id] || s.pts.length === 0) return null;
              return (
                <g key={s.agent_id}>
                  {s.pts.length > 1 && (
                    <polyline
                      fill="none"
                      stroke={s.color}
                      strokeWidth="2.4"
                      strokeLinejoin="round"
                      strokeLinecap="round"
                      points={s.polyline}
                      opacity="0.9"
                    />
                  )}
                  {s.pts.map((pt, ptIdx) => {
                    const isNotable = pt.trust_delta !== 0;
                    const isDrop = pt.trust_delta < 0;
                    const isLatest = ptIdx === s.pts.length - 1;
                    const isHovered = hovered?.id === pt.id;
                    const radius = isHovered ? 9.5 : isLatest ? 8 : 6;
                    return (
                      <g
                        key={pt.id}
                        style={{ cursor: 'pointer' }}
                        onMouseEnter={() => setHovered(pt)}
                        onMouseLeave={() => setHovered(null)}
                      >
                        <title>
                          {pt.agentName}: {pt.trust_score_after} ({pt.trust_delta >= 0 ? `+${pt.trust_delta}` : pt.trust_delta}) — {pt.event_label}
                        </title>
                        <circle
                          cx={pt.x}
                          cy={pt.y}
                          r={12}
                          fill="transparent"
                        />
                        <circle
                          cx={pt.x}
                          cy={pt.y}
                          r={radius}
                          fill={isDrop ? '#ef4444' : pt.color}
                          stroke="#0f172a"
                          strokeWidth={2}
                        />
                        {isNotable && (Math.abs(pt.trust_delta) >= 10 || isHovered) && (
                          <text
                            x={pt.x}
                            y={pt.y + (isDrop ? 19 : -13)}
                            textAnchor="middle"
                            fill={isDrop ? '#fca5a5' : '#6ee7b7'}
                            fontSize="9.5"
                            fontWeight="700"
                          >
                            {pt.trust_delta > 0 ? `+${pt.trust_delta}` : pt.trust_delta}
                          </text>
                        )}
                      </g>
                    );
                  })}
                </g>
              );
            })}

            {/* Axis caption */}
            <text
              x={PAD_LEFT + PLOT_W / 2}
              y={HEIGHT - 10}
              textAnchor="middle"
              fill="#94a3b8"
              fontSize="10"
            >
              Timeline ({maxPoints} snapshot{maxPoints === 1 ? '' : 's'})
            </text>
          </svg>
        )}

        <div className="graph-tooltip" role="status" aria-live="polite">
          {hovered ? (
            <>
              <span>
                <strong>{hovered.agentName}</strong> · Score <strong>{hovered.trust_score_after}</strong> ·{' '}
                {hovered.event_label} ({formatLocalTime(hovered.created_at)})
              </span>
              <span className={`badge ${hovered.trust_delta < 0 ? 'badge-critical' : hovered.trust_delta > 0 ? 'badge-info' : 'badge-paused'}`}>
                {hovered.trust_delta > 0 ? `+${hovered.trust_delta}` : hovered.trust_delta}
              </span>
            </>
          ) : (
            <span style={{ color: 'var(--text-muted)' }}>
              Hover over any data point to inspect the exact trust score, penalty or reward, and timestamp.
            </span>
          )}
        </div>
      </div>
    </div>
  );
}
