# Story Weaver

Ein Spielbuchformat in Markdown mit ink-Semantik und einer RPG-Schicht im Stil
der Spielbücher der 80er. `docs/produkt/SPEC.md` ist die Sprachdefinition und entscheidet;
der Code folgt ihr, nicht umgekehrt. Weicht der Code ab, ist entweder die Spec
zu ändern oder der Code, aber nie stillschweigend nur eines von beidem.

## Arbeiten in diesem Projekt

```bash
node --test 'test/*.test.js'
node src/cli.js lint examples/thornwood-book/book.yaml --strict
node src/cli.js lint examples/house/book.yaml --strict
node src/cli.js lint examples/nightside/book.yaml --strict
node src/cli.js lint examples/leuchtturm/book.yaml --strict
node src/cli.js lint examples/brueder-dunklen-rufes/book.yaml --strict
node src/cli.js export examples/thornwood-book/book.yaml --out build/play.html
node src/cli.js bundle examples/thornwood-book/book.yaml --out build/native
```

- Keine Abhängigkeiten, kein Build-Schritt, Node 20 oder neuer. Was Node nicht
  mitbringt, wird geschrieben statt installiert (siehe `src/yaml.js`).
- Jede Quelldatei trägt den MPL-2.0-Header. Neue Datei, neuer Header.
- Fehler tragen einen Code aus SPEC 18.3, Warnungen einen aus SPEC 19. Ein
  neuer Prüffall braucht einen Code, einen Eintrag in der Spec und einen Test.
- Die fünf geschriebenen Beispiele müssen `--strict` sauber bleiben; sie sind
  der Abnahmetest. `thornwood-book` und `house` decken die Grundschicht ab,
  `nightside` die 0.7-Schicht aus Fakten, Ereignissen, Orten und Host-Zeit,
  `leuchtturm` die 0.8-Schicht: ein Bild, ein `holds:`-Fakt, `due` und ein
  Einstieg für eine App, die das Buch als Episode spielt.
  `brueder-dunklen-rufes` deckt den gewöhnlichen Fall in voller Länge ab: 69
  Knoten, zwei Kämpfe, eine Verfolgungsschleife, keine Fakten, keine
  Ereignisse, keine Orte - und als einziges Beispiel nur eine Sprache. Das
  Abenteuer ist nach Folge 47 des Podcasts Over the Hills nacherzählt; der
  Quellenhinweis steht im Kopf seiner `book.yaml` und gehört dorthin, nicht
  in eine Fußnote.
- `test/fixtures/thornwood.md` ist kein Beispiel, sondern eine eingefrorene
  Fixture: dieselbe Geschichte als eine einzelne Datei mit Frontmatter, weil
  `test/names.test.js` eine Quelle braucht, in der es per `replace()` Fehler
  einbauen kann. Sie stand bis zum 15.08.2026 als `examples/thornwood.md` im
  Regal und ist dort gelöscht, weil sie dieselbe Geschichte doppelt erzählte.
- Deutsche Texte mit echten Umlauten, auch in Beispielen und Commit-Nachrichten.

## Abweichungen von den Workspace-Standards

**Lokale CI über `scripts/test.sh`**: Die Git-Hooks
kommen aus `~/GitHub/local-ci/hooks`; vor jedem Push läuft `scripts/test.sh`
(`npm test`). Was darüber hinaus vor jedem Commit von Hand geprüft wird:

```bash
node --test 'test/*.test.js'
node src/cli.js lint examples/thornwood-book/book.yaml --strict   # und house, nightside, leuchtturm, brueder-dunklen-rufes
cd hosts/ios && swift test
cd hosts/ios && xcrun swiftc -typecheck -sdk "$(xcrun --sdk iphonesimulator --show-sdk-path)" \
  -target arm64-apple-ios16.0-simulator Sources/StoryWeaver/*.swift
```

Der letzte Befehl ist kein Build, sondern eine Typprüfung: `swift test` läuft auf
macOS und kompiliert alles hinter `#if canImport(UIKit)` nie. Genau dort saß ein
Fehler - `AccessibilityNotification` gibt es erst ab iOS 17, das Package sagt 16.
Ein echter Build gehört nicht in diese Liste: er braucht ein Xcode-Projekt, und
das hat nur `hosts/demo/`.

Entschieden mit Tobias am 11.08.2026, um den iOS-Host erweitert am 14.08.2026.

**Die Demo baut `scripts/build.sh`**: Es erzeugt
das nicht eingecheckte Xcode-Projekt mit `xcodegen` und baut ohne Gerät über
die Lauf-Warteschlange von local-ci (`~/GitHub/local-ci/share/xcode-lauf.sh`,
globale Regeln „Simulatoren und Maschine“). Die Bücher kompiliert ein
Pre-Build-Schritt aus `examples/`, sodass jeder Bau die aktuellen Fassungen
mitnimmt. Installieren auf dem Simulator oder auf dem iPhone von Tobias läuft
ebenfalls über die Warteschlange (`sim-lauf.sh --geraet iphone` bzw. ohne Gerät
für `devicectl`); den Simulator-Broker gibt es nicht mehr.
Signiert wird automatisch gegen Team `9DNN6V58J9`; scheitert das, ist es eine
Sache des Developer-Portals und nicht der Projektdatei.

Am 15.08.2026 so auf iPhone Tobias installiert.

**Der iOS-Host lebt in `hosts/ios/`.** Entschieden mit Tobias am 14.08.2026,
gegen ein eigenes Repo: Protokoll und Host ändern sich im selben Commit. Damit
gilt hier nicht mehr "kein Swift im Projekt", und zwei Annahmen ziehe ich
daraus, bis Tobias widerspricht:

- **SwiftLint bleibt aus.** Der Workspace-Standard führt ihn als Stage 1 der
  local-CI, und die läuft hier nicht. Ein Package ohne Xcode-Target hat kein
  Schema, das sie aufrufen könnte.
- **Der iOS-Simulator ist nicht Teil des Abnahmetests.** `swift test` läuft auf
  macOS gegen dasselbe JavaScriptCore und beweist, was hier zu beweisen ist:
  dass die Runtime in JSC dieselbe Geschichte spielt wie in Node. Die
  Typprüfung oben schließt die Lücke, die das lässt. Ein echter Bau für
  Simulator oder Gerät läuft über `hosts/demo/` und `scripts/build.sh`
  (siehe oben), nicht über dieses Package.

**`examples/intercept/` ist importiert, nicht geschrieben.** Es entsteht aus
`story-weaver import` über inkles ink-Quelle von *The Intercept* und trägt deren
MIT-Vermerk in der `book.yaml` statt des MPL-Headers - fremder Text bleibt unter
fremder Lizenz. Es ist als einziges Beispiel nicht `--strict` sauber: L012 meldet
wiederholte Wahltexte, die im Original so stehen. Geprüft wird es mit `lint` ohne
`--strict` und mit `simulate`. Wer den englischen Text ändern will, ändert den
Importer und importiert neu; der Import schreibt eine Einzeldatei, deren
Frontmatter danach wieder in die `book.yaml` gehoben wird.

Englisch ist die Standardsprache und bleibt der importierte Wortlaut. Am
15.08.2026 hat Tobias eine deutsche Fassung angeordnet, gegen die Entscheidung
vom 12.08.2026; sie liegt als Katalog in `de/` und kann die Struktur nicht
anfassen, also bleibt der Nachweis, was er war.

Eine Abweichung vom Original gibt es: Gedankenstriche jeder Breite werden beim
Import zum einfachen Bindestrich. Das Original setzt sie auch mitten im Wort
("gun-metal"), und die Beispiele hier kennen nur den Bindestrich. Der Importer
macht das selbst und meldet die Anzahl, damit ein Neuimport dieselbe Datei
ergibt.

**Die VS-Code-Erweiterung liegt in `tools/vscode/`.** Installiert wird sie
über `node tools/vscode/pack.mjs` und `code --install-extension`; ein Symlink
nach `~/.vscode/extensions` genügt seit VS Code 1.74 nicht mehr, der Ordner
wird nicht mehr gescannt. `pack.mjs` schreibt die .vsix selbst - ein Zip mit
Manifest -, damit `vsce` und ein Paketmanager draußen bleiben. Im Paket liegt
`vendor/src` als Kopie; ein Checkout über der Erweiterung gewinnt darüber
(`sourceDir`), sodass hier eine Änderung an `src/` sofort im Panel wirkt. `extension.js` ist CommonJS, weil VS Code `main` mit `require`
lädt; alles ohne `vscode`-API steht in `book.mjs` und `document.mjs` und wird
von `test/vscode.test.js` mitgeprüft. Der Abnahmetest für die Erweiterung ist
`node --test` plus F5 von Hand - ein Editor lässt sich hier nicht skripten.
Angenommen am 15.08.2026, bis Tobias widerspricht.

**Keine swift-contracts.** Sie prüfen Regeln für App-Code; `hosts/ios/` ist ein
Package aus einer Bridge und einer Ansicht, kein App-Target.

`tokensave` ist eingerichtet und indiziert nach jedem Commit über den globalen
post-commit-Hook.
