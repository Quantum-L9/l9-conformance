# CONF-FIX-SERVICE: nine audit findings in the service run and the sign-in proof
Brief-SHA256: 52683886242c6b41739523677463a67d8f4b2f971c7b0321aab982d92a6b2436

The service run (#61) and the sign-in proof (#64) were audited after their merge. This lane repairs the nine findings of
the two verdicts. Every service and every sign-in named here is **synthetic**.

## Text in the evidence (F61-13, F64-3)

The launcher's record lies beside the directory the service starts in. The service could write a line to it, and the run
took the name of an exception from there as it stood. So an address with a password, or a part of a token, could stand
in the evidence. When every text field was listed, three more ways were found, and they are closed too: the method in the
route table, the spelling of a version in `/health`, and the names, versions and paths of what was installed.

These are all fields of both documents whose text comes from the service, the installer or another program:

| Field | Who writes it | What bounds it |
| --- | --- | --- |
| `start.exception`, `without_variable[].exception`, sign-in `starts[].exception` | the launcher's record, which the service can write | the name of a built-in exception, or null |
| `start.refused`, sign-in `starts[].refused` | the same record | how often each of three known words stands there |
| `identity` | the service, in `/health` | the declared value when the answer says the same, `<another>` for any other, or null |
| `routes[]` | the launcher's file, which the service can write | a declared route as it is; otherwise a method of HTTP or `<another>`, and the path `<undeclared>`. A file of another form is null |
| sign-in `starts[].outcome` and `answers` | the asker's file, which the service can write | one word of a closed list; the names of the probe's own questions; one of three words each. A file of another form counts as not written |
| `installation.distributions[]` | the metadata of the installed packages, which the code that builds a package can write | a name that is bound or locked, and a version that is bound or locked with it; otherwise `<another>` |
| `installation.packages[].files[].path` | the same | a path of the bound files, or `<another>` |
| `installation.packages[].files[].sha256` | the probe | a digest |
| `stopped`, `installation.failure` | the probe | a step and a reason from a closed list, and a word of the bound closure. What the installer said goes to stderr only |
| `toolchain.uv`, sign-in `servers[].version` of PostgreSQL | `uv --version`, `postgres --version` | digits and dots, or `unknown` |

Statuses, exit codes, counts and times are numbers. Everything else is written by the probe from the bound closure, the
checked plan or its own environment.
