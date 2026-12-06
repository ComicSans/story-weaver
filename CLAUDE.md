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

**Bauen und Testen über die Projektskripte (T-001).** Voraussetzungen:
Xcode mit verfügbarer iOS-Simulator-Runtime, XcodeGen, Node 20 oder neuer und
Python 3 (für Geräteauswahl und Projekt-Hook).

```bash
./scripts/build.sh                       # Demo auf beiden Projektgeräten bauen
./scripts/test.sh                        # Node, Swift/macOS, Demo-Build und iOS-Tests
./scripts/test.sh --device ipad          # iOS-Schritte nur auf dem Projekt-iPad
./scripts/check-simulator-broker-retired.sh  # statische Ratsche, ohne Simulator
```

`build.sh` und `test.sh` rufen `xcodebuild` direkt auf. Sie verwenden ausschließlich
`inkle-md iPhone` und `inkle-md iPad` und legen fehlende Geräte mit einer
installierten iOS-Runtime an. Mehrdeutige Namen oder nicht verfügbare Projektgeräte
führen zum Abbruch; fremde Geräte werden nicht verändert. Die iOS-Tests laufen
seriell, ohne parallele Simulator-Klone. Beim normalen Ende, bei Fehlern sowie
INT/TERM fahren die Skripte ihre ausgewählten Geräte herunter.

`ci-prepare.sh` kompiliert zuerst die Beispielbücher und erzeugt danach das
Xcode-Projekt aus `hosts/demo/project.yml`. Die Demo kompiliert ihre Bücher auch
im Pre-Build-Schritt. Simulator-Builds benötigen keine Signatur. Geräteinstallation
und Veröffentlichung gehören nicht zu diesen Skripten.

Logs liegen in `build/ci/`, Testresultate in dessen `tests.*`-Unterverzeichnissen.
DerivedData liegt in `build/DerivedData`; `LOCAL_CI_DERIVED_DATA` überschreibt den
Pfad für die lokale CI. Eine Verzeichnissperre verhindert gleichzeitige Läufe mit
demselben DerivedData. Nach SIGKILL oder Rechnerabsturz kann die Sperre
`.inkle-simulators.lock` zurückbleiben; vor dem manuellen Entfernen sicherstellen,
dass kein zugehöriger Lauf mehr arbeitet.

Der versionierte Projekt-Hook in `.claude/settings.json` sperrt direkte
`xcodebuild`-Aufrufe und mutierendes `simctl` in Claude-Bash-Aufrufen. Andere
Clients halten dieselbe Regel über diese Projektanweisung ein: Bau und Test nur
über die Skripte. Lesende Simulatorabfragen und Screenshots bleiben erlaubt.

`.localci.conf` nennt den verschachtelten, generierten Projektpfad sowie
Vorbereitung und Ratsche. Der zentrale pre-push-Hook muss `inkle-md` noch in
`BROKER_ABGELOEST` aufnehmen. Bis dahin hält seine Konsistenzprüfung Code-Pushes
an. Für Projekte mit Testziel ruft der zentrale Hook `test.sh` auf; dieses führt
auch den Demo-Build aus. Die endgültige Abnahme braucht einen autorisierten
Code-Push, die Prüfung der Nutzungsspur und heruntergefahrene Projektgeräte.

**Der iOS-Host lebt in `hosts/ios/`.** Die bestehende Swift-Package-Suite läuft
auf macOS, weil sie Node über `Foundation.Process` startet. Das separate
`StoryWeaverDemoTests`-Ziel öffnet auf iPhone/iPad alle gebündelten Regalbücher in
JavaScriptCore und prüft das Wiederherstellen eines Spielstands. Die fünf
selbst geschriebenen Beispiele müssen weiterhin mit `lint --strict` sauber
bleiben (siehe oben). SwiftLint und swift-contracts sind hier nicht eingerichtet.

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
