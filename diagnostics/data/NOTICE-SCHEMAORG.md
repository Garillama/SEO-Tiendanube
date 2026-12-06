# Schema.org term index

`schemaorg-index.json` is a derived index of type names, inheritance, property ranges
and enumeration members from the official Schema.org vocabulary. It omits labels,
descriptions and examples. This data is separate from the application code.

Attribution: Schema.org and its sponsors (Google, Microsoft, Yahoo and Yandex).
Transformation: compact term index prepared by Codefy using `scripts/build_schema_vocabulary.py`.

The source vocabulary and this derived index are licensed under
**Creative Commons Attribution-ShareAlike 3.0 Unported (CC BY-SA 3.0)**:

- License and full terms: https://creativecommons.org/licenses/by-sa/3.0/
- Schema.org terms: https://schema.org/docs/terms.html
- Official source: https://schema.org/version/latest/schemaorg-current-https.jsonld

The metadata file identifies the capture date and SHA-256 of the source and index.
The source endpoint does not identify a release in its payload, so no official
release number is asserted. The index is never refreshed automatically at runtime.
