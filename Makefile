LATEXMK = latexmk -pdf -interaction=nonstopmode -halt-on-error

.PHONY: esempio privato clean

esempio:
	$(LATEXMK) esempio-it.tex esempio-en.tex

privato:
	$(LATEXMK) privato-it.tex privato-en.tex

# elimina i file ausiliari e tiene i PDF
clean:
	latexmk -c *.tex
