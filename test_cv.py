import copy
import json
import shutil
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import cv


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


def sorgente(dati, documento="generale", lingua="it"):
    return cv.Generatore(dati, documento, lingua, cv.RADICE / "cartella-che-non-esiste").genera()


class TestLatex(unittest.TestCase):
    def test_caratteri_speciali(self):
        self.assertEqual(cv.latex("R&D 100% C# a_b $5 {x}"), r"R\&D 100\% C\# a\_b \$5 \{x\}")
        self.assertEqual(cv.latex("\\input{x}"), r"\textbackslash{}input\{x\}")
        self.assertEqual(cv.latex('"~^`'), r"\textquotedbl{}\textasciitilde{}\textasciicircum{}\textasciigrave{}")

    def test_spazi_e_a_capo(self):
        self.assertEqual(cv.latex("  uno   due\n\ntre\u200b "), r"uno due\par tre")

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
        self.assertIn(r"\begin{voce}{Barista}{Bar \& Co.}{}{09/2023 -- \incorso}", tex)
        self.assertIn("mario_rossi@example.com", tex)
        self.assertIn(r"\privacy", tex)

    def test_sezioni_vuote_non_stampate(self):
        tex = sorgente(esempio())
        self.assertNotIn(r"\sezione{progetti}", tex)
        self.assertNotIn(r"\sezione{profilo}", tex)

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
        self.assertIn(r"Bar \& Co.", tex)
        self.assertNotIn(r"\privacy", tex)

    def test_inglese_mancante(self):
        dati = esempio()
        dati["archivio"]["esperienza"][0]["titolo"] = {"it": "Cameriere"}
        with self.assertRaisesRegex(cv.ErroreCV, "Cameriere"):
            sorgente(dati, lingua="en")

    def test_foto(self):
        dati = esempio()
        self.assertNotIn("foto", sorgente(dati))
        dati["ambiti"][0]["foto"] = {"it": True}
        with self.assertRaisesRegex(cv.ErroreCV, "foto"):
            sorgente(dati)
        self.assertNotIn("foto", sorgente(dati, lingua="en"))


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
        generatore.genera()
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
        for percorso in ("/../cv.py", "/pdf/../../cv/it/x.pdf", "/cv.json"):
            self.assertEqual(self.chiama(percorso)[0], 404)


if __name__ == "__main__":
    unittest.main()
