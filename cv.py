#!/usr/bin/env python3
"""Genera i CV in PDF a partire da cv.json e apre il modulo per compilarlo.

    python3 cv.py apri     apre il modulo nel browser
    python3 cv.py pdf      genera tutti i PDF
    python3 cv.py nuovo    crea privato/cv.json, vuoto
"""
import argparse
import collections
import copy
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import unicodedata
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

RADICE = Path(__file__).resolve().parent
LINGUE = {"it": "italian", "en": "english"}

# Generi dei campi:
#   tradotto  italiano obbligatorio, inglese tradotto in automatico
#   nome      nome proprio: l'inglese e' facoltativo, se manca si usa l'italiano
#   semplice  uguale nelle due lingue
CAMPI = {
    "voce": [
        ("titolo", "Titolo", "tradotto"),
        ("ente", "Azienda o ente", "nome"),
        ("luogo", "Luogo", "nome"),
        ("inizio", "Inizio", "semplice"),
        ("fine", "Fine", "semplice"),
        ("incorso", "In corso", "casella"),
        ("testo", "Descrizione", "tradotto"),
        ("punti", "Punti", "punti"),
        ("link", "Link", "semplice"),
    ],
    "breve": [
        ("titolo", "Titolo", "tradotto"),
        ("ente", "Ente", "nome"),
        ("data", "Data", "semplice"),
    ],
    "gruppo": [
        ("categoria", "Categoria", "tradotto"),
        ("elenco", "Elenco", "tradotto"),
    ],
    "lingua": [
        ("lingua", "Lingua", "tradotto"),
        ("livello", "Livello", "tradotto"),
        ("certificazione", "Certificazione", "tradotto"),
    ],
    "pubblicazione": [
        ("autori", "Autori", "semplice"),
        ("titolo", "Titolo", "nome"),
        ("rivista", "Rivista o convegno", "nome"),
        ("data", "Anno", "semplice"),
    ],
    "testo": [("testo", "Testo", "tradotto")],
}

# Le chiavi sono quelle di \sezione in cv.cls. Il profilo sta negli ambiti.
SEZIONI = {
    "profilo": ("Profilo", None),
    "esperienza": ("Esperienza lavorativa", "voce"),
    "istruzione": ("Istruzione e formazione", "voce"),
    "progetti": ("Progetti", "voce"),
    "competenze": ("Competenze", "gruppo"),
    "certificazioni": ("Certificazioni", "breve"),
    "corsi": ("Corsi", "breve"),
    "lingue": ("Lingue", "lingua"),
    "volontariato": ("Volontariato", "voce"),
    "pubblicazioni": ("Pubblicazioni", "pubblicazione"),
    "premi": ("Premi e riconoscimenti", "breve"),
    "interessi": ("Interessi", "testo"),
    "referenze": ("Referenze", "testo"),
    "altro": ("Altre informazioni", "gruppo"),
}

DATI = [
    ("nome", "Nome e cognome", "semplice"),
    ("email", "Email", "semplice"),
    ("telefono", "Telefono", "semplice"),
    ("citta", "Città", "tradotto"),
    ("linkedin", "LinkedIn (nome utente)", "semplice"),
    ("github", "GitHub (nome utente)", "semplice"),
    ("sito", "Sito", "semplice"),
    ("datanascita", "Data di nascita", "semplice"),
    ("nazionalita", "Nazionalità", "tradotto"),
]


class ErroreCV(Exception):
    """Errore da mostrare a chi compila il CV."""


# ---------------------------------------------------------------- Lettura e scrittura
def leggi(cartella):
    """Restituisce i dati e la loro revisione, cioe' l'impronta del file."""
    file = cartella / "cv.json"
    try:
        contenuto = file.read_bytes()
    except FileNotFoundError:
        raise ErroreCV(f"Non trovo {file.relative_to(RADICE)}. Crealo con: make nuovo")
    try:
        cv = json.loads(contenuto)
    except ValueError as errore:
        raise ErroreCV(f"{file.relative_to(RADICE)} non è scritto correttamente: {errore}")
    valida(cv)
    return cv, hashlib.sha256(contenuto).hexdigest()


def scrivi(cartella, cv):
    valida(cv)
    file = cartella / "cv.json"
    contenuto = (json.dumps(cv, ensure_ascii=False, indent=2) + "\n").encode()
    if file.exists():
        if file.read_bytes() == contenuto:
            return hashlib.sha256(contenuto).hexdigest()
        shutil.copy2(file, cartella / "cv.json.bak")
    provvisorio = cartella / "cv.json.tmp"
    provvisorio.write_bytes(contenuto)
    os.replace(provvisorio, file)
    return hashlib.sha256(contenuto).hexdigest()


def valida(cv):
    def controlla(condizione, messaggio):
        if not condizione:
            raise ErroreCV(messaggio)

    controlla(isinstance(cv, dict), "cv.json deve contenere un oggetto.")
    for chiave, tipo in (("dati", dict), ("archivio", dict), ("ambiti", list), ("candidature", list)):
        controlla(isinstance(cv.get(chiave), tipo), f"In cv.json manca \"{chiave}\" o non è del tipo giusto.")
    controlla(cv["ambiti"], "Serve almeno un ambito.")

    visti = set()
    for sezione, voci in cv["archivio"].items():
        controlla(SEZIONI.get(sezione, (None, None))[1], f"Sezione sconosciuta nell'archivio: {sezione}")
        controlla(isinstance(voci, list), f"La sezione {sezione} deve essere un elenco.")
        for voce in voci:
            controlla(isinstance(voce, dict), f"Voce non valida nella sezione {sezione}.")
            for elemento in [voce, *voce.get("punti", [])]:
                controlla(isinstance(elemento, dict) and elemento.get("id"), f"Una voce di {sezione} non ha \"id\".")
                controlla(elemento["id"] not in visti, f"L'id {elemento['id']} è usato due volte.")
                visti.add(elemento["id"])

    documenti = set()
    ambiti = {ambito.get("id") for ambito in cv["ambiti"]}
    for documento in cv["ambiti"] + cv["candidature"]:
        # L'id diventa il nome di una cartella: niente "/" o ".."
        nome = str(documento.get("id", ""))
        controlla(re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", nome), f"Id non valido: \"{nome}\"")
        controlla(nome not in documenti, f"L'id {nome} è usato due volte.")
        documenti.add(nome)
        scelte = documento if nome in ambiti else documento.get("modifiche", {})
        for sezione in scelte.get("sezioni", []):
            controlla(sezione in SEZIONI, f"Sezione sconosciuta in {nome}: {sezione}")
    for candidatura in cv["candidature"]:
        controlla(candidatura.get("ambito") in ambiti,
                  f"La candidatura {candidatura['id']} usa un ambito che non esiste.")
        lingue = candidatura.get("lingue")
        controlla(lingue and set(lingue) <= set(LINGUE), f"Scegli la lingua della candidatura {candidatura['id']}.")


def crea_privato():
    """Crea un CV vuoto con gli stessi ambiti dell'esempio, senza sovrascrivere niente."""
    cartella = RADICE / "privato"
    if (cartella / "cv.json").exists():
        raise ErroreCV("privato/cv.json esiste già: non lo modifico.")
    esempio, _ = leggi(RADICE / "esempio")
    for ambito in esempio["ambiti"]:
        ambito.update(ruolo={}, profilo={}, voci={}, punti_nascosti=[])
    cartella.mkdir(exist_ok=True)
    scrivi(cartella, {"dati": {}, "archivio": {}, "ambiti": esempio["ambiti"], "candidature": []})
    return cartella


# ---------------------------------------------------------------- Ambiti e candidature
def scelte_di(cv, id_documento):
    """Scelte complete di un ambito o di una candidatura, con le lingue da generare."""
    ambiti = {ambito["id"]: ambito for ambito in cv["ambiti"]}
    if id_documento in ambiti:
        return copy.deepcopy(ambiti[id_documento]), list(LINGUE)
    for candidatura in cv["candidature"]:
        if candidatura["id"] == id_documento:
            scelte = copy.deepcopy(ambiti[candidatura["ambito"]])
            for chiave, valore in candidatura.get("modifiche", {}).items():
                if chiave in ("voci", "foto", "anagrafica", "privacy"):
                    scelte[chiave] = {**scelte.get(chiave, {}), **valore}
                else:
                    scelte[chiave] = valore
            return scelte, candidatura["lingue"]
    raise ErroreCV(f"Non trovo il CV \"{id_documento}\".")


# ---------------------------------------------------------------- Traduzione
# Un testo tradotto e' {"it", "en", "da", "rivista"}: "da" e' l'italiano da cui viene
# l'inglese, "rivista" dice che l'inglese e' stato confermato o scritto a mano.
def testi_tradotti(cv):
    """Tutti i testi da tradurre, ovunque si trovino."""
    def campi(contenitore, elenco):
        for campo, _, genere in elenco:
            if genere == "tradotto" and isinstance(contenitore.get(campo), dict):
                yield contenitore[campo]
            elif genere == "punti":
                for punto in contenitore.get("punti", []):
                    if isinstance(punto.get("testo"), dict):
                        yield punto["testo"]

    yield from campi(cv["dati"], DATI)
    for sezione, voci in cv["archivio"].items():
        for voce in voci:
            yield from campi(voce, CAMPI[SEZIONI[sezione][1]])
    for scelte in cv["ambiti"] + [c.get("modifiche", {}) for c in cv["candidature"]]:
        for campo in ("ruolo", "profilo"):
            if isinstance(scelte.get(campo), dict):
                yield scelte[campo]


def da_tradurre(testo):
    """Vero se l'inglese manca o e' superato; mai se e' stato scritto a mano."""
    if not testo.get("it", "").strip():
        return False
    if testo.get("rivista") and testo.get("en"):
        return False
    return not testo.get("en") or testo.get("da") != testo["it"]


def completa_traduzioni(cv, traduttore):
    testi = [testo for testo in testi_tradotti(cv) if da_tradurre(testo)]
    if testi:
        for testo, inglese in zip(testi, traduttore([t["it"] for t in testi])):
            testo.update(en=inglese, da=testo["it"], rivista=False)
    return len(testi)


def programma_traduttore():
    """Compila traduci.swift al primo uso. Funziona solo su macOS 26 o successivi."""
    sorgente = RADICE / "traduci.swift"
    programma = RADICE / "build" / "traduci"
    if programma.exists() and programma.stat().st_mtime >= sorgente.stat().st_mtime:
        return programma
    if sys.platform != "darwin" or not shutil.which("swiftc"):
        raise ErroreCV("La traduzione automatica richiede macOS 26 e gli strumenti di sviluppo di Apple.")
    print("Preparo il traduttore, solo la prima volta...", flush=True)
    programma.parent.mkdir(exist_ok=True)
    esito = subprocess.run(["swiftc", "-O", str(sorgente), "-o", str(programma)], capture_output=True, text=True)
    if esito.returncode:
        raise ErroreCV("La traduzione automatica non è disponibile su questo computer.")
    return programma


def esegui_traduttore(argomenti, ingresso=""):
    try:
        esito = subprocess.run([str(programma_traduttore()), *argomenti], input=ingresso,
                               capture_output=True, text=True, encoding="utf-8", timeout=90)
    except (OSError, subprocess.TimeoutExpired):
        raise ErroreCV("Il traduttore di macOS non risponde.")
    if esito.returncode:
        raise ErroreCV(esito.stderr.strip() or "Traduzione non riuscita.")
    return esito.stdout


def traduci(testi):
    return json.loads(esegui_traduttore([], json.dumps(testi)))


# ---------------------------------------------------------------- Da testo a LaTeX
SPECIALI = {
    "\\": r"\textbackslash{}", "{": r"\{", "}": r"\}", "&": r"\&", "%": r"\%", "$": r"\$",
    "#": r"\#", "_": r"\_", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}",
    '"': r"\textquotedbl{}", "`": r"\textasciigrave{}",
}


def latex(testo):
    """Testo normale -> LaTeX. Gli a capo diventano nuovi paragrafi."""
    testo = unicodedata.normalize("NFC", str(testo or ""))
    righe = []
    for riga in testo.splitlines():
        riga = "".join(c for c in riga if c.isspace() or unicodedata.category(c)[0] != "C")
        riga = " ".join(riga.split())
        if riga:
            righe.append("".join(SPECIALI.get(c, c) for c in riga))
    return r"\par ".join(righe)


def contatto(valore, nome, prefisso=""):
    """Email, sito e nomi utente: cv.cls li usa anche come link, quindi vanno lasciati intatti."""
    valore = re.sub(r"^https?://", "", str(valore or "").strip())
    if prefisso:
        valore = re.sub(r"^(www\.)?" + re.escape(prefisso), "", valore)
    valore = valore.rstrip("/")
    if re.search(r'[\\{}%#$^~"\s]', valore):
        raise ErroreCV(f"{nome}: \"{valore}\" contiene spazi o caratteri non ammessi.")
    return valore


def collegamento(indirizzo):
    indirizzo = indirizzo.strip()
    if not re.match(r"https?://", indirizzo):
        indirizzo = "https://" + indirizzo
    if re.search(r'[\\{}^"\s]', indirizzo):
        raise ErroreCV(f"Il link \"{indirizzo}\" contiene spazi o caratteri non ammessi.")
    mostrato = latex(re.sub(r"^https?://(www\.)?", "", indirizzo).rstrip("/"))
    return r"\href{%s}{%s}" % (re.sub(r"([%#])", r"\\\1", indirizzo), mostrato)


class Generatore:
    """Scrive il .tex di un CV in una lingua."""

    def __init__(self, cv, id_documento, lingua, cartella):
        self.cv = cv
        self.lingua = lingua
        self.cartella = cartella
        self.scelte, _ = scelte_di(cv, id_documento)
        self.mancanti = []
        self.da_rivedere = []

    def testo(self, contenitore, campo, dove, genere="tradotto", rif=None):
        valore = contenitore.get(campo) or {}
        italiano = valore.get("it", "").strip()
        if self.lingua == "it":
            return latex(italiano)
        inglese = valore.get("en", "").strip()
        if genere == "nome":
            return latex(inglese or italiano)
        if not italiano and not inglese:
            return ""
        if not inglese:
            self.mancanti.append(f"{dove}: {italiano[:60]}")
        elif not valore.get("rivista") or valore.get("da") != valore.get("it"):
            self.da_rivedere.append({"dove": dove, "it": italiano, "en": inglese, **(rif or {})})
        return latex(inglese)

    def attivo(self, opzione):
        return bool(self.scelte.get(opzione, {}).get(self.lingua))

    def genera(self):
        dati = self.cv["dati"]
        if not str(dati.get("nome", "")).strip():
            raise ErroreCV("Scrivi nome e cognome in \"I miei dati\".")
        opzioni = LINGUE[self.lingua]
        righe = []
        if self.attivo("foto"):
            foto = trova_foto(self.cartella)
            if not foto:
                raise ErroreCV("Hai scelto di inserire la foto, ma non l'hai ancora caricata.")
            opzioni += ",foto"
            righe.append(r"\foto{%s}" % foto.relative_to(RADICE).as_posix())

        rif = {"sezione": "dati"}
        righe += [
            r"\nome{%s}" % latex(dati["nome"]),
            r"\ruolo{%s}" % self.testo(self.scelte, "ruolo", "Ruolo", rif={"sezione": "scelte"}),
            r"\email{%s}" % contatto(dati.get("email"), "Email"),
            r"\telefono{%s}" % latex(dati.get("telefono")),
            r"\citta{%s}" % self.testo(dati, "citta", "Città", rif=rif),
            r"\linkedin{%s}" % contatto(dati.get("linkedin"), "LinkedIn", "linkedin.com/in/"),
            r"\github{%s}" % contatto(dati.get("github"), "GitHub", "github.com/"),
            r"\sito{%s}" % contatto(dati.get("sito"), "Sito"),
        ]
        if self.attivo("anagrafica"):
            righe += [
                r"\datanascita{%s}" % latex(dati.get("datanascita")),
                r"\nazionalita{%s}" % self.testo(dati, "nazionalita", "Nazionalità", rif=rif),
            ]
        corpo = [self.sezione(chiave) for chiave in self.scelte.get("sezioni", [])]
        if self.attivo("privacy"):
            corpo.append("\\privacy\n")
        if self.mancanti:
            raise ErroreCV("Manca l'inglese in:\n" + "\n".join(self.mancanti))
        return "\n".join([
            "% File generato da cv.py: non modificarlo, le modifiche andrebbero perse.",
            r"\documentclass[%s]{cv}" % opzioni, *righe, "",
            r"\begin{document}", r"\intestazione", "",
            *[parte for parte in corpo if parte],
            r"\end{document}", "",
        ])

    def sezione(self, chiave):
        titolo, tipo = SEZIONI[chiave]
        if chiave == "profilo":
            contenuto = self.testo(self.scelte, "profilo", titolo, rif={"sezione": "scelte"})
        else:
            scelti = set(self.scelte.get("voci", {}).get(chiave, []))
            voci = [voce for voce in self.cv["archivio"].get(chiave, []) if voce["id"] in scelti]
            pezzi = [getattr(self, "_" + tipo)(voce, titolo, {"sezione": chiave, "id": voce["id"]}) for voce in voci]
            contenuto = "\n".join(pezzo for pezzo in pezzi if pezzo)
            if tipo == "pubblicazione" and contenuto:
                contenuto = "\\begin{itemize}\n%s\n\\end{itemize}" % contenuto
        return "\\sezione{%s}\n%s\n" % (chiave, contenuto) if contenuto else ""

    def _voce(self, voce, dove, rif):
        titolo = self.testo(voce, "titolo", dove, rif=rif)
        inizio = latex(voce.get("inizio"))
        fine = r"\incorso" if voce.get("incorso") else latex(voce.get("fine"))
        date = " -- ".join(data for data in (inizio, fine) if data)
        righe = [r"\begin{voce}{%s}{%s}{%s}{%s}" % (
            titolo, self.testo(voce, "ente", dove, "nome"), self.testo(voce, "luogo", dove, "nome"), date)]
        descrizione = self.testo(voce, "testo", f"{dove}, descrizione", rif=rif)
        if descrizione:
            righe.append("  " + descrizione)
        nascosti = set(self.scelte.get("punti_nascosti", []))
        punti = [self.testo(punto, "testo", dove, rif=rif)
                 for punto in voce.get("punti", []) if punto["id"] not in nascosti]
        if str(voce.get("link") or "").strip():
            punti.append("Link: " + collegamento(voce["link"]))
        punti = [r"    \item {%s}" % punto for punto in punti if punto]
        if punti:
            righe += [r"  \begin{itemize}", *punti, r"  \end{itemize}"]
        return "\n".join([*righe, "\\end{voce}\n"]) if titolo else ""

    def _breve(self, voce, dove, rif):
        titolo = self.testo(voce, "titolo", dove, rif=rif)
        return r"\vocebreve{%s}{%s}{%s}" % (
            titolo, self.testo(voce, "ente", dove, "nome"), latex(voce.get("data"))) if titolo else ""

    def _gruppo(self, voce, dove, rif):
        categoria = self.testo(voce, "categoria", dove, rif=rif)
        elenco = self.testo(voce, "elenco", dove, rif=rif)
        return r"\competenza{%s}{%s}" % (categoria, elenco) if categoria else (elenco and elenco + r"\par")

    def _lingua(self, voce, dove, rif):
        campi = tuple(self.testo(voce, campo, dove, rif=rif) for campo in ("lingua", "livello", "certificazione"))
        return r"\lingua{%s}{%s}{%s}" % campi if campi[0] else ""

    def _pubblicazione(self, voce, dove, rif):
        titolo = self.testo(voce, "titolo", dove, "nome")
        parti = [latex(voce.get("autori")), titolo and r"\textit{%s}" % titolo,
                 self.testo(voce, "rivista", dove, "nome"), latex(voce.get("data"))]
        return r"  \item {%s.}" % ", ".join(parte for parte in parti if parte) if titolo else ""

    def _testo(self, voce, dove, rif):
        testo = self.testo(voce, "testo", dove, rif=rif)
        return testo and testo + r"\par"


# ---------------------------------------------------------------- PDF
def trova_foto(cartella):
    for nome in ("foto.jpg", "foto.jpeg", "foto.png"):
        if (cartella / nome).exists():
            return cartella / nome
    return None


def file_pdf(cartella, cv, id_documento, lingua):
    nome = unicodedata.normalize("NFKD", str(cv["dati"].get("nome", ""))).encode("ascii", "ignore").decode()
    nome = "_".join(re.findall(r"[A-Za-z0-9]+", nome)) or "Curriculum"
    return cartella / "pdf" / id_documento / f"{nome}_CV_{lingua}.pdf"


def errore_latex(registro):
    carattere = re.search(r"Unicode character (\S+)", registro)
    if carattere:
        return f"Il carattere \"{carattere[1]}\" non si può stampare nel CV: toglilo o sostituiscilo."
    mancante = re.search(r"File `([^']+)' not found", registro)
    if mancante:
        return f"Nella distribuzione TeX manca il file {mancante[1]}."
    riga = re.search(r"^(?:!|\S+:\d+:) (.+)$", registro, re.M)
    return "LaTeX non è riuscito a creare il PDF" + (f": {riga[1]}" if riga else ".")


# Lo stesso CV non va compilato due volte insieme; CV diversi si'.
blocchi_latex = collections.defaultdict(threading.Lock)


def crea_pdf(cartella, cv, id_documento, lingua):
    generatore = Generatore(cv, id_documento, lingua, cartella)
    sorgente = generatore.genera()
    if not shutil.which("latexmk"):
        raise ErroreCV("Non trovo latexmk: installa MacTeX o TeX Live.")
    # Percorsi relativi alla cartella principale: LaTeX trova cv.cls e non incontra spazi.
    build = (cartella / "build").relative_to(RADICE)
    base = build / f"{id_documento}-{lingua}"
    with blocchi_latex[str(base)]:
        (RADICE / build).mkdir(exist_ok=True)
        (RADICE / f"{base}.tex").write_text(sorgente, encoding="utf-8")
        try:
            esito = subprocess.run(
                ["latexmk", "-pdf", "-interaction=nonstopmode", "-halt-on-error",
                 "-latexoption=-no-shell-escape", f"-outdir={build.as_posix()}", f"{base.as_posix()}.tex"],
                cwd=RADICE, capture_output=True, timeout=180,
                env={**os.environ, "max_print_line": "10000"})  # righe del registro mai spezzate
        except subprocess.TimeoutExpired:
            raise ErroreCV("LaTeX ci sta mettendo troppo: generazione interrotta.")
        log = RADICE / f"{base}.log"
        registro = log.read_text(encoding="utf-8", errors="replace") if log.exists() else ""
        if esito.returncode:
            raise ErroreCV(errore_latex(registro))
        destinazione = file_pdf(cartella, cv, id_documento, lingua)
        destinazione.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(RADICE / f"{base}.pdf", destinazione)
    pagine = re.search(r"Output written on .*?\((\d+) page", registro, re.S)
    return {
        "file": destinazione.relative_to(RADICE).as_posix(),
        "pagine": int(pagine[1]) if pagine else None,
        "da_rivedere": generatore.da_rivedere,
    }


def crea_tutti(cartella):
    cv, _ = leggi(cartella)
    try:
        if completa_traduzioni(cv, traduci):
            scrivi(cartella, cv)
    except ErroreCV as errore:
        print(f"Attenzione: {errore}")

    def crea(lavoro):
        try:
            return crea_pdf(cartella, cv, *lavoro)
        except ErroreCV as errore:
            return errore

    lavori = [(documento["id"], lingua) for documento in cv["ambiti"] + cv["candidature"]
              for lingua in scelte_di(cv, documento["id"])[1]]
    errori = 0
    with ThreadPoolExecutor(min(4, os.cpu_count() or 1)) as gruppo:
        for (nome, lingua), esito in zip(lavori, gruppo.map(crea, lavori)):
            if isinstance(esito, ErroreCV):
                errori += 1
                print(f"ERRORE {nome} ({lingua}): {esito}")
                continue
            note = f", traduzioni da rivedere: {len(esito['da_rivedere'])}" if esito["da_rivedere"] else ""
            print(f"{esito['file']} ({esito['pagine']} pag.{note})")
    return errori


# ---------------------------------------------------------------- Modulo nel browser
PAGINE = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
}
PESI = {"/font/regular": "FiraSans-Regular.otf", "/font/bold": "FiraSans-SemiBold.otf"}
LIMITE = 20 * 1024 * 1024


def trova_font():
    """Il modulo usa lo stesso carattere del CV, preso dalla distribuzione TeX."""
    trovati = {}
    for indirizzo, nome in PESI.items():
        try:
            esito = subprocess.run(["kpsewhich", nome], capture_output=True, text=True, timeout=10)
        except (OSError, subprocess.TimeoutExpired):
            break
        if esito.stdout.strip():
            trovati[indirizzo] = Path(esito.stdout.strip())
    return trovati


class Conflitto(ErroreCV):
    pass


class Gestore(BaseHTTPRequestHandler):
    cartella = None
    font = {}
    blocco = threading.Lock()

    def log_message(self, *_):
        pass

    def rispondi(self, corpo, tipo="application/json; charset=utf-8", stato=200):
        if not isinstance(corpo, bytes):
            corpo = json.dumps(corpo, ensure_ascii=False).encode()
        self.send_response(stato)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(corpo)

    def consentita(self):
        """Solo il modulo puo' usare il server, non altri siti aperti nel browser."""
        porta = self.server.server_address[1]
        ospiti = {f"127.0.0.1:{porta}", f"localhost:{porta}"}
        origine = self.headers.get("Origin")
        return self.headers.get("Host") in ospiti and (
            origine is None or origine in {f"http://{ospite}" for ospite in ospiti})

    def gestisci(self, azione):
        if not self.consentita():
            self.close_connection = True
            return self.rispondi({"errore": "Richiesta non consentita."}, stato=403)
        try:
            azione(unquote(urlsplit(self.path).path))
        except Conflitto as errore:
            self.rispondi({"errore": str(errore)}, stato=409)
        except ErroreCV as errore:
            self.rispondi({"errore": str(errore)}, stato=400)
        except (KeyError, TypeError, ValueError, AttributeError) as errore:
            self.rispondi({"errore": f"Dati non validi: {errore!r}"}, stato=400)

    def do_GET(self):
        self.gestisci(self.leggi_risorsa)

    def do_POST(self):
        self.gestisci(self.esegui)

    def leggi_risorsa(self, percorso):
        if percorso in PAGINE:
            nome, tipo = PAGINE[percorso]
            return self.rispondi((RADICE / "web" / nome).read_bytes(), tipo)
        if percorso in self.font:
            return self.rispondi(self.font[percorso].read_bytes(), "font/otf")
        if percorso == "/api/cv":
            return self.rispondi(self.tutto())
        if percorso == "/foto" and trova_foto(self.cartella):
            foto = trova_foto(self.cartella)
            return self.rispondi(foto.read_bytes(), "image/png" if foto.suffix == ".png" else "image/jpeg")
        pdf = re.fullmatch(r"/pdf/([a-z0-9-]+)/(it|en)/[^/]+\.pdf", percorso)
        if pdf:
            file = file_pdf(self.cartella, leggi(self.cartella)[0], pdf[1], pdf[2])
            if file.exists():
                return self.rispondi(file.read_bytes(), "application/pdf")
        self.rispondi({"errore": "Pagina non trovata."}, stato=404)

    def esegui(self, percorso):
        lunghezza = int(self.headers.get("Content-Length") or 0)
        if lunghezza > LIMITE:
            self.close_connection = True
            raise ErroreCV("Il file è troppo grande.")
        corpo = self.rfile.read(lunghezza)
        if percorso == "/api/foto":
            return self.salva_foto(corpo)
        if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
            raise ErroreCV("Richiesta non valida.")
        richiesta = json.loads(corpo or b"{}")
        if percorso == "/api/salva":
            with self.blocco:
                if leggi_revisione(self.cartella) != richiesta["revisione"]:
                    raise Conflitto("cv.json è stato modificato altrove dopo l'apertura di questa pagina.")
                return self.rispondi({"revisione": scrivi(self.cartella, richiesta["cv"])})
        if percorso == "/api/traduci":
            return self.rispondi({"traduzioni": traduci([str(testo) for testo in richiesta["testi"]])})
        if percorso == "/api/pdf":
            cv, _ = leggi(self.cartella)
            if richiesta["lingua"] not in LINGUE:
                raise ErroreCV("Lingua sconosciuta.")
            esito = crea_pdf(self.cartella, cv, richiesta["id"], richiesta["lingua"])
            esito["url"] = f"/pdf/{richiesta['id']}/{richiesta['lingua']}/{Path(esito['file']).name}"
            return self.rispondi(esito)
        if percorso == "/api/nuovo":
            with self.blocco:
                Gestore.cartella = crea_privato()
            return self.rispondi(self.tutto())
        self.rispondi({"errore": "Pagina non trovata."}, stato=404)

    def tutto(self):
        cv, revisione = leggi(self.cartella)
        try:
            esegui_traduttore(["stato"])
            traduttore = ""
        except ErroreCV as errore:
            traduttore = str(errore)
        return {
            "cv": cv, "revisione": revisione, "foto": bool(trova_foto(self.cartella)),
            "esempio": self.cartella.name == "esempio", "problema_traduttore": traduttore,
            "schema": {
                "dati": DATI, "campi": CAMPI,
                "sezioni": {chiave: {"titolo": titolo, "tipo": tipo} for chiave, (titolo, tipo) in SEZIONI.items()},
            },
        }

    def salva_foto(self, corpo):
        if corpo.startswith(b"\xff\xd8\xff"):
            nome = "foto.jpg"
        elif corpo.startswith(b"\x89PNG\r\n\x1a\n"):
            nome = "foto.png"
        else:
            raise ErroreCV("La foto deve essere un file JPG o PNG.")
        vecchia = trova_foto(self.cartella)
        if vecchia:
            os.replace(vecchia, self.cartella / f"foto-precedente{vecchia.suffix}")
        (self.cartella / nome).write_bytes(corpo)
        self.rispondi({"foto": True})


def leggi_revisione(cartella):
    return hashlib.sha256((cartella / "cv.json").read_bytes()).hexdigest()


def apri(cartella, porta, browser=True):
    leggi(cartella)
    Gestore.cartella = cartella
    Gestore.font = trova_font()
    try:
        programma_traduttore()
    except ErroreCV as errore:
        print(errore)
    try:
        server = ThreadingHTTPServer(("127.0.0.1", porta), Gestore)
    except OSError:
        server = ThreadingHTTPServer(("127.0.0.1", 0), Gestore)
    indirizzo = f"http://127.0.0.1:{server.server_address[1]}/"
    print(f"Modulo aperto su {indirizzo}\nPer chiudere: Ctrl+C", flush=True)
    if browser:
        webbrowser.open(indirizzo)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print()


def main():
    analizzatore = argparse.ArgumentParser(description="Genera i CV in PDF.")
    analizzatore.add_argument("comando", choices=["apri", "pdf", "nuovo"])
    analizzatore.add_argument("--cartella", choices=["privato", "esempio"],
                              help="predefinita: privato, se esiste, altrimenti esempio")
    analizzatore.add_argument("--porta", type=int, default=8765)
    analizzatore.add_argument("--senza-browser", action="store_true")
    argomenti = analizzatore.parse_args()
    nome = argomenti.cartella or ("privato" if (RADICE / "privato" / "cv.json").exists() else "esempio")
    try:
        if argomenti.comando == "nuovo":
            print(f"Creato {crea_privato().name}/cv.json. Ora esegui: make")
        elif argomenti.comando == "pdf":
            sys.exit(1 if crea_tutti(RADICE / nome) else 0)
        else:
            apri(RADICE / nome, argomenti.porta, not argomenti.senza_browser)
    except ErroreCV as errore:
        sys.exit(str(errore))


if __name__ == "__main__":
    main()
