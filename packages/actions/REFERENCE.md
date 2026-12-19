# actions — reference

Import with `use actions`. Governed writes to a system of record — Honeyguide's safe actions, written in Crow on Magpie. An action names an object, the fields it may change, its risk and its business rules. A proposal of one is validated and previewed as an exact field-level change, then decided by policy (rules written as functions, or Open Policy Agent over HTTP, with a conservative default and engines that fail closed), approved where policy asks (a quorum, delegation, timeouts that expire or escalate; an approval never carries over to a record that has since changed) and executed under guards (kill switches by tenant, connector, workflow and action, a blast-radius cap, a rate limit, a circuit breaker, shadow mode) through a ledger of one row per action: idempotency keys, a conditional write, read-back verification, and reconciliation of a write whose outcome is unknown, so a worker that dies during a write never causes a second one. Compensation undoes a write as a new governed action. Inside a workflow, `act` does all of it as journaled calls, and a run that needs an approval waits for it without a worker. The simulated CRM — records with versions, idempotency keys, an audit trail and faults injected on request — is what the examples and tests write to. A package, called qualified; REFERENCE.md lists every function.

Written in Crow on Magpie (`packages/actions/main.co`), with a simulated CRM to write to. `crow test packages/actions/main.co` runs its tests, and `example.co` shows it at work. Its Python original is Honeyguide's `honeyguide-actions`.

```
use actions

d = actions.desk['desk', 'crm', approvers = ['ann', 'cy'], quorum = 2]
a = actions.action['assign_owner', 'lead', ['OwnerId'], risk = 'medium', rules = [owner_can_take]]
p = actions.propose[d, a, 'L-1001', '{"OwnerId": "ada"}', why = 'covers emea']   --- previewed, validated
log[actions.decide[d, p]]                            --- allow, approve or deny, and by whom
r = actions.execute[d, p]                            --- refused until approved; then written once
```

A write to a system of record is never made by a model directly: an agent proposes an action, the action's rules and the desk's policies (functions, or an OPA server that fails closed) decide it, a person approves it where policy says so (a quorum, delegation, no one voting twice, expiry), and the desk executes it once: conditional on the record's version, idempotent by key, verified by reading it back, and kept in a ledger that says what was intended, written, verified, failed or unknown. A lost answer is reconciled by reading the record, never by writing again. Kill switches (per action, connector, tenant or all), a breaker, rate and spend caps and shadow mode guard every write. Inside a workflow `act` pins the proposal and waits for its approval as a signal, so the run holds no worker while a person decides.

## The simulated CRM

| Function | Description |
|----------|-------------|
| `crm[dir]` | a simulated system of record at `dir`, made where it is not yet: each write a row (the record, its object, its version, its fields as JSON after the write, the write's idempotency key, `create` or `update`, who wrote it, when), so the log is its audit trail |
| `record[crm_dir, id]` | a record as it stands |
| `create_record[crm_dir, id, object, fields]` | a record made (an error where the id is taken) |
| `records[crm_dir, object]` | every record of an object as it stands (JSON list of {id, version, fields}) |
| `history[crm_dir, id]` | a record's audit trail (frame: version, fields, idem, op, by, at) |
| `inject[crm_dir, fail_next = 0, lose_answer = 0, slow_ms = 0]` | faults the CRM answers its next writes with: `fail_next` writes refused (a 503), `lose_answer` writes made but answered with a timeout (an outcome the writer cannot know), each write slowed by `slow_ms` |
| `crm_write[crm_dir, id, object, changes, idem, seen, by]` | the CRM's own write: refused where the record changed since its version `seen` (a conditional write; -1 for a new record), answered the earlier write's record where the idempotency key was used already |

## Salesforce

| Function | Description |
|----------|-------------|
| `salesforce[instance, token_env = 'SALESFORCE_TOKEN', key_field = 'Raven_Key__c', api = 'v62.0']` | a connector to a Salesforce org over its REST API, to give a desk in place of a simulated CRM's directory. The access token is read from the environment variable `token_env` at each call (the connector obtains no token: the OAuth flow that fits the deployment puts it there). Writes are safe the way the REST API allows: an update carries `If-Unmodified-Since` with the record's last modified date as it was previewed, and Salesforce answers 412 where it changed since; every write stamps `key_field` (a unique text field and an external ID) with the action's idempotency key, so a write whose answer was lost is found by a query instead of being made again. HTTP dates count seconds, so the desk reads every write back. The org's daily API use, from each answer's `Sforce-Limit-Info`, is kept (`api_usage`) |
| `api_usage[c]` | the org's API use of the day as Salesforce last reported it (`api-usage=25/15000`), empty before any call |
| `record_in[crm_dir, object, id]` | a record of the connector's kind: the simulated CRM's, or the org's |

## Actions and proposals

| Function | Description |
|----------|-------------|
| `action[name, object, fields, risk = 'low', rules = [], connector = 'crm']` | `action[name, object, fields, risk = 'low', rules = [], connector = 'crm']` |
| `desk[dir, crm_dir, policies = [], opa = '', approvers = [], quorum = 1, cap = 0, rate = 0, shadow = false, cedar_rules = '']` | `desk[dir, crm, policies = [], opa = '', approvers = [], quorum = 1, cap = 0, rate = 0, shadow = false, cedar_rules = '']` |
| `propose[d, a, rec, changes, why = '', tenant = 'default', workflow = '', run = '', trust = '', step_key = '']` | a proposal validated and previewed: the fields the action may change, its rules, and the exact change against the record as it stands; answers the proposal (JSON) or an error of kind `actions` |

## Policy

| Function | Description |
|----------|-------------|
| `facts[d, p]` | what policy sees of a proposal (JSON): the proposal, its risk, how many changes the action made in the last hour, and the trust of what it was made from |
| `default_policy[f]` | the conservative default: a high risk, or a medium one made from untrusted text, asks a person; the rest is allowed |
| `decide[d, p]` | policy's decision on a proposal — `allow`, `approve` or `deny` — with why (JSON: decision, by): the strictest answer of the desk's rules, OPA and the default (a rule's or OPA's `allow` stands over the default's `approve`; a failure of either denies) |

## Approvals

| Function | Description |
|----------|-------------|
| `approval[d, id]` | `approval[d, id]` |
| `ask_approval[d, p, seconds = 0.0, on_timeout = 'expire']` | a person's approval asked of the exact change, answered by the desk's approvers (`quorum` of them); after `seconds` it expires or escalates. Asking twice for one proposal is one request |
| `delegate[d, giver, taker]` | an approver's vote given to another |
| `vote[d, id, who, yes, remark = '']` | an approver's vote on an approval: refused from someone who is not an approver (nor holds one's vote), twice for one approver, or once it is decided; the approval as it stands after (a `no` rejects it; `quorum` yeses approve it) |
| `vote_all[d, ids, who, yes, remark = '']` | one person's vote on a batch of approvals at once, each counted as `vote` counts it; answers how many of them it settled (approved or rejected) |
| `expire_due[d]` | the approvals past their deadline expired or escalated; answers how many |
| `pending[d]` | the approvals waiting for a person (frame) |

## Guards

| Function | Description |
|----------|-------------|
| `kill[d, scope, why = '', on = true]` | a kill switch thrown (`on` false: put back) for a scope — `tenant:<t>`, `connector:<c>`, `workflow:<w>` or `action:<a>`; a write in a killed scope is refused |
| `guarded[d, p]` | why a guard refuses the write, empty text where none does |

## The ledger and execution

| Function | Description |
|----------|-------------|
| `entry[d, id]` | `entry[d, id]` |
| `execute[d, p, approved = false]` | a decided proposal written: refused by a guard, or where policy denied it or asked an approval it does not have; written once through the ledger (a proposal written already answers its first outcome; one whose write's outcome is unknown is reconciled against the CRM by its idempotency key, never written blind); the write conditional on the version proposed (an approval does not carry over to a record that changed); read back and verified. Answers the ledger's result (JSON: id, state, outcome, version) |
| `reconcile[d, id]` | a write whose outcome is unknown (a timeout, or a worker that died between its intent and its outcome) settled against the CRM: a row with its idempotency key means it was made (verified now); none means it was not, and it is made now, once |
| `compensate[d, a, id, why = 'compensation']` | a verified write undone as a new proposal (each changed field back to what it was), governed as any other: answers the proposal, to decide and execute |
| `ledger[d]` | every action's newest ledger row (frame) |

## Inside a workflow

| Function | Description |
|----------|-------------|
| `act[ctx, d, a, rec, changes, why = '', seconds = 86400.0]` | an action taken from a node: proposed (with the visit's trust label), decided, approved where policy asks — the run waits for the approval without a worker, a signal `approval:<id>` waking it — and executed once, each as a journaled call, so a run that resumes never proposes, asks or writes twice. Answers the ledger's result (JSON), an error of kind `park` while it waits (hand it back from the node), or of kind `approval` once the approval was rejected, expired or escalated |
| `answer_approval[rt, d, id, who, yes, remark = '']` | a person's vote, and the run waiting for it woken once it is decided |

## Records

| Record | Fields | What it is |
|--------|--------|------------|
| `Record` | id, object, version, fields, pos | a record as the CRM holds it: its id, object, version, fields (JSON) and where its newest row is (-1 where there is no such record) |
| `Faults` | fail_next, lose_answer, slow_ms |  |
| `SfConn` | instance, token_env, key_field, api |  |
| `SfUsage` | info |  |
| `Action` | name, object, fields, risk, rules, connector | an action: its name, the object it changes, the fields it may change, its risk (`low`, `medium`, `high`), its business rules (functions of the change, JSON, answering why it is refused or empty text), and the connector it writes through |
| `Desk` | dir, crm, policies, opa, approvers, quorum, cap, rate, shadow, cedar_rules | a desk: where actions are kept (the ledger, approvals, switches and delegations, Magpie logs under `dir`), the CRM written to, the policy rules (functions of the facts, JSON, answering `allow`, `deny`, `approve` or empty text for no opinion), an OPA URL (empty for none), the approvers and the quorum, the blast-radius cap (changes per action an hour, 0 for none), the rate limit (writes per connector a minute, 0 for none), whether it is in shadow mode, and its Cedar policies (text, none where empty) |
| `Approval` | id, proposal, status, votes, deadline, on_timeout, quorum, pos | an approval as it stands: its id (the proposal's), the proposal, its status (`pending`, `approved`, `rejected`, `expired`, `escalated`), the votes (JSON list of {who, yes, for}), its deadline (ms, 0 for none), what a timeout does, the quorum, and where it was written |
| `Who` | name |  |
| `Breaker` | fails, opened_at |  |
| `Entry` | id, state, outcome, version, pos, proposal | a ledger row as it stands: the proposal's id, its state (`intended`, `written`, `verified`, `failed`, `unknown`, `shadow`, `refused`), the outcome (the record's fields after, or why), the record's version after, and where it was written |
| `Pending` | d, p, approved |  |

