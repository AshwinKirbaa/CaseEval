# Architecture

- Generator entry point generate.py enforces a generation-stage file-read boundary. The generator reads marketing_requests.csv and source SQLite databases and uses source-derived media observations.
- generator/strategies/dsia.py builds cutoff-restricted source evidence and intermediate calculations. Historical allocation, verdict and comparison inputs from DSIA 3.0 have been removed from the analysis signature.
- generator/standalone.py dispatches specialized and ordinary strategies through request patterns, evidence shape and applicable constraints. Selection is independent of historical case verdicts. Source identifiers remain necessary for joining records.
- generator/strategies contains executable strategy families. Direct allocation, scope capacity, historical arms, quote timing, creative clearance, peer comparison, language trials, portfolio optimization and source reconciliation produce fresh recommendations.
- generator/evidence holds asset hashes, actual source observations and scoped clearance observations. Prior creative proposal text was removed. Original provider inspection observations were extracted without historical recommendations, checked against source asset fingerprints and tied to served intervals. These observations are semantic evidence, with finite coverage.
- verification contains separate SQL reference checks, source-driven semantic assertions, original structural/metric checks and post-generation differential qualification.
- fixtures contains the immutable baseline comparison rows, previous verification receipts and worked examples. Verification reuses a previous whole-row receipt only when the independently generated normalized row and request fingerprint agree. Changed rows require reference and semantic qualification, including preserved booking where applicable.
- run contains generated recommendations, local verdicts, case-level differential, requirement coverage, strategy dependencies, independent checks and negative controls.

The generation-only environment was constructed without baseline outputs, historical verdicts, answer caches, sample outputs or verification code. A second clean extraction reproduced both scored output and strategy execution manifest byte-for-byte. Architectural audit and source artifact hashes are supplied.

The engine supports a primary case strategy that composes source retrieval, allocation, constraints, media approval, comparison and explanation components. It does not yet implement an arbitrary cross-domain strategy dependency scheduler or automatic unseen-domain multimodal interpretation.
