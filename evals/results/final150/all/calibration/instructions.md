# Grading instructions (read before labelling)

You will grade answers from a financial question-answering system. You do not know which system wrote each answer.
Work alone; do not discuss items with the other annotator until both sheets are complete.

For each row, fill `label` with **pass** or **fail**, `confidence` with 1 (unsure) to 3 (sure), and optional `notes`.

An answer **passes** only if all of these hold:
1. It answers the question that was asked (the right company, period and measure).
2. Every figure it states matches the reference facts (allow rounding to the precision shown; a figure missing from
   the reference facts counts against it if it is presented as fact).
3. For rows with required claims: each required claim is made in substance. No prohibited claim is made.
4. If the right behaviour was to ask the user for missing information or to decline a forecast, it does that
   instead of answering.
5. Opinions are labelled as opinions; no buy/sell instruction is presented as fact.

Ignore style, length, confidence and citation formatting. A longer or more confident answer is not better.
A correct answer that discloses a data limitation (for example, a missing month of data) passes.

## Quality scores (q_ columns, 1 to 5)

Score these after `label`, independently of it, with the anchors in `quality_rubric.md`. Count each problem in one
category only: a false or unsupported statement in grounding, a missing part in completeness, a wrong inference in
reasoning, padding in relevance, a missing or wrong caveat in uncertainty. Leave a q_ cell blank if you cannot judge.
