"""The proof of a generated sign-in port (ADR-007).

What a run asks and what follows from the answers, apart from the run itself:

* :mod:`declaration` reads what the package manifest says about the sign-in, and the floor below
  which no declaration counts;
* :mod:`credentials` is the list of questions, each with the rule it is about;
* :mod:`forge` makes the credentials, and :mod:`issuer` is the issuer the probe starts. Only these
  two need the optional extra ``sign-in``;
* :mod:`result` derives the status of the proof from the answers.
"""
