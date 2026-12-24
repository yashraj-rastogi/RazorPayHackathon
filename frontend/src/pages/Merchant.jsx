import { useState, useEffect } from 'react';
import { Link } from 'react-router-dom';
import {Workspace, Queue} from './Workspace';
import RecoveryReport from './RecoveryReport.jsx';
import './Merchant.css';

const key = import.meta.env.VITE_FIREBASE_API_KEY;

async function firebase(action, data) {
  const res = await fetch('https://identitytoolkit.googleapis.com/v1/accounts:' + action +
    '?key=' + encodeURIComponent(key), {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(data),
  });
  if (!res.ok) throw new Error('Check your email and password or try again later.');
  return res.json();
}

const probeErrors = {
  sync_config: 'Set RG_TEST_WORKSPACE and RG_TEST_ACCOUNT_ID in Preview before syncing.',
  staging_disabled: 'This check requires a staging deployment.',
  workspace_config: 'Check RG_TEST_WORKSPACE and the Vercel Preview environment.',
  preview_pair_missing: 'Check RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET for this Preview branch, then redeploy.',
  dedicated_pair_incomplete: 'Set both RG_TEST_KEY_ID and RG_TEST_KEY_SECRET, or remove both Preview overrides and redeploy.',
  live_key_blocked: 'Live key blocked. Use a test key pair for this Preview branch.',
  invalid_test_id: 'Check that the Preview key ID starts with rzp_test_ and has no quotes.',
  both_rejected: 'Razorpay rejected authentication on both Subscriptions and Payments (401). Compare this ID with the active test key in Razorpay.',
  subscriptions_only: 'Payments accepted the test pair. Subscriptions returned 401. Check Subscriptions access with Razorpay before changing keys.',
  comparison_unavailable: 'Subscriptions returned 401. The Payments comparison was inconclusive.',
  secret_format: 'Subscriptions returned 401. Check the test secret for quotes, spaces, or a pasted key ID.',
  credentials_rejected: 'Razorpay rejected authentication. Check that the test key and secret belong to the same pair.',
  subscriptions_denied: 'Razorpay denied access to Subscriptions. Check test account permissions.',
  provider_not_found: 'Subscription not found. Check the subscription ID and Test Mode account.',
  request_rejected: 'Razorpay rejected the subscriptions request (400). Check test account access.',
  rate_limited: 'Razorpay rate limit reached. Wait a minute before retrying.',
  provider_timeout: 'Razorpay timed out. Retry shortly.',
  provider_network: 'The server could not reach Razorpay. Retry shortly.',
  provider_response: 'Razorpay returned an unexpected response.',
  provider_error: 'Razorpay returned an error. Retry shortly.',
};

async function api(token, path, command) {
  const headers = {Authorization: 'Bearer ' + token};
  const options = {headers, cache: 'no-store'};
  if (command) {
    headers['Content-Type'] = 'application/json';
    headers['Idempotency-Key'] = command.key;
    options.method = 'POST';
    options.body = JSON.stringify(command.body);
  }
  const res = await fetch('/api/v2/' + path, options);
  if (!res.ok && path.startsWith('integrations/razorpay-test') && res.status !== 401) {
    const {code, requestId, probe} = await res.json().catch(() => ({}));
    const fallback = res.status === 403 ? 'Sign in as the configured test workspace owner.'
      : 'Connection check failed (HTTP ' + res.status + '). Refresh the workspace and retry.';
    const message = Object.hasOwn(probeErrors, code) ? probeErrors[code] : fallback;
    const selected = ['RG_TEST_KEY_ID', 'RAZORPAY_KEY_ID'].includes(probe?.source)
      && /^[a-zA-Z0-9]{4}$/.test(probe.suffix) ? ' Using ' + probe.source + ' ending in ' + probe.suffix + '.' : '';
    throw new Error(message + selected + (/^[a-f0-9]{32}$/.test(requestId) ? ' Reference ' + requestId : ''));
  }
  if (!res.ok && path === 'report' && ![401, 403].includes(res.status)) {
    const {code, requestId} = await res.json().catch(() => ({}));
    const reason = code === 'report_index_required'
      ? 'This workspace needs Firestore report indexes to calculate complete totals.'
      : 'Workspace report failed (HTTP ' + res.status + '). Retry the report.';
    throw new Error(reason + (/^[a-f0-9]{32}$/.test(requestId) ? ' Reference ' + requestId : ''));
  }
  if (!res.ok) throw new Error(({
    401: 'Session expired. Sign in again.',
    403: 'Verify your email and ask the workspace owner to activate your membership.',
    409: 'Case changed. Refresh before saving.',
  })[res.status] || 'Workspace unavailable. Please try again.');
  return res.json();
}

export default function Merchant() {
  const [session, setSession] = useState(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [pending, setPending] = useState(null);

  useEffect(() => {
    if (!session) return;
    const timeout = setTimeout(() => {
      setSession(null);
      setPending(null);
      setMessage('Session expired. Sign in again.');
    }, Math.max(0, session.until - Date.now()));
    return () => clearTimeout(timeout);
  }, [session]);

  const token = session?.token;
  const needsReport = !!session && !session.report;
  useEffect(() => {
    if (!token || !needsReport) return;
    let current = true;
    api(token,'report').then(data=>{
      if (current) setSession(old=>old && {...old,report:data,reportError:null});
    }).catch(error=>{
      if (current) setSession(old=>old && {...old,reportError:error.message});
    });
    return ()=>{current=false;};
  }, [token,needsReport]);

  async function run(action) {
    setBusy(true);
    setMessage('');
    try { await action(); }
    catch (error) { setMessage(error.message); }
    finally { setBusy(false); }
  }

  function login(event) {
    event.preventDefault();
    const signup = event.nativeEvent.submitter?.value === 'register';
    const form = event.currentTarget;
    const data = Object.fromEntries(new FormData(form));
    form.elements.password.value = '';
    run(async () => {
      const {idToken, expiresIn} = await firebase(signup ? 'signUp' : 'signInWithPassword',
        {...data, returnSecureToken: true});
      if (signup || event.nativeEvent.submitter?.value === 'resend') {
        await firebase('sendOobCode', {idToken, requestType: 'VERIFY_EMAIL'});
        setMessage('Check your inbox to verify your email, then sign in after workspace activation.');
        return;
      }
      const member = await api(idToken, 'me');
      const {items, nextCursor} = await api(idToken, 'cases');
      setSession({member, items, nextCursor, token: idToken, until: Date.now() + Number(expiresIn) * 1000});
    });
  }

  async function simulate() {
    const eventId = crypto.randomUUID();
    const result = await api(session.token, 'sandbox/events', {
      key: eventId, body: {eventId, invoiceId: 'demo799', amountPaise: 79900},
    });
    const {items, nextCursor} = await api(session.token, 'cases');
    setSession(old => old && {...old, items, nextCursor, report: null, history: null});
    setMessage(result.outcome === 'RESERVED'
      ? 'Reserved one check for test-demo799. No payment was sent.'
      : 'Recorded another event for test-demo799. No extra check was created.');
  }

  async function loadMore() {
    const page = await api(session.token, 'cases?cursor=' + encodeURIComponent(session.nextCursor));
    setSession(old => old && {...old, items: [...old.items, ...page.items], nextCursor: page.nextCursor});
  }

  function lookup(event) {
    event.preventDefault();
    const sync = event.nativeEvent.submitter?.value === 'sync';
    const subscriptionId = event.currentTarget.elements.subscriptionId.value.trim();
    setSession(old => old && {...old, lookup: null});
    run(async () => {
      if (sync) {
        const {result, status} = await api(session.token, 'integrations/razorpay-test/sync', {
          key: crypto.randomUUID(), body: {subscriptionId},
        });
        if (result === 'INELIGIBLE') {
          setMessage('Nothing imported. Sync requires a pending or halted subscription with one fully outstanding INR invoice.');
          return;
        }
        const {items, nextCursor} = await api(session.token, 'cases');
        setSession(old => old && {...old, items, nextCursor, report: null, history: null});
        const label = {IMPORTED: 'Case imported', UPDATED: 'Case updated', UNCHANGED: 'Case already tracked'};
        setMessage(label[result] + ' · ' + status + '. No payment was attempted.');
        return;
      }
      const result = await api(session.token, 'integrations/razorpay-test/lookup', {
        key: crypto.randomUUID(), body: {subscriptionId},
      });
      setSession(old => old && {...old, lookup: result});
    });
  }

  async function report() {
    setSession(old => old && {...old, reportError: null});
    const data = await api(session.token, 'report');
    setSession(old => old && {...old, report: data});
  }

  async function historyFor(id) {
    const {items} = await api(session.token, 'cases/' + encodeURIComponent(id) + '/audit');
    setSession(old => old && {...old, history: {id, items}});
  }

  function save(event, item) {
    event.preventDefault();
    const form = event.currentTarget;
    const reason = form.elements.reason.value.trim();
    if (reason.length < 3) return setMessage('Enter at least three characters.');
    const command = pending?.id === item.id && pending.body.reason === reason ? pending :
      {id: item.id, key: crypto.randomUUID(), body: {reason, expectedVersion: item.version}};
    setPending(command);
    run(async () => {
      const result = await api(session.token, 'cases/' + encodeURIComponent(item.id) + '/reviews', command);
      setPending(null);
      form.reset();
      setSession(old => old && {...old, history: null, items: old.items.map(row =>
        row.id === item.id ? {...row, version: result.version} : row)});
      setMessage('Review saved for ' + item.id + '. No payment or message was sent.');
    });
  }

  if (!session) return <main className="merchant login-card">
    <Link to="/">← RevGuard</Link>
    <h1>Merchant workspace</h1>
    <Link to="/demo">Explore demo without signing in →</Link>
    <p role="status">{message}</p>
    {!key ? <p>Merchant access is disabled here. <Link to="/cockpit">Read-only demo</Link></p> :
      <form onSubmit={login}>
        <label>Email<input required type="email" name="email" autoComplete="email" /></label>
        <label>Password<input required type="password" name="password" autoComplete="current-password" /></label>
        <button className="btn btn-primary" disabled={busy}>Sign in</button>
        <button className="btn" disabled={busy} value="register">Create account</button>
        <button className="btn" disabled={busy} value="resend">Resend verification</button>
        <p>Registration requires email verification and workspace activation by an administrator.</p>
      </form>}
  </main>;
  return <Workspace>
        <p role="status">{message}</p>
        <small>{session.member.workspaceId} · {session.member.role}</small>
        <div className="merchant-tools">
        <button className="btn" disabled={busy} onClick={() => location.reload()}>Sign out</button>
        <button className="btn" disabled={busy} onClick={() => run(async () => {
          const member = await api(session.token, 'me');
          const {items, nextCursor} = await api(session.token, 'cases');
          setSession(old => old && {...old, member, items, nextCursor, lookup: null, report: null, history: null});
          setPending(null);
        })}>Refresh</button>
        <button className="btn" disabled={busy} onClick={() => run(report)}>Workspace report</button>
        </div>
        {session.reportError && <p role="alert">{session.reportError}</p>}
        {session.member.role === 'owner' && <details className="workspace-settings">
          <summary>Settings &amp; test tools</summary>
          <div className="merchant-tools">
        {session.member.role === 'owner' && <button className="btn" disabled={busy}
          onClick={() => run(simulate)}>Run ₹799 test</button>}
        {session.member.role === "owner" && <button className="btn" disabled={busy}
          onClick={() => run(async () => {
            await api(session.token, "integrations/razorpay-test");
            setMessage("Razorpay test subscriptions API connected. Webhook delivery remains unverified.");
          })}>Check Razorpay test connection</button>}
          </div>
          <details>
          <summary style={{cursor: 'pointer'}}>Verify a test subscription</summary>
          <form onSubmit={lookup}>
            <label>Razorpay subscription ID
              <input name="subscriptionId" required pattern="sub_[A-Za-z0-9]{1,64}"
                placeholder="sub_…" autoComplete="off" disabled={busy}
                onChange={() => setSession(old => old && {...old, lookup: null})}/>
            </label>
            <button className="btn" disabled={busy}>Check subscription status</button>
            <button className="btn" value="sync" disabled={busy}>Sync with Razorpay</button>
            <small>Sync saves eligible unpaid test invoices to this workspace. It never retries a payment.</small>
          </form>
          {session.lookup && <section role="status">
            <p>Razorpay status · <strong>{session.lookup.status}</strong></p>
            <p>{!session.lookup.webhookConfigured
              ? 'Webhook settings incomplete. Delivery is unverified.'
              : session.lookup.received.length
                ? 'Recorded event types for this subscription · ' + session.lookup.received.join(', ')
                : 'No matching webhook recorded for this subscription.'}</p>
            <small>Read-only check. Event types cover all billing cycles.</small>
          </section>}
        </details></details>}
        {session.report && <RecoveryReport data={session.report} />}
        <Queue canPreview={session.member.role!=="viewer"} items={session.items} more={!!session.nextCursor}>{item => <>
          <button className="btn" disabled={busy} onClick={() => run(() => historyFor(item.id))}>
            View history
          </button>
          {session.history?.id === item.id && <section className="work-log">
            <h4>Recent activity</h4>
            {!session.history.items.length && <p>No activity yet.</p>}
            {session.history.items.map((entry, index) => <p key={index}>
              {entry.transition} · {entry.actor} · {new Date(entry.at).toLocaleString()}
            </p>)}
          </section>}
          {['owner', 'operator'].includes(session.member.role) && <form onSubmit={e => save(e, item)}>
            <label>Review note<input required name="reason" minLength={3} maxLength={300} /></label>
            <button className="btn btn-primary" disabled={busy}>Save review</button>
          </form>}
        </>}</Queue>
        {session.nextCursor && <button className="btn" disabled={busy} onClick={() => run(loadMore)}>Load more cases</button>}
  </Workspace>;
}
