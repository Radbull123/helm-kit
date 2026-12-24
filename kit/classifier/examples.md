# Worked examples

Each example is a real piece of work with the names changed, and the answer that proved right. It shows how to
decide. It does not show which answer is usual: decide each work on its own facts.

<examples>
<example>
<work>
### Task 6: A failed payment call is saved as failed, with its sentence

Files: change `shop/payments/session.py` (made in Task 2) and `shop/payments/worker.py` (made in Task 3); test in
`tests/test_payment_worker.py`.

The rule: a call that ends in an error is saved as failed with its sentence, and the worker takes the next one.

- Step 1: write the failing test. (The text gives the whole test, three cases.)
- Step 2: run it. Expected: three failures.
- Step 3: change the code. (The text gives the new `ended()` and `failed()` for `session.py`, 29 lines.)
- Step 4: run it again. Expected: passed. Then commit.

Note from the lead: this text was written before the two fixes to Task 5. `session.py` now has a time limit around
the connect call, and it clears what is left of a cut call. Keep both.
</work>
<accepted_when>A call that ends in an error is saved as failed with its sentence, and the next call is answered.</accepted_when>
<risk_zone>none</risk_zone>
<answer>{"why": "The code is given, but the lead's note says session.py changed since, so the 29 lines must be fitted around the time limit and the clearing; losing one of the two would pass the three tests and go unnoticed.", "model": "sonnet", "effort": "high"}</answer>
</example>
</examples>
