// Browser-only fixtures. A receipt and a settled invoice are separate facts.
export function start() {
  return {phase: 'pending', paidBy: null, optedOut: false, messages: 0,
    history: ['Renewal failed. One ₹799 invoice is open.']};
}

export const steps = {
  pending: ['Bank retry pending', 'Wait for the bank before contacting the customer. Two outcomes are possible.', 'halt', 'Bank retries exhausted'],
  review: ['Review the invoice', 'The retry window closed. One unpaid invoice remains. The customer opted in and no other collection is active.', 'approve', 'Approve mock reminder'],
  accepted: ['Reminder accepted', 'The messaging service accepted the reminder. Delivery is still unconfirmed.', 'deliver', 'Simulate delivery'],
  delivered: ['Reminder delivered', 'The customer can pay the invoice or stop future reminders.', 'receipt', 'Simulate ₹799 payment'],
  receipt: ['Confirm settlement', 'A payment receipt arrived. Check the invoice ID, currency and amount before counting any recovery.', 'match', 'Confirm invoice match'],
  mismatch: ['Manual review required', 'The receipt was for ₹499. No recovery is credited and further reminders are paused.'],
  failed: ['Delivery failed', 'The reminder never reached the customer. Hold for review without sending a second message.'],
  stopped: ['Customer opted out', 'STOP immediately blocks further outreach. The invoice remains unpaid.'],
  declined: ['Reminder declined', 'The operator withheld outreach. No message was created.'],
  paid: ['Invoice settled', 'The balance is zero. Replaying the callback cannot increase the amount.'],
};

const transitions = {
  pending: {halt: ['review', 'Retries exhausted. Invoice held for review.'],
    bank: ['paid', 'Bank retry succeeded before outreach.', {paidBy: 'bank'}]},
  review: {approve: ['accepted', 'Operator approved one reminder. Service accepted it.', {messages: 1}],
    decline: ['declined', 'Operator declined outreach.']},
  accepted: {deliver: ['delivered', 'Delivery confirmed.'], fail: ['failed', 'Delivery failed.']},
  delivered: {receipt: ['receipt', 'Receipt received. Awaiting invoice confirmation.']},
  receipt: {match: ['paid', 'Invoice matched and settled in full.', {paidBy: 'reminder'}],
    mismatch: ['mismatch', 'Amount mismatch. No credit recorded.']},
};

export function move(state, event) {
  if (event === 'reset') return start();
  const next = event === 'stop' && ['review', 'accepted', 'delivered'].includes(state.phase)
    ? ['stopped', 'STOP received. Consent withdrawn.', {optedOut: true}]
    : transitions[state.phase]?.[event];
  if (!next) return state;
  const [phase, message, changes] = next;
  return {...state, ...changes, phase, history: [...state.history, message]};
}
