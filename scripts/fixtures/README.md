## Regression fixtures

The four tasks use [more-itertools](https://github.com/more-itertools/more-itertools) under the [upstream MIT license](LICENSE.more-itertools).

| Upstream change | Historical test class | Regression | Split |
| --- | --- | --- | --- |
| [1309](https://github.com/more-itertools/more-itertools/pull/1309) | BucketTests | Falsey callable validator | train |
| [1311](https://github.com/more-itertools/more-itertools/pull/1311) | AllUniqueTests | Falsey callable key | train |
| [1338](https://github.com/more-itertools/more-itertools/pull/1338) | ReplaceTests | Window padding on empty input | dev |
| [1342](https://github.com/more-itertools/more-itertools/pull/1342) | ChunkedEvenTests | Non-positive chunk size | dev |

`tasks.json` pins the original PR bases, upstream revisions, archive hashes and manually selected line ranges. The issue descriptions and `public_*.py` probes were written for this harness. Each numbered text file contains test methods added by the corresponding upstream PR. Preparation creates a subclass of the historical test class with those methods. The test module never goes into the source snapshot.

`maintainers.json` contains the two training fixes reduced to their changed expressions. Only the separate offline bootstrap script reads these answers. The live agent gets the original excerpt, issue, public probe and public failure. No upstream solution, training example or independent test is part of its prompt.

These public tasks are useful for development and may be present in model training data. They belong to the same package. Reserve new repositories and later time periods for a generalization study.
