const currency = new Intl.NumberFormat('en-IN', {style: 'currency', currency: 'INR'});
const money = paise => currency.format(paise / 100);

export function Recommendation({item}) {
  if (item.source === 'synthetic') {
    return <aside className="case-tip"><strong>Simulation</strong> Check the activity history for duplicate events. This case is excluded from Razorpay balances.</aside>;
  }
  if (item.source !== 'razorpay_test') return null;
  const actions = {
    REVIEW: ['Review invoice', 'Check the latest invoice and mandate in Razorpay Test Mode. Record your findings before considering any outreach.'],
    RETRY_PENDING: ['Wait for Razorpay', 'A retry may still be pending. Check the subscription in Razorpay before taking action to avoid a duplicate payment.'],
    PROVIDER_PAID: ['Payment recorded', 'No follow-up needed. This settlement alone does not establish that RevGuard recovered the payment.'],
  };
  const action = actions[item.status];
  return action && <aside className="case-tip"><strong>{action[0]}</strong> {action[1]}</aside>;
}

export default function RecoveryReport({data, demo=false}) {
  const {review, pending} = data;
  const total = review.paise + pending.paise;
  const groups = [['Needs review', review], ['Awaiting retry', pending]];
  return <section className="merchant-report" aria-label="Recovery overview">
    <h3>{demo ? 'Sample invoices' : 'Razorpay test invoices'}</h3>
    <p>{data.cases} cases · {data.synthetic} synthetic · {data.unmatched} flagged events</p>
    <small>Outstanding in saved cases</small>
    <div className="open-value">{money(total)}</div>
    {groups.map(([name, group]) => <div className="balance" key={name}>
      <span>{name} · {group.quantity}</span><b>{money(group.paise)}</b>
      <div aria-hidden="true"><div style={{width: (total ? group.paise / total * 100 : 0) + '%'}} /></div>
    </div>)}
    <p>{review.quantity ? 'Start with the review queue. Confirm the latest invoice status in Razorpay.'
      : pending.quantity ? 'Monitor pending retries before taking action.' : 'No outstanding test invoices recorded.'}</p>
    <dl>
      <div><dt>Provider settlements</dt><dd>{money(data.providerPaise)}</dd></div>
      <div><dt>After reminders</dt><dd>{money(data.reminderPaise)}</dd></div>
    </dl>
    <small>{demo ? 'Illustrative figures.' : 'All pages · Saved data only.'} Open balances exclude simulations. Settlements show recorded payments and do not prove recovery by RevGuard.</small>
  </section>;
}
