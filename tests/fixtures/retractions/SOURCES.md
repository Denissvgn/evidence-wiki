# Sources

`crossref-works.jsonl` holds, for 30 published works, what `https://api.crossref.org/works/{doi}` answered on
2026-12-28, one work a line. Each answer is cut to the fields that are read: the DOI of the work, and for every
notice in `updated-by` its DOI, type, source and date. No title, author, abstract or reference is kept: of a title only
a mark at its start is read, and the tests of that use titles of their own.

Source: Crossref REST API, <https://www.crossref.org/documentation/retrieve-metadata/rest-api/>. Crossref states
there that almost none of the metadata is subject to copyright and that it may be used for any purpose; the
exception it names, abstracts, is not part of the file.

The answers are a record of one day. They are no list of retractions, and a work without a notice in them is not
thereby sound.
