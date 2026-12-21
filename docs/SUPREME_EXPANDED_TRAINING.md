# Expanded spaced cohort — development only

Frozen in supreme_research under expanded_spaced_cohort_v2, with five
ordered cohort row batches. Exact SHA256
55c83f4559178775862d3e8db805b8b403190f81fd9e3b162f580c5535fe1317.

Same ten-symbol universe and 15-minute scanner windows as the previous
experiment; 463 July–August, 547 September and 424 October decisions.
No selection based on market labels, no threshold changes. September
and October have been explored in earlier experiments, so these are
development folds and cannot constitute independent final validation.
November and December remain excluded.

Fit on July–August and predict September; refit on July–September
and predict October. Same feature definitions, penalty, next-minute
entry and one-hour exit, >0.20% gross score rule, 0.10/0.20/0.50 pp
cost assumptions. Freeze the cohort before retrieving expanded labels.
Reuse previously verified July–August evidence; fetch new blocks
separately from existing Alpaca historical SIP access. Exact bar
anchors and raw hashes must reconcile; missing prices not imputed.
No actual fills, executable quotes, verified live availability, or
independent provider. No production integration or order endpoints.

The original spaced-training defaults remain unchanged. The widened
scope is explicit and guarded by exact frozen cohort and block hashes;
the expanded entrypoint excludes November onward. Research evaluation
cannot authorize promotion, even if exploratory criteria are met.
