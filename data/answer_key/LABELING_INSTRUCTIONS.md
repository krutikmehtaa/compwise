# CompWise answer key: labeling instructions (Rules Doc v0.1, sections 3 and 6)

You are a reviewer building the reference answer key. For each **subject home** you see its **closest 25 candidate comparables** (Tier 3 search, ranked by size closeness then age). Decide, for **every** candidate, whether it is a valid comparable for an unequal-appraisal comparison.

You are **value-blind**: no dollar values are shown, and you must never keep or reject a candidate because of what you think it is worth (Rules 3.4). Decide only on physical facts and data quality.

## What every candidate already satisfies (code guaranteed it)
Same neighborhood code, same construction class, condition within one step, living area within ±25%, year built within ±20 years, single-family (state code A1).

## Columns in the packet
`tier` = the strictest search tier the candidate meets (T1 strict, T2, T3 loosest) · `type` = main dwelling type (01 detached house, 16 townhome) · `cond(steps)` = condition and how many steps from the subject (order S, P, F, A, G, E) · `area(diff%)` living area and % difference · `yr(diff)` year built and difference · `lot_ratio` = candidate lot ÷ subject lot · `main` = number of main dwellings · `2nd_units` = garage apartments / ADUs / duplex units · `done%` = construction complete · `warnings` = signs code noticed (R6/R7/R8/R9). For candidates with warnings or several buildings, a `buildings of …` line lists each building: type, description, living area, year, completion and its parts.

## Labels (one per candidate)
- **Keep**: a usable comparable with standard adjustments.
- **Adjust**: usable, but a reader should know something. Give a flag:
  - **F2**: condition differs by one step from the subject.
  - **F4**: a data issue you noticed but that does not invalidate it (say what in the note).
- **Reject**: not a valid comparable. Give exactly one main reason code:
  - **R6**: more than one main dwelling, or a second living unit (ADU = type 120/483, garage apartment = 21, duplex/triplex = 02/03/04). Look at the buildings line: a second building with real living area (floor segments plus things like HVAC or a bathroom) is a living unit → reject. If the extra "main" building has **no living area** (only storage, garage, carport, pool or similar parts), it is not a second dwelling → you may **Keep** and write "R6 flag cleared: <why>".
  - **R7**: lot more than 2× the subject's lot (`lot_ratio` > 2.0). Reject when the ratio is confirmed above 2.0.
  - **R8**: missing, zero or clearly implausible data (for example a year built in the future, or living area that contradicts its own buildings line). Only for clear problems; do not reject on hunches.
  - **R9**: construction not 100% complete.
  - **R11**: any other reason that makes it not comparable. **Always** explain in the note (for example "townhome vs detached subject", or "same physical home as subject under a second ID").

Priority if several apply: R9 > R8 > R6 > R7 > R11. Condition one step different **and** otherwise fine → Adjust/F2. A flag you clear must be explained in the note.

## Subject problems
If the **subject itself** looks unusable (missing data, second dwelling, unfinished), add one extra row with `candidate_id` = `SUBJECT`, `label` = `A4` and explain in the note. Otherwise do not add a subject row.

## Output
Write a CSV with exactly this header and one row per candidate (25 per case unless the packet lists fewer):

```
case_id,subject_id,candidate_id,label,codes,note
```

- `label` is one of `Keep`, `Adjust`, `Reject` (or `A4` on a SUBJECT row).
- `codes` is empty for Keep, `F2` or `F4` for Adjust, one R-code for Reject.
- `note` is short (under 15 words). Empty is fine for a plain Keep. Required for R8, R11, F4 and any cleared flag. Quote it if it contains a comma.
