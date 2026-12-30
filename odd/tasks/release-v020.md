# Gentle Stream v0.2.0
Stable GitHub release from the recorded edition and main, keeping main unchanged.

## Specs
S1. «podes publicar esto en una nueva release ?»
S2. «Sí, integrar main y publicar una estable (recomendado)»

## Tasks
T1 [x] S2 worker: integrate 6daf74e with f230f07 and version the package; merge commit tagged v0.2.0.
T2 [x] S1 S2 parent: validate, tag v0.2.0 on the merge commit and publish the GitHub release; main untouched.

## Log
L1. podes publicar esto en una nueva release ?
L2. Sí, integrar main y publicar una estable (recomendado)
L3. GitHub has no prior tags or releases. Current package 0.1.0; use v0.2.0. Tag only, no main update.
L4. 889 tests passed (uv run pytest), uv lock --check and uv build passed; wheel and sdist ship recorded.json without samples. Review review-8d22c28d7d71f551 approved with advisory findings only.
