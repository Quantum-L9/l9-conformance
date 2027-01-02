# ADR-006: The proof of a port that a consumed package answers

- **Status:** Proposed (2027-01-01). It becomes Accepted when the owner merges it.
- **Decision source:** campaign SCE-FULL-PRODUCT-REALIZATION-01, lane CONF-PORT, ruling SCEF-M304.
- **Extends:** ADR-003. The closures, the receipts, the birth gate and every schema keep their bytes
  and their meaning, and no product's result changes.

## Context

Receipt `@4` names every port of a service and fixes its `runtime_verdict` to `unresolved`. For a port
that reaches a store or a provider that is right: nothing here exercised one. For a port that another
compiled package answers it asks for evidence about a provider that does not exist. Behind it is only
a generated adapter and a package whose bytes the run already binds and executes. What was missing is
a record of which operations of the port a case called.

## Decision

### 1. What stands behind a port decides which proofs it needs

`l9_conformance/composed/ports.py` derives it from the verified package manifest and the behavior
contracts the manifest binds. A product cannot choose a proof. A port may need several. It keeps the
class of each operation, `read`, `commit` or `external`, as the contract states it.

| Behind the port | Read from | Proof today |
|---|---|---|
| a consumed package | `generated_outbound_adapters`: a generated module of the package, for a bound consumed package | this ADR |
| a provider that is only read | a record store whose operations are all of class `read` | none |
| a store that is written, or an effect outside | a record store with any other operation | none |
| nobody | `l9.unbound-port/v1` | none |
| not stated, or stated in two ways | everything else | none |
| a sign-in, in addition to one of the above | nothing says it yet | none |

An entry of another form than the compiler's leaves the port not stated and stops no run.

The manifest does not say which port is the sign-in. Until it does, every port stays `unqualified`
for that reason, because the list of proofs it needs may be incomplete. The proof of the consumed
package has its own status and can already be `qualified`.

### 2. The guard records the calls, and the product records nothing

The composition guard (ADR-003) runs in the process of every case. It now also watches the generated
adapters, through Python's `sys.monitoring`. For each operation it writes how many calls started, how
many raised, and for those that came back: the outcome, and whether the package was reached in that
same call. Sums would not do, since one call can reach the package and raise while another returns
without it.

*Reached* means that the operation itself called the function its file imports from the package, as
the package's files have it. Which function that is, and its body, is read from the bound files before
the case begins. The body is compared in the moment it starts, so an exchange that is put back counts
as one. A function put in that place, a wrapper around the real one, another function of the same
package and another body do not count. Where the files do not settle which function it is, for example
because its name is given twice or it is decorated, no call is known to reach it and the port stays
open.

Watching changes nothing for the case. While the case runs the watcher makes no audited call: no frame, no
`id`, no `__code__`, no file, because a case may listen for audit events. It keeps no object of the case
and runs no code of it: what belongs to the case is asked for its type and its identity only. An error
of the watcher leaves no record, and the verdict of the case as it is.

A subject without such an adapter is not watched, and its cases run as before.

### 3. The status of the proof

| Status | When |
|---|---|
| `qualified` | every declared operation came back at least once with a declared outcome, having reached the package in that call, in a case that passed; and the consumed package has a receipt of its own that is birth-passable |
| `failed` | a case that called the port failed |
| `error` | the record is missing or unreadable, or the watcher was disturbed |
| `unqualified` | anything else, with every reason |

`failed` decides before `error`, and `error` before `unqualified`, as verdicts are ordered elsewhere.
A call that is cancelled before it began is no call and disturbs nothing.

These are the qualification words. A port is never `pass`.

One call for each operation is enough; the outcomes are recorded, so a stricter rule needs no new
record. This holds for the port of a consumed package only. A store or an effect needs more.

The receipt of the consumed package is the one the caller supplies. It is verified, and matched to the
product, the manifest digest and the authority of the bound package, before any case runs. No
statement of the product stands in for it.

### 4. A disturbed watcher is an error

After the case the guard checks that it still holds its tool id, that its events and callbacks are
the ones it set, that no operation ended that it did not see start, and that every body that ran as
an operation is the one in the adapter's file. Otherwise nothing it recorded is used. The case keeps its
own verdict.

`sys.monitoring` exists since Python 3.12. Cases on an older interpreter leave no record. The port
stays `unqualified` and the reason names the version.

### 5. Nothing reads the result yet

`CaseOutcome.port_calls` carries the checked record of a case, and `ports.derive` turns the records of
a run into one result for each port. The runner puts neither into a receipt.

## Limits

- **The call need not come from generated behavior.** A case may call the adapter itself. What is
  proven is that the bound adapter, in this composition, reaches the bound package and names a declared
  outcome. It is not proven that the product's behavior uses it.
- One call says nothing about the other outcomes of an operation, or about the values it returned.
- Calls of one operation that wait at the same time cannot be told apart by Python. None of them
  counts.
- A replacement deeper inside the consumed package, below the function the adapter calls, is not
  noticed, and neither are other default values of that function. The package's own receipt is about its behavior.
- The case and the watcher share a process. The checks above notice what a case does to the watcher by
  mistake or in the open. Code written to deceive it can still do so, as it can with the import record of
  ADR-003.
- Watching needs the monitoring id 4 of the interpreter. A case that takes it for itself ends in `error`.
- To see every call the watcher restarts the events of the whole interpreter. A case whose own monitoring tool
  switched an event off with `DISABLE` sees it again.

## Planned, not decided

The successor of receipt `@4` for services, `conformance-receipt@6`, is a later lane. Its fields are
fixed when the evidence of the service run, of this proof and of the sign-in exists. Planned are:

- for each port: the adapter with its digest and origin, what stands behind it, its operations with
  their class, and the list of required proofs;
- for each case: the port operations recorded here;
- for each port and proof: status, reasons, the digest of the evidence, the server and its version,
  whether the probe started it, and each attempt with its outcome;
- the evidence documents by role; the lock and the digest of the joined tree;
- the gate rule by name and digest, so that a change of the rule does not change the receipt.

It is for services only. Dependencies keep `@4` and websites keep `@5`.

## Consequences

- The guard's digest and `composed_code_digest` in a new receipt differ from those of an earlier
  version. Nothing else in it does.
- The adapter form this reads is the compiler's: one method for each operation, and the package's
  functions imported by name. Another form is not reached and leaves the port open.

## Evidence

`tests/test_composed_ports.py` and the audit's `tests/test_composed_ports_audit.py`, on synthetic packages, through the real runner: the proof under both
suite bindings, every way around the adapter and the watcher, the record, and what the manifest must
say. Each check was taken out once. A test failed each time but one, where a second check leads to the same result.

## Amendment (2027-01-02): two ways, and nothing of a case

From the audits after the merge. Neither changes a decision above; both make the code do what it says.

- **Stated in two ways** (decision 1) holds for the behavior contract as well. A port, an operation or an outcome that it lists twice, or a
  name it gives twice in one mapping, leaves the port not stated.
- **No code of the case** (decision 2) includes a body whose tables, names or constants are of a class of the case's own, a module under such
  a name, and built-in functions the case replaced. Bodies are compared part by part, and only values of one built-in type.
- **An error of the watcher leaves the verdict as it is** (decision 2) includes whatever an audit listener of the case raises when the watcher
  ends, also what is no `Exception`. There is no record then, which is an `error` of the port. A listener that ends the process cannot be held back.
