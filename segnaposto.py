"""Riempie un template LaTeX con i dati del CV.

<<campo>> inserisce un valore. Le righe che iniziano con %> ripetono o nascondono un pezzo e
finiscono con "%> fine"; per LaTeX sono commenti. La guida e' nel README.
"""
import difflib
import re

# Dove si puo' usare ogni campo. Un blocco vede anche i campi di quelli che lo contengono.
CAMPI = {
    "": ["nome", "ruolo", "email", "telefono", "citta", "linkedin", "github", "sito", "datanascita",
         "nazionalita", "foto", "privacy", "lingua", "babel"],
    "contatti": ["etichetta", "valore", "url"],
    "sezioni": ["sezione"],
    "voci": ["titolo", "ente", "luogo", "dove", "date", "inizio", "fine", "testo", "link"],
    "punti": ["punto"],
}
CONDIZIONI = {"": ["italiano", "inglese", "contatti"], "voci": ["punti"]}
DENTRO = {"contatti": "", "sezioni": "", "voci": "sezioni", "punti": "voci"}
# Stampare un campo composto vale come stampare le sue parti.
COMPOSTI = {"dove": ("ente", "luogo"), "date": ("inizio", "fine")}

RIGA = re.compile(r"\s*%>\s*(.*?)\s*$")
CAMPO = re.compile(r"<<([a-z_]+)>>")


class ErroreTemplate(Exception):
    def __init__(self, problemi):
        self.problemi = problemi
        super().__init__("\n".join(f"{p['file']}, riga {p['riga']}: {p['testo']}" for p in problemi))


class Blocco:
    def __init__(self, tipo, argomenti, riga, sopra=None):
        self.tipo, self.argomenti, self.riga, self.sopra = tipo, argomenti, riga, sopra
        self.figli, self.altrimenti = [], None

    def aggiungi(self, nodo):
        (self.figli if self.altrimenti is None else self.altrimenti).append(nodo)

    def ambienti(self):
        """I blocchi ripetuti che contengono questo punto, dal piu' interno; "" e' il documento."""
        blocco = self
        while blocco:
            if blocco.tipo != "se":
                yield blocco.tipo
            blocco = blocco.sopra


def simile(parola, possibili):
    vicini = difflib.get_close_matches(parola, possibili, 1)
    return f" Intendevi \"{vicini[0]}\"?" if vicini else ""


class Template:
    """Tutti i file .tex di un template: {nome: testo}. Con `sezioni` si indicano le chiavi ammesse."""

    def __init__(self, file, sezioni):
        self.chiavi = list(sezioni)
        self.problemi = []
        self.usati = set()      # campi presenti nel template
        self.collocate = set()  # sezioni che hanno un blocco tutto loro
        self.nota = ""
        self.alberi = {nome: self._leggi(nome, testo) for nome, testo in file.items()}
        if self.problemi:
            raise ErroreTemplate(self.problemi)

    # -------------------------------------------------------- Lettura
    def _leggi(self, file, testo):
        radice = blocco = Blocco("", [], 0)

        def problema(riga, messaggio):
            self.problemi.append({"file": file, "riga": riga, "testo": messaggio})

        for numero, riga in enumerate(testo.splitlines(), 1):
            comando = RIGA.match(riga)
            if not comando:
                self._controlla_campi(riga, numero, blocco, problema)
                blocco.aggiungi((numero, riga))
                continue
            tipo, *argomenti = comando[1].split() or [""]
            if tipo == "nota":
                self.nota = self.nota or " ".join(argomenti)
            elif tipo == "fine":
                if blocco is radice:
                    problema(numero, "\"%> fine\" di troppo: qui non c'è nessun blocco aperto.")
                else:
                    blocco = blocco.sopra
            elif tipo == "altrimenti":
                if blocco.tipo != "se" or blocco.altrimenti is not None:
                    problema(numero, "\"%> altrimenti\" va dentro un blocco \"%> se\".")
                else:
                    blocco.altrimenti = []
            elif tipo in DENTRO or tipo == "se":
                nuovo = Blocco(tipo, argomenti, numero, blocco)
                self._controlla_blocco(nuovo, problema)
                blocco.aggiungi(nuovo)
                blocco = nuovo
            else:
                problema(numero, f"Non conosco \"%> {tipo}\"." + simile(tipo, [*DENTRO, "se", "altrimenti", "fine"]))
        while blocco is not radice:
            problema(blocco.riga, f"Il blocco \"%> {blocco.tipo}\" non è chiuso: manca \"%> fine\".")
            blocco = blocco.sopra
        return radice

    def _controlla_campi(self, riga, numero, blocco, problema):
        if riga.lstrip().startswith("%"):
            return
        ambienti = list(blocco.ambienti())
        for campo in CAMPO.findall(riga):
            casa = next((a for a, campi in CAMPI.items() if campo in campi), None)
            if casa is None:
                tutti = [c for campi in CAMPI.values() for c in campi]
                problema(numero, f"Non conosco <<{campo}>>." + simile(campo, tutti))
            elif casa not in ambienti:
                problema(numero, f"<<{campo}>> si può usare solo dentro \"%> {casa}\".")
            self.usati.add(campo)

    def _controlla_blocco(self, blocco, problema):
        tipo, argomenti = blocco.tipo, blocco.argomenti
        sopra = list(blocco.sopra.ambienti())
        if tipo == "se":
            nomi = argomenti[1:] if argomenti[:1] == ["non"] else argomenti
            possibili = [c for a in sopra for c in CAMPI[a] + CONDIZIONI.get(a, [])]
            if sopra[0]:
                possibili += ["prima", "ultima"]
            if len(nomi) != 1:
                problema(blocco.riga, "Scrivi una sola condizione, per esempio \"%> se foto\" o \"%> se non foto\".")
            elif nomi[0] not in possibili:
                problema(blocco.riga, f"Qui non si può usare la condizione \"{nomi[0]}\"." + simile(nomi[0], possibili))
            return
        if sopra[0] != DENTRO[tipo]:
            dove = f"dentro \"%> {DENTRO[tipo]}\"" if DENTRO[tipo] else "fuori dagli altri blocchi ripetuti"
            problema(blocco.riga, f"\"%> {tipo}\" va {dove}.")
        if tipo not in ("sezioni", "voci"):
            if argomenti:
                problema(blocco.riga, f"\"%> {tipo}\" non vuole altre parole.")
            return
        for chiave in argomenti:
            if chiave not in self.chiavi and not (tipo == "sezioni" and argomenti == ["altre"]):
                problema(blocco.riga, f"Non conosco la sezione \"{chiave}\"." + simile(chiave, self.chiavi))
        if tipo == "sezioni" and argomenti != ["altre"]:
            self.collocate.update(argomenti)

    @property
    def vuoto(self):
        """Vero se non c'e' nessun segnaposto: il PDF mostrerebbe i testi dell'autore del template."""
        return not self.usati

    # -------------------------------------------------------- Riempimento
    def riempi(self, dati):
        """Restituisce i file riempiti, {nome: testo}, e per ogni riga il numero di quella d'origine."""
        self.stampati = set()
        testi, origini = {}, {}
        for nome, albero in self.alberi.items():
            righe = list(self._righe(albero.figli, [dati]))
            testi[nome] = "\n".join(riga for _, riga in righe) + "\n"
            origini[nome] = [numero for numero, _ in righe]
        return testi, origini

    def _valore(self, campo, pila):
        for contesto in reversed(pila):
            if campo in contesto:
                for parte in (campo, *COMPOSTI.get(campo, ())):
                    self.stampati.add((id(contesto), parte))
                return contesto[campo]
        return ""

    def _righe(self, nodi, pila):
        for nodo in nodi:
            if isinstance(nodo, Blocco):
                yield from self._blocco(nodo, pila)
                continue
            numero, riga = nodo
            if riga.lstrip().startswith("%"):
                yield numero, riga
                continue
            piena = CAMPO.sub(lambda trovato: str(self._valore(trovato[1], pila)), riga)
            # Una riga di soli campi vuoti sparisce: per LaTeX sarebbe un nuovo paragrafo.
            if piena.strip() or not riga.strip():
                yield numero, piena

    def _blocco(self, blocco, pila):
        if blocco.tipo == "se":
            nome = blocco.argomenti[-1]
            vero = next((bool(c[nome]) for c in reversed(pila) if nome in c), False)
            yield from self._righe(blocco.figli if vero != (blocco.argomenti[0] == "non") else blocco.altrimenti or [], pila)
            return
        elementi = pila[-1][blocco.tipo]
        if blocco.tipo == "sezioni" and blocco.argomenti:
            elementi = [s for s in elementi if (s["chiave"] not in self.collocate if blocco.argomenti == ["altre"]
                                                else s["chiave"] in blocco.argomenti)]
        if blocco.tipo == "voci" and not self._tocca_a(blocco, pila[-1]["chiave"]):
            return
        self.stampati.add((id(pila[-1]), blocco.tipo))
        for i, elemento in enumerate(elementi):
            posizione = {"prima": i == 0, "ultima": i == len(elementi) - 1}
            yield from self._righe(blocco.figli, [*pila, posizione, elemento])

    @staticmethod
    def _tocca_a(blocco, chiave):
        """Il formato generico, "%> voci", vale per le sezioni che non ne hanno uno proprio."""
        if blocco.argomenti:
            return chiave in blocco.argomenti
        sezione = blocco.sopra
        while sezione.tipo != "sezioni":
            sezione = sezione.sopra
        return not any(chiave in altro.argomenti for altro in formati(sezione))

    def non_stampati(self, dati):
        """Quello che e' stato scelto per il CV ma non compare nell'ultimo riempimento."""
        nomi = {"foto": "la foto", "privacy": "l'autorizzazione privacy", "datanascita": "la data di nascita",
                "nazionalita": "la nazionalità", "ruolo": "il ruolo", "nome": "il nome", "email": "l'email",
                "telefono": "il telefono", "citta": "la città", "linkedin": "LinkedIn", "github": "GitHub", "sito": "il sito"}
        if (id(dati), "contatti") in self.stampati:
            nomi = {campo: nomi[campo] for campo in ("foto", "privacy", "ruolo", "nome")}
        persi = [nome for campo, nome in nomi.items() if dati[campo] and (id(dati), campo) not in self.stampati]
        for sezione in dati["sezioni"]:
            if (id(sezione), "voci") not in self.stampati:
                persi.append(f"la sezione {sezione['sezione']}")
                continue
            campi = [campo for campo in ("titolo", "ente", "luogo", "inizio", "fine", "testo", "punti", "link")
                     if any(voce[campo] and (id(voce), campo) not in self.stampati for voce in sezione["voci"])]
            if campi:
                persi.append(f"{', '.join(campi)} in {sezione['sezione']}")
        return persi


def formati(blocco):
    """I blocchi "%> voci" di una sezione, anche dentro un "%> se"."""
    for figlio in [*blocco.figli, *(blocco.altrimenti or [])]:
        if isinstance(figlio, Blocco):
            if figlio.tipo == "voci":
                yield figlio
            else:
                yield from formati(figlio)
