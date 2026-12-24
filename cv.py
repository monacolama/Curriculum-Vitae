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
import io
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import unicodedata
import webbrowser
import zipfile
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlsplit

from segnaposto import CAMPI as SEGNAPOSTO, CAMPO, RIGA, ErroreTemplate, Template

RADICE = Path(__file__).resolve().parent
LINGUE = {"it": "italian", "en": "english"}
PREDEFINITO = "classico"  # il template di chi non ne ha scelto uno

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

# Titolo, tipo delle voci e titolo inglese. Il profilo non ha voci: sta negli ambiti.
SEZIONI = {
    "profilo": ("Profilo", None, "Profile"),
    "esperienza": ("Esperienza lavorativa", "voce", "Work experience"),
    "istruzione": ("Istruzione e formazione", "voce", "Education"),
    "progetti": ("Progetti", "voce", "Projects"),
    "competenze": ("Competenze", "gruppo", "Skills"),
    "certificazioni": ("Certificazioni", "breve", "Certifications"),
    "corsi": ("Corsi", "breve", "Courses"),
    "lingue": ("Lingue", "lingua", "Languages"),
    "volontariato": ("Volontariato", "voce", "Volunteering"),
    "pubblicazioni": ("Pubblicazioni", "pubblicazione", "Publications"),
    "premi": ("Premi e riconoscimenti", "breve", "Awards"),
    "interessi": ("Interessi", "testo", "Interests"),
    "referenze": ("Referenze", "testo", "References"),
    "altro": ("Altre informazioni", "gruppo", "Additional information"),
}

PRIVACY = {
    "it": "Autorizzo il trattamento dei dati personali contenuti nel presente curriculum ai sensi del D.Lgs. 196/2003, "
          "come modificato dal D.Lgs. 101/2018, e del Regolamento (UE) 2016/679 (GDPR), ai fini della ricerca e "
          "selezione del personale.",
    "en": "I authorise the processing of the personal data contained in this CV under Italian Legislative Decree "
          "196/2003, as amended by Legislative Decree 101/2018, and Regulation (EU) 2016/679 (GDPR), for recruitment "
          "purposes.",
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


# Gli id diventano nomi di cartelle: niente "/" o "..".
ID = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")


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
        nome = str(documento.get("id", ""))
        controlla(ID.fullmatch(nome), f"Id non valido: \"{nome}\"")
        controlla(nome not in documenti, f"L'id {nome} è usato due volte.")
        documenti.add(nome)
        scelte = documento if nome in ambiti else documento.get("modifiche", {})
        for sezione in scelte.get("sezioni", []):
            controlla(sezione in SEZIONI, f"Sezione sconosciuta in {nome}: {sezione}")
        controlla(ID.fullmatch(str(scelte.get("template", PREDEFINITO))), f"Template non valido in {nome}.")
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
    return r"\endgraf ".join(righe)  # come \par, ma ammesso anche negli argomenti dei comandi


def contatto(valore, nome, prefisso=""):
    """Email, sito e nomi utente: i template li usano anche come link: niente spazi o caratteri speciali."""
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
    """Prepara i dati di un CV in una lingua, gia' scritti in LaTeX, per riempire un template."""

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

    def scegli(self, italiano, inglese):
        return italiano if self.lingua == "it" else inglese

    def dati(self):
        """I valori dei segnaposto: i nomi sono quelli di segnaposto.CAMPI."""
        dati = self.cv["dati"]
        if not str(dati.get("nome", "")).strip():
            raise ErroreCV("Scrivi nome e cognome in \"I miei dati\".")
        foto = trova_foto(self.cartella) if self.attivo("foto") else None
        if self.attivo("foto") and not foto:
            raise ErroreCV("Hai scelto di inserire la foto, ma non l'hai ancora caricata.")

        rif = {"sezione": "dati"}
        anagrafica = self.attivo("anagrafica")
        valori = {
            "nome": latex(dati["nome"]),
            "ruolo": self.testo(self.scelte, "ruolo", "Ruolo", rif={"sezione": "scelte"}),
            "email": latex(contatto(dati.get("email"), "Email")),
            "telefono": latex(dati.get("telefono")),
            "citta": self.testo(dati, "citta", "Città", rif=rif),
            "linkedin": latex(contatto(dati.get("linkedin"), "LinkedIn", "linkedin.com/in/")),
            "github": latex(contatto(dati.get("github"), "GitHub", "github.com/")),
            "sito": latex(contatto(dati.get("sito"), "Sito")),
            "datanascita": latex(dati.get("datanascita")) if anagrafica else "",
            "nazionalita": self.testo(dati, "nazionalita", "Nazionalità", rif=rif) if anagrafica else "",
            "foto": foto.name if foto else "",
            "privacy": latex(PRIVACY[self.lingua]) if self.attivo("privacy") else "",
            "lingua": self.lingua, "babel": LINGUE[self.lingua],
            "italiano": self.lingua == "it", "inglese": self.lingua == "en",
        }
        valori["contatti"] = [
            {"etichetta": etichetta, "valore": mostrato + valori[campo], "url": indirizzo and indirizzo + valori[campo]}
            for campo, etichetta, mostrato, indirizzo in (
                ("email", "Email", "", "mailto:"),
                ("telefono", self.scegli("Telefono", "Phone"), "", ""),
                ("citta", self.scegli("Città", "City"), "", ""),
                ("linkedin", "LinkedIn", "linkedin.com/in/", "https://www.linkedin.com/in/"),
                ("github", "GitHub", "github.com/", "https://github.com/"),
                ("sito", self.scegli("Sito", "Website"), "", "https://"),
                ("datanascita", self.scegli("Data di nascita", "Date of birth"), "", ""),
                ("nazionalita", self.scegli("Nazionalità", "Nationality"), "", ""),
            ) if valori[campo]]
        sezioni = [self.sezione(chiave) for chiave in self.scelte.get("sezioni", [])]
        valori["sezioni"] = [sezione for sezione in sezioni if sezione["voci"]]
        if self.mancanti:
            raise ErroreCV("Manca l'inglese in:\n" + "\n".join(self.mancanti))
        return valori

    def sezione(self, chiave):
        titolo, tipo, inglese = SEZIONI[chiave]
        if chiave == "profilo":
            voci = [{"testo": self.testo(self.scelte, "profilo", titolo, rif={"sezione": "scelte"})}]
        else:
            scelti = set(self.scelte.get("voci", {}).get(chiave, []))
            voci = [getattr(self, "_" + tipo)(voce, titolo, {"sezione": chiave, "id": voce["id"]})
                    for voce in self.cv["archivio"].get(chiave, []) if voce["id"] in scelti]
        return {"chiave": chiave, "sezione": self.scegli(titolo, inglese),
                "voci": [self.completa(voce) for voce in voci if voce.get("titolo") or voce.get("testo")]}

    @staticmethod
    def completa(voce):
        """Tutti i tipi di voce hanno gli stessi campi: a un template basta un solo formato."""
        voce = {campo: voce.get(campo, "") for campo in ("titolo", "ente", "luogo", "inizio", "fine", "testo", "link")} | {
            "punti": [{"punto": punto} for punto in voce.get("punti", [])]}
        voce["dove"] = ", ".join(parte for parte in (voce["ente"], voce["luogo"]) if parte)
        voce["date"] = " -- ".join(data for data in (voce["inizio"], voce["fine"]) if data)
        return voce

    def _voce(self, voce, dove, rif):
        titolo = self.testo(voce, "titolo", dove, rif=rif)
        if not titolo:
            return {}
        nascosti = set(self.scelte.get("punti_nascosti", []))
        punti = [self.testo(punto, "testo", dove, rif=rif)
                 for punto in voce.get("punti", []) if punto["id"] not in nascosti]
        return {
            "titolo": titolo,
            "ente": self.testo(voce, "ente", dove, "nome"), "luogo": self.testo(voce, "luogo", dove, "nome"),
            "inizio": latex(voce.get("inizio")),
            "fine": self.scegli("in corso", "present") if voce.get("incorso") else latex(voce.get("fine")),
            "testo": self.testo(voce, "testo", f"{dove}, descrizione", rif=rif),
            "punti": [punto for punto in punti if punto],
            "link": collegamento(voce["link"]) if str(voce.get("link") or "").strip() else "",
        }

    def _breve(self, voce, dove, rif):
        titolo = self.testo(voce, "titolo", dove, rif=rif)
        return {"titolo": titolo, "ente": self.testo(voce, "ente", dove, "nome"),
                "fine": latex(voce.get("data"))} if titolo else {}

    def _gruppo(self, voce, dove, rif):
        return {"titolo": self.testo(voce, "categoria", dove, rif=rif), "testo": self.testo(voce, "elenco", dove, rif=rif)}

    def _lingua(self, voce, dove, rif):
        lingua, livello, certificazione = (
            self.testo(voce, campo, dove, rif=rif) for campo in ("lingua", "livello", "certificazione"))
        livello = " ".join(parte for parte in (livello, certificazione and f"({certificazione})") if parte)
        return {"titolo": lingua, "testo": livello} if lingua else {}

    def _pubblicazione(self, voce, dove, rif):
        titolo = self.testo(voce, "titolo", dove, "nome")
        return {"titolo": titolo, "ente": self.testo(voce, "rivista", dove, "nome"),
                "fine": latex(voce.get("data")), "testo": latex(voce.get("autori"))} if titolo else {}

    def _testo(self, voce, dove, rif):
        return {"testo": self.testo(voce, "testo", dove, rif=rif)}


# ---------------------------------------------------------------- Linee guida
# Codice fiscale (con l'omocodia alcune cifre diventano lettere) e carta d'identita', elettronica o cartacea.
CIFRA = "[0-9LMNPQRSTUV]"
DOCUMENTO = re.compile(rf"\b(?:(?i:[A-Z]{{6}}{CIFRA}{{2}}[A-EHLMPR-T]{CIFRA}{{2}}[A-Z]{CIFRA}{{3}}[A-Z])"
                       r"|C[A-Z][0-9]{5}[A-Z]{2}|[A-Z]{2} ?[0-9]{7})\b")


def linea_guida(stato, titolo, testo, vai=None):
    """Stato: ok, promemoria o attenzione. `vai` e' [testo del pulsante, scheda, sezione]."""
    return {"stato": stato, "titolo": titolo, "testo": testo, "vai": vai}


def guida_lunghezza(pagine):
    titolo = "Una pagina, al massimo due"
    if pagine == 1:
        return linea_guida("ok", titolo, "Il CV sta in una pagina.")
    if pagine and pagine > 2:
        return linea_guida("attenzione", titolo, f"Il CV è di {pagine} pagine: togli qualche voce.",
                           ["Scegli le voci", "contenuti", None])
    return linea_guida("promemoria", titolo, "Due pagine vanno bene se hai molto da raccontare. Con poca esperienza "
                                             "è meglio una sola.", ["Scegli le voci", "contenuti", None])


def linee_guida(cv, id_documento, lingua, dati):
    """Consigli controllati su quello che finisce nel PDF. `dati` viene da Generatore.dati()."""
    sezioni = {sezione["chiave"]: sezione for sezione in dati["sezioni"]}
    return [guida_annuncio(cv, id_documento, sezioni), guida_risultati(sezioni),
            guida_documenti(dati, sezioni), guida_personali(dati, lingua)]


def guida_annuncio(cv, id_documento, sezioni):
    titolo = "Adatta profilo e competenze all'annuncio"
    termini = "Usa gli stessi termini dell'annuncio."
    candidatura = next((c for c in cv["candidature"] if c["id"] == id_documento), None)
    if not candidatura:
        return linea_guida("promemoria", titolo, f"Si fa in ogni candidatura, partendo da questo ambito. {termini}")
    modifiche = candidatura.get("modifiche", {})
    adattate = {"profilo": "profilo" in modifiche, "competenze": "competenze" in modifiche.get("voci", {})}
    presenti = [chiave for chiave in adattate if chiave in sezioni]
    uguali = [chiave for chiave in presenti if not adattate[chiave]]
    if not presenti:
        return linea_guida("promemoria", titolo, "In questo CV non ci sono né il profilo né le competenze: valuta se "
                                                 "aggiungerli.", ["Vai ai contenuti", "contenuti", None])
    if not uguali:
        return linea_guida("ok", titolo, f"Li hai adattati a questa candidatura. {termini}")
    nomi = {"profilo": "il profilo", "competenze": "le competenze"}
    return linea_guida("attenzione" if uguali == presenti else "promemoria", titolo,
                       f"Come nell'ambito: {' e '.join(nomi[chiave] for chiave in uguali)}. {termini}",
                       [f"Modifica {nomi[uguali[0]]}", "contenuti", uguali[0]])


def guida_risultati(sezioni):
    titolo = "Descrivi i risultati, non solo le mansioni"
    chiavi = [chiave for chiave in ("esperienza", "progetti", "volontariato") if chiave in sezioni]
    testi = [testo for chiave in chiavi for voce in sezioni[chiave]["voci"]
             for testo in (voce["testo"], *(punto["punto"] for punto in voce["punti"]))]
    if any(re.search(r"\d", testo) for testo in testi):
        return linea_guida("ok", titolo, "C'è almeno un numero nelle descrizioni: controlla che sia reale.")
    return linea_guida("promemoria", titolo, "Nelle descrizioni non ci sono numeri: aggiungine solo se sono reali.",
                       ["Modifica i testi", "dati", chiavi[0]] if chiavi else None)


def guida_documenti(dati, sezioni):
    titolo = "Niente codice fiscale o carta d'identità"
    trovati = []
    if any(DOCUMENTO.search(contatto["valore"]) for contatto in dati["contatti"]) or DOCUMENTO.search(dati["nome"]):
        trovati.append(("Contatti e foto", ["Correggi", "dati", ""]))
    if DOCUMENTO.search(dati["ruolo"]):
        trovati.append(("Ruolo", ["Correggi", "contenuti", "ruolo"]))
    for chiave, sezione in sezioni.items():
        testi = [testo for voce in sezione["voci"] for campo, testo in voce.items() if campo not in ("link", "punti")]
        testi += [punto["punto"] for voce in sezione["voci"] for punto in voce["punti"]]
        if any(map(DOCUMENTO.search, testi)):
            trovati.append((SEZIONI[chiave][0], ["Correggi", "contenuti" if chiave == "profilo" else "dati", chiave]))
    if not trovati:
        return linea_guida("ok", titolo, "Non ne ho trovati.")
    return linea_guida("attenzione", titolo, f"Sembra che ce ne sia uno in: {', '.join(nome for nome, _ in trovati)}. "
                                             "Nel CV non servono.", trovati[0][1])


def guida_personali(dati, lingua):
    titolo = "Foto, data di nascita e nazionalità solo se richieste"
    nomi = {"foto": "foto", "datanascita": "data di nascita", "nazionalita": "nazionalità"}
    presenti = ", ".join(nome for campo, nome in nomi.items() if dati[campo])
    if not presenti:
        return linea_guida("ok", titolo, "Non ci sono.")
    vai = ["Vai ad Aspetto", "aspetto", None]
    if lingua == "en":
        return linea_guida("attenzione", titolo, f"Nel CV in inglese: {presenti}. Nel Regno Unito e negli Stati Uniti "
                                                 "si omettono.", vai)
    return linea_guida("promemoria", titolo, f"Nel CV: {presenti}. Tienile solo se l'annuncio le chiede.", vai)


# ---------------------------------------------------------------- Template
MODIFICABILI = (".tex", ".cls", ".sty")
LIMITE_ZIP = 50 * 1024 * 1024


def cartelle_template(cartella):
    """I template pronti e quelli caricati da chi usa il modulo: {id: cartella}."""
    trovati = {}
    for radice in (RADICE / "template", cartella / "template"):
        for template in sorted(radice.glob("*")) if radice.is_dir() else []:
            if template.is_dir() and ID.fullmatch(template.name):
                trovati.setdefault(template.name, template)
    return trovati


def trova_template(cartella, id_template):
    trovata = cartelle_template(cartella).get(id_template)
    if not trovata:
        raise ErroreCV(f"Non trovo il template \"{id_template}\": scegline un altro in \"Aspetto\".")
    return trovata


def leggi_file(template):
    """I file di testo del template: {percorso relativo: contenuto}."""
    file = {}
    for percorso in sorted(template.rglob("*")):
        if percorso.suffix.lower() in MODIFICABILI and percorso.is_file():
            nome = percorso.relative_to(template).as_posix()
            try:
                file[nome] = percorso.read_bytes().decode("utf-8")
            except UnicodeDecodeError:
                raise ErroreCV(f"Il file {nome} del template non è in UTF-8: salvalo di nuovo con questa codifica.")
    return file


def file_principale(file):
    """Il .tex da compilare. Se ce n'e' piu' d'uno, quello in cui sono stati messi i segnaposto."""
    candidati = [nome for nome, testo in file.items()
                 if nome.endswith(".tex") and re.search(r"^[^%\n]*\\documentclass", testo, re.M)]
    if not candidati:
        raise ErroreCV("Nel template manca un file .tex con \\documentclass.")
    preferiti = ["main.tex", "template.tex", "cv.tex", "resume.tex"]
    return min(candidati, key=lambda nome: (
        not CAMPO.search(file[nome]) and not any(map(RIGA.match, file[nome].splitlines())), nome.count("/"),
        preferiti.index(nome) if nome in preferiti else len(preferiti), nome))


def analizza(file):
    return Template({nome: testo for nome, testo in file.items() if nome.endswith(".tex")}, SEZIONI)


def motore(file, principale):
    """L'opzione di latexmk: XeLaTeX se il template lo chiede o se usa i font del computer.

    LuaLaTeX no: un template potrebbe usarlo per scrivere file sul computer.
    """
    indicato = re.search(r"^%\s*!\s*TeX\s+(?:TS-)?program\s*=\s*(\w+)", file[principale], re.M | re.I)
    if indicato:
        return "-pdf" if indicato[1].lower() == "pdflatex" else "-pdfxe"
    font = any(re.search(r"^[^%\n]*\\(usepackage|RequirePackage)[^%\n]*\{[^}]*fontspec", testo, re.M) for testo in file.values())
    return "-pdfxe" if font else "-pdf"


def elenco_template(cartella):
    elenco = []
    for nome, template in cartelle_template(cartella).items():
        try:
            nota = analizza(leggi_file(template)).nota
        except (ErroreCV, ErroreTemplate):
            nota = ""
        elenco.append({"id": nome, "nome": nome.replace("-", " ").capitalize(), "nota": nota,
                       "mio": template.parent != RADICE / "template"})
    return elenco


def impronta(testo):
    return hashlib.sha256(testo.encode()).hexdigest()


def problemi_template(file):
    """Quello che impedisce al template di funzionare, da mostrare mentre lo si adatta."""
    try:
        template = analizza(file)
        principale = file_principale(file)
    except ErroreTemplate as errore:
        return errore.problemi
    except ErroreCV as errore:
        return [{"testo": str(errore)}]
    if template.vuoto:
        return [{"file": principale, "testo": "Non c'è ancora nessun segnaposto: il PDF mostra i testi "
                                              "dell'autore del template, non i tuoi."}]
    return []


def apri_template(cartella, id_template):
    template = trova_template(cartella, id_template)
    file = leggi_file(template)
    try:
        principale = file_principale(file)
    except ErroreCV:
        principale = next(iter(file), "")
    return {"id": id_template, "mio": template.parent != RADICE / "template", "principale": principale,
            "file": {nome: {"testo": testo, "revisione": impronta(testo)} for nome, testo in file.items()},
            "problemi": problemi_template(file)}


def template_mio(cartella, id_template):
    template = trova_template(cartella, id_template)
    if template.parent == RADICE / "template":
        raise ErroreCV("I template già pronti non si modificano: duplicalo e lavora sulla copia.")
    return template


def salva_template(cartella, richiesta):
    template = template_mio(cartella, richiesta["id"])
    file = leggi_file(template)
    nome, testo = richiesta["file"], str(richiesta["testo"])
    if nome not in file:  # solo file che esistono gia': cosi' il percorso non puo' uscire dalla cartella
        raise ErroreCV("Questo file non fa parte del template.")
    if impronta(file[nome]) != richiesta["revisione"]:
        raise Conflitto(f"{nome} è stato modificato altrove dopo l'apertura di questa pagina.")
    (template / nome).write_bytes(testo.encode())
    file[nome] = testo
    return {"revisione": impronta(testo), "problemi": problemi_template(file)}


def nuovo_template(cartella, nome, riempi):
    """Crea la cartella di un template; `riempi` ci mette i file. Se qualcosa va storto non resta niente."""
    if cartella.name == "esempio":
        raise ErroreCV("Prima crea il tuo CV: la cartella di esempio finisce nella repo pubblica.")
    semplice = unicodedata.normalize("NFKD", nome).encode("ascii", "ignore").decode().lower()
    base = "-".join(re.findall(r"[a-z0-9]+", semplice))[:40].strip("-") or "template"
    usati, id_template, numero = cartelle_template(cartella), base, 2
    while id_template in usati:
        id_template, numero = f"{base}-{numero}", numero + 1
    provvisoria = cartella / "template" / ".nuovo"
    shutil.rmtree(provvisoria, ignore_errors=True)
    provvisoria.mkdir(parents=True)
    try:
        riempi(provvisoria)
        file_principale(leggi_file(provvisoria))
        provvisoria.rename(cartella / "template" / id_template)
    finally:
        shutil.rmtree(provvisoria, ignore_errors=True)
    return id_template


def carica_template(cartella, nome_file, contenuto):
    """Un .tex oppure uno .zip, come quello che si scarica da Overleaf."""
    nome = PurePosixPath(nome_file.replace("\\", "/")).stem

    def riempi(destinazione):
        if not contenuto.startswith(b"PK\x03\x04"):
            if not nome_file.lower().endswith(".tex"):
                raise ErroreCV("Il template deve essere un file .tex oppure uno .zip.")
            (destinazione / "main.tex").write_bytes(contenuto)
            return
        try:
            with zipfile.ZipFile(io.BytesIO(contenuto)) as archivio:
                estrai(archivio, destinazione)
        except (zipfile.BadZipFile, RuntimeError, NotImplementedError, OSError):
            raise ErroreCV("Non riesco ad aprire questo zip: è rovinato o protetto da password.")

    return nuovo_template(cartella, nome, riempi)


def estrai(archivio, destinazione):
    """Lo zip viene da Internet: niente percorsi che escono dalla cartella, file nascosti o archivi enormi."""
    voci = []
    for voce in archivio.infolist():
        percorso = PurePosixPath(voce.filename.replace("\\", "/"))
        if percorso.is_absolute() or ".." in percorso.parts or ":" in voce.filename:
            raise ErroreCV("Questo zip contiene percorsi non ammessi.")
        nascosto = any(parte.startswith(".") or parte == "__MACOSX" for parte in percorso.parts)
        if not voce.is_dir() and not nascosto and percorso.name.lower() != "latexmkrc":
            voci.append((voce, percorso))
    if len(voci) > 500 or sum(voce.file_size for voce, _ in voci) > LIMITE_ZIP:
        raise ErroreCV("Questo zip è troppo grande per essere un template.")
    # Spesso lo zip contiene una sola cartella con dentro tutto il resto.
    while voci and all(len(p.parts) > 1 for _, p in voci) and len({p.parts[0] for _, p in voci}) == 1:
        voci = [(voce, PurePosixPath(*percorso.parts[1:])) for voce, percorso in voci]
    for voce, percorso in voci:
        file = destinazione / percorso
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(archivio.read(voce))


def duplica_template(cartella, id_template, nome):
    origine = trova_template(cartella, id_template)
    return nuovo_template(cartella, nome, lambda destinazione: shutil.copytree(origine, destinazione, dirs_exist_ok=True))


def elimina_template(cartella, id_template):
    template = template_mio(cartella, id_template)
    cv, _ = leggi(cartella)
    usi = [d.get("nome") or d.get("azienda") or d["id"] for d in cv["ambiti"] + cv["candidature"]
           if d.get("template", d.get("modifiche", {}).get("template")) == id_template]
    if usi:
        raise ErroreCV(f"Il template è usato da: {', '.join(usi)}. Prima scegline un altro lì.")
    shutil.rmtree(template)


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


def errore_latex(registro, origini):
    """Il primo errore del registro, con la riga del template invece di quella del file riempito."""
    trovato = re.search(r"^(?:! |(\S[^:\n]*):(\d+): )(.+)$", registro, re.M)
    dove = ""
    if trovato and trovato[2]:
        nome, riga = trovato[1].removeprefix("./"), int(trovato[2])
        righe = origini.get(nome)
        if righe:
            riga = righe[min(riga, len(righe)) - 1]
        dove = f" ({nome}, riga {riga})"
    carattere = re.search(r"Unicode character (\S+)", registro)
    if carattere:
        return f"Il carattere \"{carattere[1]}\" non si può stampare con questo template: toglilo o sostituiscilo."
    mancante = re.search(r"File `([^']+)' not found", registro)
    if mancante:
        return f"Manca il file {mancante[1]}: non è nel template né nella distribuzione TeX."
    return "LaTeX non è riuscito a creare il PDF" + (f": {trovato[3]}{dove}" if trovato else ".")


# Lo stesso CV non va compilato due volte insieme; CV diversi si'.
blocchi_latex = collections.defaultdict(threading.Lock)


def prepara(build, template, id_template, foto):
    """Copia il template in una cartella tutta sua: i percorsi relativi funzionano e l'originale non cambia."""
    segno = build / ".template"
    if build.exists() and (not segno.exists() or segno.read_text() != id_template):
        shutil.rmtree(build)  # i file intermedi di un altro template darebbero errori
    shutil.copytree(template, build, dirs_exist_ok=True)
    segno.write_text(id_template)
    if foto:
        shutil.copyfile(foto, build / foto.name)


def crea_pdf(cartella, cv, id_documento, lingua, prova=None):
    """Crea il PDF. Con `prova` usa quel template e lascia stare il PDF vero."""
    generatore = Generatore(cv, id_documento, lingua, cartella)
    dati = generatore.dati()
    guida = linee_guida(cv, id_documento, lingua, dati)  # prima che i link finiscano fra i punti
    id_template = prova or generatore.scelte.get("template", PREDEFINITO)
    template = trova_template(cartella, id_template)
    file = leggi_file(template)
    principale = file_principale(file)
    try:
        modello = analizza(file)
    except ErroreTemplate as errore:
        raise ErroreCV(f"Il template \"{id_template}\" va corretto.\n{errore}")
    if "link" not in modello.usati:  # chi non ha un posto per il link lo ritrova fra i punti
        for voce in (voce for sezione in dati["sezioni"] for voce in sezione["voci"] if voce["link"]):
            voce["punti"].append({"punto": "Link: " + voce["link"]})
            voce["link"] = ""
    testi, origini = modello.riempi(dati)
    if not shutil.which("latexmk"):
        raise ErroreCV("Non trovo latexmk: installa MacTeX o TeX Live.")

    build = cartella / "build" / (f"_prova-{lingua}" if prova else f"{id_documento}-{lingua}")
    with blocchi_latex[str(build)]:
        prepara(build, template, id_template, trova_foto(cartella) if dati["foto"] else None)
        for nome, testo in testi.items():
            (build / nome).write_text(testo, encoding="utf-8")
        log = build / f"{Path(principale).stem}.log"
        log.unlink(missing_ok=True)
        try:
            # -norc: un template scaricato non deve poter configurare latexmk, che esegue codice Perl.
            esito = subprocess.run(
                ["latexmk", "-norc", motore(file, principale), "-g", "-interaction=nonstopmode", "-halt-on-error",
                 "-file-line-error", "-latexoption=-no-shell-escape", principale],
                cwd=build, capture_output=True, timeout=180,
                env={**os.environ, "openout_any": "p", "max_print_line": "10000"})  # righe del registro mai spezzate
        except subprocess.TimeoutExpired:
            raise ErroreCV("LaTeX ci sta mettendo troppo: generazione interrotta.")
        registro = log.read_text(encoding="utf-8", errors="replace") if log.exists() else ""
        if esito.returncode:
            for ausiliario in build.rglob("*.aux"):  # rimasto a meta': rovinerebbe anche la prossima prova
                ausiliario.unlink()
            raise ErroreCV(errore_latex(registro, origini))
        prodotto = build / f"{Path(principale).stem}.pdf"
        if not prova:
            destinazione = file_pdf(cartella, cv, id_documento, lingua)
            destinazione.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(prodotto, destinazione)
            prodotto = destinazione
    pagine = re.search(r"Output written on .*?\((\d+) page", registro, re.S)
    pagine = int(pagine[1]) if pagine else None
    return {
        "file": prodotto.relative_to(RADICE).as_posix(),
        "pagine": pagine,
        "linee_guida": [guida_lunghezza(pagine), *guida],
        "da_rivedere": generatore.da_rivedere,
        "non_stampati": [] if modello.vuoto else modello.non_stampati(dati),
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
            note += f", il template non stampa: {'; '.join(esito['non_stampati'])}" if esito["non_stampati"] else ""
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
        prova = re.fullmatch(r"/prova/(it|en)/([A-Za-z0-9_. -]+\.pdf)", percorso)
        if prova:
            file = self.cartella / "build" / f"_prova-{prova[1]}" / prova[2]
            if file.exists():
                return self.rispondi(file.read_bytes(), "application/pdf")
        template = re.fullmatch(r"/api/template/([a-z0-9-]+)", percorso)
        if template:
            return self.rispondi(apri_template(self.cartella, template[1]))
        self.rispondi({"errore": "Pagina non trovata."}, stato=404)

    def esegui(self, percorso):
        lunghezza = int(self.headers.get("Content-Length") or 0)
        if lunghezza > LIMITE:
            self.close_connection = True
            raise ErroreCV("Il file è troppo grande.")
        corpo = self.rfile.read(lunghezza)
        if percorso == "/api/foto":
            return self.salva_foto(corpo)
        if percorso == "/api/template/carica":
            with self.blocco:
                nuovo = carica_template(self.cartella, unquote(self.headers.get("X-Nome", "")), corpo)
            return self.rispondi({"id": nuovo, "template": elenco_template(self.cartella)})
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
            prova = richiesta.get("template")
            esito = crea_pdf(self.cartella, cv, richiesta["id"], richiesta["lingua"], prova)
            inizio = "/prova" if prova else f"/pdf/{richiesta['id']}"
            esito["url"] = f"{inizio}/{richiesta['lingua']}/{Path(esito['file']).name}"
            return self.rispondi(esito)
        if percorso == "/api/template/salva":
            with self.blocco:
                return self.rispondi(salva_template(self.cartella, richiesta))
        if percorso == "/api/template/duplica":
            with self.blocco:
                nuovo = duplica_template(self.cartella, richiesta["id"], richiesta["nome"])
            return self.rispondi({"id": nuovo, "template": elenco_template(self.cartella)})
        if percorso == "/api/template/elimina":
            with self.blocco:
                elimina_template(self.cartella, richiesta["id"])
            return self.rispondi({"template": elenco_template(self.cartella)})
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
            "template": elenco_template(self.cartella), "template_predefinito": PREDEFINITO,
            "schema": {
                "dati": DATI, "campi": CAMPI, "segnaposto": SEGNAPOSTO,
                "sezioni": {chiave: {"titolo": titolo, "tipo": tipo} for chiave, (titolo, tipo, _) in SEZIONI.items()},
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
