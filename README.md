# Curriculum Vitae

Template LaTeX per un curriculum a colonna singola, in italiano e in inglese. Il testo del PDF
resta selezionabile e nell'ordine giusto, così lo leggono bene sia le persone sia i software di
selezione (ATS).

> La repo è pubblica e contiene solo dati di esempio. I file che iniziano con `privato` e tutti i
> PDF sono ignorati da Git: il CV vero va tenuto lì.

## Uso

Serve una distribuzione TeX (TeX Live o MacTeX) con `latexmk`.

```sh
make            # compila esempio-it.pdf ed esempio-en.pdf
make privato    # compila il CV personale, se esiste
make clean      # elimina i file ausiliari
```

I file `.tex` nella cartella principale si compilano anche da VS Code o Overleaf, con pdfLaTeX.

### Creare il proprio CV

```sh
cp -r esempio privato
sed 's#esempio/#privato/#' esempio-it.tex > privato-it.tex
sed 's#esempio/#privato/#' esempio-en.tex > privato-en.tex
```

1. Compila `privato/dati.tex` con nome e contatti. I campi mancanti non vengono stampati.
2. Scrivi le sezioni in `privato/it/` e `privato/en/`.
3. In `privato-it.tex` e `privato-en.tex` commenta le sezioni che non servono e riordina le altre.

## Struttura

| File | Contenuto |
| --- | --- |
| `cv.cls` | stile, comandi e titoli delle sezioni |
| `esempio-it.tex`, `esempio-en.tex` | documenti principali: lingua, foto, ordine delle sezioni |
| `esempio/dati.tex` | dati personali, comuni alle due lingue |
| `esempio/it/`, `esempio/en/` | un file per sezione |

Sezioni disponibili: profilo, esperienza, istruzione, progetti, competenze, certificazioni, corsi,
lingue, volontariato, pubblicazioni, premi, interessi, referenze, altre informazioni.

## Opzioni e comandi

`\documentclass[italian]{cv}` oppure `[english]`; aggiungi `foto` per mostrare la foto.

| Comando | Uso |
| --- | --- |
| `\sezione{esperienza}` | titolo della sezione nella lingua del CV |
| `\begin{voce}{titolo}{ente}{luogo}{date}` | esperienza, titolo di studio, progetto |
| `\vocebreve{titolo}{ente}{data}` | certificazione, corso o premio su una riga |
| `\competenza{categoria}{elenco}` | gruppo di competenze |
| `\lingua{lingua}{livello}{certificazione}` | lingua con livello QCER |
| `\bilingue{italiano}{inglese}` | testo diverso in base alla lingua |
| `\incorso` | "in corso" o "present" |
| `\privacy` | autorizzazione al trattamento dei dati |

Gli argomenti che non servono si lasciano vuoti: `{}`. I colori si cambiano all'inizio di `cv.cls`.

## Consigli

- Una pagina se hai poca esperienza, al massimo due.
- Adatta profilo e competenze a ogni annuncio, usando gli stessi termini.
- Descrivi i risultati, non solo le mansioni; usa numeri solo se sono reali.
- Non inserire codice fiscale o numero della carta d'identità.
- Foto, data di nascita e nazionalità solo se richieste. Nel Regno Unito e negli Stati Uniti si omettono.
