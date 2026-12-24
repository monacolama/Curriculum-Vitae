import copy
import io
import json
import shutil
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from http.server import ThreadingHTTPServer
from pathlib import Path

import cv
import segnaposto


def testo(it, en="", rivista=False):
    return {"it": it, "en": en, "da": it, "rivista": rivista} if en else {"it": it}


def esempio():
    return {
        "dati": {"nome": "Mario Rossi", "email": "mario_rossi@example.com"},
        "archivio": {
            "esperienza": [
                {"id": "bar", "titolo": testo("Barista", "Barista"), "ente": {"it": "Bar & Co."},
                 "inizio": "09/2023", "incorso": True,
                 "punti": [{"id": "bar-1", "testo": testo("Cassa", "Till")},
                           {"id": "bar-2", "testo": testo("Banco", "Counter")}]},
                {"id": "museo", "titolo": testo("Guardia", "Attendant")},
            ],
            "progetti": [],
        },
        "ambiti": [{
            "id": "generale", "nome": "Generale", "ruolo": testo("Studente", "Student"), "profilo": {},
            "sezioni": ["profilo", "esperienza", "progetti"], "voci": {"esperienza": ["bar", "museo"]},
            "punti_nascosti": [], "foto": {}, "anagrafica": {}, "privacy": {"it": True},
        }],
        "candidature": [{
            "id": "acme", "ambito": "generale", "azienda": "Acme", "lingue": ["it"],
            "modifiche": {"voci": {"esperienza": ["bar"]}, "punti_nascosti": ["bar-2"], "privacy": {"en": True}},
        }],
    }


def valori(dati, documento="generale", lingua="it"):
    return cv.Generatore(dati, documento, lingua, cv.RADICE / "cartella-che-non-esiste").dati()


def sorgente(dati, documento="generale", lingua="it", template="classico"):
    file = cv.leggi_file(cv.RADICE / "template" / template)
    return cv.analizza(file).riempi(valori(dati, documento, lingua))[0]["main.tex"]


def riempi(testo, dati=None):
    return segnaposto.Template({"main.tex": testo}, cv.SEZIONI).riempi(dati or valori(esempio()))[0]["main.tex"]


class TestLatex(unittest.TestCase):
    def test_caratteri_speciali(self):
        self.assertEqual(cv.latex("R&D 100% C# a_b $5 {x}"), r"R\&D 100\% C\# a\_b \$5 \{x\}")
        self.assertEqual(cv.latex("\\input{x}"), r"\textbackslash{}input\{x\}")
        self.assertEqual(cv.latex('"~^`'), r"\textquotedbl{}\textasciitilde{}\textasciicircum{}\textasciigrave{}")

    def test_spazi_e_a_capo(self):
        self.assertEqual(cv.latex("  uno   due\n\ntre\u200b "), r"uno due\endgraf tre")

    def test_contatti(self):
        self.assertEqual(cv.contatto("https://www.linkedin.com/in/mario_r/", "LinkedIn", "linkedin.com/in/"), "mario_r")
        self.assertRaises(cv.ErroreCV, cv.contatto, "a}b", "Sito")

    def test_link(self):
        self.assertEqual(cv.collegamento("example.com/a_b#c"),
                         r"\href{https://example.com/a_b\#c}{example.com/a\_b\#c}")
        self.assertRaises(cv.ErroreCV, cv.collegamento, r"https://x.it/\input{y}")


class TestGeneratore(unittest.TestCase):
    def test_ambito(self):
        tex = sorgente(esempio())
        self.assertIn(r"\begin{voce}{Barista}{Bar \& Co.}{}{09/2023 -- in corso}", tex)
        self.assertIn(r"\email{mario\_rossi@example.com}", tex)
        self.assertIn(r"\privacy", tex)

    def test_sezioni_vuote_non_stampate(self):
        tex = sorgente(esempio())
        self.assertNotIn(r"\sezione{Progetti}", tex)
        self.assertNotIn(r"\sezione{Profilo}", tex)

    def test_candidatura_cambia_solo_le_differenze(self):
        tex = sorgente(esempio(), "acme")
        self.assertNotIn("Guardia", tex)
        self.assertNotIn("Banco", tex)
        self.assertIn("Cassa", tex)
        self.assertIn("Studente", tex)
        self.assertIn(r"\privacy", tex)

    def test_candidatura_segue_l_ambito(self):
        dati = esempio()
        dati["ambiti"][0]["ruolo"] = testo("Barista esperto")
        self.assertIn("Barista esperto", sorgente(dati, "acme"))

    def test_inglese(self):
        tex = sorgente(esempio(), lingua="en")
        self.assertIn("Attendant", tex)
        self.assertIn(r"\sezione{Work experience}", tex)
        self.assertIn("09/2023 -- present", tex)
        self.assertIn(r"Bar \& Co.", tex)
        self.assertNotIn(r"\privacy", tex)

    def test_inglese_mancante(self):
        dati = esempio()
        dati["archivio"]["esperienza"][0]["titolo"] = {"it": "Cameriere"}
        with self.assertRaisesRegex(cv.ErroreCV, "Cameriere"):
            sorgente(dati, lingua="en")

    def test_foto(self):
        dati = esempio()
        self.assertEqual(valori(dati)["foto"], "")
        dati["ambiti"][0]["foto"] = {"it": True}
        with self.assertRaisesRegex(cv.ErroreCV, "foto"):
            sorgente(dati)
        self.assertEqual(valori(dati, lingua="en")["foto"], "")

    def test_template_ereditato_dall_ambito(self):
        dati = esempio()
        self.assertNotIn("template", cv.scelte_di(dati, "acme")[0])
        dati["ambiti"][0]["template"] = "accademico"
        self.assertEqual(cv.scelte_di(dati, "acme")[0]["template"], "accademico")
        dati["candidature"][0]["modifiche"]["template"] = "due-colonne"
        self.assertEqual(cv.scelte_di(dati, "acme")[0]["template"], "due-colonne")


class TestLineeGuida(unittest.TestCase):
    def guida(self, dati, documento="generale", lingua="it", **altri):
        voci = cv.linee_guida(dati, documento, lingua, valori(dati, documento, lingua) | altri)
        return dict(zip(("annuncio", "risultati", "documenti", "personali"), voci))

    def test_lunghezza(self):
        stati = [cv.guida_lunghezza(pagine)["stato"] for pagine in (1, 2, 3, None)]
        self.assertEqual(stati, ["ok", "promemoria", "attenzione", "promemoria"])

    def test_adattata_all_annuncio(self):
        dati = esempio()
        self.assertEqual(self.guida(dati)["annuncio"]["stato"], "promemoria")
        self.assertEqual(self.guida(dati, "acme")["annuncio"]["stato"], "promemoria")  # niente profilo ne' competenze
        dati["ambiti"][0]["profilo"] = testo("Studente di informatica")
        uguale = self.guida(dati, "acme")["annuncio"]
        self.assertEqual((uguale["stato"], uguale["vai"][1:]), ("attenzione", ["contenuti", "profilo"]))
        modifiche = dati["candidature"][0]["modifiche"]
        modifiche["profilo"] = testo("Cerco un tirocinio da Acme")
        self.assertEqual(self.guida(dati, "acme")["annuncio"]["stato"], "ok")
        dati["archivio"]["competenze"] = [{"id": "c1", "categoria": testo("Linguaggi"), "elenco": testo("Python")}]
        dati["ambiti"][0]["sezioni"].append("competenze")
        dati["ambiti"][0]["voci"]["competenze"] = ["c1"]
        self.assertEqual(self.guida(dati, "acme")["annuncio"]["vai"][2], "competenze")
        self.assertEqual(self.guida(dati, "acme")["annuncio"]["stato"], "promemoria")

    def test_risultati(self):
        dati = esempio()
        self.assertEqual(self.guida(dati)["risultati"]["stato"], "promemoria")  # le date non contano
        dati["archivio"]["esperienza"][0]["punti"][1]["testo"] = testo("Servivo 80 clienti al giorno")
        self.assertEqual(self.guida(dati)["risultati"]["stato"], "ok")
        self.assertEqual(self.guida(dati, "acme")["risultati"]["stato"], "promemoria")  # lì il punto è nascosto

    def test_documenti(self):
        dati = esempio()
        self.assertEqual(self.guida(dati)["documenti"]["stato"], "ok")
        punto = dati["archivio"]["esperienza"][0]["punti"][1]
        for numero in ("RSSMRA80A01H501U", "rssmra80a01h501u", "RSSMRA80A01H5LMU", "CA12345AB", "AT 1234567"):
            punto["testo"] = testo(f"Documento: {numero}.")
            trovato = self.guida(dati)["documenti"]
            self.assertEqual(trovato["stato"], "attenzione", numero)
            self.assertIn("Esperienza lavorativa", trovato["testo"])
            self.assertNotIn(numero, trovato["testo"])
            self.assertEqual(self.guida(dati, "acme")["documenti"]["stato"], "ok")  # lì il punto è nascosto
        punto["testo"] = testo("Certificazione ISO27001, esame AZ-900, telefono 0491234567")
        self.assertEqual(self.guida(dati)["documenti"]["stato"], "ok")
        dati["ambiti"][0]["ruolo"] = testo("Studente RSSMRA80A01H501U")
        self.assertEqual(self.guida(dati)["documenti"]["vai"][1:], ["contenuti", "ruolo"])

    def test_dati_personali(self):
        dati = esempio()
        self.assertEqual(self.guida(dati)["personali"]["stato"], "ok")
        self.assertEqual(self.guida(dati, foto="foto.jpg")["personali"]["stato"], "promemoria")
        self.assertEqual(self.guida(dati, lingua="en", foto="foto.jpg")["personali"]["stato"], "attenzione")
        dati["dati"]["datanascita"] = "01/01/2000"
        self.assertEqual(self.guida(dati, lingua="en")["personali"]["stato"], "ok")  # scritta ma non stampata
        dati["ambiti"][0]["anagrafica"] = {"it": True, "en": True}
        self.assertIn("data di nascita", self.guida(dati, lingua="en")["personali"]["testo"])


class TestSegnaposto(unittest.TestCase):
    def problemi(self, testo):
        with self.assertRaises(segnaposto.ErroreTemplate) as errore:
            riempi(testo)
        return [(p["riga"], p["testo"]) for p in errore.exception.problemi]

    def test_ripetizioni(self):
        tex = riempi("%> sezioni\n[<<sezione>>]\n%> voci\n<<titolo>>;\n%> punti\n- <<punto>>\n%> fine\n%> fine\n%> fine")
        self.assertEqual(tex, "[Esperienza lavorativa]\nBarista;\n- Cassa\n- Banco\nGuardia;\n")

    def test_condizioni(self):
        self.assertEqual(riempi("%> se foto\nA\n%> altrimenti\nB\n%> fine"), "B\n")
        self.assertEqual(riempi("%> se non foto\nA\n%> fine\n%> se inglese\nB\n%> fine"), "A\n")
        self.assertEqual(riempi("%> contatti\n<<valore>>\n%> se non ultima\n,\n%> fine\n%> fine"), "mario\\_rossi@example.com\n")

    def test_righe_vuote(self):
        self.assertEqual(riempi("a\n<<sito>>\n\nb"), "a\n\nb\n")  # resta solo quella voluta

    def test_formato_proprio_di_una_sezione(self):
        dati = esempio()
        dati["archivio"]["competenze"] = [{"id": "c1", "categoria": {"it": "Lingue"}, "elenco": {"it": "Python"}}]
        dati["ambiti"][0]["sezioni"].append("competenze")
        dati["ambiti"][0]["voci"]["competenze"] = ["c1"]
        testo = "%> sezioni\n%> voci\nG <<titolo>>\n%> fine\n%> voci competenze\nC <<testo>>\n%> fine\n%> fine"
        self.assertEqual(riempi(testo, valori(dati)), "G Barista\nG Guardia\nC Python\n")
        barra = "%> sezioni altre\n<<sezione>>\n%> fine\n--\n%> sezioni competenze\n<<sezione>>\n%> fine"
        self.assertEqual(riempi(barra, valori(dati)), "Esperienza lavorativa\n--\nCompetenze\n")

    def test_errori_con_la_riga(self):
        self.assertEqual(self.problemi("\n<<nme>>"), [(2, "Non conosco <<nme>>. Intendevi \"nome\"?")])
        self.assertIn("solo dentro", self.problemi("<<titolo>>")[0][1])
        self.assertIn("non è chiuso", self.problemi("a\n%> sezioni")[0][1])
        self.assertIn("di troppo", self.problemi("%> fine")[0][1])
        self.assertIn("va dentro", self.problemi("%> voci\n%> fine")[0][1])
        self.assertIn("competenze", self.problemi("%> sezioni competenza\n%> fine")[0][1])
        self.assertIn("condizione", self.problemi("%> se fotto\n%> fine")[0][1])

    def test_ignora_commenti_e_virgolette(self):
        self.assertEqual(riempi("% <<boh>>\n<<Ciao a tutti>>"), "% <<boh>>\n<<Ciao a tutti>>\n")

    def test_segnala_quello_che_non_stampa(self):
        modello = segnaposto.Template({"main.tex": "<<nome>>\n%> sezioni\n%> voci\n<<titolo>> <<date>>\n%> fine\n%> fine"}, cv.SEZIONI)
        dati = valori(esempio())
        modello.riempi(dati)
        persi = " ".join(modello.non_stampati(dati))
        for atteso in ("email", "privacy", "ente, punti in Esperienza lavorativa"):
            self.assertIn(atteso, persi)
        self.assertNotIn("inizio", persi)

    def test_riga_dell_errore_latex(self):
        modello = segnaposto.Template({"main.tex": "%> sezioni\n%> voci\n<<titolo>>\n%> fine\n%> fine\n\\boh"}, cv.SEZIONI)
        _, origini = modello.riempi(valori(esempio()))
        self.assertIn("main.tex, riga 6", cv.errore_latex("./main.tex:3: Undefined control sequence.\n", origini))


class TestTemplate(unittest.TestCase):
    MINIMO = b"\\documentclass{article}\n\\begin{document}John Doe\\end{document}\n"

    def setUp(self):
        self.cartella = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.cartella)

    def zip(self, file):
        memoria = io.BytesIO()
        with zipfile.ZipFile(memoria, "w") as archivio:
            for nome, contenuto in file.items():
                archivio.writestr(nome, contenuto)
        return memoria.getvalue()

    def test_carica_tex(self):
        nome = cv.carica_template(self.cartella, "Il mio CV è bello.tex", self.MINIMO)
        self.assertEqual(nome, "il-mio-cv-e-bello")
        self.assertIn("nessun segnaposto", cv.apri_template(self.cartella, nome)["problemi"][0]["testo"])
        self.assertEqual(cv.carica_template(self.cartella, "Il mio CV è bello.tex", self.MINIMO), nome + "-2")

    def test_carica_zip(self):
        contenuto = self.zip({"cartella/main.tex": self.MINIMO, "cartella/img/logo.png": b"x", "cartella/latexmkrc": b"system('x')",
                              "cartella/.latexmkrc": b"system('x')", "__MACOSX/x.tex": b""})
        nome = cv.carica_template(self.cartella, "cv.zip", contenuto)
        trovati = sorted(p.relative_to(self.cartella / "template" / nome).as_posix()
                         for p in (self.cartella / "template" / nome).rglob("*") if p.is_file())
        self.assertEqual(trovati, ["img/logo.png", "main.tex"])

    def test_rifiuta_zip_pericolosi_o_rotti(self):
        fuori = self.zip({"main.tex": self.MINIMO, "../../fuori.tex": b"x"})
        for contenuto in (fuori, b"PK\x03\x04rotto", self.zip({"nota.tex": b"ciao"})):
            self.assertRaises(cv.ErroreCV, cv.carica_template, self.cartella, "cv.zip", contenuto)
        self.assertRaises(cv.ErroreCV, cv.carica_template, self.cartella, "cv.docx", b"ciao")
        self.assertEqual(list((self.cartella / "template").iterdir()), [])
        self.assertFalse((self.cartella.parent / "fuori.tex").exists())

    def test_principale_e_motore(self):
        file = {"lettera.tex": "\\documentclass{letter}", "cv.tex": "\\documentclass{article}\n<<nome>>", "a.tex": "<<ruolo>>"}
        self.assertEqual(cv.file_principale(file), "cv.tex")
        self.assertEqual(cv.motore(file, "cv.tex"), "-pdf")
        self.assertEqual(cv.motore(file | {"x.cls": "\\RequirePackage{fontspec}"}, "cv.tex"), "-pdfxe")
        self.assertEqual(cv.motore({"cv.tex": "% !TeX program = xelatex\n"}, "cv.tex"), "-pdfxe")

    def test_modifica_duplica_elimina(self):
        cv.scrivi(self.cartella, esempio())
        nome = cv.duplica_template(self.cartella, "classico", "Il mio")
        aperto = cv.apri_template(self.cartella, nome)
        self.assertEqual(aperto["problemi"], [])
        modifica = {"id": nome, "file": "main.tex", "testo": "%> boh", "revisione": aperto["file"]["main.tex"]["revisione"]}
        self.assertTrue(cv.salva_template(self.cartella, modifica)["problemi"])
        self.assertRaises(cv.Conflitto, cv.salva_template, self.cartella, modifica)
        self.assertRaises(cv.ErroreCV, cv.salva_template, self.cartella, modifica | {"file": "../../cv.json"})
        self.assertRaises(cv.ErroreCV, cv.salva_template, self.cartella, modifica | {"id": "classico"})
        dati = esempio()
        dati["candidature"][0]["modifiche"]["template"] = nome
        cv.scrivi(self.cartella, dati)
        with self.assertRaisesRegex(cv.ErroreCV, "Acme"):
            cv.elimina_template(self.cartella, nome)
        cv.scrivi(self.cartella, esempio())
        cv.elimina_template(self.cartella, nome)
        self.assertRaises(cv.ErroreCV, cv.elimina_template, self.cartella, "classico")

    def test_esempio_non_modificabile(self):
        self.assertRaises(cv.ErroreCV, cv.duplica_template, cv.RADICE / "esempio", "classico", "x")

    @unittest.skipUnless(shutil.which("latexmk"), "serve una distribuzione TeX")
    def test_i_template_pronti_stampano_tutto(self):
        dati, _ = cv.leggi(cv.RADICE / "esempio")
        dati["dati"].update(email="a_b@example.com", datanascita="01/01/2000", nazionalita=testo("Italiana & altro", "Italian"))
        ambito = dati["ambiti"][0]
        ambito.update(sezioni=list(cv.SEZIONI), anagrafica={"it": True, "en": True}, privacy={"it": True, "en": True},
                      voci={sezione: [voce["id"] for voce in voci] for sezione, voci in dati["archivio"].items()})
        cartella = cv.RADICE / "build" / "test"  # crea_pdf lavora con percorsi dentro la cartella principale
        shutil.rmtree(cartella, ignore_errors=True)
        self.addCleanup(shutil.rmtree, cartella, ignore_errors=True)

        def crea(lavoro):
            template, lingua = lavoro
            copia = copy.deepcopy(dati)
            copia["ambiti"][0].update(id=template, template=template)
            copia["candidature"] = []
            return cv.crea_pdf(cartella, copia, template, lingua)["non_stampati"]

        lavori = [(template, lingua) for template in cv.cartelle_template(cartella) for lingua in cv.LINGUE]
        with ThreadPoolExecutor(4) as gruppo:
            for lavoro, persi in zip(lavori, gruppo.map(crea, lavori)):
                self.assertEqual(persi, [], lavoro)


class TestTraduzioni(unittest.TestCase):
    def test_non_tocca_quelle_riviste(self):
        dati = esempio()
        bar = dati["archivio"]["esperienza"][0]
        bar["titolo"] = {"it": "Barista capo", "en": "Bartender", "da": "Barista", "rivista": True}
        bar["punti"][0]["testo"]["it"] = "Cassa e conti"
        bar["punti"].append({"id": "bar-3", "testo": {"it": "Pulizie"}})
        self.assertEqual(cv.completa_traduzioni(dati, lambda testi: [t.upper() for t in testi]), 2)
        self.assertEqual(bar["titolo"]["en"], "Bartender")
        self.assertEqual(bar["punti"][0]["testo"]["en"], "CASSA E CONTI")
        self.assertEqual(bar["punti"][2]["testo"]["en"], "PULIZIE")

    def test_segnala_quelle_da_rivedere(self):
        generatore = cv.Generatore(esempio(), "generale", "en", cv.RADICE)
        generatore.dati()
        self.assertIn("Till", [voce["en"] for voce in generatore.da_rivedere])


class TestValidazione(unittest.TestCase):
    def test_esempio_della_repo(self):
        cv.leggi(cv.RADICE / "esempio")

    def test_errori(self):
        casi = [
            lambda d: d["ambiti"][0].update(id="../fuori"),
            lambda d: d["candidature"][0].update(ambito="boh"),
            lambda d: d["candidature"][0].update(id="generale"),
            lambda d: d["archivio"]["esperienza"][1].update(id="bar"),
            lambda d: d.pop("archivio"),
            lambda d: d["ambiti"][0].update(template="../fuori"),
        ]
        for rovina in casi:
            dati = copy.deepcopy(esempio())
            rovina(dati)
            self.assertRaises(cv.ErroreCV, cv.valida, dati)


class TestServer(unittest.TestCase):
    def setUp(self):
        self.cartella = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.cartella)
        self.revisione = cv.scrivi(self.cartella, esempio())
        cv.Gestore.cartella = self.cartella
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), cv.Gestore)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.indirizzo = f"http://127.0.0.1:{self.server.server_address[1]}"

    def chiama(self, percorso, corpo=None, **intestazioni):
        richiesta = urllib.request.Request(
            self.indirizzo + percorso, None if corpo is None else json.dumps(corpo).encode(),
            {"Content-Type": "application/json", **intestazioni})
        try:
            with urllib.request.urlopen(richiesta) as risposta:
                return risposta.status, risposta.read()
        except urllib.error.HTTPError as errore:
            with errore:
                return errore.code, errore.read()

    def test_salva_con_copia_precedente(self):
        dati = esempio()
        dati["dati"]["nome"] = "Anna Bianchi"
        stato, _ = self.chiama("/api/salva", {"cv": dati, "revisione": self.revisione})
        self.assertEqual(stato, 200)
        self.assertEqual(cv.leggi(self.cartella)[0]["dati"]["nome"], "Anna Bianchi")
        self.assertIn("Mario Rossi", (self.cartella / "cv.json.bak").read_text())

    def test_non_sovrascrive_modifiche_altrui(self):
        stato, _ = self.chiama("/api/salva", {"cv": esempio(), "revisione": "vecchia"})
        self.assertEqual(stato, 409)

    def test_rifiuta_altri_siti(self):
        self.assertEqual(self.chiama("/", Origin="https://example.com")[0], 403)
        self.assertEqual(self.chiama("/", Host="example.com")[0], 403)
        self.assertEqual(self.chiama("/api/salva", {}, Origin="https://example.com")[0], 403)
        self.assertEqual(self.chiama("/")[0], 200)

    def test_percorsi_fuori_dalla_cartella(self):
        for percorso in ("/../cv.py", "/pdf/../../cv/it/x.pdf", "/cv.json", "/prova/it/../x.pdf",
                         "/api/template/../cv"):
            self.assertEqual(self.chiama(percorso)[0], 404)


if __name__ == "__main__":
    unittest.main()
