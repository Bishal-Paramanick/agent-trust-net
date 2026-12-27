import { useMemo, useState } from 'react';

const WIDTH = 620;
const HEIGHT = 360;
const CENTER_X = WIDTH / 2;
const CENTER_Y = HEIGHT / 2;
const NODE_RADIUS = 28;

function getNodeColor(node) {
  if (node.status === 'BANNED' || node.is_attacker) {
    return { fill: '#450a0a', stroke: '#f87171', text: '#fecaca' };
  }
  if (node.status === 'PAUSED') {
    return { fill: '#451a03', stroke: '#fbbf24', text: '#fde68a' };
  }
  if (node.trust_score >= 50) {
    return { fill: '#064e3b', stroke: '#34d399', text: '#d1fae5' };
  }
  return { fill: '#1e293b', stroke: '#94a3b8', text: '#e2e8f0' };
}

function edgePath(src, dst, curveOffset) {
  const dx = dst.x - src.x;
  const dy = dst.y - src.y;
  const dist = Math.hypot(dx, dy) || 1;
  const ux = dx / dist;
  const uy = dy / dist;

  const startX = src.x + ux * (NODE_RADIUS + 4);
  const startY = src.y + uy * (NODE_RADIUS + 4);
  const endX = dst.x - ux * (NODE_RADIUS + 8);
  const endY = dst.y - uy * (NODE_RADIUS + 8);

  // Perpendicular control point to separate parallel/reciprocal edges cleanly.
  const nx = -uy;
  const ny = ux;
  const cx = (startX + endX) / 2 + nx * curveOffset;
  const cy = (startY + endY) / 2 + ny * curveOffset;

  return `M ${startX.toFixed(1)} ${startY.toFixed(1)} Q ${cx.toFixed(1)} ${cy.toFixed(1)} ${endX.toFixed(1)} ${endY.toFixed(1)}`;
}

function formatEdgeLabel(edge) {
  if (edge.type === 'impersonation') {
    return 'Impersonation blocked';
  }
  if (edge.type === 'task') {
    return edge.flagged ? 'Task blocked (unverified)' : 'Verified task handoff';
  }
  if (edge.type === 'review') {
    if (edge.flagged) {
      return `Blocked suspicious review (${edge.rating}/5)`;
    }
    return `Accepted peer review (${edge.rating}/5)`;
  }
  return edge.label || 'Connection';
}

export default function TrustGraph({ graph }) {
  const [hovered, setHovered] = useState(null);

  const nodes = graph?.nodes || [];
  const edges = graph?.edges || [];
  const stats = graph?.stats || { total_nodes: 0, total_edges: 0, flagged_edges: 0 };

  const positions = useMemo(() => {
    const map = {};
    const count = Math.max(nodes.length, 1);
    const rx = Math.min(220, 145 + count * 10);
    const ry = 122;

    nodes.forEach((node, idx) => {
      const angle = (2 * Math.PI * idx) / count - Math.PI / 2;
      map[node.id] = {
        ...node,
        x: CENTER_X + rx * Math.cos(angle),
        y: CENTER_Y + ry * Math.sin(angle),
      };
    });
    return map;
  }, [nodes]);

  const renderedEdges = useMemo(() => {
    const pairCounts = {};
    return edges
      .filter((e) => positions[e.source] && positions[e.target] && e.source !== e.target)
      .slice(0, 60)
      .map((edge) => {
        const key = `${edge.source}->${edge.target}`;
        const idx = pairCounts[key] || 0;
        pairCounts[key] = idx + 1;
        const baseOffset = edge.flagged ? 26 : 14;
        const curveOffset = baseOffset + (idx % 4) * 14 * (idx % 2 === 0 ? 1 : -1);
        return {
          ...edge,
          path: edgePath(positions[edge.source], positions[edge.target], curveOffset),
        };
      });
  }, [edges, positions]);

  return (
    <section className="panel" aria-labelledby="trust-graph-heading">
      <div className="panel-header">
        <h2 id="trust-graph-heading">Trust &amp; Collusion Graph</h2>
        <span className="panel-meta">
          {stats.total_nodes} nodes · {stats.total_edges} edges ·{' '}
          <strong style={{ color: stats.flagged_edges > 0 ? '#f87171' : '#34d399' }}>
            {stats.flagged_edges} flagged
          </strong>
        </span>
      </div>

      <div className="graph-legend" aria-label="Graph legend">
        <span className="legend-item">
          <span className="legend-dot" style={{ background: '#34d399' }} />
          ACTIVE Trusted
        </span>
        <span className="legend-item">
          <span className="legend-dot" style={{ background: '#fbbf24' }} />
          PAUSED
        </span>
        <span className="legend-item">
          <span className="legend-dot" style={{ background: '#f87171' }} />
          BANNED / Attacker
        </span>
        <span className="legend-item">
          <span className="legend-line" />
          Verified Task / Accepted Review
        </span>
        <span className="legend-item">
          <span className="legend-line legend-line-dashed" />
          Blocked / Sybil / Impersonation
        </span>
      </div>

      <div className="graph-wrap">
        <svg
          className="graph-svg"
          viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
          role="img"
          aria-label={`Agent trust graph with ${stats.total_nodes} agents, ${stats.total_edges} links, and ${stats.flagged_edges} flagged suspicious links`}
        >
          <defs>
            <marker
              id="arrow-ok"
              viewBox="0 0 10 10"
              refX="8"
              refY="5"
              markerWidth="6"
              markerHeight="6"
              orient="auto-start-reverse"
            >
              <path d="M 0 0 L 10 5 L 0 10 z" fill="#60a5fa" />
            </marker>
            <marker
              id="arrow-task"
              viewBox="0 0 10 10"
              refX="8"
              refY="5"
              markerWidth="6"
              markerHeight="6"
              orient="auto-start-reverse"
            >
              <path d="M 0 0 L 10 5 L 0 10 z" fill="#34d399" />
            </marker>
            <marker
              id="arrow-flag"
              viewBox="0 0 10 10"
              refX="8"
              refY="5"
              markerWidth="7"
              markerHeight="7"
              orient="auto-start-reverse"
            >
              <path d="M 0 0 L 10 5 L 0 10 z" fill="#f87171" />
            </marker>
          </defs>

          {/* Edges */}
          {renderedEdges.map((edge) => {
            const isHovered = hovered?.kind === 'edge' && hovered?.data?.id === edge.id;
            const strokeColor = edge.flagged
              ? '#f87171'
              : edge.type === 'task'
              ? '#34d399'
              : '#60a5fa';
            const markerId = edge.flagged
              ? 'url(#arrow-flag)'
              : edge.type === 'task'
              ? 'url(#arrow-task)'
              : 'url(#arrow-ok)';

            return (
              <path
                key={edge.id}
                d={edge.path}
                fill="none"
                stroke={strokeColor}
                strokeWidth={edge.flagged ? (isHovered ? 4.2 : 3.2) : isHovered ? 3 : 2}
                strokeDasharray={edge.flagged ? '7 5' : undefined}
                strokeOpacity={isHovered ? 1 : edge.flagged ? 0.95 : 0.72}
                markerEnd={markerId}
                style={{ cursor: 'pointer' }}
                onMouseEnter={() => setHovered({ kind: 'edge', data: edge })}
                onMouseLeave={() => setHovered(null)}
              >
                <title>
                  {edge.source} → {edge.target}: {formatEdgeLabel(edge)}
                </title>
              </path>
            );
          })}

          {/* Nodes */}
          {nodes.map((node) => {
            const pos = positions[node.id];
            const palette = getNodeColor(node);
            const isHovered = hovered?.kind === 'node' && hovered?.data?.id === node.id;

            return (
              <g
                key={node.id}
                transform={`translate(${pos.x}, ${pos.y})`}
                style={{ cursor: 'pointer' }}
                onMouseEnter={() => setHovered({ kind: 'node', data: node })}
                onMouseLeave={() => setHovered(null)}
              >
                <title>
                  {node.name} ({node.id}) — Trust {node.trust_score}, Status: {node.status}
                </title>
                <circle
                  r={isHovered ? NODE_RADIUS + 3 : NODE_RADIUS}
                  fill={palette.fill}
                  stroke={palette.stroke}
                  strokeWidth={isHovered ? 3.5 : 2.5}
                />
                <text
                  textAnchor="middle"
                  dy="-2"
                  fill={palette.text}
                  fontSize="12"
                  fontWeight="700"
                >
                  {node.trust_score}
                </text>
                <text
                  textAnchor="middle"
                  dy="12"
                  fill="#cbd5e1"
                  fontSize="9"
                  fontWeight="600"
                >
                  {node.status === 'ACTIVE' ? 'OK' : node.status}
                </text>
                <text
                  textAnchor="middle"
                  y={NODE_RADIUS + 15}
                  fill="#f1f5f9"
                  fontSize="11"
                  fontWeight="700"
                >
                  {node.name}
                </text>
                <text
                  textAnchor="middle"
                  y={NODE_RADIUS + 27}
                  fill="#94a3b8"
                  fontSize="9"
                >
                  {node.id}
                </text>
              </g>
            );
          })}
        </svg>

        <div className="graph-tooltip" role="status" aria-live="polite">
          {hovered?.kind === 'edge' ? (
            <>
              <span>
                <strong>
                  {hovered.data.source} → {hovered.data.target}
                </strong>{' '}
                · {formatEdgeLabel(hovered.data)}
              </span>
              <span className={`badge ${hovered.data.flagged ? 'badge-critical' : 'badge-info'}`}>
                {hovered.data.flagged ? 'BLOCKED' : hovered.data.type.toUpperCase()}
              </span>
            </>
          ) : hovered?.kind === 'node' ? (
            <>
              <span>
                <strong>{hovered.data.name}</strong> ({hovered.data.id}) · Trust{' '}
                <strong>{hovered.data.trust_score}/100</strong>
              </span>
              <span className="badge badge-info">{hovered.data.status}</span>
            </>
          ) : (
            <span style={{ color: 'var(--text-muted)' }}>
              Hover over any agent node or directed arrow to inspect edge type, rating, and flag status.
            </span>
          )}
        </div>
      </div>
    </section>
  );
}
