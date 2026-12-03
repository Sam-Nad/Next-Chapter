# Data quality and ISBN coverage

The BookCrossing mirror supplied **271,360 catalog rows** and **1,149,780 interaction rows**. The interaction table had **105,283 distinct readers**, **340,556 distinct rated ISBN strings**, and zero repeated exact reader–ISBN pairs. Combining rated and catalog ISBN strings gave **341,765**. Many interaction keys have no catalog row. The original source includes demographics for 278,858 registered profiles. The dashboard and evaluation do not use them.

## Historical mapping audit

Both retained exact-string mapping outputs were joined back to the same ratings CSV. A distinct rated ISBN is counted once, even if it appears in many rating rows. The second row of metrics instead counts each explicit rating record, including repeated ISBNs across different readers.

| Verified measure | First scan | Compressed editions scan |
|---|---:|---:|
| Uniquely mapped rated ISBNs | 100,866 / 340,556 (29.62%) | 264,089 / 340,556 (77.55%) |
| Explicit rating records with a unique work | 159,730 / 433,671 (36.83%) | 358,264 / 433,671 (82.61%) |

The saved reports name an uncompressed text file and a compressed snapshot with the same October 31, 2026 date. The initial text input was reported to be incomplete. The retained outputs establish the coverage difference, and the original dump bytes are unavailable for a completeness or checksum comparison. The fuller scan reports 39,003 rated ISBNs absent, 2,722 present without a usable work ID, and 34,742 with competing work IDs. Those outcomes and the uniquely mapped count add up to the rated-ISBN denominator.

More work matches let ratings across editions support the same recommendations. They can also collapse different editions across languages and formats. Coverage measures match availability. Match accuracy requires independent labeling.

## Current pipeline

The updated resolver validates ISBN-10 and ISBN-13 checksums after stripping formatting and converts ISBN-10 to a canonical ISBN-13 for lookup. The output preserves source identifiers for exact joins and fallback keys. It accepts a work only when all usable matches agree. Invalid and unlinked identifiers stay separate. We verified aliases, ambiguity, and malformed records against a synthetic dump. A full scan with the new resolver would require the original bulk snapshot or a new acquisition. An ISBN-only run over the real CSVs found 340,553 distinct rated identifiers after trimming, of which 328,464 passed checksum validation. Three other raw strings collapse on trimming.

The Spark pipeline excludes malformed ratings and rows without a reader or edition identifier. It resolves duplicate ratings at edition level before averaging explicit opinions across editions. A zero remains available as interaction evidence. For catalog display, a deterministic ISBN order selects an edition with a nonblank title if one is available. That can still select a paperback or a different language than the reader expects. Author filtering uses normalized text and does not resolve pseudonyms or co-authorship.

Exact historical inputs can be identified locally by SHA-256:

| File | SHA-256 |
|---|---|
| Raw Books.csv | `8a406befc83452ab2dded8050dec47bccb6aa8110edb2512b62d8402f1a3d8dd` |
| Raw Ratings.csv | `fbb819408aa8d42e7675200b26d48d66660b6e712bbd82585e5b564053d29de9` |
| Retained compressed-scan mapping CSV | `7ca555542de86f5f472038a0101d3bd777a8f19d03613cd51bef74f84f310404` |

Aggregate exploration is in [quick_eda](../quick_eda). Source provenance and redistribution scope are in [third-party notices](../THIRD_PARTY_NOTICES.md).
