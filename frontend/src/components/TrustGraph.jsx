import { useMemo, useRef, useState } from 'react';

const WIDTH = 640;
const HEIGHT = 360;
const CENTER_X = WIDTH / 2;
const CENTER_Y = HEIGHT / 2;
const NODE_RADIUS = 27;

function getNodeColor(node) {
  if (node.status === 'BANNED' || node.flagged_sybil) {
    return { fill: '#450a0a', stroke: '#f87171', text: '#fecaca' };
  }
  if (node.status === 'PROBATION') {
    return { fill: '#451a03', stroke: '#fbbf24', text: '#fde68a' };
  }
  if (node.status === 'PAUSED') {
    return { fill: '#1e293b', stroke: '#94a3b8', text: '#e2e8f0' };
  }
  return { fill: '#064e3b', stroke: '#34d399', text: '#d1fae5' };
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

  const nx = -uy;
  const ny = ux;
  const cx = (startX + endX) / 2 + nx * curveOffset;
  const cy = (startY + endY) / 2 + ny * curveOffset;

  return `M ${startX.toFixed(1)} ${startY.toFixed(1)} Q ${cx.toFixed(1)} ${cy.toFixed(1)} ${endX.toFixed(1)} ${endY.toFixed(1)}`;
}

function formatEdgeLabel(edge) {
  if (edge.reason) {
    return edge.reason;
  }
  if (edge.type === 'impersonation') {
    return 'Forged identity signature rejected';
  }
  if (edge.type === 'task') {
    return edge.flagged ? 'Task blocked (unverified)' : 'Verified task handoff';
  }
  if (edge.type === 'review') {
    if (edge.flagged_collusion || edge.flagged) {
      return 'No verified task receipt / velocity burst';
    }
    return `Accepted peer review (${edge.rating}/5)`;
  }
  return edge.label || 'Connection';
}

export default function TrustGraph({ graph }) {
  const [hovered, setHovered] = useState(null);
  const [customPositions, setCustomPositions] = useState({});
  const dragStateRef = useRef(null);
  const svgRef = useRef(null);

  const nodes = graph?.nodes || [];
  const edges = graph?.edges || [];
  const stats = graph?.stats || { total_nodes: 0, total_edges: 0, flagged_edges: 0, sybil_nodes: 0 };

  const positions = useMemo(() => {
    const map = {};
    const count = Math.max(nodes.length, 1);
    const rx = Math.min(220, 145 + count * 10);
    const ry = 122;

    nodes.forEach((node, idx) => {
      const nodeId = node.agent_id || node.id;
      const angle = (2 * Math.PI * idx) / count - Math.PI / 2;
      const saved = customPositions[nodeId];
      map[nodeId] = {
        ...node,
        id: nodeId,
        x: saved ? saved.x : CENTER_X + rx * Math.cos(angle),
        y: saved ? saved.y : CENTER_Y + ry * Math.sin(angle),
      };
    });
    return map;
  }, [nodes, customPositions]);

  const renderedEdges = useMemo(() => {
    const pairCounts = {};
    return edges
      .filter((e) => positions[e.source] && positions[e.target] && e.source !== e.target)
      .slice(0, 80)
      .map((edge) => {
        const key = `${edge.source}->${edge.target}`;
        const idx = pairCounts[key] || 0;
        pairCounts[key] = idx + 1;
        const isAlert = Boolean(edge.flagged_collusion || edge.flagged);
        const baseOffset = isAlert ? 26 : 14;
        const curveOffset = baseOffset + (idx % 4) * 14 * (idx % 2 === 0 ? 1 : -1);
        return {
          ...edge,
          isAlert,
          path: edgePath(positions[edge.source], positions[edge.target], curveOffset),
        };
      });
  }, [edges, positions]);

  const clientToSvgCoords = (clientX, clientY) => {
    const svg = svgRef.current;
    if (!svg) return { x: CENTER_X, y: CENTER_Y };
    const rect = svg.getBoundingClientRect();
    const x = ((clientX - rect.left) / (rect.width || 1)) * WIDTH;
    const y = ((clientY - rect.top) / (rect.height || 1)) * HEIGHT;
    return {
      x: Math.max(NODE_RADIUS + 8, Math.min(WIDTH - NODE_RADIUS - 8, x)),
      y: Math.max(NODE_RADIUS + 8, Math.min(HEIGHT - NODE_RADIUS - 34, y)),
    };
  };

  const handlePointerDown = (nodeId, e) => {
    e.currentTarget.setPointerCapture(e.pointerId);
    dragStateRef.current = { nodeId, pointerId: e.pointerId };
  };

  const handlePointerMove = (e) => {
    const active = dragStateRef.current;
    if (!active) return;
    const coords = clientToSvgCoords(e.clientX, e.clientY);
    setCustomPositions((prev) => ({
      ...prev,
      [active.nodeId]: coords,
    }));
  };

  const handlePointerUp = () => {
    dragStateRef.current = null;
  };

  const hasCustomLayout = Object.keys(customPositions).length > 0;
  const hasSybilAlert = stats.sybil_nodes > 0 || renderedEdges.some((e) => e.flagged_collusion);

  return (
    <div className="graph-section">
      <div className="graph-legend" aria-label="Graph legend">
        <span className="legend-item">
          <span className="legend-dot" style={{ background: '#34d399' }} />
          Active
        </span>
        <span className="legend-item">
          <span className="legend-dot" style={{ background: '#fbbf24' }} />
          Probation
        </span>
        <span className="legend-item">
          <span className="legend-dot" style={{ background: '#94a3b8' }} />
          Paused
        </span>
        <span className="legend-item">
          <span className="legend-dot" style={{ background: '#f87171' }} />
          Banned / Collusion Ring
        </span>
        <span className="legend-item">
          <span className="legend-line" />
          Verified Task / Review
        </span>
        <span className="legend-item">
          <span className="legend-line legend-line-dashed" />
          Collusion / Blocked
        </span>
        {hasCustomLayout && (
          <button
            type="button"
            className="btn-xs"
            onClick={() => setCustomPositions({})}
          >
            Reset Layout
          </button>
        )}
      </div>

      {hasSybilAlert && (
        <div className="radar-alert" role="status">
          <strong>Collusion Radar Active:</strong> Suspicious ring accounts and blocked links are pulsing in red. Drag nodes to inspect connections.
        </div>
      )}

      <div className="graph-wrap">
        <svg
          ref={svgRef}
          className="graph-svg"
          viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
          role="img"
          aria-label={`Agent trust graph and collusion radar with ${stats.total_nodes} agents, ${stats.total_edges} links, and ${stats.flagged_edges} flagged links`}
          onPointerMove={handlePointerMove}
          onPointerUp={handlePointerUp}
          onPointerLeave={handlePointerUp}
        >
          <defs>
            <marker id="arrow-ok" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
              <path d="M 0 0 L 10 5 L 0 10 z" fill="#60a5fa" />
            </marker>
            <marker id="arrow-task" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
              <path d="M 0 0 L 10 5 L 0 10 z" fill="#34d399" />
            </marker>
            <marker id="arrow-flag" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
              <path d="M 0 0 L 10 5 L 0 10 z" fill="#f87171" />
            </marker>
          </defs>

          {/* Edges */}
          {renderedEdges.map((edge) => {
            const isHovered = hovered?.kind === 'edge' && hovered?.data?.id === edge.id;
            const strokeColor = edge.isAlert
              ? '#f87171'
              : edge.type === 'task'
              ? '#34d399'
              : '#60a5fa';
            const markerId = edge.isAlert
              ? 'url(#arrow-flag)'
              : edge.type === 'task'
              ? 'url(#arrow-task)'
              : 'url(#arrow-ok)';

            return (
              <path
                key={edge.id}
                d={edge.path}
                className={edge.flagged_collusion ? 'edge-collusion-pulse' : undefined}
                fill="none"
                stroke={strokeColor}
                strokeWidth={edge.isAlert ? (isHovered ? 4.4 : 3.2) : isHovered ? 3 : 2}
                strokeDasharray={edge.isAlert ? '7 5' : undefined}
                strokeOpacity={isHovered ? 1 : edge.isAlert ? 0.95 : 0.72}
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
            const nodeId = node.agent_id || node.id;
            const pos = positions[nodeId];
            const palette = getNodeColor(node);
            const isHovered = hovered?.kind === 'node' && hovered?.data?.id === nodeId;

            return (
              <g
                key={nodeId}
                transform={`translate(${pos.x}, ${pos.y})`}
                style={{ cursor: 'grab', touchAction: 'none' }}
                onPointerDown={(e) => handlePointerDown(nodeId, e)}
                onMouseEnter={() => setHovered({ kind: 'node', data: { ...node, id: nodeId } })}
                onMouseLeave={() => setHovered(null)}
              >
                <title>
                  {node.name} ({nodeId}) — Trust {node.trust_score}, Status: {node.status}
                  {node.flagged_sybil ? ' — Flagged in fake-review ring' : ''}
                </title>
                {node.flagged_sybil && (
                  <circle
                    r={NODE_RADIUS + 7}
                    className="node-sybil-ring"
                    fill="none"
                    stroke="#ef4444"
                    strokeWidth="2.5"
                  />
                )}
                <circle
                  r={isHovered ? NODE_RADIUS + 3 : NODE_RADIUS}
                  fill={palette.fill}
                  stroke={palette.stroke}
                  strokeWidth={isHovered ? 3.5 : 2.5}
                />
                <text textAnchor="middle" dy="-2" fill={palette.text} fontSize="12" fontWeight="700">
                  {node.trust_score}
                </text>
                <text textAnchor="middle" dy="11" fill="#cbd5e1" fontSize="8.5" fontWeight="600">
                  {node.status === 'ACTIVE' ? 'OK' : node.status}
                </text>
                <text textAnchor="middle" y={NODE_RADIUS + 14} fill="#f1f5f9" fontSize="11" fontWeight="700">
                  {node.name}
                </text>
                <text textAnchor="middle" y={NODE_RADIUS + 26} fill="#94a3b8" fontSize="8.5">
                  {nodeId}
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
              <span className={`badge ${hovered.data.isAlert ? 'badge-critical' : 'badge-info'}`}>
                {hovered.data.flagged_collusion
                  ? 'COLLUSION'
                  : hovered.data.isAlert
                  ? 'BLOCKED'
                  : hovered.data.type.toUpperCase()}
              </span>
            </>
          ) : hovered?.kind === 'node' ? (
            <>
              <span>
                <strong>{hovered.data.name}</strong> ({hovered.data.id}) · Trust{' '}
                <strong>{hovered.data.trust_score}/100</strong>
                {hovered.data.flagged_sybil ? ' · Flagged in suspicious review ring' : ''}
              </span>
              <span
                className={`badge ${
                  hovered.data.flagged_sybil || hovered.data.status === 'BANNED'
                    ? 'badge-critical'
                    : hovered.data.status === 'PROBATION'
                    ? 'badge-warning'
                    : hovered.data.status === 'PAUSED'
                    ? 'badge-paused'
                    : 'badge-info'
                }`}
              >
                {hovered.data.status}
              </span>
            </>
          ) : (
            <span style={{ color: 'var(--text-muted)' }}>
              Drag any agent node to rearrange, or hover over nodes and arrows to inspect collusion warnings.
            </span>
          )}
        </div>
      </div>
    </div>
  );
}
