import {useState} from 'react';
import {money,decide} from './recoveryPolicy';

export function Recommendation({item,canPreview}) {
  const [scenario,set] = useState({channel:'Email'});
  const result = decide(item,scenario);
  const update = patch => set({...scenario,...patch});
  return <section className="policy">
    <strong>Recommended action</strong>
    <p role="status">{result.reason}</p>
    {canPreview && item.source==='razorpay_test' && item.status==='REVIEW' &&
      <fieldset>
        <legend>Reminder preview</legend>
        <small>Local scenario only. No customer consent is recorded and no messages are sent. Closing details clears these choices.</small>
        <label className="confirm"><input type="checkbox" checked={!!scenario.confirmed} onChange={e=>update({confirmed:e.target.checked})}/> Still unpaid with no further retries</label>
        <div className="pickers">
          <label>Channel<select aria-label="Channel" value={scenario.channel} onChange={e=>update({channel:e.target.value,consent:'unknown'})}>
            <option>Email</option><option>SMS</option></select></label>
          <label>Channel consent<select value={scenario.consent || 'unknown'} onChange={e=>update({consent:e.target.value})}>
            <option value="unknown">Unknown</option><option value="granted">Granted</option><option value="stopped">Opted out</option></select></label>
          <label>Reminder in last 24h<select value={scenario.recent || 'unknown'} onChange={e=>update({recent:e.target.value})}>
            <option value="unknown">Unknown</option><option value="yes">Yes</option><option value="no">No</option></select></label>
        </div>
        {result.draft && <blockquote>{result.draft}</blockquote>}
      </fieldset>}
  </section>;
}

export default function RecoveryReport({data,demo=false}) {
  const [count,toggle] = useState(false);
  const {review,pending} = data;
  const total = review.paise+pending.paise;
  const n = review.quantity+pending.quantity;
  const field = count?'quantity':'paise';
  const denom = count?n:total;
  const share = denom ? review[field]/denom*100 : 0;
  return <section className="summary-panel" aria-label="Recovery overview">
    <div className="kpis">
      {[['Outstanding',money(total),n+' open invoices'],['Needs review',money(review.paise),review.quantity+' awaiting review'],
        ['Awaiting retry',money(pending.paise),pending.quantity+' pending'],
        ['Provider settlements',money(data.providerPaise),'After reminders · '+money(data.reminderPaise)]].map(([name,value,caption])=>
        <div key={name}><span>{name}</span><strong>{value}</strong><small>{caption}</small></div>)}
    </div>
    <section className="mix">
      <div className="work-row"><h3>Open invoices</h3>
        <div className="switcher">{['Value','Count'].map((label,i)=><button key={label} aria-pressed={count===!!i} onClick={()=>toggle(!!i)}>{label}</button>)}</div>
      </div>
      <div className={'split'+(denom?'':' empty')}><div style={{width:share+'%'}}/></div>
      <div className="work-row"><span>Needs review · {denom?Math.round(share)+'%':'—'}</span><span>Awaiting retry · {denom?100-Math.round(share)+'%':'—'}</span></div>
      <small>{demo? '4 fictional cases' : data.cases+' cases · '+data.synthetic+' synthetic'} · {data.unmatched} flagged events · {demo?'Sample balances':'All saved pages, simulations excluded from balances'}. Settlements alone don’t establish recovery.</small>
    </section>
  </section>;
}
