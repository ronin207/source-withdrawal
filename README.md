# source-withdrawal-paper

LaTeX source for the paper "Source Withdrawal in Consolidated Agent Memory" (ACM SAC 2027 submission format, `acmart` sigconf with biblatex/biber).

## Build

    make            # latexmk + biber; produces "ACM SAC template.pdf"

`Makefile` uses `biber-arm64` if it is on PATH, otherwise `biber`.

## Layout

- `ACM SAC template.tex`: main file (preamble, abstract, `\input` of sections).
- `sections/01-intro.tex` … `07-conclusion.tex`: body sections.
- `figures/system-model.tex`, `figures/mem0-cohorts.tex`: TikZ/pgfplots figures.
- `refs.bib`: bibliography.
- `acmart.cls`, `ACM-Reference-Format.bst`, `acmdatamodel.dbx`, `acmnumeric.bbx`, `acmnumeric.cbx`: ACM template files.
- `breakdown.tex`: section-by-section bullet digest of the full (pre-trim) draft; its red tags mark content the eight-page version omits.
