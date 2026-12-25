// Read-only fixtures. No customer contact data, payment URLs or provider calls.
const created = '2026-09-05T10:00:00Z';
export const samples = [
  ['demo-799', 79900, 'QUEUE_FOR_REVIEW', 'QUEUED_FOR_REVIEW', 'unknown', 0.58,
    'Ambiguous bank response. Verify the invoice before deciding.'],
  ['demo-499', 49900, 'AUTO', 'RECOVERED', 'temporary_failure', 0.97,
    'A matching payment settled the outstanding invoice.'],
  ['demo-299', 29900, 'BLOCKED', 'CLOSED', 'mandate_inactive', 0.99,
    'Inactive mandate. Further outreach is blocked.'],
].map(([id, amount, decision, status, bucket, confidence, reason], index) => ({
  case_id: id, amount, status, customer_id: 'sample-' + id, merchant_id: 'sample-shop',
  event_id: 'event-' + id, created_at: created, updated_at: created,
  recovery_probability: [0.58, 0.9, 0][index],
  priority_score: [463, 449, 0][index], attempt_count: 1,
  diagnosis: { bucket, confidence, method: 'sample', explanation: reason },
  policy: { decision, reasons: [reason], policy_version: 'v1' },
}));

export const sampleApi = {
  async getDashboard() {
    return {
      total_cases: samples.length, revenue_at_risk: samples[0].amount,
      revenue_recovered: samples[1].amount, recovery_rate: 0.5,
      cases: { auto: 1, review: 1, blocked: 1 },
      root_causes: { unknown: 1, temporary_failure: 1, mandate_inactive: 1 },
    };
  },
  async getCases({ decision } = {}) {
    const cases = samples.filter(c => !decision || decision === c.policy.decision);
    return { cases, count: cases.length };
  },
  async getCase(id) {
    const c = samples.find(item => item.case_id === id);
    if (!c) throw new Error('Sample case not found.');
    return { case: c, event: {
      event_id: c.event_id, reason: c.diagnosis.bucket, occurred_at: created,
      gateway_message: c.diagnosis.explanation, attempt_count: c.attempt_count,
    } };
  },
  async getCaseAudit(id) {
    const { case: c } = await sampleApi.getCase(id);
    return { events: [
      { action: 'SAMPLE_FAILURE', stage: 'ingestion', actor: 'demo', timestamp: created },
      { action: c.policy.decision, stage: 'policy', actor: 'demo', timestamp: created,
        details: { reason: c.policy.reasons[0] } },
      { action: c.status, stage: 'outcome', actor: 'demo', timestamp: created },
    ] };
  },
  async getCaseMessage() { return null; },
  async getMetrics() { throw new Error('Evaluation runs are available in the local sandbox.'); },
};
