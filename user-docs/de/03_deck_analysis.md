# 3. Deck-Analyse

Die Analyse eines Decks öffnest du über **Decks verwalten** →
**Deck analysieren** in der jeweiligen Deck-Zeile. Der Tab zeigt drei
Unter-Tabs: **Statische Analyse**, **Dynamische Analyse**,
**Bracket-Analyse** und **Empfehlungen**.

Alles außer dem Combo-Abgleich wird **lokal im Browser** aus den
Kartendaten des Decks berechnet — es gibt keinen KI-/LLM-Aufruf. Die
Combo-Liste gleicht das Backend mit einem lokalen Commander-Spellbook-
Snapshot ab, der bei der ersten Combo-Analyse lazy geladen und in
SQLite gespeichert wird. Die Einordnungen (Manarock, Fetchland, Board
Wipe usw.) sind
Muster-Erkennung über den Regeltext jeder Karte, keine offizielle oder
geprüfte Kategorisierung — bei ungewöhnlich formulierten Karten kann
eine Einordnung gelegentlich falsch sein oder fehlen.

## Statische Analyse

Eine rein numerische Auswertung mit einem Inhaltsverzeichnis zum
direkten Springen. Sie bewertet **nicht** Kartenqualität, Synergien
oder Archetyp — dafür ist "Dynamische Analyse" gedacht (siehe unten).

- **Übersichtskacheln**: Anzahl Tutoren, Anzahl Länder (und Anteil am
  Deck), durchschnittlicher Manawert mit/ohne Länder, Gesamt-Manawert
  und die Anzahl erkannter "Beschleuniger" (Manarocks + -dorks +
  Land-Ramp).
- **Manakurve**: ein Balkendiagramm plus Tabelle der Nichtland-Karten
  nach Manawert.
- **Erwartete verfügbare Mana pro Zug**: ein Liniendiagramm, das
  schätzt, wie viel Mana dir in welchem Zug zur Verfügung steht,
  basierend auf der exakten erwarteten Anzahl gespielter Landdrops aus
  Starthand und Zügen; Fetchlands werden beim Ausspielen geöffnet und
  finden ein Land, falls noch eines in der Bibliothek ist. Drei Linien
  werden gezeigt: nur Länder,
  Länder + Beschleuniger   ("realistisch" — Mittelwert aus 8.192 reproduzierbar
  gemischten Starthänden und Ziehungen) und Länder + Beschleuniger
  ("maximal" — günstige Ziehungen und Spielbarkeit). Manarocks können
  im Ausspielzug benutzt werden; Aktivierungskosten (z. B. bei Signets)
  werden von ihrem Ertrag abgezogen. Erkannte Länder wie Ancient Tomb
  tragen ihre tatsächliche Mana-Produktion bei. Manadorks produzieren
  erst ab dem Folgezug. Die Maximal-Kurve begrenzt Beschleuniger auf
  die nach Landdrops noch verfügbaren Handkarten. Eine vereinfachte Schätzung, keine volle
  Simulation; Mana wird als Erwartungswert berechnet, nicht als
  Wahrscheinlichkeit, die Kosten einer konkreten Karte bezahlen zu können.
- **Kartentyp-Verteilung**: Anzahl nach Typ (Kreatur, Land, Artefakt,
  Spontanzauber usw. — eine Karte mit zwei Typen zählt in beiden
  Balken).
- **Land-Archetypen**: Länder werden bekannten Zyklen zugeordnet —
  Basisland, Fetchland, Schockland, Painland, Checkland, Fastland,
  Slowland, Kampfland, Triome, Bounce-Land (Karoo), Horizon-/
  Canopy-Land, Kreaturland, MDFC (modale Zauber//Land-Karten),
  Utility-Land oder eine nicht erkannte Sammelkategorie.
- **Manasymbole: Kartenbedarf vs. Manaquellen**: pro Farbe, wie viele
  farbige Manasymbole deine Karten benötigen im Vergleich zu wie
  vielen Quellen (Länder, Rocks, Dorks), die diese Farbe erzeugen
  können.
- **Starthand & Landziehungen**: die hypergeometrische Wahrscheinlichkeit,
  genau *k* Länder in der Starthand (7 Karten) zu ziehen, plus eine
  Tabelle der erwarteten Länder im Zeitverlauf (unter Berücksichtigung
  des zusätzlichen Landes, das ein Fetchland effektiv findet).
- **Erkannte Beschleuniger**: die tatsächlichen Kartenlisten hinter
  den obigen Ramp-Zahlen — Manarocks, Manadorks, land-verzaubernde
  Auren, Land-Tutor-Ramp-Zauber, sowie Rituale und
  Treasure-Generatoren zur reinen Übersicht (letztere beide zählen
  nicht zu den dauerhaften Mana-Summen, da ein Ritual ein einmaliger
  Schub ist und ein Treasure-Token beim Nutzen verbraucht wird).
- **Funktionale Kategorien**: jede Nichtland-Karte wird genau einer
  Command-Zone-artigen Kategorie zugeordnet — Ramp, Card Advantage,
  Targeted Disruption, Mass Disruption oder Plan Cards (der Rest) —
  mit Unterkategorien (z. B. gliedert sich Targeted Disruption in
  Konterzauber, Entfernung, Bounce usw.) und einer separaten
  Tutoren-Liste (Tutoren schneiden quer durch die Kategorien, daher
  keine eigene Kategorie).
- **Commander-Spellbook-Combos**: gelistete Varianten, deren Karten im
  Deck enthalten sind. Der Server lädt beim ersten Aufruf den
  komprimierten Gesamtsnapshot von Commander Spellbook; spätere
  Analysen verwenden die lokale SQLite-Datenbank. Karten werden über
  den exakten Namen abgeglichen. Zusätzliche Template-Voraussetzungen
  werden angezeigt, aber nicht gegen das Deck geprüft — solche
  Varianten beeinflussen die Bracket-Schätzung nicht.

## Dynamische Analyse

Noch nicht implementiert. Diese soll später einmal Strategie,
Archetyp, Synergien und die Gesamtkohärenz eines Decks bewerten — der
Tab weist derzeit nur darauf hin.

## Bracket-Analyse

Eine **inoffizielle, heuristische Annäherung** an das
"Commander Brackets"-System von Wizards of the Coast (Beta, Stand des
Updates vom 14. Dezember 2026) — eine 5-stufige Skala, die die
Power-Level-Erwartung vor einem Spiel einordnen soll: 1 Exhibition,
2 Battlecruiser, 3 Clash, 4 High-Power, 5 Unlimited (umfasst cEDH). Das
ist **kein offizielles Urteil**, sondern nur eine grobe Schätzung. Der
Tab listet außerdem die fünf offiziellen Bracket-Definitionen.

Nicht alle Kriterien, die Brackets unterscheiden, lassen sich aus einer
Deckliste ablesen. Dieser Tab prüft die folgenden Signale:

- **Game Changers** — Karten auf WotCs offizieller Game-Changers-Liste
  (keine in Bracket 1–2, bis zu 3 in Bracket 3, bis zu 6 in Bracket 4,
  unbegrenzt in 5). Effiziente Tutoren wie Entomb oder Demonic
  Consultation sind selbst Game Changer; Tutoren sind kein eigenes
  Kriterium.
- **Permanent Fast Mana** — die Game Changer aus WotCs Fast-Mana-
  Kategorie (Mox Opal, Mana Vault, Ancient Tomb, …): in Bracket 3 gar
  nicht erlaubt, in Bracket 4 höchstens 3.
- **Mass Land Denial** — Effekte, die allen Spielern die Länder
  entziehen (nur in Bracket 5).
- **Extra-Turn-Karten** — eine einzelne ist unbedenklich; mehr als eine
  deutet auf die Absicht, mehrere Extra-Turns zu nehmen, die
  Bracket 1–3 ausschließen (geschätzt mindestens Bracket 4).

Zwei-Karten-Infinite-Combos werden aus Commander-Spellbook-Varianten
abgeleitet, deren ausdrücklich ausgewiesene Ergebnisse "Infinite"
enthalten. Varianten mit nicht geprüften Template-Voraussetzungen
werden nicht dafür verwendet. Bracket 1–3 erlauben keine
Zwei-Karten-Combos, daher hebt jede solche Combo die Schätzung auf
mindestens Bracket 4. Zur Info zeigt die App außerdem den frühesten Zug,
in dem die Teile ausgespielt werden können; dafür werden die Manawerte
zugweise mit der maximalen Mana-Kurve bezahlt (ungenutztes Mana wird
nicht übertragen; Farben und konkrete Spielsituationen werden nicht
simuliert).

Der Tab zeigt eine vorgeschlagene **Mindest-Bracket** samt Begründung,
sowie die tatsächlichen Karten hinter jedem Signal. Das Fehlen eines
Signals belegt nie, dass ein Deck in Bracket 1–3 gehört — nur die
Feinabstimmungs-Absicht (die sich nicht aus einer Liste ablesen lässt)
unterscheidet diese drei wirklich.

## Empfehlungen

Der Unter-Tab vergleicht die Manakurve mit Frank Karstens Commander-
Referenzmodell aus dem [TCGplayer-Leitfaden](https://www.tcgplayer.com/content/article/What-s-an-Optimal-Mana-Curve-and-Land-Ramp-Count-for-Commander/e22caad1-b04b-4f8a-951b-a41e9f08da14/).
Für Commander-Manawerte von 2 bis 6 zeigt er die Beispielzahlen des
Artikels für Zauber, Manarocks und Länder neben den erkannten Deckwerten.
Die Referenzkurve lässt sich als Tabelle oder Balkengrafik anzeigen. Der
Mana-Basis-Abschnitt nennt die Modellwerte für Länder und Manarocks sowie
die Differenz zwischen diesen Zielen und den Deckwerten.
Der Leitfaden empfiehlt einen Schwerpunkt auf Zwei-, Drei- und
Vier-Manazaubern, weniger Karten auf dem Manawert des Commanders und
generell mehr Länder, als viele verbreitete Vorlagen vorsehen. Das
vereinfachte Modell ist eine Referenz, keine Vorschrift; Synergien und
der konkrete Deckplan können Abweichungen rechtfertigen.

Modale doppelseitige Zauber/Land-Karten zählen in den Länderhinweisen als
halbes Land. Wo verfügbar, vergleicht die Mana-Basis die Länder- und
Rock-Zahlen mit dem Commander-spezifischen Referenzmodell. Sie zeigt
außerdem die grobe Untergrenze von 37 Ländern und den allgemeinen
Startpunkt von 42 Ländern plus Sol Ring. Außerhalb der Commander-
Referenzmodelle wird bei vorhandenem Sol Ring aus dem Rock-Länder-
Verhältnis ein grober Zielbereich abgeleitet. Das sind Richtwerte, keine
Regeln. Farbquellen-Hinweise verwenden
die heuristischen Zählungen der statischen Analyse; Verfügbarkeit,
getappte Länder und exakte Manakosten werden nicht berücksichtigt.

Der zusätzliche Vergleich **Empirische Länderschätzung und Ramp-Konsistenz**
nutzt Karstens veröffentlichte Formel von 2022: 31,42 + 3,13 × mittlerer
Nichtland-Manawert − 0,28 × günstige Zieh-/Ramp-Karten. Commander gehören
nicht zum Mittelwert. Günstig bedeutet meist Manawert höchstens zwei;
Ein-Mana-Cycling zählt ebenfalls. Jede Karte zählt einmal. Das gewöhnliche
Länderziel zieht den veröffentlichten MDFC-Anteil ab (0,38 nicht-mythic /
0,74 mythic) und rundet. Fehlt die Seltenheit, wird dieses Ziel zurückgehalten.
Das ist eine ungefähre 99-Karten-Referenz aus 60-Karten-Turnierdaten, kein
Deck-spezifisches Optimum.

Die Ramp-Tabelle zeigt exakte Chancen, mindestens eine erkannte frühe
Ramp-Karte sowie gemeinsam Länder und Ramp zu ziehen. Mit einer
Zuverlässigkeitspräferenz von 70%, 80% oder 90% erhältst du die nötige frühe
Ramp-Zahl bis Zug 2. Anforderungen an Länder und Ramp in der Starthand sind
separat wählbar. Die Rechnung verwendet die tatsächliche Bibliotheksgröße,
keine Mulligans oder zusätzlichen Kartenzüge und schließt Ziehen in Zug 1 ein.
Sie misst gezogene Karten, nicht verfügbares farbiges Mana oder gewirkte
Ramp. MDFCs zählen in diesen Wahrscheinlichkeiten weder als Länder noch als
Ramp. Frühe Ramp ist enger definiert als die Ramp der Regression. Beide
Eingabelisten und Grenzen stehen unter **Eingaben, Annahmen und Quellen**.

Der Combo-Abschnitt schlägt fehlende feste Kartenbestandteile aus
Commander-Spellbook-Varianten vor, die mindestens eine Karte mit dem
Deck gemeinsam haben. Die Vorschläge stammen aus dem lokalen
Spellbook-Snapshot und prüfen weder Template-Voraussetzungen noch die
tatsächliche Spielbarkeit der Combo. Sie ändern die Bracket-Schätzung
nicht.
