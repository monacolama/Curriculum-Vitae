# Curriculum Vitae

Un curriculum a colonna singola, in italiano e in inglese, da compilare nel browser e adattare a ogni
annuncio. Si scrive testo normale, solo in italiano: l'inglese viene tradotto in automatico e il PDF lo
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
2. **Ambiti**: un'impostazione per ogni tipo di lavoro. Scegli ruolo, testo del profilo, voci da mostrare e ordine.
3. **Candidature**: per ogni annuncio premi "Nuova candidatura", scegli l'ambito, la lingua e se inserire la foto.
   Quello che ritocchi lì vale solo per quell'annuncio.

I PDF finiscono in `privato/pdf/`, in una cartella per ogni ambito e candidatura.

## Traduzione in inglese

Usa il traduttore di macOS (dalla versione 26), che lavora senza Internet: i dati non escono dal computer.
Servono gli strumenti di sviluppo di Apple (`xcode-select --install`) e le lingue scaricate in Impostazioni di
Sistema > Generali > Lingua e zona > Lingue di traduzione. Su altri sistemi l'inglese si scrive a mano.

Le traduzioni da rileggere sono evidenziate in giallo:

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
| `cv.py` | legge i dati, scrive il LaTeX, crea i PDF e apre il modulo |
| `traduci.swift` | traduzione dall'italiano all'inglese |
| `web/` | il modulo |
| `cv.cls` | stile del CV; i colori si cambiano all'inizio del file |
| `esempio/cv.json` | dati di esempio |

I dati stanno in un solo file, `cv.json`, che si può modificare anche a mano. A ogni salvataggio la versione
precedente resta in `cv.json.bak`. Git non salva `privato/`: fanne una copia di tanto in tanto.

## Consigli

- Una pagina se hai poca esperienza, al massimo due.
- Adatta profilo e competenze a ogni annuncio, usando gli stessi termini.
- Descrivi i risultati, non solo le mansioni; usa numeri solo se sono reali.
- Non inserire codice fiscale o numero della carta d'identità.
- Foto, data di nascita e nazionalità solo se richieste. Nel Regno Unito e negli Stati Uniti si omettono.
