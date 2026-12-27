import { useCallback, useEffect, useState } from 'react';
import { api } from './api.js';
import TrustGraph from './components/TrustGraph.jsx';

function formatTimestamp(ts) {
  if (!ts) return '—';
  const date = new Date(ts);
  if (Number.isNaN(date.getTime())) return ts;
  return date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
}

function getTrustBarColor(agent) {
  if (agent.status === 'BANNED' || agent.trust_score < 35) return '#ef4444';
  if (agent.status === 'PAUSED' || agent.trust_score < 60) return '#f59e0b';
  return '#10b981';
}

export default function App() {
  const [agents, setAgents] = useState([]);
  const [logs, setLogs] = useState([]);
  const [graph, setGraph] = useState({ nodes: [], edges: [], stats: { total_nodes: 0, total_edges: 0, flagged_edges: 0 } });
  const [emergencyStop, setEmergencyStop] = useState({ active: false, reason: null, updated_at: null });
  const [busyAction, setBusyAction] = useState(null);
  const [feedback, setFeedback] = useState(null);

  const refreshAll = useCallback(async () => {
    try {
      const [agentsData, statusData, logsData, graphData] = await Promise.all([
        api.getAgents(),
        api.getSystemStatus(),
        api.getAuditLogs(60),
        api.getTrustGraph(),
      ]);
      setAgents(agentsData);
      setEmergencyStop(statusData.emergency_stop || { active: false });
      setLogs(logsData);
      setGraph(graphData);
    } catch (err) {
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

  const handleRunTask = () =>
    runAction(
      'run_task',
      () => api.runTask('stu_1'),
      (res) => ({
        tone: res.status === 'COMPLETED' ? 'success' : 'danger',
        text:
          res.status === 'COMPLETED'
            ? `Task completed — ${res.roadmap?.length || 0} courses planned and verified.`
            : 'Task stopped before completion. Check the Activity Log for details.',
      }),
      'Could not start task. Please check that the network is active.'
    );

  const handleAttack = (type, label) =>
    runAction(
      `attack_${type}`,
      () => api.simulateAttack(type),
      (res) => {
        const targetName = res.attacker_id || res.target_agent_id;
        const score = res.trust_after ?? res.target_trust_after;
        const statusNote = res.new_status === 'BANNED' ? ' and banned' : '';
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
      () => ({
        tone: 'success',
        text: 'Demo reset — all agents restored to starting scores and activity cleared.',
      }),
      'Could not reset the demo right now. Please try again.'
    );

  const handleEmergencyStop = () => {
    const nextActive = !emergencyStop.active;
    return runAction(
      'estop',
      () =>
        api.setEmergencyStop(
          nextActive,
          nextActive ? 'Engaged from Control Room dashboard.' : 'Cleared from Control Room dashboard.'
        ),
      (res) => ({
        tone: res.emergency_stop.active ? 'danger' : 'success',
        text: res.emergency_stop.active
          ? 'GLOBAL EMERGENCY STOP ENGAGED: All running tasks and agent actions are currently paused. Resume the network to continue.'
          : 'Network resumed — agents are ready for new tasks.',
      }),
      'Could not update the Emergency Stop state. Please try again.'
    );
  };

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

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="topbar-brand">
          <h1>Agent Trust Net — Control Room</h1>
          <p className="topbar-subtitle">
            Trusted Discovery · Verified Handoffs · Anti-Cheat Protection · Kill Switch
          </p>
        </div>

        <div className="control-group" role="toolbar" aria-label="Control Room actions">
          <button
            type="button"
            className="btn btn-primary"
            disabled={isBusy}
            onClick={handleRunTask}
          >
            {busyAction === 'run_task' ? 'Running…' : 'Run Task'}
          </button>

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

          <button
            type="button"
            className="btn btn-reset"
            disabled={isBusy}
            onClick={handleReset}
          >
            Reset Demo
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
      </header>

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
                      : agent.status === 'PAUSED'
                      ? 'badge-paused'
                      : 'badge-banned';
                  const barColor = getTrustBarColor(agent);

                  return (
                    <article
                      key={agent.agent_id}
                      className={`agent-card status-${agent.status.toLowerCase()}`}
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

                      <div className="cap-list">
                        {(agent.capabilities || []).map((cap) => (
                          <span key={cap} className="cap-pill">
                            {cap}
                          </span>
                        ))}
                      </div>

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
                    </article>
                  );
                })}
              </div>
            )}
          </section>

          {/* Trust Graph */}
          <TrustGraph graph={graph} />
        </div>

        {/* Live Chronological Audit Trail */}
        <section className="panel" aria-labelledby="audit-heading">
          <div className="panel-header">
            <h2 id="audit-heading">Live Audit Trail</h2>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              <span className="panel-meta">Auto-updates every 3s · {logs.length} events</span>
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

          {logs.length === 0 ? (
            <p className="empty-state">
              No activity yet. Click <strong>Run Task</strong> or try an attack simulation to watch live events.
            </p>
          ) : (
            <div className="audit-list" role="log" aria-label="Chronological audit trail">
              {logs.map((entry) => {
                const sevLower = (entry.severity || 'INFO').toLowerCase();
                const delta = Number(entry.trust_delta || 0);
                const deltaText = delta > 0 ? `+${delta}` : `${delta}`;
                const deltaClass = delta > 0 ? 'delta-pos' : delta < 0 ? 'delta-neg' : 'delta-zero';

                return (
                  <article key={entry.log_id} className={`audit-item sev-${sevLower}`}>
                    <div className="audit-top">
                      <div className="audit-tags">
                        <span className={`badge badge-${sevLower}`}>{entry.severity}</span>
                        <span className="audit-action">{entry.action}</span>
                        {entry.agent_id && <span className="audit-agent">{entry.agent_id}</span>}
                      </div>
                      <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                        <span className={`audit-delta ${deltaClass}`}>{deltaText}</span>
                        <span className="audit-time">{formatTimestamp(entry.created_at)}</span>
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
