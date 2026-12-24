.PHONY: apri nuovo pdf test clean

# apre il modulo nel browser
apri:
	@python3 cv.py apri

# crea il CV personale in privato/, senza sovrascriverlo se esiste
nuovo:
	@python3 cv.py nuovo

# genera tutti i PDF senza aprire il modulo
pdf:
	@python3 cv.py pdf

test:
	@python3 -m unittest

# elimina i file intermedi e tiene i PDF
clean:
	rm -rf build esempio/build privato/build __pycache__
