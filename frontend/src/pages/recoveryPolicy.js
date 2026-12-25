export const money = value => new Intl.NumberFormat('en-IN', {style:'currency',currency:'INR'}).format(value/100);

export function decide(item, scenario = {}) {
  const hold = reason => ({reason, draft:null});
  if (item.source !== 'razorpay_test') return hold('Simulation only. Inspect the event history.');
  if (item.status === 'PROVIDER_PAID') return hold('Payment recorded. No reminder needed.');
  if (item.status === 'RETRY_PENDING') return hold('Wait for Razorpay. Check the retry outcome before following up.');
  if (item.status !== 'REVIEW' || !Number.isSafeInteger(item.amountPaise) || item.amountPaise <= 0)
    return hold('Verify the invoice status and amount first.');
  const {channel, consent, confirmed, recent} = scenario;
  if (consent === 'stopped') return hold('Opted out. Suppress reminders.');
  if (!confirmed) return hold('Confirm the invoice is still unpaid and retries have ended.');
  if (recent !== 'no') return hold('Check for a reminder in the past 24 hours. Avoid repeat contact.');
  if (!['Email','SMS'].includes(channel) || consent !== 'granted') return hold('Channel consent is required.');
  const amount = money(item.amountPaise);
  return {reason:'Eligible for a draft in this scenario.', draft: channel === 'Email'
    ? 'Subject: Your subscription renewal\n\nHello, your renewal of '+amount+' is outstanding. Please check your billing settings in your account. If you already paid, please ignore this reminder. You can disable reminders in notification settings.'
    : 'Your '+amount+' renewal is outstanding. Check billing in your account. Ignore if already paid. Reply STOP to opt out.'};
}
