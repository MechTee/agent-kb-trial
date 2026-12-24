# Knowledge base: table

`facts.csv` holds one row per statement: what it is about, the property, the value, and the period in which it held.
`valid_until` is empty while a row holds. Rows are sorted by subject, property and date.
Every entry carries its date and the id of its source document (S1234). The documents themselves, if they are kept, are in
`sources/week-NN/`.

## Reading

Search `facts.csv` with `rg`, or filter it with command-line tools. Cite the files you used.
