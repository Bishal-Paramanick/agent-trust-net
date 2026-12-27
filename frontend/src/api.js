const API_BASE = import.meta.env.VITE_API_URL || 'http://127.0.0.1:8000';

async function request(path, options = {}) {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: {
      'Content-Type': 'application/json',
      ...(options.headers || {}),
    },
    ...options,
  });

  const text = await res.text();
  let data = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = { detail: text };
  }

  if (!res.ok) {
    const err = new Error(data?.detail || `HTTP ${res.status}`);
    err.status = res.status;
    err.data = data;
    throw err;
  }
  return data;
}

export const api = {
  getAgents: () => request('/agents'),
  getSystemStatus: () => request('/system/status'),
  getAuditLogs: (limit = 60) => request(`/audit-logs?limit=${limit}`),
  getTrustGraph: () => request('/graph/trust'),
  getTrustHistory: () => request('/agents/trust-history'),
  getLatestAttackReports: (limit = 20) => request(`/reports/latest-attacks?limit=${limit}`),
  runTask: (studentId = 'stu_1') =>
    request('/tasks/run', {
      method: 'POST',
      body: JSON.stringify({ student_id: studentId }),
    }),
  simulateAttack: (attackType) =>
    request(`/simulate/attack/${encodeURIComponent(attackType)}`, {
      method: 'POST',
    }),
  resetDemo: () =>
    request('/simulate/reset', {
      method: 'POST',
    }),
  approveAgent: (agentId) =>
    request(`/agents/${encodeURIComponent(agentId)}/approve`, {
      method: 'POST',
    }),
  setAgentStatus: (agentId, status, reason = '') =>
    request(`/agents/${encodeURIComponent(agentId)}/status`, {
      method: 'POST',
      body: JSON.stringify({ status, reason }),
    }),
  setEmergencyStop: (active, reason = '') =>
    request('/system/emergency-stop', {
      method: 'POST',
      body: JSON.stringify({ active, reason }),
    }),
};
