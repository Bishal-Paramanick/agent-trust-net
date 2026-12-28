/**
 * Format an ISO timestamp (including naive UTC strings from PostgreSQL)
 * in the user's local browser timezone (e.g. "09:44:20 AM").
 */
export function formatLocalTime(value) {
  if (!value) return '—';

  let normalized = value;
  if (typeof value === 'string') {
    const trimmed = value.trim().replace(' ', 'T');
    const hasTimezone = /(?:Z|[+-]\d{2}(?::?\d{2})?)$/i.test(trimmed);
    normalized = hasTimezone ? trimmed : `${trimmed}Z`;
  }

  const date = new Date(normalized);
  if (Number.isNaN(date.getTime())) {
    return String(value);
  }

  return date.toLocaleTimeString([], {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: true,
  });
}
