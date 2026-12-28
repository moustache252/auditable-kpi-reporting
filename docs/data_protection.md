# Data protection

How the GDPR principles are applied in this project. The data is synthetic, but the pipeline is built as if it were not.

## What is done

| Principle | In this project | Where |
|---|---|---|
| Data minimisation (Art. 5(1)(c)) | Name, e-mail, birth date and commune never leave the landing zone. The analysis needs an age band, a segment and a branch, so that is all it gets. | `src/pseudonymise.py` |
| Pseudonymisation (Art. 4(5), Art. 32) | The customer number becomes a keyed hash (HMAC-SHA256). The same customer always gets the same key, so joins still work, but the hash cannot be recomputed without the secret. | `src/pseudonymise.py` |
| Generalisation | Exact onboarding and activation dates become a month, a number of days and a yes / no. Birth dates become five age bands. | `src/pseudonymise.py` |
| Protection by design and by default (Art. 25) | Pseudonymisation is the first step of the pipeline, not an option. A control fails the run if a direct identifier column appears in the warehouse. | `src/quality.py`, check M11 |
| Small cell suppression | A published figure must describe at least 5 customers. Smaller cells are emptied before publication. | `sql/03_kpis.sql`, check M10 |
| Landing zone kept apart | Raw files are in `data/raw/`, excluded from version control. | `.gitignore` |

## What pseudonymisation does not do

Pseudonymised data is still personal data under the GDPR (Recital 26): whoever holds the key can link a
row back to a person. It lowers the risk; it does not remove the obligations. Only the aggregated,
suppressed tables are close to anonymous, and even there a combination of rare attributes can single
someone out, which is why the minimum cell size exists.

## What a real project would add

- The key in a secrets vault, held by a different person from the analyst. Here it comes from the `PSEUDO_KEY`
  environment variable, with a public demo value when it is not set.
- Access rights by role on each layer: very few people on the landing zone, analysts on the model, the business
  on the published tables.
- A retention period for each layer and a way to honour an erasure request.
- A record of the processing and, depending on the use, a data protection impact assessment with the DPO.
