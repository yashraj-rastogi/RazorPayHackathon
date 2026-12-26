# RevGuard | Preventing duplicate renewal actions

A subscription can generate several failure notifications for one invoice. If each notification creates a payment request, a merchant risks contacting someone who already paid. RevGuard keeps event delivery, payment obligation and settlement separate.

## Walkthrough

1. Open `/simulate` and choose **Bank retry succeeds**. The balance reaches zero with no reminder.
2. Reset and choose **Bank retries exhausted**. Approve the reminder and simulate delivery. A payment receipt alone leaves ₹799 outstanding until the invoice matches.
3. Confirm the match and replay the callback. The total stays at ₹799. Repeat with an amount mismatch to see the manual review path.
4. Open `/cockpit` to filter three independent sample invoices. The simulator never changes these fixtures or the staging database.

## Implementation

- **Identity.** FastAPI verifies Firebase ID tokens. A server-side membership lookup selects the workspace. Owner, operator and viewer permissions apply on the server.
- **Concurrency.** A Firestore transaction creates the event receipt, invoice case, action, job and audit entry together. A losing create reads the winning receipt. If the event ID differs but the invoice matches, the second event is retained without a second job.
- **Failure recovery.** Competing workers originally exhausted transaction retries. The worker now conditionally commits the job, action and audit entry against the job’s last update time. The lease token prevents a stale worker from finishing a reclaimed job.
- **Reporting.** Workspace reports sum settlement records by source independently of the case list. The emulator suite exercises 1,001 cases over 21 pages. The browser demo uses fixed examples, so its numbers are illustrative.
- **Consent.** In the local sandbox, STOP takes precedence over model inference and language changes. Accepted messages are distinguished from delivered ones.

## Measured behavior

[The recorded local run](benchmark.json) on Python 3.12.16 and Firestore emulator 1.19.8 used eight threads. The first phase submitted 100 unique synthetic events, then the second submitted the same 100 again. Each invocation timed the server-side intake function including membership lookup and Firestore operations. Percentiles use nearest rank over successful invocations. HTTP, sign-in, cloud latency and provider calls were excluded.

| Phase | Calls | Errors | Median | p95 |
| --- | ---: | ---: | ---: | ---: |
| New events | 100 | 0 | 23.18 ms | 42.74 ms |
| Exact replays | 100 | 0 | 43.16 ms | 56.91 ms |

The final journal contained 100 events, 100 cases, 100 actions tied to distinct cases and 100 jobs. No duplicate action was observed. These timings describe one local run. They are unsuitable as a production latency commitment.

### Reproduce

Install the development requirements from the project root. Use Java 21 and the emulator download and checksum commands in [CI](../.github/workflows/ci.yml). Start the emulator in a separate terminal.

```bash
java -jar /tmp/fire.jar --host 127.0.0.1 --port 8777
```

```bash
export FIRESTORE_EMULATOR_HOST=127.0.0.1:8777
python -m backend.tests.emulator
python -m backend.tests.benchmark
```

Both scripts use random workspaces in the local demo project. The integration suite separately sends 50 concurrent copies of one event, checks a second event ID for that invoice, races five workers, and verifies late and mismatched payment handling against mocked provider responses.

## Boundaries

The public demo runs without external accounts. Staging verified a synthetic ₹799 case with two delivery records. The staging owner subsequently imported a separate pending ₹799 Razorpay Test Mode invoice. The report showed ₹799 outstanding and ₹0 settled, excluding the synthetic case. Real subscription reconciliation, hosted workers, Twilio delivery and Gemini output remain unverified. No revenue impact is claimed.
