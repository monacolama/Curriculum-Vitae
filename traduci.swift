// Traduce dall'italiano all'inglese con il traduttore di macOS, senza Internet.
// Riceve un array JSON di testi e restituisce un array JSON con le traduzioni.
// Con l'argomento "stato" dice solo se le lingue sono installate.
import Foundation
import Translation

func esci(_ messaggio: String) -> Never {
    FileHandle.standardError.write(Data((messaggio + "\n").utf8))
    exit(1)
}

let italiano = Locale.Language(identifier: "it")
var inglese = Locale.Language(identifier: "en-GB")
var stato = await LanguageAvailability().status(from: italiano, to: inglese)
if stato != .installed {
    inglese = Locale.Language(identifier: "en")
    stato = await LanguageAvailability().status(from: italiano, to: inglese)
}
guard stato == .installed else {
    esci("Scarica italiano e inglese in Impostazioni di Sistema > Generali > Lingua e zona > Lingue di traduzione.")
}
if CommandLine.arguments.contains("stato") { exit(0) }

do {
    let testi = try JSONDecoder().decode([String].self, from: FileHandle.standardInput.readDataToEndOfFile())
    let sessione = TranslationSession(installedSource: italiano, target: inglese)
    var tradotti: [String] = []
    for testo in testi {
        let vuoto = testo.allSatisfy(\.isWhitespace)
        tradotti.append(vuoto ? "" : try await sessione.translate(testo).targetText)
    }
    FileHandle.standardOutput.write(try JSONEncoder().encode(tradotti))
} catch {
    esci("Traduzione non riuscita: \(error.localizedDescription)")
}
