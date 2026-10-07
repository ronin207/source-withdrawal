MAIN = ACM SAC template
# The TeX Live 2026 universal biber fails its lipo self-extraction on this Mac;
# ~/.local/bin/biber-arm64 is the arm64 slice thinned from it (biber 2.21).
BIBER ?= $(shell command -v biber-arm64 2>/dev/null || command -v $(HOME)/.local/bin/biber-arm64 2>/dev/null || echo biber)

all:
	latexmk -pdf -interaction=nonstopmode -halt-on-error -e '$$biber=q{$(BIBER) %O %S}' "$(MAIN).tex"

clean:
	latexmk -C "$(MAIN).tex"
	rm -f *.bbl *.bcf *.run.xml *.fdb_latexmk *.fls *.synctex.gz

.PHONY: all clean
