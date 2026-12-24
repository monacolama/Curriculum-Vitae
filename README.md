# Curriculum Vitae

Un curriculum in italiano e in inglese, da compilare nel browser e adattare a ogni annuncio, con la grafica
che si preferisce: tre template pronti oppure il proprio, in LaTeX. Si scrive testo normale, solo in italiano: l'inglese viene tradotto in automatico e il PDF lo
prepara LaTeX, senza doverlo conoscere. Il testo del PDF resta selezionabile e nell'ordine giusto, così
lo leggono bene sia le persone sia i software di selezione (ATS).

> La repo è pubblica e contiene solo dati di esempio. La cartella `privato/` e tutti i PDF sono ignorati
> da Git: il CV vero sta lì.

## Per iniziare

Servono Python 3 e una distribuzione TeX (MacTeX o TeX Live) con `latexmk`.

```sh
make nuovo    # solo la prima volta: crea il tuo CV, vuoto, in privato/
make          # apre il modulo nel browser
```

Il modulo gira solo sul tuo computer e salva da solo. Per chiuderlo: `Ctrl+C` nel terminale.

1. **I miei dati**: contatti, foto e tutte le esperienze, gli studi, i progetti. Si inseriscono una volta sola.
2. **Ambiti**: un'impostazione per ogni tipo di lavoro. Scegli ruolo, testo del profilo, voci da mostrare, ordine e template.
3. **Candidature**: per ogni annuncio premi "Nuova candidatura", scegli l'ambito, la lingua e se inserire la foto.
   Quello che ritocchi lì vale solo per quell'annuncio.
4. **Template**: la grafica. Qui carichi la tua o parti da una copia di quelle pronte.

L'anteprima accanto al modulo si aggiorna da sola.

I PDF finiscono in `privato/pdf/`, in una cartella per ogni ambito e candidatura.

## Usa il tuo template

I dati e la grafica sono separati: cambiando template non si riscrive niente. In **Template** carica un file `.tex` o
lo `.zip` che si scarica da Overleaf, poi sostituisci i testi finti dell'autore con dei segnaposto:

```latex
\name{<<nome>>}
\email{<<email>>}
%> se foto
\photo{<<foto>>}
%> fine

%> sezioni
\section{<<sezione>>}
  %> voci profilo competenze lingue altro
  \cvitem{<<titolo>>}{<<testo>>}
  %> fine
  %> voci
  \cventry{<<date>>}{<<titolo>>}{<<ente>>}{<<luogo>>}{}{<<testo>>}
  %> fine
%> fine
```

Basta una sezione e una voce d'esempio: si ripetono da sole. Il modulo indica gli errori con il numero di riga e
avvisa se il template non stampa qualcosa che hai scelto.

**Campi**: `<<nome>>` inserisce il valore, già pronto per LaTeX. Una riga fatta solo di campi vuoti sparisce.

| Dove | Campi |
| --- | --- |
| ovunque | `nome` `ruolo` `email` `telefono` `citta` `linkedin` `github` `sito` `datanascita` `nazionalita` `foto` `privacy` `lingua` (it, en) `babel` (italian, english) |
| in `%> contatti` | `etichetta` `valore` `url` |
| in `%> sezioni` | `sezione` |
| in `%> voci` | `titolo` `ente` `luogo` `dove` (ente e luogo) `date` `inizio` `fine` `testo` `link` |
| in `%> punti` | `punto` |

Tutte le voci hanno gli stessi campi. Per competenze e altre informazioni `titolo` è la categoria e `testo` l'elenco;
per le lingue `testo` è il livello; per le pubblicazioni `ente` è la rivista e `testo` gli autori. Se il template
non usa `<<link>>`, il link compare fra i punti. `linkedin` e `github` contengono solo il nome utente.

**Blocchi**: ognuno finisce con `%> fine`. Per LaTeX sono commenti.

| Blocco | Effetto |
| --- | --- |
| `%> sezioni` | ripete per ogni sezione, nell'ordine scelto nel modulo |
| `%> sezioni competenze lingue` | solo quelle, per esempio in una barra laterale |
| `%> sezioni altre` | quelle senza un posto tutto loro |
| `%> voci` | ripete per ogni voce della sezione |
| `%> voci competenze lingue` | un formato diverso per quelle sezioni |
| `%> punti` | ripete per ogni punto della voce |
| `%> contatti` | ripete per ogni contatto compilato |
| `%> se foto`, `%> se non foto` | solo se il campo c'è, o non c'è; `%> altrimenti` è facoltativo |

Oltre ai campi, `se` accetta `italiano`, `inglese`, `punti`, `contatti` e, nei blocchi ripetuti, `prima` e `ultima`.
Le sezioni sono `profilo` `esperienza` `istruzione` `progetti` `competenze` `certificazioni` `corsi` `lingue`
`volontariato` `pubblicazioni` `premi` `interessi` `referenze` `altro`.

Da sapere:

- I segnaposto funzionano in tutti i `.tex` del template, ma un blocco deve chiudersi nello stesso file.
- Si usa pdfLaTeX, oppure XeLaTeX se il template contiene `% !TeX program = xelatex` o carica `fontspec`.
- I template caricati stanno in `privato/template/` e si possono modificare anche con un altro editor.
- `%> nota ...` è la descrizione mostrata nel modulo.
- Controlla la licenza dei template che scarichi, se vuoi ridistribuirli.

## Traduzione in inglese

Usa il traduttore di macOS (dalla versione 26), che lavora senza Internet: i dati non escono dal computer.
Servono gli strumenti di sviluppo di Apple (`xcode-select --install`) e le lingue scaricate in Impostazioni di
Sistema > Generali > Lingua e zona > Lingue di traduzione. Su altri sistemi l'inglese si scrive a mano.

Di norma si vedono solo le traduzioni da rileggere; "Mostra l'inglese" le fa comparire tutte:

| Etichetta | Significato |
| --- | --- |
| automatica | nessuno l'ha ancora riletta: confermala o correggila |
| da ricontrollare | l'hai scritta o confermata tu, ma poi l'italiano è cambiato |
| manca | va scritta, altrimenti il PDF in inglese non si genera |

Una traduzione corretta a mano non viene mai sovrascritta.

## Comandi

| Comando | Effetto |
| --- | --- |
| `make` | apre il modulo su `privato/`, o sull'esempio se non esiste |
| `make nuovo` | crea `privato/cv.json`, senza sovrascriverlo se c'è già |
| `make pdf` | genera tutti i PDF senza aprire il modulo |
| `make test` | esegue i test |
| `make clean` | elimina i file intermedi e tiene i PDF |

## Struttura

| File | Contenuto |
| --- | --- |
| `cv.py` | legge i dati, crea i PDF e apre il modulo |
| `segnaposto.py` | riempie i template con i dati |
| `template/` | i template pronti: `classico`, `due-colonne`, `accademico` |
| `traduci.swift` | traduzione dall'italiano all'inglese |
| `web/` | il modulo |
| `esempio/cv.json` | dati di esempio |

I dati stanno in un solo file, `cv.json`, che si può modificare anche a mano. A ogni salvataggio la versione
precedente resta in `cv.json.bak`. Git non salva `privato/`: fanne una copia di tanto in tanto.

## Consigli

Nel modulo, la scheda "Linee guida" di ogni ambito e candidatura li controlla sul CV che stai guardando, dove è
possibile. Sono avvisi: il PDF si crea comunque.

- Una pagina se hai poca esperienza, al massimo due.
- Adatta profilo e competenze a ogni annuncio, usando gli stessi termini.
- Descrivi i risultati, non solo le mansioni; usa numeri solo se sono reali.
- Non inserire codice fiscale o numero della carta d'identità.
- Foto, data di nascita e nazionalità solo se richieste. Nel Regno Unito e negli Stati Uniti si omettono.
