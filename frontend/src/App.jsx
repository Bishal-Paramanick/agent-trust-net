import { useCallback, useEffect, useState } from 'react';
import { api } from './api.js';
import TrustGraph from './components/TrustGraph.jsx';
import TrustHistoryChart from './components/TrustHistoryChart.jsx';
import { formatLocalTime } from './utils/time.js';

const DEMO_VIDEO_URL = "https://drive.google.com/file/d/1Boit1OqBsDj0-BAkASmmZaER3vtM1R9h/view?usp=sharing";

function getTrustBarColor(agent) {
  if (agent.status === 'BANNED' || agent.trust_score < 20) return '#ef4444';
  if (agent.status === 'PROBATION' || agent.status === 'PAUSED' || agent.trust_score < 60) return '#f59e0b';
  return '#10b981';
}

function extractStatusBadge(reason) {
  if (!reason) return null;
  if (reason.includes('AUTO-QUARANTINED') || reason.includes('(PROBATION)')) {
    return { label: 'PROBATION', cls: 'badge-probation' };
  }
  if (reason.includes('(BANNED)') || reason.includes('AUTO_BANNED')) {
    return { label: 'BANNED', cls: 'badge-banned' };
  }
  return null;
}

export default function App() {
  const [agents, setAgents] = useState([]);
  const [logs, setLogs] = useState([]);
  const [graph, setGraph] = useState({ nodes: [], edges: [], stats: { total_nodes: 0, total_edges: 0, flagged_edges: 0, sybil_nodes: 0 } });
  const [history, setHistory] = useState({ probation_threshold: 30, series: [], events: [] });
  const [activeVisualTab, setActiveVisualTab] = useState('graph');
  const [auditFilter, setAuditFilter] = useState('ALL');
  const [emergencyStop, setEmergencyStop] = useState({ active: false, reason: null, updated_at: null });
  const [isTaskRunning, setIsTaskRunning] = useState(false);
  const [resetConfirmed, setResetConfirmed] = useState(false);
  const [attackReports, setAttackReports] = useState([]);
  const [copyStatus, setCopyStatus] = useState('');
  const [busyAction, setBusyAction] = useState(null);
  const [feedback, setFeedback] = useState(null);

  const refreshAll = useCallback(async () => {
    try {
      const [agentsData, statusData, logsData, graphData, historyData] = await Promise.all([
        api.getAgents(),
        api.getSystemStatus(),
        api.getAuditLogs(60),
        api.getTrustGraph(),
        api.getTrustHistory(),
      ]);
      setAgents(agentsData);
      setEmergencyStop(statusData.emergency_stop || { active: false });
      setLogs(logsData);
      setGraph(graphData);
      setHistory(historyData);
    } catch {
      setFeedback({
        tone: 'danger',
        text: 'Unable to reach the live control network. Please make sure the service is running.',
      });
    }
  }, []);

  useEffect(() => {
    refreshAll();
    const timer = setInterval(refreshAll, 3000);
    return () => clearInterval(timer);
  }, [refreshAll]);

  const runAction = async (key, fn, formatSuccess, fallbackError) => {
    setBusyAction(key);
    try {
      const res = await fn();
      if (formatSuccess) {
        setFeedback(formatSuccess(res));
      }
      await refreshAll();
    } catch (err) {
      let friendly = fallbackError || 'Could not complete that action. Please try again.';
      if (err.status === 423) {
        friendly = 'Running task paused by Emergency Stop. Resume the network to continue.';
      } else if (err.status === 404) {
        friendly = 'That item is no longer available. Please refresh and try again.';
      }
      setFeedback({
        tone: 'danger',
        text: friendly,
      });
      await refreshAll();
    } finally {
      setBusyAction(null);
    }
  };

  const handleRunTask = () => {
    setIsTaskRunning(true);
    return runAction(
      'run_task',
      () => api.runTask('stu_1'),
      (res) => ({
        tone: res.status === 'COMPLETED' ? 'success' : 'danger',
        text:
          res.status === 'COMPLETED'
            ? `Task completed — ${res.roadmap?.length || 0} courses planned and verified. Network stays live.`
            : 'Task stopped before completion. Check the Activity Log for details.',
      }),
      'Could not start task. Please check that the network is active.'
    ).then(() => {
      if (emergencyStop.active) {
        setIsTaskRunning(false);
      }
    });
  };

  const handleAttack = (type, label) =>
    runAction(
      `attack_${type}`,
      () => api.simulateAttack(type),
      (res) => {
        if (res.report) {
          setAttackReports((prev) => [res.report, ...prev]);
        }
        const targetName = res.attacker_id || res.target_agent_id;
        const score = res.trust_after ?? res.target_trust_after;
        const statusNote =
          res.new_status === 'BANNED'
            ? ' and banned'
            : res.new_status === 'PROBATION'
            ? ' and moved to probation'
            : '';
        return {
          tone: res.blocked ? 'info' : 'danger',
          text: res.blocked
            ? `Blocked suspicious activity (${label}). ${targetName} trust score is now ${score}${statusNote}.`
            : `${label} simulation finished.`,
        };
      },
      `Could not run the ${label.toLowerCase()} simulation. Please try again.`
    );

  const handleReset = () =>
    runAction(
      'reset',
      () => api.resetDemo(),
      () => {
        setIsTaskRunning(false);
        setAttackReports([]);
        setResetConfirmed(true);
        setTimeout(() => setResetConfirmed(false), 2200);
        return {
          tone: 'success',
          text: 'Demo reset ✓ — all agents, graph, trust history, and activity restored to baseline.',
        };
      },
      'Could not reset the demo right now. Please try again.'
    );

  const handleEmergencyStop = () => {
    const nextActive = !emergencyStop.active;
    if (nextActive) {
      setIsTaskRunning(false);
    }
    return runAction(
      'estop',
      () =>
        api.setEmergencyStop(
          nextActive,
          nextActive ? 'Engaged from Control Room dashboard.' : 'Cleared from Control Room dashboard.'
        ),
      (res) => {
        if (res.emergency_stop.active) {
          setIsTaskRunning(false);
        }
        return {
          tone: res.emergency_stop.active ? 'danger' : 'success',
          text: res.emergency_stop.active
            ? 'GLOBAL EMERGENCY STOP ENGAGED: All running tasks and agent actions are currently paused. Resume the network to continue.'
            : 'Network resumed — agents are ready for new tasks.',
        };
      },
      'Could not update the Emergency Stop state. Please try again.'
    );
  };

  const resolveReportPayload = async () => {
    let entries = attackReports;
    if (entries.length === 0) {
      try {
        const fetched = await api.getLatestAttackReports(20);
        entries = fetched?.reports || [];
      } catch {
        entries = [];
      }
    }
    return {
      generated_at: new Date().toISOString(),
      total_attacks: entries.length,
      attacks: entries,
    };
  };

  const handleCopyReport = async () => {
    const payload = await resolveReportPayload();
    const formatted = JSON.stringify(payload, null, 2);
    try {
      await navigator.clipboard.writeText(formatted);
      setCopyStatus('Copied!');
      setTimeout(() => setCopyStatus(''), 2000);
    } catch {
      setFeedback({
        tone: 'danger',
        text: 'Clipboard copy was blocked by the browser. Use Download Report instead.',
      });
    }
  };

  const handleDownloadReport = async () => {
    const payload = await resolveReportPayload();
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = 'agent-trust-net-attack-report.json';
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
    setFeedback({
      tone: 'success',
      text: `Downloaded attack report (${payload.total_attacks} event${payload.total_attacks === 1 ? '' : 's'}).`,
    });
  };

  const handleApproveAgent = (agentId) =>
    runAction(
      `approve_${agentId}`,
      () => api.approveAgent(agentId),
      (agent) => ({
        tone: 'success',
        text: `${agent.name} approved and restored to Active — ready for tasks and reviews.`,
      }),
      'Could not approve agent. Please try again.'
    );

  const handleAgentStatus = (agentId, status) =>
    runAction(
      `status_${agentId}_${status}`,
      () => api.setAgentStatus(agentId, status, `Updated to ${status} from Control Room.`),
      (agent) => {
        const message =
          status === 'PAUSED'
            ? `${agent.name} paused — it will be skipped for new tasks.`
            : status === 'BANNED'
            ? `${agent.name} banned — it is blocked from the network.`
            : `${agent.name} resumed — it is available for new tasks.`;
        return {
          tone: status === 'BANNED' ? 'danger' : status === 'PAUSED' ? 'info' : 'success',
          text: message,
        };
      },
      'Could not update agent status. Please try again.'
    );

  const isBusy = busyAction !== null;

  // Compact KPI metrics derived purely from live dashboard state.
  const activeAgentsCount = agents.filter((a) => a.status === 'ACTIVE').length;
  const bannedCount = agents.filter((a) => a.status === 'BANNED').length;
  const attackActions = new Set([
    'IMPERSONATION_ATTEMPT',
    'FAKE_REVIEWS_SUMMARY',
    'FAKE_REVIEW_BLOCKED',
    'SYBIL_CLUSTER_FLAGGED',
    'FAILED_AUDIT',
    'PROBATION_REVIEW_BLOCKED',
  ]);
  const blockedFromLogs = logs.filter((l) => attackActions.has(l.action)).length;
  const attacksBlockedCount = Math.max(blockedFromLogs, attackReports.length);
  const trustedAgents = agents.filter((a) => !a.is_attacker && a.status !== 'BANNED');
  const avgTrustedScore =
    trustedAgents.length > 0
      ? Math.round(
          trustedAgents.reduce((sum, a) => sum + Number(a.trust_score || 0), 0) /
            trustedAgents.length
        )
      : 0;

  const filteredLogs =
    auditFilter === 'ALL'
      ? logs
      : logs.filter((entry) => (entry.severity || 'INFO').toUpperCase() === auditFilter);

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="topbar-row">
          <div className="topbar-brand">
            <div className="topbar-title-row">
              <h1>Agent Trust Net — Control Room</h1>
              {isTaskRunning && !emergencyStop.active ? (
                <span className="live-pill" role="status">
                  <span className="live-dot" aria-hidden="true" />
                  Live Network
                </span>
              ) : (
                <span className="live-pill offline-pill" role="status">
                  <span className="live-dot offline-dot" aria-hidden="true" />
                  Offline Network
                </span>
              )}
              <a
                href={DEMO_VIDEO_URL}
                target="_blank"
                rel="noopener noreferrer"
                className="btn-demo-video"
              >
                <span aria-hidden="true">▶</span> Demo Video
              </a>
            </div>
            <p className="topbar-subtitle">
              Trusted Discovery · Verified Handoffs · Anti-Cheat Protection · Kill Switch
            </p>
          </div>

          <div className="control-group" role="toolbar" aria-label="Control Room actions">
          <button
            type="button"
            className={`btn ${isTaskRunning && !emergencyStop.active ? 'btn-running' : 'btn-primary'}`}
            disabled={isBusy}
            onClick={handleRunTask}
          >
            {busyAction === 'run_task' ? (
              'Starting…'
            ) : isTaskRunning && !emergencyStop.active ? (
              <>
                <span className="live-dot" aria-hidden="true" />
                Live
              </>
            ) : (
              'Run Task'
            )}
          </button>

          <div className="attack-group" role="group" aria-label="Simulate Attack">
            <span className="attack-group-label">Simulate Attack:</span>
            <button
              type="button"
              className="btn btn-attack"
              disabled={isBusy}
              onClick={() => handleAttack('impersonation', 'Impersonation')}
            >
              Impersonation
            </button>
            <button
              type="button"
              className="btn btn-attack"
              disabled={isBusy}
              onClick={() => handleAttack('fake_reviews', 'Fake Reviews')}
            >
              Fake Reviews
            </button>
            <button
              type="button"
              className="btn btn-attack"
              disabled={isBusy}
              onClick={() => handleAttack('poisoned_output', 'Poisoned Output')}
            >
              Poisoned Output
            </button>
          </div>

          <button
            type="button"
            className={`btn btn-reset ${resetConfirmed ? 'btn-reset-done' : ''}`}
            disabled={isBusy}
            onClick={handleReset}
          >
            {busyAction === 'reset' ? 'Resetting…' : resetConfirmed ? 'Demo reset ✓' : 'Reset Demo'}
          </button>

          <button
            type="button"
            className={`btn btn-estop ${emergencyStop.active ? 'active' : ''}`}
            aria-pressed={emergencyStop.active}
            disabled={isBusy}
            onClick={handleEmergencyStop}
          >
            {emergencyStop.active ? 'Stop Active — Clear' : 'Global Emergency Stop'}
          </button>
          </div>
        </div>

        <div className="report-strip">
          <span className="panel-meta">
            Attack Report ({attackReports.length} this session)
          </span>
          <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap' }}>
            <button
              type="button"
              className="btn-xs"
              disabled={isBusy}
              onClick={handleCopyReport}
            >
              {copyStatus || 'Copy Report JSON'}
            </button>
            <button
              type="button"
              className="btn-xs"
              disabled={isBusy}
              onClick={handleDownloadReport}
            >
              Download Report
            </button>
          </div>
        </div>
      </header>

      <section className="kpi-strip" aria-label="Network summary metrics">
        <div className="kpi-card kpi-emerald">
          <span className="kpi-label">Active Agents</span>
          <strong className="kpi-value">{activeAgentsCount}</strong>
        </div>
        <div className="kpi-card kpi-red">
          <span className="kpi-label">Banned</span>
          <strong className="kpi-value">{bannedCount}</strong>
        </div>
        <div className="kpi-card kpi-amber">
          <span className="kpi-label">Attacks Blocked</span>
          <strong className="kpi-value">{attacksBlockedCount}</strong>
        </div>
        <div className="kpi-card kpi-blue">
          <span className="kpi-label">Avg Trusted Score</span>
          <strong className="kpi-value">{avgTrustedScore}</strong>
        </div>
      </section>

      {emergencyStop.active && (
        <div className="banner banner-danger" role="alert">
          <span>
            <strong>GLOBAL EMERGENCY STOP ENGAGED:</strong> All running tasks and agent actions are
            currently paused. Resume the network to continue.
          </span>
          <button
            type="button"
            className="btn-banner-action"
            disabled={isBusy}
            onClick={handleEmergencyStop}
          >
            Resume Network
          </button>
        </div>
      )}

      {feedback && (
        <div
          className={`banner banner-${feedback.tone}`}
          role={feedback.tone === 'danger' ? 'alert' : 'status'}
          aria-live={feedback.tone === 'danger' ? 'assertive' : 'polite'}
        >
          <span>{feedback.text}</span>
          <button
            type="button"
            className="btn-xs"
            aria-label="Dismiss notification"
            onClick={() => setFeedback(null)}
          >
            Dismiss
          </button>
        </div>
      )}

      <main className="dashboard-grid">
        <div style={{ display: 'flex', flexDirection: 'column', gap: '16px', minWidth: 0 }}>
          {/* Agent Cards Grid */}
          <section className="panel" aria-labelledby="agents-heading">
            <div className="panel-header">
              <h2 id="agents-heading">Agent Registry &amp; Kill Switch</h2>
              <span className="panel-meta">{agents.length} registered agents</span>
            </div>

            {agents.length === 0 ? (
              <p className="empty-state">No agents available right now. Please check that the network service is running.</p>
            ) : (
              <div className="agents-grid">
                {agents.map((agent) => {
                  const statusClass =
                    agent.status === 'ACTIVE'
                      ? 'badge-active'
                      : agent.status === 'PROBATION'
                      ? 'badge-probation'
                      : agent.status === 'PAUSED'
                      ? 'badge-paused'
                      : 'badge-banned';
                  const barColor = getTrustBarColor(agent);
                  const reviewsUsed = agent.reviews_used_today ?? 0;
                  const maxReviews = agent.max_reviews_per_day ?? 2;
                  const isAtRisk = agent.decay_status === 'At Risk';

                  return (
                    <article
                      key={agent.agent_id}
                      className={`agent-card status-${agent.status.toLowerCase()}${
                        agent.is_attacker ? ' is-attacker' : ''
                      }`}
                    >
                      <div className="agent-card-top">
                        <div>
                          <h3 className="agent-name">{agent.name}</h3>
                          <span className="agent-id">{agent.agent_id}</span>
                        </div>
                        <div className="badges">
                          <span className={`badge ${statusClass}`}>{agent.status}</span>
                          {agent.is_attacker && (
                            <span className="badge badge-attacker">ATTACKER</span>
                          )}
                        </div>
                      </div>

                      {agent.status === 'PROBATION' && (
                        <div className="probation-note" role="status">
                          Auto-quarantined: score &lt; 30 · Reviews blocked
                        </div>
                      )}

                      <div className="trust-row">
                        <div className="trust-label">
                          <span>Trust Score</span>
                          <strong>{agent.trust_score} / 100</strong>
                        </div>
                        <div
                          className="trust-track"
                          role="progressbar"
                          aria-label={`${agent.name} trust score`}
                          aria-valuenow={agent.trust_score}
                          aria-valuemin={0}
                          aria-valuemax={100}
                        >
                          <div
                            className="trust-fill"
                            style={{ width: `${agent.trust_score}%`, backgroundColor: barColor }}
                          />
                        </div>
                      </div>

                      <div className="metrics-strip">
                        <span
                          className={`metric-pill ${reviewsUsed >= maxReviews ? 'metric-warn' : ''}`}
                        >
                          Reviews today: {reviewsUsed}/{maxReviews}
                        </span>
                        <span
                          className={`metric-pill ${isAtRisk ? 'metric-risk' : 'metric-stable'}`}
                          title={agent.decay_note || ''}
                        >
                          {isAtRisk ? 'Decay: At Risk' : 'Decay: Stable'}
                        </span>
                      </div>

                      <div className="cap-list">
                        {(agent.capabilities || []).map((cap) => (
                          <span key={cap} className="cap-pill">
                            {cap}
                          </span>
                        ))}
                      </div>

                      {agent.status === 'PROBATION' ? (
                        <div className="agent-actions agent-actions-probation">
                          <button
                            type="button"
                            className="btn-xs btn-xs-approve"
                            aria-label={`Approve and restore ${agent.name}`}
                            disabled={isBusy}
                            onClick={() => handleApproveAgent(agent.agent_id)}
                          >
                            Approve / Restore
                          </button>
                          <button
                            type="button"
                            className="btn-xs btn-xs-ban"
                            aria-label={`Ban ${agent.name}`}
                            disabled={isBusy}
                            onClick={() => handleAgentStatus(agent.agent_id, 'BANNED')}
                          >
                            Ban
                          </button>
                        </div>
                      ) : (
                        <div className="agent-actions">
                          <button
                            type="button"
                            className="btn-xs btn-xs-pause"
                            aria-label={`Pause ${agent.name}`}
                            disabled={isBusy || agent.status === 'PAUSED'}
                            onClick={() => handleAgentStatus(agent.agent_id, 'PAUSED')}
                          >
                            Pause
                          </button>
                          <button
                            type="button"
                            className="btn-xs btn-xs-resume"
                            aria-label={`Resume ${agent.name}`}
                            disabled={isBusy || agent.status === 'ACTIVE'}
                            onClick={() => handleAgentStatus(agent.agent_id, 'ACTIVE')}
                          >
                            Resume
                          </button>
                          <button
                            type="button"
                            className="btn-xs btn-xs-ban"
                            aria-label={`Ban ${agent.name}`}
                            disabled={isBusy || agent.status === 'BANNED'}
                            onClick={() => handleAgentStatus(agent.agent_id, 'BANNED')}
                          >
                            Ban
                          </button>
                        </div>
                      )}
                    </article>
                  );
                })}
              </div>
            )}
          </section>

          {/* Tabbed Analytics Panel: Trust Graph & Collusion Radar / Trust Score History */}
          <section className="panel" aria-labelledby="visuals-heading">
            <div className="panel-header">
              <h2 id="visuals-heading">
                {activeVisualTab === 'graph'
                  ? 'Trust Graph & Collusion Radar'
                  : 'Trust Score History'}
              </h2>
              <div className="tab-group" role="tablist" aria-label="Network visualization views">
                <button
                  type="button"
                  role="tab"
                  aria-selected={activeVisualTab === 'graph'}
                  className={`tab-btn ${activeVisualTab === 'graph' ? 'active' : ''}`}
                  onClick={() => setActiveVisualTab('graph')}
                >
                  Collusion Radar
                  {graph.stats?.flagged_edges > 0 && (
                    <span className="tab-badge tab-badge-alert">{graph.stats.flagged_edges}</span>
                  )}
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={activeVisualTab === 'history'}
                  className={`tab-btn ${activeVisualTab === 'history' ? 'active' : ''}`}
                  onClick={() => setActiveVisualTab('history')}
                >
                  Trust History
                  {history.events?.length > 0 && (
                    <span className="tab-badge">{history.events.length}</span>
                  )}
                </button>
              </div>
            </div>

            {activeVisualTab === 'graph' ? (
              <TrustGraph graph={graph} />
            ) : (
              <TrustHistoryChart history={history} />
            )}
          </section>
        </div>

        {/* Live Chronological Audit Trail */}
        <section className="panel" aria-labelledby="audit-heading">
          <div className="panel-header">
            <h2 id="audit-heading">Live Audit Trail</h2>
            <div className="audit-controls">
              <div className="filter-pills" role="group" aria-label="Filter audit trail by severity">
                {[
                  { key: 'ALL', label: 'All' },
                  { key: 'CRITICAL', label: 'Critical' },
                  { key: 'WARNING', label: 'Warning' },
                  { key: 'INFO', label: 'Info' },
                ].map((opt) => (
                  <button
                    key={opt.key}
                    type="button"
                    aria-pressed={auditFilter === opt.key}
                    className={`filter-pill filter-pill-${opt.key.toLowerCase()} ${
                      auditFilter === opt.key ? 'active' : ''
                    }`}
                    onClick={() => setAuditFilter(opt.key)}
                  >
                    {opt.label}
                  </button>
                ))}
              </div>
              <button
                type="button"
                className="btn-xs"
                onClick={refreshAll}
                aria-label="Refresh audit trail"
              >
                Refresh
              </button>
            </div>
          </div>

          <span className="panel-meta" style={{ marginTop: '-6px' }}>
            Auto-updates every 3s · Showing {filteredLogs.length} of {logs.length} events
          </span>

          {filteredLogs.length === 0 ? (
            <p className="empty-state">
              {logs.length === 0 ? (
                <>
                  No activity yet. Click <strong>Run Task</strong> or try an attack simulation to watch live events.
                </>
              ) : (
                <>No {auditFilter.toLowerCase()} events match the current filter.</>
              )}
            </p>
          ) : (
            <div className="audit-list" role="log" aria-label="Chronological audit trail">
              {filteredLogs.map((entry) => {
                const sevLower = (entry.severity || 'INFO').toLowerCase();
                const delta = Number(entry.trust_delta || 0);
                const deltaText = delta > 0 ? `+${delta}` : `${delta}`;
                const deltaClass = delta > 0 ? 'delta-pos' : delta < 0 ? 'delta-neg' : 'delta-zero';
                const statusBadge = extractStatusBadge(entry.reason);

                return (
                  <article key={entry.log_id} className={`audit-item sev-${sevLower}`}>
                    <div className="audit-top">
                      <div className="audit-tags">
                        <span className={`badge badge-${sevLower}`}>{entry.severity}</span>
                        <span className="audit-action">{entry.action}</span>
                        {statusBadge && (
                          <span className={`badge ${statusBadge.cls}`}>{statusBadge.label}</span>
                        )}
                        {entry.agent_id && <span className="audit-agent">{entry.agent_id}</span>}
                      </div>
                      <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                        <span className={`audit-delta audit-delta-pill ${deltaClass}`}>{deltaText}</span>
                        <span className="audit-time">{formatLocalTime(entry.created_at)}</span>
                      </div>
                    </div>
                    <p className="audit-reason">{entry.reason}</p>
                  </article>
                );
              })}
            </div>
          )}
        </section>
      </main>
    </div>
  );
}
